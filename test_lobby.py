"""Exercise the Flash lobby through the login gateway with isolated accounts."""

import select
import socket
import struct
import threading
import unittest
from contextlib import ExitStack
from unittest.mock import patch

import accounts
import lobby
import server


class Client:
    def __init__(self, address, name):
        self.sock = socket.create_connection(address, timeout=3)
        self.stream = self.sock.makefile("rb", buffering=0)
        self.get(20017)
        self.get(20242)
        self.send(20201, server.LOGIN_REQUEST.pack(232, 1, name.encode(), b"x", b"", 0, 0, 0))
        assert server.LOGIN_REPLY.unpack_from(self.get(20202))[0] == 1

    def close(self):
        self.stream.close()
        self.sock.close()

    def send(self, mid, data):
        self.sock.sendall(server.encode_packet(mid, data))

    def get(self, mid):
        actual, data = server.read_packet(self.stream)
        assert actual == mid, (actual, mid)
        return data

    def page(self, mode=1, op=2, target=0, filters=1024, section=3):
        self.send(20401, lobby.PAGE.pack(op, section, mode, target, filters))
        assert self.get(20402) == b"\x01\x00"
        return self.rows()

    def rows(self):
        data = self.get(20404)
        page, size = struct.unpack_from("<IH", data)
        pos = 6
        rows = []
        for _ in range(size):
            length, rid = struct.unpack_from("<BI", data, pos)
            rows.append((rid, data[pos+10], data[pos+13], data[pos+26:pos+length]))
            pos += length
        assert pos == len(data)
        return page, rows

    def removed(self):
        data = self.get(20405)
        _, count = struct.unpack_from("<IH", data)
        entries = list(struct.iter_unpack("<HHI", data[6:]))
        assert len(entries) == count and all(e[:2] == (8, 0) for e in entries)
        return [i for _, _, i in entries]

    def create(self, name, capacity=8):
        self.send(20501, lobby.CREATE.pack(name, b"", 3, capacity, 5 if capacity == 5 else 2,
                                           0, True, False, 0, 1, False, False))
        result, rid = struct.unpack_from("<HI", self.get(20502))
        assert result == 1
        return rid


class LobbyTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        def auth(name, password):
            return 1, accounts.Account(int(name[1:]), name, name, 0)
        for key, fn in {
            "authenticate": auth, "open_session": lambda uid: str(uid),
            "close_session": lambda *args: None,
            "profile": lambda name: dict(game_settings={}, experience=15000, title_id=0, coins=0),
        }.items():
            stack.enter_context(patch.object(accounts, key, fn))
        self.gateway = stack.enter_context(server.LocalTCPServer(0, server.GatewayHandler))
        self.gateway.lobby.page_size = 1
        thread = threading.Thread(target=self.gateway.serve_forever)
        thread.start()
        stack.callback(thread.join)
        stack.callback(self.gateway.shutdown)
        self.next_id = 1
        self.stack = stack

    def connect(self):
        client = Client(self.gateway.server_address, f"u{self.next_id}")
        self.next_id += 1
        self.stack.callback(client.close)
        return client

    def test_pages_and_disconnect(self):
        first, second, observer, other, next_page = [self.connect() for _ in range(5)]
        for mode in (5, 16, 15):
            self.assertEqual(other.page(mode), (1, []))
        self.assertEqual(observer.page(), (1, []))
        first.page()
        a = first.create(b"first")
        self.assertEqual(observer.rows(), (1, [(a, 8, 1, b"first")]))
        second.page()
        b = second.create(b"second")
        next_page.page()
        self.assertEqual(next_page.page(op=3), (2, [(b, 8, 1, b"second")]))
        first.close()
        self.assertEqual(observer.removed(), [a])
        self.assertEqual(observer.rows(), (1, [(b, 8, 1, b"second")]))
        self.assertEqual(next_page.page(op=1), (1, [(b, 8, 1, b"second")]))
        self.assertFalse(select.select([other.sock], [], [], 0.1)[0])

    def test_ai_rooms_start_at_identity_assignment(self):
        from chibi.generals import GENERALS, standard

        for mode, capacity in ((5, 5), (16, 5), (1, 8), (15, 8)):
            with self.subTest(mode=mode):
                owner = self.connect()
                owner.page(mode)
                rid = owner.create(b"game", capacity)
                owner.send(20507, struct.pack("<ii", 1, 0))
                packet = owner.get(20508)
                self.assertEqual(struct.unpack_from("<iHH", packet), (1, 1, capacity))
                seats = list(struct.iter_unpack("<I40sBB??", packet[8:]))
                ids = [seat[0] for seat in seats]
                self.assertEqual(len(set(ids)), capacity)
                self.assertEqual(len({s[1] for s in seats}), capacity)
                self.assertEqual([(s[3], s[4], s[5]) for s in seats],
                                 [(i, i == 0, i != 0) for i in range(capacity)])
                owner.get(20517)
                self.assertEqual(owner.get(21205), struct.pack("<H", capacity)
                                 + b"".join(bytes((i, i != 0)) for i in range(capacity)))
                owner.send(21404, seats[1][1] + bytes(8))
                bot_id, bot_name = struct.unpack_from("<I40s", owner.get(21405))
                self.assertEqual((bot_id, bot_name), seats[1][:2])
                viewer = self.connect()
                self.assertEqual(viewer.page(mode, filters=257)[1][0][1], capacity)
                owner.send(21206, struct.pack("<i", 1))
                self.assertEqual(owner.get(21207), struct.pack("<i", 1))
                layout = owner.get(21208)
                self.assertEqual(layout[0], 1)
                slots = list(struct.iter_unpack("<IB", layout[1:]))
                self.assertEqual(len(slots), 8)
                self.assertCountEqual([i for i, _ in slots if i], ids)
                self.assertEqual(viewer.removed(), [rid])
                with self.gateway.lobby.lock:
                    room = self.gateway.lobby.rooms[mode, 3][rid]
                    game = room.game
                    self.assertEqual(game.state, "roles_assigned")
                    self.assertTrue(all(not m.general and not m.hand for m in game.players))
                    self.assertEqual(game.players[0].role, "lord")
                    self.assertEqual(slots[:capacity],
                                     [(p.account.id, i) for i, p in room.seats.items()])
                    figures = [lobby.FIGURES[p.role] for p in game.players]
                    self.assertCountEqual(figures, [1, 2, 3, 3, 4] if capacity == 5
                                          else [1, 2, 2, 3, 3, 3, 3, 4])
                    human_seat = room.master.seat
                    packs = {"standard_cards", "standard_ex_cards"}
                    if mode in (15, 16):
                        packs.add("maneuvering")
                        expected = set(GENERALS) - {"shenlvbu1", "shenlvbu2"}
                    else:
                        expected = {r[0] for r in standard.GENERALS if not r[4]}
                    self.assertEqual(set(game.general_pool), expected)
                    self.assertEqual({c.pack for c in game.pile}, packs)
                self.assertEqual(owner.get(21223), bytes((1, 0, 1)))
                if human_seat:
                    self.assertEqual(owner.get(21223), bytes((figures[human_seat], human_seat, 1)))
                offer = owner.get(21224)
                self.assertEqual(offer[0], 2 if human_seat else 1)
                self.assertEqual((len(offer) - 7) % 3, 0)
                owner.send(21206, struct.pack("<i", 1))
                self.assertEqual(owner.get(21207), struct.pack("<i", 7))
                owner.send(20505, struct.pack("<?I", True, 1))
                self.assertEqual(struct.unpack("<HHI", owner.get(20506)), (1, 1, rid))
                self.assertEqual(viewer.page(mode), (1, []))

    def test_hulao_lobby_to_result_and_rematch(self):
        from chibi.generals import standard, wind
        from chibi.match import Match
        from chibi.wire_ids import GENERAL

        # Give the real socket writer time to drain its bounded outgoing queue.
        self.stack.enter_context(patch.object(Match, "delay_seconds", return_value=0.002))
        owner, viewer = self.connect(), self.connect()
        self.assertEqual(owner.page(17, section=4), (1, []))
        owner.send(20501, lobby.CREATE.pack(b"hulao", b"", 15, 4, 4, 0,
                                          True, False, 0, 1, False, False))
        ok, rid = struct.unpack_from("<HI", owner.get(20502))
        self.assertEqual(ok, 1)
        self.assertEqual(viewer.page(17, section=4), (1, [(rid, 4, 1, b"hulao")]))
        owner.send(20507, struct.pack("<ii", 1, 0))
        seats = list(struct.iter_unpack("<I40sBB??", owner.get(20508)[8:]))
        self.assertEqual([s[3:] for s in seats], [(0, True, False), (1, False, True),
                                                  (2, False, True), (3, False, True)])
        self.assertEqual(len({s[0] for s in seats}), 4)
        rule = lobby.RULE.unpack_from(owner.get(20517), 1)
        self.assertEqual(rule[3], 1 | 4 | 8)
        self.assertEqual(owner.get(21205), bytes((4, 0, 0, 0, 1, 1, 2, 1, 3, 1)))
        room = self.gateway.lobby.rooms[17, 4][rid]
        pool = {row[0] for pack in (standard, wind) for row in pack.GENERALS}
        for seed, expected_seat in ((0, 1), (2, 0)):
            game = room.game
            self.assertEqual(game.mode, "04_1v3")
            self.assertEqual(set(game.general_pool), pool)
            self.assertEqual({c.pack for c in game.pile}, {"standard_cards", "maneuvering"})
            self.assertNotIn("lightning", {c.name for c in game.pile})
            game.rng.seed(seed)
            owner.send(21206, struct.pack("<i", 1))
            self.assertEqual(owner.get(21207), struct.pack("<i", 1))
            layout = list(struct.iter_unpack("<IB", owner.get(21208)[1:]))
            self.assertCountEqual([uid for uid, _ in layout if uid], [s[0] for s in seats])
            seat = next(i for uid, i in layout if uid == seats[0][0])
            self.assertEqual(seat, expected_seat)
            for i in range(4):
                self.assertEqual(owner.get(21223), bytes((i + 1, i, 1)))
            self.assertEqual(owner.get(21227), struct.pack("<BBHB", 1, 0, 191, 5))
            if seat == 0:
                owner.send(21229, bytes((seat, 2)))
            draws, selections, waiting = {}, {}, []
            first = announced = picked = None
            while True:
                mid, body = server.read_packet(owner.stream)
                if mid == 21224:
                    offers = [x for x, enabled in struct.iter_unpack("<H?", body[7:]) if enabled]
                    if body[0] == 1:
                        self.assertEqual(len(offers), 3)
                        self.assertTrue(set(offers) <= {GENERAL[n] for n in pool})
                        picked = offers[0]
                        owner.send(21225, struct.pack("<H", picked))
                        owner.send(21229, bytes((seat, 2)))
                    else:
                        self.assertEqual(body[0], 2)
                        self.assertEqual(len(offers), 1)
                        waiting.append(offers[0])
                elif mid == 21227 and first is None:
                    _, i, hero, _ = struct.unpack("<BBHB", body)
                    selections[i] = hero
                elif mid == 21209 and first is None and body[:2] == bytes((1, 5)):
                    count, visible = struct.unpack_from("<HH", body, 11)
                    self.assertEqual(visible, count if body[3] == seat else 0)
                    draws[body[3]] = count
                elif mid == 21272:
                    announced = body
                elif mid == 21213 and first is None:
                    first = body
                elif mid == 21228:
                    break
            self.assertEqual(announced, bytes((1,)))
            self.assertEqual(first, bytes((1, 0)))
            self.assertEqual(waiting, [i for i in (1, 2, 3) if i != seat])
            self.assertEqual(selections.get(seat), picked)
            self.assertEqual(draws, {0: 8, 1: 3, 2: 4, 3: 5})
            self.assertEqual(selections, {i: GENERAL[game.players[i].general] for i in (1, 2, 3)})
            self.assertEqual(struct.unpack_from("<BHBB", body),
                             (4, 0, {"lord": 1, "rebel": 2, "draw": 0}[game.result["side"]], 4))
            records = list(struct.iter_unpack("<BBBB??hhhBhi", body[5:]))
            self.assertEqual([r[:3] for r in records], [(i, i + 1, p.alive) for i, p in enumerate(game.players)])
            owner.get(21205)
            self.assertIsNot(room.game, game)

    def test_play_two_matches_in_same_room(self):
        import time
        from chibi.match import Match

        # Keep the socket writer concurrent, without spending minutes on bot timers.
        self.stack.enter_context(patch.object(Match, "delay_seconds", return_value=0.002))
        for mode, capacity in ((5, 5), (15, 8)):
            owner = self.connect()
            owner.page(mode)
            rid = owner.create(b"play", capacity)
            for seed in (17, 23):
                room = self.gateway.lobby.rooms[mode, 3][rid]
                played = room.game
                room.game.rng.seed(seed)
                owner.send(21206, struct.pack("<i", 1))
                owner.get(21207)
                slots = list(struct.iter_unpack("<IB", owner.get(21208)[1:]))
                seat = next(s for uid, s in slots if uid == room.master.account.id)
                picked = None
                generals = []
                first_turn = None
                draws = {}
                while True:
                    mid, payload = server.read_packet(owner.stream)
                    if mid == 21224 and payload[0] == 1:
                        picked = struct.unpack_from("<H", payload, 7)[0]
                        owner.send(21225, struct.pack("<H", picked))
                        owner.send(21229, bytes((seat, 2)))
                    elif mid == 21227:
                        generals.append(dict((s, g) for s, g, _ in
                                             struct.iter_unpack("<BHB", payload[1:])))
                    elif mid == 21209 and first_turn is None and payload[:2] == bytes((1, 5)):
                        receiver = payload[3]
                        count, visible = struct.unpack_from("<HH", payload, 11)
                        self.assertEqual(visible, count if receiver == seat else 0)
                        draws[receiver] = draws.get(receiver, 0) + count
                    elif mid == 21213 and first_turn is None:
                        first_turn = payload[0]
                    elif mid == 21228:
                        self.assertEqual(payload[4], capacity)
                        self.assertEqual(len(payload), 5 + capacity * 19)
                        for record in struct.iter_unpack("<BBBB??hhhBhi", payload[5:]):
                            self.assertEqual(record[2], int(played.players[record[0]].alive))
                        break
                self.assertEqual(first_turn, 0)
                self.assertEqual(list(generals[0]), [0])
                self.assertEqual(len(generals[-1]), capacity - 1)
                if seat:
                    self.assertEqual(generals[1], {seat: picked})
                self.assertEqual((generals[0] | generals[-1])[seat], picked)
                self.assertTrue(all(draws[i] >= 4 for i in range(capacity)))
                owner.get(21205)

