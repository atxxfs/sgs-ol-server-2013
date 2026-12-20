"""Version 232 lobby state. A gateway owns one Lobby, shared by its sessions."""

from collections import Counter
from dataclasses import dataclass, field
from itertools import count
import struct
import threading
import logging

from chibi.engine import Game
from chibi.match import Match, MatchClosed
from chibi import game_protocol


# Enabled SectionS entries in config/global/simplified.sgsc, Modes.xml.
HULAO = 17
HULAO_EXPANSION = 1 | 4 | 8  # ExpansionType.NORMAL, FENG, JUN
SECTIONS = {5: (3, 4), 16: (3,), 1: (3, 4, 5), 15: (3, 4, 5, 6), HULAO: (4,)}
CAPACITY = {5: 5, 16: 5, 1: 8, 15: 8, HULAO: 4}
FIGURES = game_protocol.FIGURES
PAGE_SIZE = 20
WAITING, GAMING, SHOW_ALL = 256, 512, 1024
PAGE = struct.Struct("<iiiII")
CREATE = struct.Struct("<50s16sIBBH??IB??")
SIT = struct.Struct("<II16sBB4I")
RULE = struct.Struct("<I50s16sIBB????BB")
PAGE_HEADER = struct.Struct("<IH")
REQUESTS = {20401, 20403, 20414, 20501, 20539, 20505, 20507, 20515, 20519,
            21203, 21206, 20811, 20813, 21229, 21253} | game_protocol.REQUESTS


def unpack(layout, data):
    try:
        return struct.unpack(layout, data)
    except struct.error as exc:
        raise ValueError("invalid lobby message size") from exc


def field_text(raw):
    value = raw.partition(b"\0")[0]
    value.decode("gbk")
    return value


@dataclass(eq=False)
class Player:
    client: object
    level: int
    title: int
    coins: int
    channel: tuple | None = None
    page: int = 1
    filters: int = SHOW_ALL
    visible: dict = field(default_factory=dict)
    room: object = None
    seat: int = 255
    ready: bool = False

    @property
    def playing(self):
        return bool(self.room and self.room.playing)

    @property
    def account(self):
        return self.client.account

    def send(self, message, data):
        self.client.reply(message, data, self.account.id)


@dataclass
class Bot:
    id: int
    nickname: str
    seat: int
    ready: bool = True
    level: int = 0
    title: int = 0
    coins: int = 0

    @property
    def account(self):
        return self


@dataclass
class Room:
    id: int
    channel: tuple
    name: bytes
    password: bytes
    expansion: int
    capacity: int
    minimum: int
    min_level: int
    allow_view: bool
    double_traitor: bool
    seat_mode: int
    master: Player
    seats: dict = field(default_factory=dict)
    max_level: int = 255
    seconds: int = 15
    mute: bool = False
    game: Game = field(init=False)
    match: Match | None = None

    def __post_init__(self):
        if self.channel[0] == HULAO:
            self.expansion = HULAO_EXPANSION
            self.double_traitor = False
            self.minimum = self.capacity
            self.game = Game("04_1v3")
            # The Flash room distinguishes the EX mini-pack from NORMAL.
            self.game.pile = [c for c in self.game.pile if c.pack in ("standard_cards", "maneuvering")]
            return
        ruleset = "standard" if self.channel[0] in (1, 5) else "military"
        self.game = Game(f"{self.capacity:02}p", ruleset=ruleset)

    @property
    def playing(self):
        return self.game.state != "lobby"

    def humans(self):
        return [p for p in self.seats.values() if isinstance(p, Player)]

    def row(self):
        body = struct.pack("<II13BI", self.id, self.expansion, bool(self.password),
                           len(self.seats), self.capacity, self.allow_view,
                           2 if self.playing else 1, self.seat_mode, self.seconds,
                           self.mute, self.double_traitor, 0, self.min_level,
                           self.max_level, 0, 0) + self.name
        return bytes([len(body) + 1]) + body

    def rule(self, first, recipient):
        password = self.password if recipient is self.master else b""
        return (bytes([first]) + RULE.pack(self.id, self.name, password, self.expansion,
                self.seat_mode, self.seconds, self.double_traitor, self.allow_view,
                self.mute, False, self.min_level, self.max_level)
                + struct.pack("<i", 1 if first else 3))

    def seat_list(self, kind=1):
        records = [struct.pack("<I40sBB??", p.account.id, p.account.nickname.encode("gbk"),
                               1, seat, p is self.master, p.ready)
                   for seat, p in sorted(self.seats.items())]
        return struct.pack("<iHH", kind, 1, len(records)) + b"".join(records)

    def can_join(self, player):
        return (not self.playing and len(self.seats) < self.capacity
                and self.min_level <= player.level <= self.max_level
                and all(p.account.id != player.account.id for p in self.seats.values()))


