"""A room owns one rule-engine thread. Socket readers only submit replies."""
from collections import defaultdict
import queue
import random
import struct
import threading
import time

from . import game_protocol as wire
from .actions import responses
from .ai import SmartAI, keep
from .engine import PHASES
from .model import Action, Card
from .wire_ids import GENERAL, SPELL

PILE, DISCARD, STACK, REMOVED, HAND, EQUIP, JUDGE, SPECIAL, SHUFFLE, TEMP = range(1, 11)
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
        self.pending = {}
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
        self.guhuo_cards = {}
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
        self.submit(seat, None, None)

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
            inbox = self.pending.get(seat)
            if inbox is not None:
                try:
                    inbox.put_nowait((seat, mid, data))
                except queue.Full:
                    pass

    def run(self):
        self.game.observer = self.event
        self.game.ask_empty = True
        self.game.nullification_window = self.nullification_window
        self.game.select_discards = self.select_discards
        self.game.select_skill_cost = self.select_skill_cost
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
                                           int(p.alive), outcome, False, False, 0, 0, 0, 0, 0, 0))
            side = {"lord+loyalist": 1, "rebel": 2, "renegade": 3, "draw": 0}[result["side"]]
            self.send(21228, struct.pack("<BHBB", 1, 0, side, len(self.seats)) + records)
            return result
        finally:
            self.game.observer = None
            self.game.ask_empty = False
            self.game.nullification_window = self.game.select_discards = None
            self.game.select_skill_cost = None
            self.closed.set()

    def delay_seconds(self, low, high):
        return random.uniform(low, high)

    def bot_delay(self, low=2, high=4):
        if self.closed.wait(self.delay_seconds(low, high)):
            raise MatchClosed()

    def counter_delay(self, opts):
        return self.delay_seconds(2, 4) if opts else self.delay_seconds(1, 3)

    def manual(self, seat):
        return seat in self.clients and seat not in self.trust

    def select_skill_cost(self, p, skill, pool, minimum):
        if self.cost and self.cost[:2] == (p, skill):
            ids = self.cost[2]
            self.cost = None
            owned = {wire.card_id(c): c for c in p.cards}
            return [owned[i] for i in ids]
        ordered = sorted(pool, key=keep)
        if skill != "zhiheng":
            return ordered[:minimum]
        return [c for c in ordered if keep(c) < 3] or ordered[:1]

    def select_discards(self, p, count):
        seat = self.seats[p]
        inbox = queue.Queue(maxsize=16)
        with self.guard:
            manual = self.manual(seat)
            if manual:
                self.pending[seat] = inbox
            self.send(21214, struct.pack("<IBBI", self.seconds, seat, 2, count))
        if manual:
            by_id = {wire.card_id(c): c for c in p.hand}
            end = time.monotonic() + self.seconds
            try:
                while self.manual(seat) and not self.closed.is_set():
                    _, mid, body = inbox.get(timeout=max(0, end - time.monotonic()))
                    if mid != 21209:
                        continue
                    try:
                        reply = wire.decode(mid, body)
                    except (struct.error, ValueError):
                        continue
                    if (reply.seat == seat and len(reply.cards) == len(set(reply.cards)) == count
                            and all(i in by_id for i in reply.cards)):
                        return [by_id[i] for i in reply.cards]
            except queue.Empty:
                pass
            finally:
                with self.guard:
                    self.pending.pop(seat, None)
        self.bot_delay()
        return sorted(p.hand, key=keep)[:count]

    def nullification_window(self, source, target, cause, reason):
        """One shared counterspell window. Only the engine thread commits a winner."""
        while True:
            winner = self.ask_nullification(source, target, cause, reason)
            if winner is None:
                return None
            if self.game.resolve_response(*winner, target=target):
                return winner[0]
            # An exposed Guhuo spent its card but did not counter the trick.

    def ask_nullification(self, source, target, cause, reason):
        self.sync()
        game = self.game
        eligible = {self.seats[p]: tuple(responses(game, p, ("nullification",))) for p in game.order()}
        if not any(eligible.values()):
            return None
        target_id, source_id = self.seats[target], self.seats[source]
        spell = SPELL[cause]
        inbox = queue.Queue(maxsize=64)
        end = time.monotonic() + self.seconds
        bots = {}
        waiting = set(eligible)
        with self.guard:
            for seat, opts in eligible.items():
                if self.manual(seat) and opts:
                    self.pending[seat] = inbox
                else:
                    bots[seat] = time.monotonic() + self.counter_delay(opts)
            prompt = struct.pack("<IBBBHH", self.seconds, 250, target_id,
                                 source_id, spell, SPELL["nullification"])
            for seat, client in self.viewers:
                if seat in self.pending:
                    client.send(21217, prompt)
                else:
                    # Clear any previous play/response buttons before showing only timers.
                    client.send(21265, struct.pack("<IBBHHB", 0, 250, source_id, 0, 0, 0))
            self.show_timers(eligible)
        winner = None
        try:
            while waiting and not self.closed.is_set():
                now = time.monotonic()
                for seat in waiting:
                    if seat not in bots and not self.manual(seat):
                        bots[seat] = now + self.counter_delay(eligible[seat])
                due = [i for i in waiting if i in bots and bots[i] <= now]
                if due:
                    seat = min(due, key=bots.get)
                    p = game.players[seat]
                    action = self.ai(game, p, reason, eligible[seat], True, {"target": target})
                else:
                    deadlines = [bots[i] for i in waiting if i in bots]
                    timed = [i for i in waiting if i not in bots and eligible[i]]
                    if timed:
                        if now >= end:
                            waiting.difference_update(timed)
                            continue
                        deadlines.append(end)
                    try:
                        seat, mid, body = inbox.get(timeout=max(0, min(deadlines) - now))
                    except queue.Empty:
                        continue
                    if seat not in waiting or seat in bots:
                        continue
                    if mid is None:
                        continue
                    try:
                        reply = wire.decode(mid, body)
                    except (ValueError, struct.error):
                        continue
                    if reply.seat != seat:
                        continue
                    p = game.players[seat]
                    action = wire.match_reply(mid, reply, reason, p, eligible[seat], True,
                                              self.seats, spell, (target_id,))
                    if action is wire.INVALID:
                        continue
                waiting.remove(seat)
                if action is not None:
                    winner = (p, action)
                    break
        finally:
            with self.guard:
                self.pending.clear()
            # Zero triggers clear the local selector without closing Wugu's table window.
            self.send(21265, struct.pack("<IBBHHB", 0, 250, source_id, 0, 0, 0))
        if self.closed.is_set():
            raise MatchClosed()
        return winner

    def show_timers(self, seats):
        for seat in seats:
            self.send(21259, bytes((seat, self.seconds, self.seconds)))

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
        source = self.seats.get(context.get("source"), self.source)
        if prompt == "question":
            targets = context["claim_targets"]
            context["target_seat"] = self.seats[targets[0]] if targets else NONE
            context["skill"] = "guhuo"
        packet = wire.prompt_packet(self.seconds, seat, prompt, opts, context, source, cause)
        names = context.get("names", ())
        inbox = queue.Queue(maxsize=16)
        with self.guard:
            human = self.manual(seat)
            if human:
                self.pending[seat] = inbox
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
            if prompt != "jizhi":
                self.bot_delay(*((1, 3) if names and not opts else (2, 4)))
            return self.ai(game, p, prompt, opts, optional, context)
        deadline = time.monotonic() + self.seconds
        flame_targets = None
        try:
            manual_pass = not opts and (prompt == "play" or names)
            # AS3 starts a two-second auto-cancel timer on an empty response hand.
            interval = min(1, self.seconds / 2) if names and not p.hand else self.seconds / 2
            refresh = time.monotonic() + interval
            while self.manual(seat) and (manual_pass or time.monotonic() < deadline) and not self.closed.is_set():
                now = time.monotonic()
                if manual_pass and now >= refresh:
                    with self.guard:
                        if self.manual(seat):
                            self.clients[seat].send(*packet)
                    refresh = now + interval
                try:
                    _, mid, data = inbox.get(timeout=max(0, (refresh if manual_pass else deadline) - now))
                except queue.Empty:
                    continue
                if mid is None:
                    break
                try:
                    reply = wire.decode(mid, data)
                except (ValueError, struct.error):
                    continue
                if reply.seat != seat and mid != 21225:
                    continue
                if prompt == "fan" and mid == 21212:
                    attack = context["attack"]
                    if (reply.spell == SPELL["fan"] and reply.cards == tuple(map(wire.card_id, attack.cards))
                            and reply.targets in ((), (context["target_seat"],), tuple(self.seats[q] for q in attack.targets))):
                        return True
                    continue
                if prompt in ("guicai", "guidao") and mid == 21212 and reply.targets not in ((), (context["target_seat"],)):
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
                response_targets = (context["target_seat"],) if names else ()
                if names and cause == SPELL["savage_assault"]:
                    response_targets += (self.source,)
                result = wire.match_reply(mid, reply, prompt, p, opts, optional, self.seats, cause, response_targets)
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
                self.pending.pop(seat, None)
        if self.closed.is_set():
            raise MatchClosed()
        if self.manual(seat) and optional and (names or prompt in ("play", "guicai", "guidao", "axe", "fan", "ganglie_discard", "liuli", "leiji", "question", "beige", "shensu", "tianxiang")):
            return None
        if not self.manual(seat):
            if prompt != "jizhi":
                self.bot_delay(*((1, 3) if names and not opts else (2, 4)))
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
        if event == "general_chosen":
            if seat == 0:
                self.send(21227, self.general_packet([p]))
            elif seat in self.clients:
                self.clients[seat].send(21227, self.general_packet([p]))
        elif event == "country_chosen":
            if seat == 0:
                self.send(21257, self.general_packet([p]))
            elif seat in self.clients:
                self.clients[seat].send(21257, self.general_packet([p]))
        elif event == "selected":
            if seat == len(self.seats) - 1:
                self.send(21227, self.general_packet(self.game.players[1:]))
                self.revealed = True
                self.send(21209, wire.MOVE.pack(0, SHUFFLE, NONE, NONE, POSITION,
                                                 POSITION, NONE, 0, len(self.positions), 0))
        elif event == "phase":
            self.cause, self.source, self.cost = 0, seat, None
            if data["phase"] == "start":
                self.send(21213, bytes((seat, 0)))
            self.send(21213, bytes((seat, 1 + PHASES.index(data["phase"]))))
            if data["phase"] in ("discard", "finish") and not p.hand and not self.manual(seat):
                self.bot_delay(0.5, 0.5)
        elif event == "turn_end":
            self.send(21213, bytes((seat, 7)))
        elif event == "killed":
            self.send(21241, bytes((seat, self.seats.get(data.get("source"), NONE), wire.FIGURES[p.role])))
        elif event == "hp":
            mark = {"normal": 1, "fire": 2, "thunder": 4, "loss": 16}[data["nature"]]
            self.stats[seat, -2] = p.hp
            self.send(21216, struct.pack("<BbBHI", seat, p.hp, self.seats.get(data.get("source"), NONE),
                                         self.cause, mark | (8 if data.get("chain") else 0)))
        elif event == "slash_target":
            self.source, self.cause = seat, SPELL[data["action"].name]
        elif event in ("placed_delayed", "delayed_trick"):
            # Placement carries the converting skill; judgment carries the trick itself.
            self.source, self.cause = seat, wire.action_spell(data["action"])
        elif event == "targeted" and data["action"].name in ("savage_assault", "archery_attack"):
            # Earlier targets can open nested skill windows (e.g. Yiji).
            self.source = self.seats[data["source"]]
            self.cause = SPELL[data["action"].name]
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
        elif event in ("buqu_added", "buqu_removed") and data["cards"]:
            group = data["cards"]
            before = self.positions[group[0]]
            after = (REMOVED, seat) if event == "buqu_added" else (DISCARD, NONE)
            self.move(before, after, group, source=seat, cause=SPELL["buqu"])
            for card in group:
                self.positions[card] = after
        elif event == "skill_spent":
            self.send(21252, struct.pack("<B?HBi", seat, True, SPELL[data["skill"]], 1, 1))
        elif event == "question_answer":
            self.send(21220, wire.option_packet(seat, 2, SPELL["guhuo"], [int(data["questioned"])]))
        elif event == "guhuo_result":
            a = data["action"]
            card = a.cards[0]
            if data["reveal"]:
                self.move((STACK, NONE), (STACK, NONE), [card], source=seat, cause=SPELL["guhuo"])
            self.send(21220, wire.option_packet(seat, 4, SPELL["guhuo"], [
                int(data["success"]), wire.card_id(card) if data["reveal"] else 0, *wire.claim(a)]))
        elif event == "invoked":
            skill = wire.spell_id(data["skill"])
            if skill:
                target = data.get("target")
                targets = (self.seats[target],) if target in self.seats else ()
                self.skill_used(p, data["skill"], data.get("cards", ()), targets)
        elif event == "tuxi":
            self.cause, self.source = SPELL["tuxi"], seat
            self.send(21212, wire.spell_packet(seat, self.cause, GENERAL[p.general],
                                               targets=[self.seats[q] for q in data["targets"]]))
        elif event in ("judge_card", "judged"):
            skill = wire.spell_id(data["reason"])
            if skill:
                values = [wire.card_id(data["card"])]
                if event == "judged":
                    values.insert(0, int(data["success"]))
                    if data["reason"] == "beige":
                        values.extend((wire.SUITS[p.suit(data["card"])],
                                       self.seats.get(data["source"], NONE), seat))
                self.send(21220, wire.option_packet(seat, 10 if event == "judge_card" else 7, skill, values))
                if event == "judge_card":
                    self.sync()
                    self.bot_delay(0.5, 0.5)
                else:
                    self.bot_delay(1, 1)
        elif event == "pindian_result":
            a, b = data["cards"]
            self.send(21220, wire.option_packet(seat, 9, self.cause, [
                self.seats[data["target"]], int(a.rank > b.rank), wire.card_id(a), wire.card_id(b)]))
        elif event in ("action", "response_choice"):
            a = data["action"]
            spell = wire.action_spell(a)
            if event == "action":
                self.cause, self.source = SPELL.get(a.name, spell), seat
                if not a.name.startswith("@"):
                    self.cost = None
            ids = tuple(map(wire.card_id, a.cards))
            targets = tuple(self.seats[q] for q in a.targets)
            if event == "response_choice" and not targets and data.get("target") is not None:
                targets = (self.seats[data["target"]],)
            if a.skill or a.name.startswith("@") or not ids:
                paid = self.cost[2] if self.cost and self.cost[:2] == (p, a.name[1:]) else ids
                params = wire.claim(a) if a.skill == "guhuo" else (0, 0)
                if a.skill == "guhuo":
                    self.guhuo_cards[a.cards[0]] = seat
                    paid = ()
                equip = next((c for c in p.equip.values() if c.name == a.skill), None)
                self.send(21212, wire.spell_packet(seat, spell, wire.card_id(equip) if equip else GENERAL[p.general],
                                                   paid, targets, params, owner=NONE if equip else seat))
            else:
                self.send(21210, struct.pack("<BHBB", seat, ids[0], len(targets), 0) + bytes(targets))
        self.sync()

    def skill_used(self, p, skill, cards, targets):
        equip = next((c for c in p.equip.values() if c.name == skill), None)
        seat = self.seats[p]
        self.send(21212, wire.spell_packet(seat, wire.spell_id(skill), wire.card_id(equip) if equip else GENERAL[p.general],
                                           tuple(map(wire.card_id, cards)), targets, owner=NONE if equip else seat))

    def move(self, before, after, cards, *, source=None, cause=None):
        src, owner = before
        dst, receiver = after
        source = self.source if source is None else source
        cause = self.cause if cause is None else cause
        public = src in (DISCARD, STACK, EQUIP, JUDGE) or dst in (DISCARD, STACK, EQUIP, JUDGE)
        public |= (SPECIAL in (src, dst) and cause == SPELL["amazing_grace"]) or cause == SPELL["buqu"]
        ids = wire.words(list(map(wire.card_id, cards)))
        for seat, client in self.viewers:
            show = public or seat in (owner, receiver)
            header = wire.MOVE.pack(src, dst, owner, receiver, POSITION, POSITION,
                                    source, cause, len(cards), len(cards) if show else 0)
            client.send(21209, header + (ids if show else b""))

    def place_guhuo(self, owner, card):
        # The owner's hand needs the real ID removed. An empty stack move draws the back.
        for seat, client in self.viewers:
            src = HAND
            if seat == owner:
                client.send(21209, wire.MOVE.pack(HAND, TEMP, owner, owner, POSITION, POSITION,
                                                  owner, SPELL["guhuo"], 1, 1) + wire.words([wire.card_id(card)]))
                src = TEMP
            client.send(21209, wire.MOVE.pack(src, STACK, owner, NONE, POSITION, POSITION,
                                              owner, SPELL["guhuo"], 1, 0))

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
                    if zone == STACK and c in self.guhuo_cards:
                        self.place_guhuo(self.guhuo_cards.pop(c), c)
                    else:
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
