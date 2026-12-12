"""Loopback login gateway for the SanGuoSha 2.3.2 Flash client."""

import argparse
import getpass
import logging
import queue
import socket
import socketserver
import struct
import threading
import time
from contextlib import suppress

import pymysql
from cryptography.hazmat.decrepit.ciphers.modes import CFB
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms

import accounts
import lobby
import player_profile


HOST = "127.0.0.1"
POLICY_PORT = 843
GAME_PORT = 41000
CLIENT_VERSION = 232
HEADER = struct.Struct("<III")
LOGIN_REQUEST = struct.Struct("<HH48s48s40sHHB")
LOGIN_REPLY = struct.Struct("<HH48s40s")
MAX_FRAME_SIZE = 65_536

# SocketClient.as uses AES-CFB128 with this key and restarts the IV per payload.
KEY = bytes([
    243, 98, 18, 5, 19, 227, 137, 255, 35, 17, 215, 54, 1, 35, 16, 7,
    5, 162, 16, 0, 122, 204, 2, 60, 57, 1, 218, 46, 203, 18, 68, 139,
])
IV = bytes.fromhex("15FF010034AB4CD355FEA122084F1307")
PAYLOAD_CIPHER = Cipher(algorithms.AES(KEY), CFB(IV))
POLICY_REQUEST = b"<policy-file-request/>\0"
POLICY_RESPONSE = (
    b'<?xml version="1.0"?><cross-domain-policy>'
    b'<site-control permitted-cross-domain-policies="master-only"/>'
    b'<allow-access-from domain="127.0.0.1" to-ports="41000"/>'
    b'</cross-domain-policy>\0'
)

# protocol/ProtocolID.as
CLIENT_VERSION_NTF = 20017
CLIENT_LOGIN_REQ = 20201
CLIENT_LOGIN_REP = 20202
CLIENT_LOGOUT_REQ = 20205
SERVERSYS_SETTING_REQ = 20230
SERVERSYS_SETTING_REP = 20231
PRIVILEGED_IP_NTF = 20242
MODEL_USER_COUNT_NTF = 20413
MODEL_USER_COUNT_REQ = 20414
FRIEND_USER_DETAIL_REQ = 20628
USER_MONEY_NTF = 20801
USER_GOODS_REQ = 20804
USER_GOODS_REP = 20805
USER_ACHIEVEMENTS_REQ = 20901
USER_ACHIEVEMENTS_REP = 20902
HEARTBEAT_REQ = 21102
HEARTBEAT_REP = 21103
USER_DETAIL_REQ = 21402
USER_DETAIL_REP = 21403
USER_BASE_INFO_REQ = 21404
USER_BASE_INFO_REP = 21405
SAVE_PERSONAL_SETTINGS_REQ = 21410

LOG = logging.getLogger("sgs")


def encode_packet(message_id, payload=b"", user_id=0):
    encryptor = PAYLOAD_CIPHER.encryptor()
    encrypted = encryptor.update(payload) + encryptor.finalize()
    return HEADER.pack(message_id, HEADER.size + len(encrypted), user_id) + encrypted


def read_packet(stream):
    header = stream.read(HEADER.size)
    if not header:
        return None
    if len(header) != HEADER.size:
        raise ValueError("incomplete packet header")
    message_id, size, _ = HEADER.unpack(header)
    if not HEADER.size <= size <= MAX_FRAME_SIZE:
        raise ValueError(f"invalid packet size {size}")
    payload_size = size - HEADER.size
    encrypted = stream.read(payload_size)
    if len(encrypted) != payload_size:
        raise ValueError("incomplete packet payload")
    decryptor = PAYLOAD_CIPHER.decryptor()
    return message_id, decryptor.update(encrypted) + decryptor.finalize()


def read_text(field):
    return field.split(b"\0", 1)[0].decode("gbk")


class PolicyHandler(socketserver.StreamRequestHandler):
    timeout = 5

    def handle(self):
        if self.rfile.read(len(POLICY_REQUEST)) == POLICY_REQUEST:
            self.wfile.write(POLICY_RESPONSE)


