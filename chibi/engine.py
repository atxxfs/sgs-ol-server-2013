from collections import deque
from random import Random

from . import cards
from .cards import basic, equipment, tricks
from .generals import GENERALS, LORD_SKILLS, PACKAGES, standard, wind
from .model import Action, Player
from .actions import legal_actions, responses

MODES = {"05p": "ZCFFN", "04_1v3": "ZFFF", "08p": "ZCCFFFFN"}
ROLES = dict(Z="lord", C="loyalist", F="rebel", N="renegade")
PHASES = ("start", "judge", "draw", "play", "discard", "finish")


class GameOver(Exception):
    pass


class Transfiguration(Exception):
    pass


class Game:
    def __init__(self, mode="05p", seed=None, *, ruleset="military"):
        if ruleset not in ("standard", "military"):
            raise ValueError("Unknown identity ruleset")
        self.mode = mode
        self.capacity = len(MODES[mode])
        self.hulao = mode == "04_1v3"
        self.rng = Random(seed)
        self.players = []
        self.state = "lobby"
        self.result = None
        self.current = None
        self.pile = cards.deck(self.hulao)
        if self.hulao:
            self.general_pool = tuple(row[0] for pkg in (standard, wind) for row in pkg.GENERALS)
        elif ruleset == "standard":
            self.pile = [c for c in self.pile if c.pack in ("standard_cards", "standard_ex_cards")]
            self.general_pool = tuple(row[0] for row in standard.GENERALS if not row[4])
        else:
            self.general_pool = tuple(n for n in GENERALS if n not in ("shenlvbu1", "shenlvbu2"))
        self.discard = []
        self.table = []
        self.shuffles = self.turns = 0
        self.stage = 1
        self.index = 1 if self.hulao else 0
        self.extra = deque()
        self.history = []
        self.intent = {}
        self.dying = set()
        self.observer = None
        self.nullification_window = None
        self.select_discards = None
        self.select_skill_cost = None
        self.ask_empty = False

    def notify(self, event, p, **data):
        if self.observer:
            self.observer(event, p, data)

    def join(self, nickname, controller=None):
        if self.state != "lobby" or len(self.players) >= self.capacity:
            raise ValueError("Room closed or full")
        if not nickname.strip() or any(p.nickname == nickname for p in self.players):
            raise ValueError("Nickname must be nonempty and unique")
        if controller is None:
            from .controller import local_choice

            controller = local_choice
        p = Player(nickname, controller)
        self.players.append(p)
        return p

    def add_ai(self, nickname=None):
        from .ai import SmartAI

        p = self.join(nickname or f"AI-{len(self.players) + 1}", SmartAI())
        self.ready(p)
        return p

    def ready(self, p, value=True):
        if self.state != "lobby" or p not in self.players:
            raise ValueError("Invalid lobby player")
        p.ready = value

    def choose(self, p, prompt, options, optional=False, **context):
        opts = tuple(options)
        if not opts and not (self.ask_empty and optional and (prompt == "play" or context.get("names"))):
            return None
        result = p.controller(self, p, prompt, opts, optional, context)
        if result is None and optional:
            return None
        if result not in opts:
            raise ValueError(f"{p.nickname}: invalid choice for {prompt}")
        return result

    def invoke(self, p, skill, **context):
        invoked = self.choose(p, skill, (True,), True, **context) is True
        if invoked:
            self.notify("invoked", p, skill=skill, **context)
        return invoked

    def target(self, p, skill, options, *, friendly=False, optional=True):
        return self.choose(p, skill, options, optional, friendly=friendly)

    @property
    def living(self):
        return [p for p in self.players if p.alive]

    def order(self, start=None):
        start = start or self.current or self.lord
        i = self.players.index(start)
        return [p for p in self.players[i:] + self.players[:i] if p.alive]

    def others(self, p):
        return [q for q in self.order(p) if q is not p]

    def set_general(self, p, name, full=False):
        _, p.kingdom, hp, p.female, _, _, skills = GENERALS[name]
        p.general = name
        p.skills = set(skills.split())
        if p.role != "lord":
            p.skills -= LORD_SKILLS
        p.max_hp = hp + int(p.role == "lord" and not self.hulao)
        p.hp = p.max_hp if full else min(p.hp, p.max_hp)

    def assign_roles(self, *, double_traitor=False):
        if (
            self.state != "lobby"
            or len(self.players) != self.capacity
            or not all(p.ready for p in self.players)
        ):
            raise ValueError("A full ready room is required")
        roles = list(MODES[self.mode])
        if double_traitor and self.mode == "08p":
            roles[roles.index("F")] = "N"
        self.rng.shuffle(roles)
        for p, role in zip(self.players, roles):
            p.role = ROLES[role]
        self.lord = next(p for p in self.players if p.role == "lord")
        for p in self.players:
            p.lord = self.lord
        seat = self.players.index(self.lord)
        self.players[0], self.players[seat] = self.players[seat], self.players[0]
        self.state = "roles_assigned"

    def start(self):
        if self.state == "lobby":
            self.assign_roles()
        if self.state != "roles_assigned":
            raise ValueError("Game already started")
        pool = list(self.general_pool)
        self.rng.shuffle(pool)
        for p in self.players:
            if self.hulao and p is self.lord:
                choice = "shenlvbu1"
            else:
                if p is self.lord:
                    choices = [n for n in pool if GENERALS[n][5]] + [
                        n for n in pool if not GENERALS[n][5]
                    ][:2]
                else:
                    choices = pool[: 3 if self.hulao else 5]
                choice = self.choose(p, "general", choices)
                # In the smaller standard pool, unchosen offers must remain
                # available so the last seats can still select a general.
                if self.hulao or p is self.lord or len(self.general_pool) < self.capacity * 5:
                    pool.remove(choice)
                    self.rng.shuffle(pool)
                else:
                    del pool[: len(choices)]
            self.set_general(p, choice, True)
            self.notify("general_chosen", p)
            if p.kingdom == "god" and not self.hulao:
                p.kingdom = self.choose(p, "kingdom", ("wei", "shu", "wu", "qun"))
                self.notify("country_chosen", p)
            self.notify("selected", p)
        self.state = "playing"
        self.rng.shuffle(self.pile)
        for seat, p in enumerate(self.players):
            self.draw(p, (seat + 2 if seat else 8) if self.hulao else 4)
            self.emit("initial", p)

    def emit(self, event, p, **data):
        self.notify(event, p, **data)
        for module in PACKAGES:
            handler = getattr(module, "event", None)
            if handler:
                handler(self, event, p, data)
            if data.get("cancel"):
                break
        return data

    def take(self):
        if not self.pile:
            self.shuffles += 1
            if not self.discard or self.shuffles >= (2 if self.hulao else 6):
                self.end("draw")
            self.pile, self.discard = self.discard, []
            self.rng.shuffle(self.pile)
        return self.pile.pop()

    def take_many(self, n):
        revealed = []
        try:
            for _ in range(n):
                revealed.append(self.take())
        except GameOver:
            self.discard.extend(revealed)
            raise
        return revealed

    def draw(self, p, n):
        for _ in range(max(0, n)):
            p.hand.append(self.take())

    def move(self, owner, card, dest, *, reason="use"):
        if card in owner.hand:
            owner.hand.remove(card)
            zone = "hand"
        elif card in owner.equip.values():
            del owner.equip[cards.SLOTS[card.name]]
            zone = "equip"
        elif card in owner.delayed.values():
            del owner.delayed[next(k for k, v in owner.delayed.items() if v == card)]
            zone = "judge"
        else:
            next(pile for pile in owner.piles.values() if card in pile).remove(card)
            zone = "pile"
        dest.append(card)
        if owner.phase == "discard" and zone == "hand" and reason == "discard":
            owner.turn["discarded_hand_count"] = owner.turn.get("discarded_hand_count", 0) + 1
        if owner.alive and zone == "equip" and card.name == "silver_lion":
            self.heal(owner, 1)
        self.emit("lost", owner, zone=zone, card=card, reason=reason, dest=dest)

    def drop(self, p, n, options=None, prompt="discard"):
        available = list(p.cards if options is None else options)
        dropped = []
        for _ in range(n):
            available = [c for c in available if c in p.area]
            card = self.choose(p, prompt, available)
            if card is None:
                break
            available.remove(card)
            self.move(p, card, self.discard, reason="discard")
            dropped.append(card)
        return dropped

    def take_from(self, p, q, dest, *, hand=True, equip=True, delayed=False, skill=None):
        opts = (["hand"] if hand and q.hand and p is not q else []) + (
            q.hand if hand and p is q else []
        )
        opts += list(q.equip.values()) if equip else []
        opts += list(q.delayed.values()) if delayed else []
        card = self.choose(p, "choose_card", opts, target=q, skill=skill)
        if card == "hand":
            card = self.rng.choice(q.hand)
        if card is not None:
            self.move(
                q, card, dest, reason="discard" if dest is self.discard else "transfer"
            )
        return card

    def phase_discard(self, p, count):
        if not count or self.select_discards is None:
            return self.drop(p, count, p.hand)
        cards = self.select_discards(p, count)
        if len(cards) != count or len(set(cards)) != count or not set(cards) <= set(p.hand):
            raise ValueError("invalid discard selection")
        self.discard_batch(p, cards)
        return cards

    def discard_batch(self, p, selected):
        losses = []
        for c in selected:
            if c in p.hand:
                p.hand.remove(c)
                losses.append((c, "hand"))
            else:
                del p.equip[cards.SLOTS[c.name]]
                losses.append((c, "equip"))
        self.discard.extend(selected)
        hand_losses = [c for c, zone in losses if zone == "hand"]
        if p.phase == "discard":
            p.turn["discarded_hand_count"] = p.turn.get("discarded_hand_count", 0) + len(hand_losses)
        for c, zone in losses:
            if p.alive and zone == "equip" and c.name == "silver_lion":
                self.heal(p, 1)
            self.emit("lost", p, zone=zone, card=c, reason="discard", dest=self.discard,
                      last_in_batch=zone != "hand" or c == hand_losses[-1])

    def clear(self, p, zones):
        for c in list(zones):
            if c in p.area or any(c in pile for pile in p.piles.values()):
                self.move(p, c, self.discard, reason="discard")

    def equip_card(self, p, c):
        equipment.install(self, p, c)

    def finish_cards(self, cost):
        for c in cost:
            if c in self.table:
                self.table.remove(c)
                self.discard.append(c)

    def distance(self, p, q, *, without=None):
        if p is q:
            return 0
        seats = self.living
        d = abs(seats.index(p) - seats.index(q))
        return max(
            1,
            min(d, len(seats) - d)
            - ("offense" in p.equip and p.equip["offense"] != without)
            + ("defense" in q.equip)
            - p.has("mashu")
            + q.has("feiying")
            - (p.has("yicong") and p.hp > 2)
            + (q.has("yicong") and q.hp <= 2)
            - len(p.piles.get("fields", ())),
        )

    def reach(self, p, *, without=None):
        weapon = p.equip.get("weapon")
        return cards.WEAPONS[weapon.name] if weapon and weapon != without else 1

    def judge(self, p, reason, good, *, harmful=False, source=None):
        c = self.take()
        self.table.append(c)
        self.notify("judge_card", p, card=c, reason=reason)
        for q in self.order():
            for skill in ("guicai", "guidao"):
                if not q.has(skill):
                    continue
                opts = (
                    [x for x in q.cards if not q.red(x)]
                    if skill == "guidao"
                    else q.hand
                )
                x = self.choose(q, skill, opts, True, judge=p, target=p, judge_reason=reason, old=c, good=good)
                if x:
                    self.notify("invoked", q, skill=skill, target=p, cards=(x,))
                    self.table.remove(c)
                    (q.hand if skill == "guidao" else self.discard).append(c)
                    self.move(q, x, self.table)
                    c = x
                    self.notify("judge_card", p, card=c, reason=reason)
        if c.suit == "spade" and p.suit(c) == "heart":
            self.notify("invoked", p, skill="hongyan")
        self.table.remove(c)
        if p.has("tiandu") and self.invoke(p, "tiandu"):
            p.hand.append(c)
        else:
            self.discard.append(c)
        self.emit("judged", p, card=c, reason=reason, success=bool(good(c)) != harmful, source=source)
        return c

    def heal(self, p, n=1, source=None):
        if p.alive and p.lost > 0 and n > 0:
            actual = min(n, p.lost)
            p.hp += actual
            self.emit("healed", p, amount=actual, source=source)

    def damage(
        self, source, p, n=1, nature="normal", action=None, chain=False, transfer=False
    ):
        if not p.alive:
            return
        data = self.emit(
            "before_damage",
            p,
            source=source,
            amount=n,
            nature=nature,
            action=action,
            chain=chain,
            transfer=transfer,
        )
        if data.get("cancel"):
            return
        n = data["amount"]
        ignore = (
            basic.ignores_armor(source, p)
            if action and action.name in cards.SLASH
            else False
        )
        if nature == "fire":
            n += p.marks["gale"] + int(p.wearing("vine") and not ignore)
        if p.marks["fog"] and nature != "thunder":
            return
        if p.wearing("silver_lion") and not ignore:
            n = min(1, n)
        nearby = bool(source and source.alive and self.distance(source, p) <= 1)
        self.emit("damage_done", p, source=source, amount=n)
        p.hp -= n
        self.notify("hp", p, source=source, nature=nature, chain=chain, action=action)
        self.history.append(
            ("damage", source.nickname if source else None, p.nickname, n, nature)
        )
        self.check_hp(p, source)
        if source and source.alive:
            self.emit(
                "dealt",
                source,
                target=p,
                nearby=nearby,
                amount=n,
                action=action,
                nature=nature,
                chain=chain,
                transfer=transfer,
            )
        if p.alive:
            self.emit("damaged", p, source=source, amount=n, action=action)
        if nature != "normal" and p.chained and not chain:
            p.chained = False
            for q in self.others(p):
                if q.chained and q.alive:
                    q.chained = False
                    self.damage(source, q, n, nature, action, True)

    def lose_hp(self, p, n=1):
        p.hp -= n
        self.notify("hp", p, nature="loss")
        self.check_hp(p, None)

    def check_hp(self, p, source):
        if self.hulao and p.general == "shenlvbu1" and p.hp <= 4:
            self.set_general(p, "shenlvbu2", True)
            self.clear(p, p.delayed.values())
            self.stage, self.index = 2, 0
            raise Transfiguration()
        if p.hp > 0 or p in self.dying or not p.alive:
            return
        self.dying.add(p)
        try:
            self.emit("dying", p, source=source)
            if p.turn.pop("survive", False):
                return
            for q in self.order():
                if (
                    self.current
                    and self.current.alive
                    and self.current.has("wansha")
                    and q not in (p, self.current)
                ):
                    continue
                while p.hp <= 0 and q.alive:
                    a = self.respond(
                        q, ("peach", "analeptic") if q is p else ("peach",), target=p
                    )
                    if not a:
                        break
                    from .ai import observe

                    observe(self, q, (p,), -3)
                    self.heal(
                        p,
                        1 + int(p.has("jiuyuan") and q is not p and q.kingdom == "wu"),
                        q,
                    )
                    if p.turn.pop("survive", False):
                        return
            if p.hp <= 0:
                self.kill(p, source)
        finally:
            self.dying.discard(p)

    def kill(self, p, source):
        if not p.alive:
            return
        p.alive = False
        self.notify("killed", p, source=source)
        self.history.append(("death", p.nickname, p.role))
        if p is self.lord:
            self.end(
                "renegade"
                if not self.hulao
                and len(self.living) == 1
                and self.living[0].role == "renegade"
                else "rebel"
            )
        if not any(q.role in ("rebel", "renegade") for q in self.living):
            self.end("lord" if self.hulao else "lord+loyalist")
        self.emit("death", p, source=source)
        self.clear(p, p.area + [c for pile in p.piles.values() for c in pile])
        p.marks.clear()
        if self.hulao:
            p.hp = 0
            for q in self.others(self.lord):
                if self.invoke(q, "draw_1v3"):
                    self.draw(q, 1)
        elif source and source.alive:
            if p.role == "rebel":
                self.draw(source, 3)
            elif p.role == "loyalist" and source is self.lord:
                self.clear(source, source.cards)

    def end(self, side):
        self.result = {
            "side": side,
            "winners": [p.nickname for p in self.players if p.role in side.split("+")],
            "roles": {p.nickname: p.role for p in self.players},
            "turns": self.turns,
        }
        self.state = "finished"
        raise GameOver()

    def respond(
        self, p, names, *, target=None, reason="response", armor=True, delegate=True
    ):
        if not p.alive:
            return None
        if (
            "jink" in names
            and armor
            and (
                p.wearing("eight_diagram")
                or (p.has("bazhen") and "armor" not in p.equip)
            )
        ):
            if self.invoke(p, "eight_diagram") and p.red(
                self.judge(p, "eight_diagram", p.red)
            ):
                a = Action("jink")
                self.emit("responded", p, action=a)
                return a
        if delegate:
            for name, skill, kingdom in (
                ("jink", "hujia", "wei"),
                ("slash", "jijiang", "shu"),
            ):
                if name in names and p.has(skill) and self.invoke(p, skill):
                    for q in self.others(p):
                        if q.kingdom == kingdom:
                            a = self.respond(
                                q, (name,), target=p, reason="assist", delegate=False
                            )
                            if a:
                                return a
        opts = responses(self, p, names)
        a = self.choose(p, reason, opts, True, target=target, names=names)
        return self.resolve_response(p, a, target)

    def resolve_response(self, p, a, target=None):
        if a:
            self.notify("response_choice", p, action=a, target=target)
            if not self.pay(p, a, target):
                return None
            self.finish_cards(a.cards)
            self.emit("responded", p, action=a)
            if a.name in cards.SLASH and p is self.current:
                p.used["attacked"] += 1
        return a

    def pay(self, p, action, response_target=None):
        if any(c.suit == "spade" and p.suit(c) == "heart" for c in action.cards):
            self.notify("invoked", p, skill="hongyan")
        for c in action.cards:
            self.move(p, c, self.table)
        if action.skill == "guhuo":
            questioned = []
            targets = action.targets or ((response_target,) if response_target else ())
            for q in self.others(p):
                if q.hp <= 0:
                    continue
                answer = self.choose(q, "question", (True,), True, target=p, source=p,
                                     claim=action.name, claim_targets=targets)
                self.notify("question_answer", q, questioned=bool(answer))
                if answer:
                    questioned.append(q)
            c = action.cards[0]
            real = c.name == action.name or (
                action.name == "slash" and c.name in cards.SLASH
            )
            success = not questioned or (real and c.suit == "heart")
            self.notify("guhuo_result", p, action=action, reveal=bool(questioned), success=success)
            for q in questioned:
                if real:
                    self.lose_hp(q)
                else:
                    self.draw(q, 1)
            if not success:
                self.finish_cards(action.cards)
                return False
        if action.skill == "jiushi":
            p.face_up = False
        return True

    def pindian(self, p, q):
        a = self.choose(p, "pindian", p.hand, target=q)
        b = self.choose(q, "pindian", q.hand, target=p)
        if not a or not b:
            return False
        self.move(p, a, self.table)
        self.move(q, b, self.table)
        self.notify("pindian_result", p, target=q, cards=(a, b))
        self.finish_cards((a, b))
        return a.rank > b.rank

    def play_action(self, p, a):
        if a.name == "slash" and not a.skill and p.wearing("fan") and a.cards and a.cards[0].name == "slash":
            if self.choose(p, "fan", (True,), True, attack=a, target=a.targets[0]):
                a = Action("fire_slash", a.cards, a.targets, "fan")
        if a.name in ("@zhiheng", "@jieyin", "@qingnang", "@lijian"):
            from .generals.common import choose_many
            skill = a.name[1:]
            pool = p.cards if skill in ("zhiheng", "lijian") else p.hand
            minimum = 2 if skill == "jieyin" else 1
            cost = (self.select_skill_cost(p, skill, pool, minimum) if self.select_skill_cost else
                    choose_many(self, p, skill, pool, minimum, len(pool) if skill == "zhiheng" else minimum))
            a = Action(a.name, tuple(cost), a.targets)
        self.notify("action", p, action=a)
        self.history.append(
            ("use", p.nickname, a.name, tuple(q.nickname for q in a.targets))
        )
        if a.name.startswith("@"):
            skill = a.name[1:]
            p.used[skill] += 1
            if skill in ("zhiheng", "jieyin", "qingnang", "lijian"):
                self.discard_batch(p, a.cards)
                if skill == "zhiheng":
                    self.draw(p, len(a.cards))
                elif skill == "lijian":
                    tricks.duel(self, *a.targets, Action("duel", skill=skill))
                else:
                    self.heal(a.targets[0], 1, p)
                    if skill == "jieyin":
                        self.heal(p, 1, p)
                self.notify("finished_card", p, action=a)
                return
            for module in PACKAGES:
                if hasattr(module, "activate") and module.activate(
                    self, p, skill, a.targets
                ):
                    return
            raise RuntimeError(skill)
        if not self.pay(p, a):
            return
        try:
            if a.skill == "jijiang":
                for q in self.others(p):
                    if q.kingdom == "shu":
                        helped = self.respond(
                            q, ("slash",), target=p, reason="assist", delegate=False
                        )
                        if helped:
                            a = Action(helped.name, helped.cards, a.targets, "jijiang")
                            break
                else:
                    p.turn["jijiang_failed"] = True
                    return
            from .ai import observe

            if a.name in cards.SLASH or a.name in (
                "duel",
                "snatch",
                "dismantlement",
                "indulgence",
                "supply_shortage",
                "fire_attack",
            ):
                observe(self, p, a.targets, 2)
            self.emit("used", p, action=a)
            if p.has("wushuang") and (a.name in cards.SLASH or a.name == "duel"):
                self.notify("invoked", p, skill="wushuang")
            if a.name in cards.SLOTS:
                equipment.use(self, p, a)
            elif a.name in cards.BASIC:
                basic.use(self, p, a)
            else:
                tricks.use(self, p, a)
        finally:
            self.finish_cards(a.cards)
        self.emit("finished_card", p, action=a)

    def hand_limit(self, p):
        return (
            max(0, p.hp)
            + 2 * p.has("shenwei")
            + (
                2 * sum(q.kingdom == "qun" for q in self.others(p))
                if p.has("xueyi")
                else 0
            )
        )

    def step(self):
        if self.state != "playing":
            raise ValueError("Game is not playing")
        bonus = bool(self.extra)
        p = self.extra.popleft() if bonus else self.players[self.index]
        self.current = p
        self.turns += 1
        try:
            if not p.alive:
                if self.hulao and p is not self.lord:
                    if p.hp + len(p.hand) >= 6:
                        p.alive = p.face_up = True
                        p.chained = False
                    elif p.lost:
                        p.hp += 1
                    else:
                        self.draw(p, 1)
            elif not p.face_up:
                p.face_up = True
            else:
                self.take_turn(p)
        except Transfiguration:
            self.finish_cards(tuple(self.table))
            self.extra.clear()
            return
        except GameOver:
            self.finish_cards(tuple(self.table))
            return
        finally:
            p.phase = "inactive"
            for q in self.players:
                q.turn.clear()
                q.used.clear()
        if not bonus:
            if self.hulao and self.stage == 1:
                if p is self.lord:
                    self.index = self.league_next
                else:
                    self.league_next = self.index % 3 + 1
                    self.index = 0 if p.alive else self.league_next
            else:
                self.index = (self.index + 1) % self.capacity
                while not self.hulao and not self.players[self.index].alive:
                    self.index = (self.index + 1) % self.capacity

    def take_turn(self, p):
        for phase in PHASES:
            if not p.alive:
                break
            p.phase = phase
            self.history.append(("phase", p.nickname, phase))
            if phase in p.turn.get("skip", ()):
                continue
            if self.emit("phase", p, phase=phase).get("cancel") or not p.alive:
                continue
            if phase == "judge":
                tricks.judgments(self, p)
            elif phase == "draw":
                self.draw(p, self.emit("draw_count", p, amount=2)["amount"])
                self.emit("after_draw", p)
            elif phase == "play":
                while p.alive:
                    a = self.choose(p, "play", legal_actions(self, p), True)
                    if not a:
                        break
                    self.play_action(p, a)
            elif phase == "discard":
                count = max(0, len(p.hand) - self.hand_limit(p))
                discarded = self.phase_discard(p, count)
                self.emit("discarded", p, cards=discarded)
        self.emit("turn_end", p)

    def run(self):
        if self.state == "lobby":
            self.start()
        while self.state == "playing":
            self.step()
        return self.result
