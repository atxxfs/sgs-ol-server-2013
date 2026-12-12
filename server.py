"""Loopback login gateway for the SanGuoSha 2.3.2 Flash client."""

import argparse
import getpass
import logging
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
USER_GOODS_REQ = 20804
USER_GOODS_REP = 20805
HEARTBEAT_REQ = 21102
HEARTBEAT_REP = 21103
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


def encode_user_info(account):
    # Fixed layout read by UserBaseData.Read at protocol version 232.
    identity = struct.pack(
        "<I40s4IBBH", account.id, account.nickname.encode("gbk"),
        0, 0, 0, 0, 1, 1, 0,
    )
    stats = struct.pack("<9I3H2B", *([0] * 14))
    avatar = struct.pack("<I64s3H", 0, b"", 0, 0, 0)
    history = struct.pack("<3I?4I2H?I", 0, 0, 0, False, 0, 0,
                          account.registered_at, 0, 0, 0, False, 0)
    return identity + stats + avatar + history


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
            if self.session_id:
                try:
                    accounts.close_session(self.session_id, reason)
                except pymysql.MySQLError:
                    LOG.exception("Could not close session %s", self.session_id)
                else:
                    LOG.info("Session %s for %s ended (%s)", self.session_id,
                             self.account.username, reason)

    def reply(self, message_id, payload, user_id=0):
        self.wfile.write(encode_packet(message_id, payload, user_id))

    def dispatch(self, message_id, payload):
        if message_id == CLIENT_LOGIN_REQ:
            self.login(payload)
        elif message_id == HEARTBEAT_REQ and len(payload) == 4:
            if self.session_id:
                accounts.touch_session(self.session_id)
            self.reply(HEARTBEAT_REP, struct.pack("<I", int(time.time())))
        elif self.account:
            if message_id == USER_BASE_INFO_REQ:
                if len(payload) >= 40 and read_text(payload[:40]) == self.account.nickname:
                    self.reply(USER_BASE_INFO_REP, encode_user_info(self.account),
                               self.account.id)
            elif message_id == USER_GOODS_REQ:
                self.reply(USER_GOODS_REP, struct.pack("<iB", 4, 0))
            elif message_id == SERVERSYS_SETTING_REQ:
                self.reply(SERVERSYS_SETTING_REP, struct.pack("<I", 0))
            elif message_id == MODEL_USER_COUNT_REQ:
                self.reply(MODEL_USER_COUNT_NTF, b"\0")
            elif message_id != SAVE_PERSONAL_SETTINGS_REQ:
                LOG.debug("Unhandled client message %s (%s bytes)", message_id, len(payload))

    def login(self, payload):
        if len(payload) != LOGIN_REQUEST.size:
            raise ValueError("invalid login request size")
        version, login_type, username_field, password_field, _, _, reserve, _ = (
            LOGIN_REQUEST.unpack(payload)
        )
        username = read_text(username_field).strip().lower()
        password = read_text(password_field)
        account = None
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
                    self.session_id = accounts.open_session(account.id)
                    self.account = account
                    LOG.info("Session %s opened for %s", self.session_id, account.username)
            except pymysql.MySQLError:
                LOG.exception("Login database operation failed")
                result, account = 53, None
        self.reply(
            CLIENT_LOGIN_REP,
            LOGIN_REPLY.pack(result, 0, username.encode("gbk"),
                             account.nickname.encode("gbk") if account else b""),
            account.id if account else 0,
        )


class LocalTCPServer(socketserver.ThreadingTCPServer):
    def __init__(self, port, handler):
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