class GatewayHandler(socketserver.StreamRequestHandler):
    timeout = 120

    def handle(self):
        self.account = None
        self.session_id = None
        self.outgoing = queue.Queue(maxsize=256)
        writer = threading.Thread(target=self.write_replies)
        writer.start()
        reason = "disconnected"
        try:
            # The version must be set before the client decodes login replies.
            self.wfile.write(
                encode_packet(CLIENT_VERSION_NTF, struct.pack("<I", CLIENT_VERSION))
                + encode_packet(PRIVILEGED_IP_NTF, struct.pack("<iIB", 1, 0, 0))
            )
            while packet := read_packet(self.rfile):
                message_id, payload = packet
                if message_id == CLIENT_LOGOUT_REQ:
                    reason = "logout"
                    break
                self.dispatch(message_id, payload)
        except TimeoutError:
            reason = "timeout"
        except (ConnectionError, OSError):
            pass
        except ValueError as error:
            reason = "protocol_error"
            LOG.debug("Invalid packet from %s: %s", self.client_address, error)
        except pymysql.MySQLError:
            reason = "database_error"
            LOG.exception("Gateway database operation failed")
        finally:
            self.server.lobby.logout(self)
            # Wake a blocked sender or reader when the other side has left.
            with suppress(OSError):
                self.request.shutdown(socket.SHUT_RDWR)
            with suppress(queue.Full):
                self.outgoing.put_nowait(None)
            writer.join()
            if self.session_id:
                try:
                    accounts.close_session(self.session_id, reason)
                except pymysql.MySQLError:
                    LOG.exception("Could not close session %s", self.session_id)
                else:
                    LOG.info("Session %s for %s ended (%s)", self.session_id,
                             self.account.username, reason)

    def reply(self, message_id, payload, user_id=0):
        try:
            self.outgoing.put_nowait(encode_packet(message_id, payload, user_id))
        except queue.Full:
            with suppress(OSError):
                self.request.shutdown(socket.SHUT_RDWR)

    def write_replies(self):
        try:
            while (packet := self.outgoing.get()) is not None:
                self.wfile.write(packet)
        except OSError:
            with suppress(OSError):
                self.request.shutdown(socket.SHUT_RDWR)

    def dispatch(self, message_id, payload):
        if message_id == CLIENT_LOGIN_REQ:
            self.login(payload)
        elif message_id == HEARTBEAT_REQ and len(payload) == 4:
            if self.session_id:
                accounts.touch_session(self.session_id)
            self.reply(HEARTBEAT_REP, struct.pack("<I", int(time.time())))
        elif self.account:
            if message_id in (USER_BASE_INFO_REQ, USER_DETAIL_REQ, FRIEND_USER_DETAIL_REQ,
                              USER_ACHIEVEMENTS_REQ):
                self.send_profile(message_id, payload)
            elif message_id == SAVE_PERSONAL_SETTINGS_REQ:
                changes = player_profile.decode_settings(payload)
                # The stock client echoes its local privacy settings at login.
                if not self.expect_settings_echo or len(payload) != 8:
                    accounts.save_settings(self.account.id, changes)
                self.expect_settings_echo = False
            elif message_id == USER_GOODS_REQ:
                self.reply(USER_GOODS_REP, struct.pack("<iB", 4, 0))
            elif message_id == SERVERSYS_SETTING_REQ:
                self.reply(SERVERSYS_SETTING_REP, struct.pack("<I", 0))
            elif message_id in lobby.REQUESTS:
                self.server.lobby.dispatch(self, message_id, payload)
            else:
                LOG.debug("Unhandled client message %s (%s bytes)", message_id, len(payload))

    def send_profile(self, message_id, payload):
        expected = 40 if message_id == USER_ACHIEVEMENTS_REQ else 48
        if len(payload) != expected:
            raise ValueError("invalid profile query size")
        nickname = read_text(payload[:40])
        row = None
        if message_id == USER_BASE_INFO_REQ:
            row = self.server.lobby.bot_profile(self, nickname)
        if row is None:
            row = accounts.profile(nickname)
        if row is None:
            return
        if message_id == USER_ACHIEVEMENTS_REQ:
            self.reply(USER_ACHIEVEMENTS_REP, player_profile.achievements(row), row["id"])
        elif message_id == USER_BASE_INFO_REQ:
            self.reply(USER_BASE_INFO_REP, player_profile.user_info(row), row["id"])
            if row["id"] == self.account.id:
                money = struct.pack("<7i", row["coins"], row["gold"], 1, 0, 0,
                                    row["yuanbao"], row["silver"])
                self.reply(USER_MONEY_NTF, money, row["id"])
        else:
            detail = player_profile.encode_detail(row["game_statistics"])
            self.reply(USER_DETAIL_REP, player_profile.user_info(row) + detail, row["id"])

    def login(self, payload):
        if len(payload) != LOGIN_REQUEST.size:
            raise ValueError("invalid login request size")
        version, login_type, username_field, password_field, _, _, reserve, _ = (
            LOGIN_REQUEST.unpack(payload)
        )
        username = read_text(username_field).strip().lower()
        password = read_text(password_field)
        account = None
        options = b""
        if self.account:
            result = 5
        elif version != CLIENT_VERSION:
            result = 62
        elif login_type != 1 or reserve:
            result = 57
        else:
            try:
                result, account = accounts.authenticate(username, password)
                if account:
                    row = accounts.profile(account.nickname)
                    options = player_profile.login_settings(row["game_settings"])
                    self.session_id = accounts.open_session(account.id)
                    self.expect_settings_echo = True
                    self.account = account
                    level, _ = player_profile.level_progress(row["experience"])
                    self.server.lobby.login(self, level, row)
                    LOG.info("Session %s opened for %s", self.session_id, account.username)
            except pymysql.MySQLError:
                LOG.exception("Login database operation failed")
                result, account = 53, None
        self.reply(
            CLIENT_LOGIN_REP,
            LOGIN_REPLY.pack(result, 0, username.encode("gbk"),
                             account.nickname.encode("gbk") if account else b"")
            + (options if account else b""),
            account.id if account else 0,
        )