class Lobby:
    def __init__(self, page_size=PAGE_SIZE):
        self.lock = threading.Lock()
        self.users = {}
        self.rooms = {(mode, section): {} for mode, sections in SECTIONS.items()
                      for section in sections}
        self.ids = count(1)
        self.bot_ids = count(0x70000000)
        self.page_size = page_size

    def login(self, client, level, profile):
        with self.lock:
            self.users[client] = Player(client, level, profile["title_id"], profile["coins"])

    def logout(self, client):
        with self.lock:
            p = self.users.pop(client, None)
            if p and p.room:
                self.remove_seat(p, 2)

    def bot_profile(self, client, nickname):
        with self.lock:
            room = self.users[client].room
            if room:
                for bot in room.seats.values():
                    if isinstance(bot, Bot) and bot.nickname == nickname:
                        return dict(id=bot.id, nickname=nickname, experience=0, title_id=0,
                                    civil=0, military=0, valor=0, coins=0, registered_at=0,
                                    game_statistics={})
        return None

    def dispatch(self, client, message, data):
        with self.lock:
            p = self.users[client]
            if message in game_protocol.REQUESTS:
                if p.room and p.room.match:
                    p.room.match.submit(p.seat, message, data)
            elif message == 21229:
                seat, flag = unpack("<BB", data)
                if p.room and p.room.match and seat == p.seat and flag in (1, 2):
                    p.room.match.trusteeship(seat, flag)
            elif message == 21253 and not data and p.room and p.room.match:
                p.send(21254, p.room.match.discard_packet)
            elif message in (20811, 20813):
                if len(data) >= 8:
                    goods, base = struct.unpack_from("<II", data)
                    p.send(20812, struct.pack("<IIBIII", 3, 1, 0, p.account.id, goods, base))
            elif message == 20401:
                self.enter_page(p, *unpack(PAGE.format, data))
            elif message == 20403:
                if not p.room:
                    p.channel = None
                    p.visible.clear()
            elif message == 20414:
                counts = Counter(u.channel for u in self.users.values() if u.channel)
                p.send(20413, bytes([len(counts)]) + b"".join(
                    struct.pack("<BBI", *key, n) for key, n in counts.items()))
            elif message == 20501:
                self.create(p, *unpack(CREATE.format, data))
            elif message == 20539:
                self.sit(p, *unpack(SIT.format, data))
            elif message == 20505:
                force, _ = unpack("<?I", data)
                room = p.room
                result = 3 if not room else 5 if room.playing and not force else 1
                p.send(20506, struct.pack("<HHI", result, 1, room.id if room else 0))
                if result == 1:
                    self.remove_seat(p, 1)
            elif message == 20507:
                kind, _ = unpack("<iI", data)
                if p.room:
                    p.send(20508, p.room.seat_list(kind))
                    p.send(20517, p.room.rule(True, p))
                    seats = p.room.seats
                    p.send(21205, struct.pack("<H", len(seats)) + b"".join(
                        struct.pack("<B?", seat, u.ready) for seat, u in sorted(seats.items())))
                else:
                    p.send(20508, struct.pack("<iHH", kind, 3, 0))
            elif message == 20515:
                self.modify(p, *unpack(RULE.format, data))
            elif message == 20519:
                room_id, _ = unpack("<II", data)
                room = self.rooms.get(p.channel, {}).get(room_id)
                seats = room.seats.values() if room else ()
                p.send(20520, struct.pack("<IB", room_id, len(seats)) + b"".join(
                    struct.pack("<40sIHIBBHI", u.account.nickname.encode("gbk"), 0,
                                u.title & 65535, u.coins, u.level, 1, 0, u.account.id)
                    for u in seats))
            elif message == 21203:
                ready, = unpack("<?", data)
                p.send(21204, struct.pack("<i", 1 if p.room and not p.playing else 3))
                if p.room and not p.playing:
                    p.ready = ready
                    p.room.game.ready(p.room.game.players[p.seat], ready)
                    for u in p.room.humans():
                        u.send(21205, struct.pack("<HB?", 1, p.seat, ready))
            elif message == 21206:
                unpack("<i", data)
                self.start(p)

    def matching(self, p):
        rows = self.rooms[p.channel].values()
        states = p.filters & (WAITING | GAMING)
        if p.filters & SHOW_ALL or not states:
            return list(rows)
        return [r for r in rows if states & (GAMING if r.playing else WAITING)]

    def enter_page(self, p, operation, section, mode, target, filters):
        channel = mode, section
        if p.room:
            p.send(20402, struct.pack("<H", 7))
            return
        if operation == 8:
            p.channel = None
            p.visible.clear()
            p.send(20402, struct.pack("<H", 1))
            return
        if channel not in self.rooms or operation not in range(1, 8):
            p.send(20402, struct.pack("<H", 3))
            return
        if channel != p.channel:
            p.page = 1
        p.channel, p.filters = channel, filters
        rows = self.matching(p)
        last = max(1, (len(rows) + self.page_size - 1) // self.page_size)
        target = {1: p.page, 2: 1, 3: p.page + 1, 4: p.page - 1,
                  5: target, 6: last, 7: 1}[operation]
        p.page = max(1, min(target, last))
        p.send(20402, struct.pack("<H", 1))
        self.send_page(p, rows, reset=True)

    def send_page(self, p, rows, reset=False):
        p.page = min(p.page, max(1, (len(rows) + self.page_size - 1) // self.page_size))
        start = (p.page - 1) * self.page_size
        visible = {r.id: r.row() for r in rows[start:start + self.page_size]}
        # 20402 success clears the view. Otherwise 20404 only appends:
        # remove disappeared/changed rows before sending their replacements.
        if not reset:
            removed = [i for i, old in p.visible.items() if visible.get(i) != old]
            if removed:
                p.send(20405, PAGE_HEADER.pack(p.page, len(removed)) + b"".join(
                    struct.pack("<HHI", 8, 0, i) for i in removed))
        added = [row for i, row in visible.items() if reset or p.visible.get(i) != row]
        if reset or added:
            p.send(20404, PAGE_HEADER.pack(p.page, len(added)) + b"".join(added))
        p.visible = visible

    def changed(self, channel):
        for p in self.users.values():
            if p.channel == channel and not p.room:
                self.send_page(p, self.matching(p))

    def create(self, p, name, password, expansion, capacity, minimum, level,
               view, double, coins, seat_mode, renamed, ban):
        name, password = field_text(name), field_text(password)
        if p.room:
            result = 8
        elif not p.channel:
            result = 30
        elif (not name or capacity != CAPACITY[p.channel[0]] or not 1 <= minimum <= capacity
              or level > 255 or seat_mode not in (1, 2)):
            result = 2
        else:
            result = 1
        if result != 1:
            p.send(20502, struct.pack("<HIB3xI50s", result, 0, 0, 0, b""))
            return
        room = Room(next(self.ids), p.channel, name, password, expansion, capacity,
                    minimum, level, view, double, seat_mode, p)
        self.rooms[p.channel][room.id] = room
        self.take_seat(p, room, 0)
        room.game.join(p.account.nickname)
        for seat in range(1, capacity):
            bot_id = next(self.bot_ids)
            nickname = f"AI-{bot_id}"
            if nickname == p.account.nickname:
                nickname += "-2"
            member = room.game.add_ai(nickname)
            room.seats[seat] = Bot(bot_id, member.nickname, seat, member.ready)
        p.send(20502, struct.pack("<HIB3xI50s", 1, room.id, 0, 1, room.name))
        self.changed(p.channel)

    @staticmethod
    def take_seat(p, room, seat):
        p.room, p.seat, p.ready = room, seat, False
        p.visible.clear()
        room.seats[seat] = p

    def sit(self, p, kind, room_id, password, seat, invited, quick, arg1, arg2, arg3):
        rooms = self.rooms.get(p.channel, {})
        room = rooms.get(room_id)
        if kind == 2:
            room = next((r for r in rooms.values() if r.can_join(p) and not r.password), None)
        if p.room:
            result = 2
        elif not p.channel or kind not in (1, 2):
            result = 21
        elif not room:
            result = 16
        elif room.playing:
            result = 20
        elif len(room.seats) == room.capacity:
            result = 17
        elif field_text(password) != room.password:
            result = 8
        elif not room.min_level <= p.level <= room.max_level:
            result = 23 if p.level < room.min_level else 24
        elif any(u.account.id == p.account.id for u in room.seats.values()):
            result = 9
        elif seat != 255 and (seat >= room.capacity or seat in room.seats):
            result = 11
        else:
            result = 1
            if seat == 255:
                seat = next(i for i in range(room.capacity) if i not in room.seats)
            self.take_seat(p, room, seat)
        mode, section = p.channel or (0, 0)
        p.send(20504, struct.pack("<iIIBB2x50s?BB", result, room.id if room else 0, 1,
                                 seat, kind & 255, room.name if room else b"", False,
                                 section, mode))
        if result == 1:
            for u in room.humans():
                if u is not p:
                    u.send(20508, room.seat_list())
            self.changed(p.channel)

    def remove_seat(self, p, reason):
        room = p.room
        if room.match:
            room.match.disconnect(p.seat)
        del room.seats[p.seat]
        for u in room.humans():
            u.send(20509, struct.pack("<iIBI", reason, p.account.id, p.seat, 0))
        p.room, p.seat, p.ready = None, 255, False
        if not room.humans():
            del self.rooms[room.channel][room.id]
        elif p is room.master:
            room.master = room.humans()[0]
            for u in room.humans():
                u.send(21202, struct.pack("<H", room.master.seat))
        self.changed(room.channel)

    def modify(self, p, room_id, name, password, expansion, mode, seconds, double,
               view, mute, ban, minimum, maximum):
        r = p.room
        if not r or r.id != room_id:
            result = 4
        elif r.master is not p:
            result = 7
        elif r.playing:
            result = 6
        elif mode not in (1, 2) or seconds not in (5, 8, 10, 15, 20, 25, 30) or minimum > maximum:
            result = 3
        else:
            name, password = field_text(name), field_text(password)
            if r.game.hulao:
                expansion, double = HULAO_EXPANSION, False
            r.name, r.password, r.expansion = name, password, expansion
            r.seat_mode, r.seconds, r.double_traitor = mode, seconds, double
            r.allow_view, r.mute, r.min_level, r.max_level = view, mute, minimum, maximum
            result = 1
        p.send(20516, struct.pack("<i", result))
        if result == 1:
            for u in r.humans():
                u.send(20517, r.rule(False, u))
            self.changed(r.channel)

    def run_match(self, room, match):
        try:
            match.run()
        except MatchClosed:
            return
        except Exception:
            logging.getLogger("sgs").exception("Game failed in room %s", room.id)
        finally:
            with self.lock:
                if room.humans() and room.match is match:
                    room.match = None
                    room.__post_init__()
                    for seat in range(room.capacity):
                        u = room.seats.get(seat)
                        if u is None:
                            uid = next(self.bot_ids)
                            u = room.seats[seat] = Bot(uid, f"AI-{uid}", seat)
                        if isinstance(u, Bot):
                            room.game.add_ai(u.nickname)
                        else:
                            u.ready = False
                            room.game.join(u.account.nickname)
                    for u in room.humans():
                        u.send(21205, struct.pack("<H", room.capacity) + b"".join(
                            struct.pack("<B?", i, x.ready) for i, x in sorted(room.seats.items())))
                    self.changed(room.channel)

    def start(self, p):
        r = p.room
        if not r:
            result = 3
        elif p is not r.master:
            result = 8
        elif r.playing:
            result = 7
        elif len(r.seats) < r.minimum:
            result = 5
        elif any(not u.ready for u in r.seats.values() if u is not p):
            result = 6
        else:
            result = 1
            r.game.ready(r.game.players[p.seat])
            r.game.assign_roles(double_traitor=r.double_traitor, fixed_seats=r.seat_mode == 2)
            by_name = {u.account.nickname: u for u in r.seats.values()}
            r.seats = {i: by_name[m.nickname] for i, m in enumerate(r.game.players)}
            for seat, u in r.seats.items():
                u.seat = seat
        p.send(21207, struct.pack("<i", result))
        if result == 1:
            # GsCModifyUserseatNtf reads eight slots, even for a five-seat room.
            layout = b"\x01" + b"".join(
                struct.pack("<IB", r.seats[i].account.id if i in r.seats else 0, i)
                for i in range(8))
            for u in r.humans():
                u.send(21208, layout)
                for seat, member in enumerate(r.game.players):
                    if r.game.hulao or member.role == "lord" or seat == u.seat:
                        u.send(21223, bytes((game_protocol.figure(r.game, seat), seat, 1)))
            self.changed(r.channel)
            r.match = Match(r.game, {u.seat: u for u in r.humans()}, r.seconds)
            threading.Thread(target=self.run_match, args=(r, r.match),
                             name=f"room-{r.id}", daemon=True).start()

