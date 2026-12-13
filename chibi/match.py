"""A room owns one rule-engine thread. Socket readers only submit replies."""
from collections import defaultdict
import queue
import random
import struct
import threading
import time

from . import game_protocol as wire
from .ai import SmartAI
from .engine import PHASES
from .model import Action, Card
from .wire_ids import GENERAL, SPELL

PILE, DISCARD, STACK, REMOVED, HAND, EQUIP, JUDGE, SPECIAL, SHUFFLE = range(1, 10)
NONE = wire.NO_SEAT
POSITION = 65282


class MatchClosed(Exception):
    pass


class Match:
    def __init__(self, game, clients, seconds):
        self.game = game
        self.clients = dict(clients)
        self.seconds = seconds
        self.seats = {p: i for i, p in enumerate(game.players)}
        self.closed = threading.Event()
        self.guard = threading.RLock()
        self.pending = None
        self.ai = SmartAI()
        self.positions = {c: (PILE, NONE) for c in game.pile}
        self.stats = {}
        self.discard_packet = bytes(4)
        self.source = NONE
        self.cause = 0
        self.cost = None
        self.trust = set()
        self.revealed = False
        self.skills = {}
        self.displayed = {}
        self.selections = {}
        self.followups = {}
        self.viewers = tuple(self.clients.items())

    def send(self, mid, data):
        for _, client in self.viewers:
            client.send(mid, data)

    def disconnect(self, seat):
        with self.guard:
            self.clients.pop(seat, None)
            self.viewers = tuple(self.clients.items())
            if not self.clients:
                self.closed.set()
            self.wake(seat)

    def wake(self, seat):
        if self.pending and self.pending[0] == seat:
            try:
                self.pending[1].put_nowait(None)
            except queue.Full:
                pass

    def trusteeship(self, seat, flag):
        with self.guard:
            if flag == 2:
                self.trust.add(seat)
                self.wake(seat)
            else:
                self.trust.discard(seat)
            self.send(21229, bytes((seat, flag)))

    def submit(self, seat, mid, data):
        with self.guard:
            if self.pending and self.pending[0] == seat:
                try:
                    self.pending[1].put_nowait((mid, data))
                except queue.Full:
                    pass

    def run(self):
        self.game.observer = self.event
        for p in self.game.players:
            p.controller = self.choose
        try:
            self.game.start()
            self.send(21272, bytes((self.seats[self.game.lord],)))
            result = self.game.run()
            self.sync()
            records = bytearray()
            for p, seat in self.seats.items():
                self.send(21223, bytes((wire.FIGURES[p.role], seat, 4)))
                outcome = 2 if result["side"] == "draw" else int(p.nickname not in result["winners"])
                records.extend(struct.pack("<BBBB??hhhBhi", seat, wire.FIGURES[p.role],
                                           int(not p.alive), outcome, False, False, 0, 0, 0, 0, 0, 0))
            side = {"lord+loyalist": 1, "rebel": 2, "renegade": 3, "draw": 0}[result["side"]]
            self.send(21228, struct.pack("<BHBB", 1, 0, side, len(self.seats)) + records)
            return result
        finally:
            self.game.observer = None
            self.closed.set()

    def bot_delay(self):
        if self.closed.wait(random.uniform(2, 4)):
            raise MatchClosed()

    def choose(self, game, p, prompt, opts, optional, context):
        if self.closed.is_set():
            raise MatchClosed()
        self.sync()
        seat = self.seats[p]
        cause = self.cause
        context = dict(context, target_seat=self.seats.get(context.get("target"), seat))
        key = (seat, prompt)
        if key in self.followups:
            choice = self.followups.pop(key)
            if choice in opts:
                return choice
        if key in self.selections:
            return self.selected_card(key, opts, optional)
        if self.cost and self.cost[0] is p and (prompt == self.cost[1] or prompt == "discard"):
            ids = self.cost[2]
            for c in opts:
                if isinstance(c, Card) and wire.card_id(c) in ids:
                    ids.remove(wire.card_id(c))
                    return c
            if not ids and optional:
                self.cost = None
                return None
        packet = wire.prompt_packet(self.seconds, seat, prompt, opts, context, self.source, cause)
        inbox = queue.Queue(maxsize=16)
        with self.guard:
            human = seat in self.clients and seat not in self.trust
            if human:
                self.pending = (seat, inbox)
            if prompt == "gongxin":
                target = context["target_seat"]
                cards = context["visible_cards"]
                self.show_hand(target, seat, SPELL["gongxin"], cards, public=False)
            if prompt == "general":
                for i, client in self.viewers:
                    if i == seat:
                        client.send(*packet)
                    elif seat == 0 or seat == 1:
                        client.send(21224, struct.pack("<BIH", 2, self.seconds, 0))
            else:
                self.send(*packet)
        if not human:
            self.bot_delay()
            return self.ai(game, p, prompt, opts, optional, context)
        deadline = time.monotonic() + self.seconds
        flame_targets = None
        try:
            while time.monotonic() < deadline and not self.closed.is_set():
                try:
                    packet = inbox.get(timeout=max(0, deadline - time.monotonic()))
                except queue.Empty:
                    break
                if packet is None:
                    break
                mid, data = packet
                try:
                    reply = wire.decode(mid, data)
                except (ValueError, struct.error):
                    continue
                if reply.seat != seat and mid != 21225:
                    continue
                if mid == 21212 and prompt == "play" and reply.spell == SPELL["smallyeyan"]:
                    if any(a.name.endswith("yeyan") and tuple(self.seats[q] for q in a.targets) == reply.targets
                           for a in opts):
                        flame_targets = reply.targets
                        self.send(21215, struct.pack("<IBBBHHI", self.seconds, seat, seat, seat,
                                                     reply.spell, 24, 0))
                    continue
                if mid == 21220 and flame_targets is not None:
                    choice = wire.yeyan_reply(reply, flame_targets, opts, self.seats)
                    if choice is not wire.INVALID:
                        action, ids = choice
                        if wire.valid_cost(game, p, action, ids):
                            self.cost = (p, action.name[1:], list(ids))
                            return action
                    continue
                if mid == 21220 and prompt == "qixing_take" and reply.spell == SPELL["qixing"] and not reply.kind:
                    ids = reply.params
                    half = len(ids) // 2
                    hand = {wire.card_id(c): c for c in p.hand}
                    stars = {wire.card_id(c): c for c in opts}
                    if (half and len(ids) == half * 2 and len(set(ids)) == len(ids)
                            and set(ids[:half]) <= hand.keys() and set(ids[half:]) <= stars.keys()):
                        self.selections[seat, "qixing_put"] = [hand[i] for i in ids[:half]]
                        self.selections[key] = [stars[i] for i in ids[half:]]
                        return self.selected_card(key, opts, optional)
                    continue
                if mid == 21209 and prompt == "gongxin":
                    if reply.cards == (0,):
                        return None
                    if len(reply.cards) == 2 and reply.cards[1] in (0, 1):
                        taken = next((c for c in opts if c and wire.card_id(c) == reply.cards[0]), None)
                        if taken:
                            self.followups[seat, "gongxin_dest"] = ("discard", "top")[reply.cards[1]]
                            return taken
                    continue
                if prompt == "yiji_cards" and mid == 21209:
                    if reply.to_seat >= len(game.players) or seat == reply.to_seat or not game.players[reply.to_seat].alive:
                        continue
                if mid == 21209 and key[1] in ("xinzhan_hearts", "deck_top", "deck_bottom", "shelie_take"):
                    if self.accept_display(seat, reply.cards):
                        return self.selected_card(key, opts, optional)
                    continue
                result = wire.match_reply(mid, reply, prompt, p, opts, optional, self.seats, cause)
                if result is not wire.INVALID:
                    if prompt == "yiji_cards" and mid == 21209:
                        self.followups[seat, "yiji_give"] = game.players[reply.to_seat]
                    if isinstance(result, Action) and result.name.startswith("@"):
                        if not wire.valid_cost(game, p, result, reply.cards):
                            continue
                        self.cost = (p, result.name[1:], list(reply.cards))
                    return result
        finally:
            with self.guard:
                self.pending = None
        if self.closed.is_set():
            raise MatchClosed()
        return self.ai(game, p, prompt, opts, optional, context)

    def selected_card(self, key, opts, optional):
        wanted = self.selections[key]
        for i, card in enumerate(wanted):
            if card in opts:
                wanted.pop(i)
                return card
        return None if optional else opts[0]

    def accept_display(self, seat, ids):
        display = self.displayed.get(seat)
        if not display:
            return False
        skill, cards = display
        by_id = {wire.card_id(c): c for c in cards}
        if skill == "shelie":
            if any(i not in by_id for i in ids):
                return False
            take = [by_id[i] for i in ids]
            if len(take) != len({c.suit for c in cards}) or len({c.suit for c in take}) != len(take):
                return False
            self.selections[seat, "shelie_take"] = take
        elif skill in ("guanxing", "xinzhan"):
            if ids.count(0) != 1 or len(ids) != len(cards) + 1 or set(ids) != set(by_id) | {0}:
                return False
            cut = ids.index(0)
            top = [by_id[i] for i in ids[:cut]]
            bottom = [by_id[i] for i in ids[cut + 1:]]
            if skill == "xinzhan" and any(c.suit != "heart" for c in bottom):
                return False
            self.selections[seat, "deck_top"] = top
            self.selections[seat, "deck_bottom"] = [] if skill == "xinzhan" else bottom
            if skill == "xinzhan":
                self.selections[seat, "xinzhan_hearts"] = bottom
        else:
            return False
        return True

    def general_packet(self, players):
        return bytes((len(players),)) + b"".join(struct.pack(
            "<BHB", self.seats[p], GENERAL[p.general], wire.COUNTRY[p.kingdom]) for p in players)

    def show_hand(self, owner, viewer, skill, cards, public):
        for seat, client in self.viewers:
            show = public or seat == viewer
            header = wire.MOVE.pack(HAND, HAND, owner, owner, POSITION, POSITION, viewer,
                                    skill, len(cards), len(cards) if show else 0)
            client.send(21209, header + (wire.words([wire.card_id(c) for c in cards]) if show else b""))

    def event(self, event, p, data):
        if self.closed.is_set():
            raise MatchClosed()
        seat = self.seats[p]
        if event == "selected":
            if seat == 0:
                self.send(21227, self.general_packet([p]))
            elif seat == len(self.seats) - 1:
                self.send(21227, self.general_packet(self.game.players[1:]))
                self.revealed = True
                self.send(21209, wire.MOVE.pack(0, SHUFFLE, NONE, NONE, POSITION,
                                                 POSITION, NONE, 0, len(self.positions), 0))
        elif event == "phase":
            self.cause, self.source, self.cost = 0, seat, None
            if data["phase"] == "start":
                self.send(21213, bytes((seat, 0)))
            self.send(21213, bytes((seat, 1 + PHASES.index(data["phase"]))))
        elif event == "turn_end":
            self.send(21213, bytes((seat, 7)))
        elif event == "killed":
            self.send(21241, bytes((seat, self.seats.get(data.get("source"), NONE), wire.FIGURES[p.role])))
        elif event == "hp":
            mark = {"normal": 1, "fire": 2, "thunder": 4, "loss": 16}[data["nature"]]
            self.stats[seat, -2] = p.hp
            self.send(21216, struct.pack("<BbBHI", seat, p.hp, self.seats.get(data.get("source"), NONE),
                                         self.cause, mark | (8 if data.get("chain") else 0)))
        elif event == "delayed_trick":
            self.source, self.cause = seat, wire.action_spell(data["action"])
        elif event == "show_cards":
            self.cause, self.source = SPELL[data["skill"]], seat
            self.displayed[seat] = (data["skill"], tuple(data["cards"]))
            self.selections.clear()
            self.move((PILE, NONE), (SPECIAL, seat), data["cards"])
            for card in data["cards"]:
                self.positions[card] = (SPECIAL, seat)
        elif event == "shown":
            self.show_hand(seat, seat, SPELL[data["skill"]], [data["card"]], public=True)
        elif event == "forms":
            values = [GENERAL[n] for n in data["names"]]
            header = struct.pack("<B?HB", seat, False, 11, len(values))
            for i, client in self.viewers:
                tail = struct.pack(f"<{len(values)}i", *values) if i == seat else bytes(4 * len(values))
                client.send(21252, header + tail)
        elif event == "exchange":
            self.selections.pop((seat, "qixing_take"), None)
            self.selections.pop((seat, "qixing_put"), None)
        elif event == "transformed":
            self.send(21252, struct.pack("<B?HBii", seat, True, SPELL["huashen"], 2,
                                         GENERAL[data["form"]], SPELL[data["skill"]]))
            for state, value in ((13, wire.COUNTRY[p.kingdom]), (14, 2 if p.female else 1)):
                self.send(21252, struct.pack("<B?HBi", seat, False, state, 1, value))
        elif event == "invoked":
            skill = wire.spell_id(data["skill"])
            if skill:
                target = data.get("target")
                targets = (self.seats[target],) if target in self.seats else ()
                self.send(21212, wire.spell_packet(seat, skill, GENERAL[p.general], targets=targets))
        elif event in ("judge_card", "judged"):
            skill = wire.spell_id(data["reason"])
            if skill:
                values = [wire.card_id(data["card"])]
                if event == "judged":
                    values.insert(0, int(data["success"]))
                self.send(21220, wire.option_packet(seat, 10 if event == "judge_card" else 7, skill, values))
        elif event == "pindian_result":
            a, b = data["cards"]
            self.send(21220, wire.option_packet(seat, 9, self.cause, [
                self.seats[data["target"]], int(a.rank > b.rank), wire.card_id(a), wire.card_id(b)]))
        elif event in ("action", "response_choice"):
            a = data["action"]
            spell = wire.action_spell(a)
            if event == "action":
                self.cause, self.source = spell, seat
                if not a.name.startswith("@"):
                    self.cost = None
            ids = tuple(map(wire.card_id, a.cards))
            targets = tuple(self.seats[q] for q in a.targets)
            if a.skill or a.name.startswith("@") or not ids:
                paid = self.cost[2] if a.name.startswith("@") and self.cost else ids
                params = wire.claim(a) if a.skill == "guhuo" else (0, 0)
                self.send(21212, wire.spell_packet(seat, spell, GENERAL[p.general], paid, targets, params))
            else:
                self.send(21210, struct.pack("<BHBB", seat, ids[0], len(targets), 0) + bytes(targets))
        self.sync()

    def move(self, before, after, cards):
        src, owner = before
        dst, receiver = after
        public = src in (DISCARD, STACK, EQUIP, JUDGE) or dst in (DISCARD, STACK, EQUIP, JUDGE)
        public |= SPECIAL in (src, dst) and self.cause == SPELL["amazing_grace"]
        ids = wire.words(list(map(wire.card_id, cards)))
        for seat, client in self.viewers:
            show = public or seat in (owner, receiver)
            header = wire.MOVE.pack(src, dst, owner, receiver, POSITION, POSITION,
                                    self.source, self.cause, len(cards), len(cards) if show else 0)
            client.send(21209, header + (ids if show else b""))

    def sync(self):
        if not self.revealed:
            return
        game = self.game
        groups = defaultdict(list)

        def locate(cards, zone, owner):
            dest = (zone, owner)
            for c in cards:
                before = self.positions[c]
                if before != dest:
                    groups[before, dest].append(c)
                    self.positions[c] = dest

        locate(game.pile, PILE, NONE)
        locate(game.discard, DISCARD, NONE)
        locate(game.table, STACK, NONE)
        for p, seat in self.seats.items():
            locate(p.hand, HAND, seat)
            locate(p.equip.values(), EQUIP, seat)
            locate(p.delayed.values(), JUDGE, seat)
            for pile in p.piles.values():
                locate(pile, REMOVED, seat)
        for (before, after), group in groups.items():
            self.move(before, after, group)
        self.discard_packet = struct.pack("<HH", 0, len(game.discard)) + wire.words(
            [wire.card_id(c) for c in game.discard])
        for p, seat in self.seats.items():
            can_slash = not p.turn.get("no_slash") and p.used["slash"] < 1 + bool(p.turn.get("tianyi"))
            values = {1: can_slash, 4: p.chained, 5: not p.face_up, 6: bool(p.turn.get("drank")),
                      7: p.kingdom == "qun" and p is not game.lord and game.lord.has("huangtian"),
                      11: wire.SUITS.get(p.turn.get("shuangxiong"), 0),
                      12: 2 if p.turn.get("tianyi") else 0, 19: p.used["analeptic"],
                      23: bool(p.turn.get("xianzhen")), 24: bool(p.turn.get("no_slash")),
                      10: bool(p.turn.get("luoyi")), 16: p.marks["nightmare"],
                      18: p.marks["wrath"], 21: p.marks["fog"], 22: p.marks["gale"],
                      25: bool(p.turn.get("zhichi"))}
            for key, value in ((-1, p.max_hp), (-2, p.hp), *values.items()):
                if self.stats.get((seat, key), 0) != value:
                    self.stats[seat, key] = value
                    if key < 0:
                        self.send(21216, struct.pack("<BbBHI", seat, value, self.source,
                                                     self.cause, 32 if key == -1 else 0))
                    else:
                        self.send(21218, struct.pack("<BBI", seat, key, value))
            skills = {SPELL[s] for s in p.skills | set(p.turn.get("skills", ())) if s in SPELL}
            previous = self.skills.get(seat, skills)
            for state, changed in ((1, skills - previous), (2, previous - skills)):
                for skill in sorted(changed):
                    self.send(21252, struct.pack("<B?HBi", seat, False, state, 1, skill))
            self.skills[seat] = skills