class LocalTCPServer(socketserver.ThreadingTCPServer):
    def __init__(self, port, handler):
        self.lobby = lobby.Lobby()
        self.clients = set()
        self.clients_lock = threading.Lock()
        super().__init__((HOST, port), handler)

    def process_request(self, request, client_address):
        with self.clients_lock:
            self.clients.add(request)
        super().process_request(request, client_address)

    def shutdown_request(self, request):
        super().shutdown_request(request)
        with self.clients_lock:
            self.clients.discard(request)

    def server_close(self):
        with self.clients_lock:
            for client in self.clients:
                with suppress(OSError):
                    client.shutdown(socket.SHUT_RDWR)
        super().server_close()


def serve():
    with LocalTCPServer(POLICY_PORT, PolicyHandler) as policy:
        with LocalTCPServer(GAME_PORT, GatewayHandler) as gateway:
            accounts.close_abandoned_sessions()
            policy_thread = threading.Thread(target=policy.serve_forever)
            policy_thread.start()
            LOG.info("Flash policy at %s:%s, gateway at %s:%s",
                     HOST, POLICY_PORT, HOST, GAME_PORT)
            try:
                gateway.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                policy.shutdown()
                policy_thread.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="run the Flash policy and login gateway")
    create = commands.add_parser("create-account", help="create a local game account")
    create.add_argument("username")
    create.add_argument("--nickname")
    commands.add_parser("status", help="show game accounts and session status (UTC)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        accounts.initialize()
        if args.command == "create-account":
            password = getpass.getpass("Game password: ")
            if password != getpass.getpass("Confirm game password: "):
                parser.error("passwords do not match")
            account_id = accounts.create_account(args.username, password, args.nickname)
            print(f"Created account #{account_id}")
        elif args.command == "status":
            print("username\tnickname\tactive_sessions\tlast_login_utc\tlast_seen_utc\tlast_logout_utc")
            for row in accounts.list_status():
                print("\t".join(str(value) if value is not None else "-" for value in row))
        else:
            serve()
    except pymysql.err.IntegrityError as error:
        if error.args[0] == 1062:
            parser.error("username or nickname already exists")
        parser.error(str(error))
    except (ValueError, OSError, pymysql.MySQLError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
