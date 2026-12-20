"""A room owns one rule-engine thread. Socket readers only submit replies."""
from collections import defaultdict
import queue
from math import ceil
import random
import struct
import threading
import time

from . import game_protocol as wire
from .actions import responses
from .ai import SmartAI, keep
from .cards import WEAPONS
from .engine import PHASES
from .generals import LORD_SKILLS
from .model import Action, Card
from .wire_ids import GENERAL, SPELL

PILE, DISCARD, STACK, REMOVED, HAND, EQUIP, JUDGE, SPECIAL, SHUFFLE, TEMP = range(1, 11)
NONE = wire.NO_SEAT
POSITION = 65282
DISPLAY_PROMPTS = ("deck_top", "deck_bottom", "xinzhan_hearts", "shelie_take")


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
        self.opened_windows = set()
        self.guhuo_cards = {}
        self.selections = {}
        self.followups = {}
        self.rescue_cards = {}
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
            self.send(21272, bytes((self.game.index,)))
            result = self.game.run()
            self.sync()
            records = bytearray()
            for p, seat in self.seats.items():
                figure = wire.figure(self.game, seat)
                self.send(21223, bytes((figure, seat, 4)))
                outcome = 2 if result["side"] == "draw" else int(p.nickname not in result["winners"])
                records.extend(struct.pack("<BBBB??hhhBhi", seat, figure,
                                           int(p.alive), outcome, False, False, 0, 0, 0, 0, 0, 0))
            side = {"lord+loyalist": 1, "lord": 1, "rebel": 2, "renegade": 3, "draw": 0}[result["side"]]
            model = 4 if self.game.hulao else 1
            self.send(21228, struct.pack("<BHBB", model, 0, side, len(self.seats)) + records)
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

    def select_skill_cost(self, p, skill, pool, minimum, action):
        if self.cost and self.cost[:2] == (p, skill):
            ids = self.cost[2]
            self.cost = None
            owned = {wire.card_id(c): c for c in p.cards}
            return [owned[i] for i in ids]
        if action.cards:
            return action.cards
        # Bots and entrusted seats have no UseSpell packet of their own.
        from .play_protocol import bot_skill_cost
        return bot_skill_cost(self.ai, self.game, p, action, pool, minimum)

    def select_discards(self, p, count, pool=None, prompt="discard", source=None):
        self.sync()
        pool = p.hand if pool is None else pool
        # BeiGe and ShenFen have hard-coded amounts in TableSelfSeatUI.
        if (prompt == "beige_discard" and count < 2) or (prompt == "shenfen_discard" and count < 4):
            return list(pool)
        seat = self.seats[p]
        packet = (21214, struct.pack("<IBBI", self.seconds, seat, 2, count))
        if prompt != "discard":
            packet = wire.prompt_packet(self.seconds, seat, prompt, pool, {"param": count},
                                        self.seats.get(source, seat), self.cause)
        inbox = queue.Queue(maxsize=16)
        with self.guard:
            manual = self.manual(seat)
            if manual:
                self.pending[seat] = inbox
            self.send(*packet)
        if manual:
            by_id = {wire.card_id(c): c for c in pool}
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
                    partial = prompt in ("discard", "yongsi_discard")
                    if (reply.seat == reply.from_seat == seat and len(reply.cards) == len(set(reply.cards))
                            and (1 if partial else count) <= len(reply.cards) <= count
                            and all(i in by_id for i in reply.cards)):
                        return [by_id[i] for i in reply.cards]
            except queue.Empty:
                pass
            finally:
                with self.guard:
                    self.pending.pop(seat, None)
        self.bot_delay()
        return sorted(pool, key=keep)[:count]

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
            if choice in opts or (optional and choice is None):
                return choice
        if key in self.selections:
            return self.selected_card(key, opts, optional)
        # A Flash window submits the full exchange/order in one packet. An
        # automated seat still makes individual choices in the rule engine.
        window = (seat, "display" if prompt in DISPLAY_PROMPTS else prompt)
        if prompt in DISPLAY_PROMPTS or prompt == "qixing_take":
            if window in self.opened_windows:
                return self.ai(game, p, prompt, opts, optional, context)
            self.opened_windows.add(window)
            if prompt in DISPLAY_PROMPTS:
                context["skill"] = self.displayed[seat][0]
        # Flash submits these decisions in the parent packet. AI and takeover
        # still choose each component, without opening synthetic dialogs.
        if prompt in ("weapon_recast", "discard_star", "haoshi_cards", "qixing_put",
                      "gongxin_dest", "guzheng_obtain", "yiji_give"):
            return self.ai(game, p, prompt, opts, optional, context)
        source = self.seats.get(context.get("source"), self.source)
        names = context.get("names", ())
        if names and names[0] == "peach":
            pending = self.rescue_cards.get((p, context["target"]))
            if pending:
                action = pending.pop(0)
                if action in opts:
                    return action
                pending.clear()
        if prompt == "response" and cause == SPELL["lijian"] and names == ("slash",):
            source = context["target_seat"]
        if prompt == "xuanfeng" and context.get("again"):
            prompt = "xuanfeng_again"
        if prompt == "qinyin" and opts == (True,):
            prompt = "qinyin_invoke"
        if prompt == "guzheng" and self.manual(seat):
            if not self.choose(game, p, "guzheng_invoke", (True,), True, context):
                return None
            optional = False
        if prompt in ("xuanhuo_give", "fangquan_turn", "qiaobian_take", "qiaobian_move",
                      "haoshi_give", "xuanfeng_again", "luoying_cards", "guzheng",
                      "yiji_cards", "qixing_take") or prompt in DISPLAY_PROMPTS:
            source = seat
        if prompt == "question":
            targets = context["claim_targets"]
            context["target_seat"] = self.seats[targets[0]] if targets else NONE
            context["skill"] = "guhuo"
        packet = wire.prompt_packet(self.seconds, seat, prompt, opts, context, source, cause)
        inbox = queue.Queue(maxsize=16)
        with self.guard:
            human = self.manual(seat)
            if human:
                self.pending[seat] = inbox
            if prompt == "gongxin":
                # TableGameArea.StartGongXin reads HAND -> same HAND without
                # removing the cards. Only the inspecting seat gets the IDs.
                target = context["target_seat"]
                cards = context["visible_cards"]
                self.show_hand(target, seat, SPELL["gongxin"], cards, public=False)
            if prompt in ("luoying_cards", "guzheng") and human:
                self.offer_discarded(seat, prompt, opts, context.get("discarded", opts))
            if prompt == "general":
                for i, client in self.viewers:
                    if i == seat:
                        client.send(*packet)
                    elif game.hulao:
                        # TYPE_WAIT carries the selecting seat in a character slot.
                        client.send(21224, struct.pack("<BIHH?", 2, self.seconds, 0, seat, True))
                    elif seat == 0 or seat == 1:
                        client.send(21224, struct.pack("<BIH", 2, self.seconds, 0))
            else:
                self.send(*packet)
        if not human:
            if prompt != "jizhi":
                self.bot_delay(*((1, 3) if names and not opts else (2, 4)))
            self.close_preview(seat, prompt)
            return self.ai(game, p, prompt, opts, optional, context)
        deadline = time.monotonic() + self.seconds
        flame_targets = None
        try:
            manual_pass = not opts and (prompt == "play" or names and prompt != "assist")
            # An empty response hand starts a two-second Flash timer. A faster
            # refresh would continually restart it (rooms allow 5–30 seconds).
            interval = self.seconds / 2
            refresh = time.monotonic() + interval
            if manual_pass:
                deadline += min(self.seconds, 2)
            while self.manual(seat) and time.monotonic() < deadline and not self.closed.is_set():
                now = time.monotonic()
                if manual_pass and now >= refresh:
                    with self.guard:
                        if self.manual(seat):
                            self.clients[seat].send(*packet)
                    refresh = now + interval
                try:
                    _, mid, data = inbox.get(timeout=max(0, (min(refresh, deadline) if manual_pass else deadline) - now))
                except queue.Empty:
                    continue
                if mid is None:
                    break
                try:
                    reply = wire.decode(mid, data)
                except (ValueError, struct.error):
                    continue
                if mid == 21258:
                    if (prompt == "play" and not p.turn.get("wait_extended")
                            and any(a.name == "@dimeng" or a.name.endswith("yeyan") for a in opts)):
                        p.turn["wait_extended"] = True
                        deadline += self.seconds
                        left = max(0, ceil(deadline - time.monotonic()))
                        self.send(21259, bytes((seat, 2 * self.seconds, left)))
                    continue
                if reply.seat != seat and mid != 21225:
                    continue
                if mid == 21261:
                    if prompt == "qixing_take" and reply.params != (1,) and self.valid_star_move(p, reply.params):
                        self.send_to_others(seat, mid, data)
                    continue
                if mid == 21220 and reply.kind == 12:
                    # The client already moved the tile locally. These are grid
                    # indices for other views. Only the final 21209 commits IDs.
                    if reply.params != (0,) and (prompt in DISPLAY_PROMPTS or prompt == "gongxin"):
                        shown = context.get("visible_cards") or self.displayed[seat][1]
                        if not reply.spell and wire.valid_preview(reply.params, len(shown), prompt == "gongxin"):
                            self.send_to_others(seat, mid, data)
                    continue
                if mid == 21212 and prompt == "play" and reply.spell == SPELL["smallyeyan"]:
                    if not reply.cards and any(a.name.endswith("yeyan") and
                                               sorted(self.seats[q] for q in a.targets) == sorted(reply.targets)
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
                result = self.choice_reply(p, prompt, opts, optional, context, mid, reply)
                if result is not wire.INVALID:
                    return result
        finally:
            with self.guard:
                self.pending.pop(seat, None)
            self.close_preview(seat, prompt)
        if self.closed.is_set():
            raise MatchClosed()
        if self.manual(seat) and optional:
            return None
        if not self.manual(seat):
            if prompt != "jizhi":
                self.bot_delay(*((1, 3) if names and not opts else (2, 4)))
        return self.ai(game, p, prompt, opts, optional, context)

    def choice_reply(self, p, prompt, opts, optional, context, mid, reply):
        """Validate a complete Flash choice before queuing any follow-up decisions."""
        game, seat, cause = self.game, self.seats[p], self.cause
        key = (seat, prompt)
        names = context.get("names", ())
        if prompt == "guzheng":
            if (mid == 21220 and not reply.kind and reply.spell == SPELL["guzheng"]
                    and len(reply.params) == 2 and reply.params[1] in (0, 1)):
                chosen = next((c for c in opts if wire.card_id(c) == reply.params[0]), None)
                if chosen:
                    if len(context.get("discarded", opts)) > 1:
                        self.followups[seat, "guzheng_obtain"] = True if reply.params[1] else None
                    return chosen
            return wire.INVALID
        if prompt == "luoying_cards":
            cards = {wire.card_id(c): c for c in opts}
            if (mid == 21209 and reply.cards and len(reply.cards) == len(set(reply.cards))
                    and set(reply.cards) <= cards.keys()):
                self.selections[key] = [cards[i] for i in reply.cards]
                return self.selected_card(key, opts, optional)
            return wire.INVALID
        if prompt == "fan" and mid == 21212:
            attack = context["attack"]
            if (reply.spell == SPELL["fan"] and reply.cards in ((), tuple(map(wire.card_id, attack.cards)))
                    and reply.targets in ((), (context["target_seat"],), tuple(self.seats[q] for q in attack.targets))):
                return True
            return wire.INVALID
        if prompt in ("guicai", "guidao") and mid == 21212 and reply.targets not in ((), (context["target_seat"],)):
            return wire.INVALID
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
            return wire.INVALID
        if mid == 21209 and prompt == "gongxin":
            if reply.cards == (0,):
                return None
            if len(reply.cards) == 2 and reply.cards[1] in (0, 1):
                taken = next((c for c in opts if c and wire.card_id(c) == reply.cards[0]), None)
                if taken:
                    self.followups[seat, "gongxin_dest"] = ("discard", "top")[reply.cards[1]]
                    return taken
            return wire.INVALID
        if prompt == "yiji_cards" and mid == 21209:
            if (reply.from_seat != seat or reply.to_seat >= len(game.players)
                    or seat == reply.to_seat or not game.players[reply.to_seat].alive):
                return wire.INVALID
        if mid == 21211 and names and names[0] == "peach":
            target = context["target"]
            by_id = {wire.card_id(a.cards[0]): a for a in opts if not a.skill and len(a.cards) == 1}
            if (not reply.targets and 1 <= len(reply.cards) <= 1 - target.hp
                    and len(reply.cards) == len(set(reply.cards)) and set(reply.cards) <= by_id.keys()):
                self.rescue_cards[p, target] = [by_id[i] for i in reply.cards[1:]]
                return by_id[reply.cards[0]]
            return wire.INVALID
        if prompt == "haoshi_give" and mid == 21220 and not reply.kind and not reply.spell:
            hand = {wire.card_id(c): c for c in p.hand}
            ids = reply.params[1:]
            if (len(ids) == len(set(ids)) == len(p.hand) // 2 and set(ids) <= hand.keys()
                    and reply.params and reply.params[0] in (self.seats[t] for t in opts)):
                self.selections[seat, "haoshi_cards"] = [hand[i] for i in ids]
                return game.players[reply.params[0]]
            return wire.INVALID
        if prompt == "xuanhuo_give" and mid == 21209:
            if (reply.from_seat == seat and context.get("card") and reply.cards == (wire.card_id(context["card"]),)
                    and reply.to_seat in (self.seats[t] for t in opts)):
                return game.players[reply.to_seat]
            return wire.INVALID
        if prompt in ("kuangfeng", "dawu") and mid == 21212:
            stars = {wire.card_id(c): c for c in p.piles["stars"]}
            count = len(reply.cards)
            if (reply.spell == SPELL[prompt] and count > 0 and (prompt == "dawu" or count == 1)
                    and count == len(set(reply.cards)) == len(reply.targets) == len(set(reply.targets))
                    and set(reply.cards) <= stars.keys() and set(reply.targets) <= {self.seats[q] for q in opts}):
                self.selections[key] = [game.players[i] for i in reply.targets]
                self.selections[seat, "discard_star"] = [stars[i] for i in reply.cards]
                return self.selected_card(key, opts, optional)
            return wire.INVALID
        if mid == 21209 and prompt in DISPLAY_PROMPTS:
            if self.accept_display(seat, reply.cards):
                return self.selected_card(key, opts, optional)
            return wire.INVALID
        response_targets = (context["target_seat"],) if names else ()
        if names and cause == SPELL["savage_assault"]:
            response_targets += (self.source,)
        result = wire.match_reply(mid, reply, prompt, p, opts, optional, self.seats, cause, response_targets)
        if result is wire.INVALID:
            return wire.INVALID
        if prompt == "play" and game.hulao and result and result.name in WEAPONS:
            if reply.params not in ((), (1,)):
                return wire.INVALID
            self.followups[seat, "weapon_recast"] = True if reply.params == (1,) else None
        if prompt == "yiji_cards" and mid == 21209:
            self.followups[seat, "yiji_give"] = game.players[reply.to_seat]
        if isinstance(result, Action) and result.name.startswith("@"):
            if not wire.valid_cost(game, p, result, reply.cards):
                return wire.INVALID
            self.cost = (p, result.name[1:], list(reply.cards))
        return result

    def close_preview(self, seat, prompt):
        # Close once on commit, cancel or timeout, including for automated
        # seats which do not send the client-side close notification.
        if prompt == "qixing_take":
            self.send_to_others(seat, 21261, struct.pack("<BBIBH", 0, seat, 0, 2, 1))
        elif prompt in DISPLAY_PROMPTS or prompt == "gongxin":
            self.send_to_others(seat, 21220, wire.option_packet(seat, 12, 0, [0]))

    def send_to_others(self, seat, mid, data):
        for i, client in self.viewers:
            if i != seat:
                client.send(mid, data)

    @staticmethod
    def valid_star_move(p, values):
        if len(values) != 4 or values[0] or values[1] not in (0, 1):
            return False
        hands, stars = len(p.hand), len(p.piles["stars"])
        src, dst = (hands, stars) if values[1] else (stars, hands)
        return values[2] < src and values[3] < dst

    def offer_discarded(self, seat, prompt, cards, discarded):
        skill = wire.spell_id(prompt)
        # GuZhengCardSelectWindow reads the group, then the selectable subset.
        groups = (discarded, cards) if prompt == "guzheng" else (cards,)
        for group in groups:
            ids = [wire.card_id(c) for c in group]
            packet = wire.MOVE.pack(DISCARD, DISCARD, NONE, NONE, POSITION, POSITION,
                                    seat, skill, len(ids), len(ids)) + wire.words(ids)
            self.clients[seat].send(21209, packet)

    def selected_card(self, key, opts, optional):
        wanted = self.selections[key]
        for i, card in enumerate(wanted):
            if card in opts:
                wanted.pop(i)
                needs_stop = key[1] == "luoying_cards" and len(opts) > 1
                if not wanted and not needs_stop and (not optional or key[1] == "kuangfeng" or len(opts) == 1):
                    self.selections.pop(key)
                return card
        self.selections.pop(key)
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
        if event == "shuffle":
            self.sync()
            # Discard moves normally reveal IDs. Reset the zone without exposing
            # the new order or treating the first draw as a public discard pickup.
            for card in self.game.discard:
                self.positions[card] = (PILE, NONE)
            self.discard_packet = bytes(4)
            # take_many may still have cards from the old pile waiting for one
            # combined reveal. The client deducts those when that move arrives.
            count = sum(zone == PILE for zone, _ in self.positions.values())
            self.send(21209, wire.MOVE.pack(0, SHUFFLE, NONE, NONE, POSITION, POSITION, NONE, 0, count, 0))
            if self.game.hulao:
                # GameStateData counts the initial shuffle as well.
                self.send(21251, struct.pack("<B?Bi", 1, True, 1, self.game.shuffles + 1))
            return
        seat = self.seats[p]
        if event == "general_chosen":
            self.skills.pop(seat, None)
            if self.game.hulao or seat == 0:
                # In 1v3 each reveal closes that seat's timer. Replacing 191
                # with 192 also loads the new skill bar and BackGroundMusic03.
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
                if not self.game.hulao:
                    self.send(21227, self.general_packet(self.game.players[1:]))
                self.revealed = True
                self.send(21209, wire.MOVE.pack(0, SHUFFLE, NONE, NONE, POSITION,
                                                 POSITION, NONE, 0, len(self.positions), 0))
        elif event == "phase":
            self.cause, self.source, self.cost = 0, seat, None
            self.selections.clear()
            self.followups.clear()
            if data["phase"] == "start":
                self.send(21213, bytes((seat, 0)))
            self.send(21213, bytes((seat, 1 + PHASES.index(data["phase"]))))
            if data["phase"] in ("discard", "finish") and not p.hand and not self.manual(seat):
                self.bot_delay(0.5, 0.5)
        elif event == "turn_end":
            self.send(21213, bytes((seat, 7)))
        elif event == "killed":
            self.send(21241, bytes((seat, self.seats.get(data.get("source"), NONE),
                                    wire.figure(self.game, seat))))
            if self.game.hulao:
                self.stats[seat, -2] = 0  # PlayerSeat.Dead sets HP to zero.
        elif event in ("rest", "league_draw"):
            # Recovery and bonus draws are independent of the lethal card.
            self.sync(neutral=True)
            # PlayerSeat.Relive clears IsDead on *any* zero, even Alive=false.
            if event == "rest" and (data["remaining"] or p.alive):
                self.send(21250, bytes((seat, data["remaining"], p.alive)))
            return
        elif event == "rescue_end":
            for key in list(self.rescue_cards):
                if key[1] is p:
                    del self.rescue_cards[key]
        elif event in ("healed", "hp", "max_hp"):
            value, mark = p.hp, 0
            if event == "max_hp":
                # GeneralCard.UpdateMaxHP also clamps current HP.
                self.stats[seat, -1] = value = p.max_hp
                mark = 32
            elif event == "hp":
                mark = {"normal": 1, "fire": 2, "thunder": 4, "loss": 16}[data["nature"]]
                if data.get("chain"):
                    mark |= 8
            self.stats[seat, -2] = p.hp
            self.send(21216, struct.pack("<BbBHI", seat, value, self.seats.get(data.get("source"), NONE),
                                         SPELL.get(data.get("skill"), self.cause), mark))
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
            # Show cards can be nested in a Slash or trick (e.g. YiJi).
            # Preserve the outer card as the source of later responses.
            self.sync()
            self.opened_windows.discard((seat, "display"))
            self.displayed[seat] = (data["skill"], tuple(data["cards"]))
            for prompt in DISPLAY_PROMPTS:
                self.selections.pop((seat, prompt), None)
            self.move((PILE, NONE), (SPECIAL, seat), data["cards"], source=seat, cause=SPELL[data["skill"]])
            for card in data["cards"]:
                self.positions[card] = (SPECIAL, seat)
        elif event == "show_hearts":
            # TableGameArea labels this display only on SPELL -> SPELL.
            self.move((SPECIAL, seat), (SPECIAL, seat), data["cards"], source=seat, cause=SPELL["xinzhan"])
        elif event == "peek_result":
            if data["skill"] == "guanxing":
                self.send(21220, wire.option_packet(seat, 6, SPELL["guanxing"], [data["top"], data["bottom"]]))
        elif event == "shown":
            self.show_hand(seat, seat, SPELL[data["skill"]], [data["card"]], public=True)
        elif event == "skill_option":
            values = data.get("values") or [self.seats[q] for q in data["targets"]]
            self.send(21220, wire.option_packet(seat, 16, SPELL[data["skill"]], values))
        elif event == "fanjian_suit":
            self.send(21220, wire.option_packet(seat, 1, SPELL["fanjian"], [wire.SUITS[data["suit"]]]))
        elif event == "jijiang_result":
            self.send(21220, wire.option_packet(seat, 5, SPELL["jijiang"],
                                               [int(data["success"]), 1, self.seats[data["target"]]]))
        elif event == "zhiba_refused":
            self.send(21220, wire.option_packet(seat, 17, SPELL["zhiba"], [self.seats[data["target"]]]))
        elif event == "forms":
            values = [GENERAL[n] for n in data["names"]]
            header = struct.pack("<B?HB", seat, False, 11, len(values))
            for i, client in self.viewers:
                tail = struct.pack(f"<{len(values)}i", *values) if i == seat else bytes(4 * len(values))
                client.send(21252, header + tail)
        elif event == "exchange":
            self.opened_windows.discard((seat, "qixing_take"))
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
                group = data.get("targets", (target,) if target in self.seats else ())
                self.skill_used(p, data["skill"], data.get("cards", ()), tuple(self.seats[q] for q in group),
                                params=data.get("params", (0, 0)), equip=data.get("equip"))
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
        elif event == "pindian_chosen":
            skill = SPELL.get(data.get("skill"), self.cause)
            for viewer, client in self.viewers:
                face = wire.card_id(data["card"]) if viewer == seat else 0
                client.send(21220, wire.option_packet(seat, 11, skill, [face]))
        elif event == "pindian_result":
            a, b = data["cards"]
            self.send(21220, wire.option_packet(seat, 9, SPELL.get(data.get("skill"), self.cause), [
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
                paid = () if a.name in ("@rende", "@huangtian") else ids
                params = wire.claim(a) if a.skill == "guhuo" else (0, 0)
                if a.skill == "guhuo":
                    self.guhuo_cards[a.cards[0]] = seat
                    paid = ()
                equip = next((c for c in p.equip.values() if c.name == a.skill), None)
                owner = a.targets[0] if a.name in ("@huangtian", "@zhiba_pindian") else p
                self.send(21212, wire.spell_packet(seat, spell, wire.card_id(equip) if equip else GENERAL[owner.general],
                                                   paid, targets, params, owner=NONE if equip else self.seats[owner]))
            else:
                params = b"\x01" if data.get("recast") else b""
                self.send(21210, struct.pack("<BHBB", seat, ids[0], len(targets), len(params)) + bytes(targets) + params)
        self.sync(move_skill=data.get("move_skill"), move_source=data.get("move_source"))

    def skill_used(self, p, skill, cards, targets, *, params=(0, 0), equip=None):
        equip = equip or next((c for c in p.equip.values() if c.name == skill), None)
        seat = self.seats[p]
        owner = self.game.players[targets[0]] if skill in ("songwei", "baonue") and targets else p
        self.send(21212, wire.spell_packet(seat, wire.spell_id(skill), wire.card_id(equip) if equip else GENERAL[owner.general],
                                           tuple(map(wire.card_id, cards)), targets, params, owner=NONE if equip else self.seats[owner]))

    def move(self, before, after, cards, *, source=None, cause=None):
        src, owner = before
        dst, receiver = after
        source = self.source if source is None else source
        cause = self.cause if cause is None else cause
        public = src in (DISCARD, STACK, EQUIP, JUDGE) or dst in (DISCARD, STACK, EQUIP, JUDGE)
        public |= (SPECIAL in (src, dst) and cause in (SPELL["amazing_grace"], SPELL["shelie"], SPELL["zaiqi"]))
        public |= cause == SPELL["buqu"]
        public |= (src, dst, cause) == (HAND, PILE, SPELL["gongxin"])
        public |= src == SPECIAL and dst in (SPECIAL, HAND) and cause == SPELL["xinzhan"]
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

    def sync(self, *, move_skill=None, move_source=None, neutral=False):
        if not self.revealed:
            return
        game = self.game
        source, cause = (NONE, 0) if neutral else (self.source, self.cause)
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
            if before[0] == SPECIAL:
                owner = before[1]
                self.move(before, after, group, source=owner, cause=SPELL[self.displayed[owner][0]])
            else:
                self.move(before, after, group, source=self.seats.get(move_source, source),
                          cause=SPELL.get(move_skill, cause))
        self.discard_packet = struct.pack("<HH", 0, len(game.discard)) + wire.words(
            [wire.card_id(c) for c in game.discard])
        for p, seat in self.seats.items():
            can_slash = not p.turn.get("no_slash") and p.used["slash"] < 1 + bool(p.turn.get("tianyi"))
            failed = p.turn.get("jijiang_failed", ())
            values = {1: can_slash, 2: bool(p.piles.get("buqu")), 4: p.chained, 5: not p.face_up, 6: bool(p.turn.get("drank")),
                      7: p.kingdom == "qun" and not p.used["huangtian"] and any(
                          q is not p and q.has("huangtian") for q in game.living),
                      8: not p.turn.get("jijiang_blocked") and (not failed or any(q not in failed for q in game.others(p))),
                      9: not p.turn.get("hujia_blocked") and any(q.kingdom == "wei" for q in game.others(p)),
                      11: wire.SUITS.get(p.turn.get("shuangxiong"), 0),
                      12: 2 if p.turn.get("tianyi") else int(bool(p.turn.get("tianyi_lost"))), 19: p.used["analeptic"],
                      23: bool(p.turn.get("xianzhen")), 24: bool(p.turn.get("xianzhen_lost")),
                      10: bool(p.turn.get("luoyi")), 16: p.marks["nightmare"],
                      18: p.marks["wrath"], 21: p.marks["fog"], 22: p.marks["gale"],
                      25: bool(p.turn.get("zhichi")), 26: p.marks["duanchang"]}
            # Skill.Activated consults the lord's count. UseSpell itself
            # only increments the acting player's count on the client.
            for skill, action in (("huangtian", "huangtian"), ("suncezhiba", "zhiba_pindian")):
                key = (seat, skill)
                used = int(bool(p.has(skill) and game.current and game.current.used[action]))
                if used != self.stats.get(key, 0):
                    self.stats[key] = used
                    self.send(21252, struct.pack("<B?HBi", seat, True, SPELL[skill], 1, used))
            if (values[23], values[24]) != (self.stats.get((seat, 23), False), self.stats.get((seat, 24), False)):
                result = 1 if values[23] else 2 if values[24] else 0
                self.send(21252, struct.pack("<B?HBiii", seat, True, SPELL["xianzhen"], 3,
                                             p.used["xianzhen"], result, self.seats.get(p.turn.get("xianzhen"), NONE)))
            for key, value in ((-1, p.max_hp), (-2, p.hp), *values.items()):
                if self.stats.get((seat, key), int(key in (8, 9))) != value:
                    self.stats[seat, key] = value
                    if key < 0:
                        self.send(21216, struct.pack("<BbBHI", seat, value, source,
                                                     cause, 32 if key == -1 else 0))
                    else:
                        self.send(21218, struct.pack("<BBI", seat, key, value))
            skills = {SPELL[s] for s in p.skills | set(p.turn.get("skills", ())) if s in SPELL}
            previous = self.skills.get(seat, skills)
            if p.has("weidi"):
                skills = skills | {SPELL[s] for s in LORD_SKILLS if p.has(s)}
            for state, changed in ((1, skills - previous), (2, previous - skills)):
                for skill in sorted(changed):
                    self.send(21252, struct.pack("<B?HBi", seat, False, state, 1, skill))
            self.skills[seat] = skills
