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
REST_ROUNDS = 6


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
        self.phase_discards = None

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

    def assign_roles(self, *, double_traitor=False, fixed_seats=False):
        if (
            self.state != "lobby"
            or len(self.players) != self.capacity
            or not all(p.ready for p in self.players)
        ):
            raise ValueError("A full ready room is required")
        roles = list(MODES[self.mode])
        if double_traitor and self.mode == "08p":
            roles[roles.index("F")] = "N"
        if self.hulao:
            # Seat zero is always Lu Bu. Randomize all four positions, not
            # just the leader's seat, so the host can be any league member.
            if not fixed_seats:
                self.rng.shuffle(self.players)
        else:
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
            # Let observers finish public discard moves before randomizing the pile.
            self.notify("shuffle", self.current)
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

    def move(self, owner, card, dest, *, reason="use", move_skill=None, move_source=None, slot=None):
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
        if slot is None:
            dest.append(card)
        else:
            dest[slot] = card
        if reason == "discard" and dest is self.discard:
            self.record_discards(owner, (card,), int(zone == "hand"))
        movement = dict(move_skill=move_skill, move_source=move_source) if move_skill else {}
        if zone == "equip":
            equipment.lost_armor(self, owner, card, **movement)
        self.emit("lost", owner, zone=zone, card=card, reason=reason, dest=dest, **movement)

    def drop(self, p, n, options=None, prompt="discard", *, source=None):
        available = list(p.cards if options is None else options)
        if prompt.endswith("_discard") and available and n > 0 and self.select_discards:
            return self.request_discards(p, n, available, prompt, source)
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
        card = self.choose(p, "choose_card", opts, target=q, skill=skill, delayed=delayed)
        if card == "hand":
            card = self.rng.choice(q.hand)
        if card is not None:
            self.move(
                q, card, dest, reason="discard" if dest is self.discard else "transfer",
                move_skill=skill, move_source=p,
            )
        return card

    def phase_discard(self, p, count):
        if not count or self.select_discards is None:
            return self.drop(p, count, p.hand)
        return self.request_discards(p, count, p.hand, "discard", None)

    def request_discards(self, p, count, pool, prompt, source):
        # DiscardCardSelector can submit part of a normal or YongSi discard.
        dropped = []
        while pool and len(dropped) < count and p.alive:
            n = min(count - len(dropped), len(pool))
            if prompt == "discard":
                selected = self.select_discards(p, n)
                skill = None
            else:
                selected = self.select_discards(p, n, pool, prompt, source)
                skill = prompt.removesuffix("_discard")
            if not 0 < len(selected) <= n or len(selected) != len(set(selected)) or not set(selected) <= set(pool):
                raise ValueError("invalid discard selection")
            self.discard_batch(p, selected, move_skill=skill, move_source=source)
            dropped.extend(selected)
            pool = [c for c in pool if c in p.cards and c not in dropped]
        return dropped

    def record_discards(self, owner, discarded, hand_count):
        if owner.phase == "discard":
            owner.turn["discarded_hand_count"] = owner.turn.get("discarded_hand_count", 0) + hand_count
        if self.phase_discards is not None:
            # A card may have been retrieved and discarded again in this phase.
            self.phase_discards.update(dict.fromkeys(discarded, owner))

    def discard_batch(self, p, selected, *, move_skill=None, move_source=None):
        selected = tuple(selected)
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
        equip_losses = [c for c, zone in losses if zone == "equip"]
        self.record_discards(p, selected, len(hand_losses))
        movement = dict(move_skill=move_skill, move_source=move_source or p) if move_skill else {}
        # Process armor before any other loss can flush the entire batch.
        for c in equip_losses:
            equipment.lost_armor(self, p, c, **movement)
        for c, zone in losses:
            last = hand_losses[-1] if zone == "hand" else equip_losses[-1]
            self.emit("lost", p, zone=zone, card=c, reason="discard", dest=self.discard,
                      batch=selected, last_in_batch=c == last, **movement)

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
        fields = p.piles.get("fields", ())
        return max(
            1,
            min(d, len(seats) - d)
            - ("offense" in p.equip and p.equip["offense"] != without)
            + ("defense" in q.equip and q.equip["defense"] != without)
            - p.has("mashu")
            + q.has("feiying")
            - (p.has("yicong") and p.hp > 2)
            + (q.has("yicong") and q.hp <= 2)
            - len(fields) + (without in fields),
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

    def heal(self, p, n=1, source=None, *, skill=None):
        if p.alive and p.lost > 0 and n > 0:
            actual = min(n, p.lost)
            p.hp += actual
            self.emit("healed", p, amount=actual, source=source, skill=skill)
            self.check_yicong(p, p.hp - actual)

    def change_max_hp(self, p, delta, *, skill):
        old_hp = p.hp
        p.max_hp += delta
        p.hp = min(p.hp, p.max_hp)
        self.notify("max_hp", p, source=p, skill=skill)
        self.check_yicong(p, old_hp)

    def damage(
        self, source, p, n=1, nature="normal", action=None, chain=False, transfer=False, *, skill=None
    ):
        if not p.alive:
            return
        if skill is None and action is not None:
            skill = action.name
        data = self.emit(
            "before_damage",
            p,
            source=source,
            skill=skill,
            amount=n,
            nature=nature,
            action=action,
            chain=chain,
            transfer=transfer,
        )
        if data.get("cancel"):
            return
        n = data["amount"]
        # Qinggang applies to the original slash target, never to recipients
        # of chain or transferred damage from the same card.
        direct_slash = (action is not None and action.name in cards.SLASH
                        and source is not p and not (chain or transfer))
        ignore = equipment.ignores_armor(self, source, p, slash=direct_slash)
        if p.marks["fog"] and nature != "thunder":
            return
        if nature == "fire":
            n += p.marks["gale"]
            if p.wearing("vine") and not ignore:
                self.notify("invoked", p, skill="vine", params=(1, 0))
                n += 1
        if n > 1 and p.wearing("silver_lion") and not ignore:
            self.notify("invoked", p, skill="silver_lion")
            n = 1
        nearby = bool(source and source.alive and self.distance(source, p) <= 1)
        self.emit("damage_done", p, source=source, amount=n)
        p.hp -= n
        self.notify("hp", p, source=source, nature=nature, chain=chain, action=action, skill=skill)
        self.check_yicong(p, p.hp + n)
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
                direct_slash=direct_slash,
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
                    self.damage(source, q, n, nature, action, True, skill=skill)

    def lose_hp(self, p, n=1, *, skill=None, source=None):
        p.hp -= n
        # Skill attribution is for the table. HP loss never has a killer.
        self.notify("hp", p, nature="loss", skill=skill, source=source)
        self.check_yicong(p, p.hp + n)
        self.check_hp(p, None)

    def check_yicong(self, p, previous_hp):
        # The client picks the offensive/defensive sound from the updated HP.
        if (previous_hp > 2) != (p.hp > 2) and p.has("yicong"):
            self.notify("invoked", p, skill="yicong")

    def check_hp(self, p, source):
        if self.hulao and p.general == "shenlvbu1" and p.hp <= 4:
            self.stage, self.index = 2, 0
            self.extra.clear()
            p.face_up, p.chained = True, False
            self.set_general(p, "shenlvbu2", True)
            self.notify("general_chosen", p)
            self.clear(p, p.delayed.values())
            raise Transfiguration()
        if p.hp > 0 or p in self.dying or not p.alive:
            return
        self.dying.add(p)
        try:
            self.emit("dying", p, source=source)
            if p.turn.pop("survive", False) or p.hp > 0:
                return
            if self.current and self.current.alive and self.current.has("wansha"):
                self.notify("invoked", self.current, skill="wansha")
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
                    extra = p.has("jiuyuan") and q is not p and q.kingdom == "wu"
                    if extra:
                        self.notify("invoked", p, skill="jiuyuan", target=q)
                    self.heal(p, 1 + int(extra), q, skill="jiuyuan" if extra else a.name)
                    if p.turn.pop("survive", False):
                        return
            if p.hp <= 0:
                self.kill(p, source)
        finally:
            self.dying.discard(p)
            self.notify("rescue_end", p)

    def kill(self, p, source):
        if not p.alive:
            return
        p.alive = False
        if self.hulao:
            p.hp = 0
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
            self.notify("rest", p, remaining=REST_ROUNDS)
            for q in self.others(self.lord):
                if self.choose(q, "draw_1v3", (True,), True, target=p):
                    self.draw(q, 1)
                    self.notify("league_draw", q)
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

    def ask_jijiang(self, p, target, *, keep_on_table):
        for q in self.others(p):
            if q.kingdom == "shu":
                helped = self.respond(q, ("slash",), reason="assist", target=target,
                                      delegate=False, source=p, keep_on_table=keep_on_table)
                if helped:
                    return helped

    def respond(
        self, p, names, *, target=None, reason="response", armor=True, delegate=True,
        keep_on_table=False, source=None,
    ):
        if not p.alive:
            return None
        if "jink" in names and armor and not equipment.armor_disabled(self, p):
            virtual = p.has("bazhen") and "armor" not in p.equip
            if (virtual or p.wearing("eight_diagram")) and self.invoke(
                p, "bazhen" if virtual else "eight_diagram"
            ):
                if virtual:
                    # BaZhen has its own yes/no dialog but delegates the
                    # animation and red-card judgment to BaGuaZhen.
                    self.notify("invoked", p, skill="eight_diagram")
                if p.red(self.judge(p, "eight_diagram", p.red)):
                    a = Action("jink")
                    self.emit("responded", p, action=a)
                    return a
        context = {"source": source} if source is not None else {}
        if delegate and "jink" in names and p.has("hujia"):
            # HuJia is an ASK skill. The lord's activation and each Wei
            # player's decision to help are separate client dialogs.
            helpers = [q for q in self.others(p) if q.kingdom == "wei"]
            if helpers and self.invoke(p, "hujia", source=target):
                for q in helpers:
                    if q.alive and self.choose(q, "hujia_assist", (True,), True, source=p, target=p):
                        helped = self.respond(q, ("jink",), target=p, reason="assist", delegate=False, source=p)
                        if helped:
                            return helped
        opts = responses(self, p, names)
        if (delegate and "slash" in names and p.has("jijiang")
                and any(q.kingdom == "shu" for q in self.others(p))):
            # JiJiang is PASSIVE, not ASK. Its button belongs in the original
            # duel / Savage Assault response alongside the lord's own cards.
            summon = Action("slash", skill="jijiang")
            a = self.choose(p, reason, [*opts, summon], True, target=target, names=names, **context)
            if a != summon:
                return self.resolve_response(p, a, target, keep_on_table=keep_on_table)
            self.notify("invoked", p, skill="jijiang", target=target)
            helped = self.ask_jijiang(p, target, keep_on_table=keep_on_table)
            if helped:
                if p is self.current:
                    p.used["attacked"] += 1
                return helped
            opts = responses(self, p, names)
            if not opts:
                return None
        # Suppress a second delegation in the fallback prompt, but only for
        # this one response (WuShuang and RouLin can ask twice).
        blocked = ("hujia_blocked" if "jink" in names and p.has("hujia") else
                   "jijiang_blocked" if "slash" in names and p.has("jijiang") else None)
        if blocked:
            p.turn[blocked] = True
        try:
            a = self.choose(p, reason, opts, True, target=target, names=names, **context)
        finally:
            if blocked:
                p.turn.pop(blocked, None)
        return self.resolve_response(p, a, target, keep_on_table=keep_on_table)

    def resolve_response(self, p, a, target=None, *, keep_on_table=False):
        if a:
            self.notify("response_choice", p, action=a, target=target)
            if not self.pay(p, a, target):
                return None
            # A Slash supplied through Jijiang is still in use until the
            # lord's attack resolves (e.g. Jianxiong can claim these cards).
            if not keep_on_table:
                self.finish_cards(a.cards)
            self.emit("responded", p, action=a)
            if a.name in cards.SLASH and p is self.current:
                p.used["attacked"] += 1
        return a

    def pay(self, p, action, response_target=None):
        # WuShen is rendered by the client's UseCard handler. JinJiu's
        # UseCard branch only records the target and needs a separate spell.
        if (p.has("jiejiu") and action.name == "slash" and not action.skill
                and action.cards and action.cards[0].name == "analeptic"):
            targets = action.targets or ((response_target,) if response_target else ())
            self.notify("invoked", p, skill="jiejiu", cards=action.cards, targets=targets)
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
                    self.lose_hp(q, skill="guhuo", source=p)
                else:
                    self.draw(q, 1)
            if not success:
                self.finish_cards(action.cards)
                return False
        if action.skill == "jiushi":
            p.face_up = False
        return True

    def compare_cards(self, p, q, skill=None):
        a = self.choose(p, "pindian", p.hand, target=q, source=p, skill=skill, param=1)
        self.notify("pindian_chosen", p, card=a, skill=skill)
        b = self.choose(q, "pindian", q.hand, target=p, source=p, skill=skill)
        self.notify("pindian_chosen", q, card=b, skill=skill)
        self.move(p, a, self.table, move_skill=skill, move_source=p)
        self.move(q, b, self.table, move_skill=skill, move_source=p)
        self.notify("pindian_result", p, target=q, cards=(a, b), skill=skill)
        return a, b

    def pindian(self, p, q, skill=None):
        if not p.hand or not q.hand:
            return False
        a, b = self.compare_cards(p, q, skill)
        self.finish_cards((a, b))
        return a.rank > b.rank

    def ask_slash(self, p, reason, target=None, source=None):
        # Flash submits the card and all selected targets together. These are
        # card uses (with a damage card on the table), unlike a duel response.
        for retry in (False, True):
            if not p.alive or (target and not target.alive):
                return False
            options = legal_actions(self, p, requested=reason, target=target)
            if retry:
                # An unsuccessful delegation still lets the lord play a card.
                options = [a for a in options if a.skill != "jijiang"]
                if not options:
                    return False
            attack = self.choose(p, reason, options, True, names=("slash",), target=target, source=source)
            if not attack:
                return False
            if reason == "blade" and not retry:
                self.notify("invoked", p, skill="blade", target=target)
            played = self.play_action(p, attack, requested=True)
            if played or attack.skill != "jijiang":
                return played

    def play_action(self, p, a, *, requested=False):
        if a.name == "slash" and a.targets:
            a = equipment.fan(self, p, a, a.targets[0])
        recast = (self.hulao and a.name in cards.WEAPONS
                  and self.choose(p, "weapon_recast", (True,), True, card=a.cards[0]) is True)
        cost = None
        if a.name.startswith("@"):
            from .generals.common import choose_many
            skill = a.name[1:]
            pool = p.hand if skill in ("jieyin", "qingnang", "rende") else p.cards
            minimum = 2 if skill == "jieyin" else 1
            # The client sends the whole payment in UseSpell. Consume it once,
            # before nested loss triggers can open unrelated choice windows.
            if self.select_skill_cost:
                cost = self.select_skill_cost(p, skill, pool, minimum, a)
            if cost is None and a.cards:
                cost = a.cards
            if cost is None and skill in ("zhiheng", "jieyin", "qingnang", "lijian"):
                cost = choose_many(self, p, skill, pool, minimum, len(pool) if skill == "zhiheng" else minimum)
            if cost is not None:
                a = Action(a.name, tuple(cost), a.targets)
        self.notify("action", p, action=a, recast=recast)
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
                    # LiJianTargetSelector sends the first responder first.
                    defender, attacker = a.targets
                    duel = Action("duel", targets=(defender,), skill=skill)
                    self.emit("used", attacker, action=duel)
                    tricks.use(self, attacker, duel)
                else:
                    self.heal(a.targets[0], 1, p, skill=skill)
                    if skill == "jieyin":
                        self.heal(p, 1, p, skill=skill)
                self.notify("finished_card", p, action=a)
                return
            for module in PACKAGES:
                if hasattr(module, "activate") and module.activate(
                    self, p, skill, a.targets, cost
                ):
                    self.notify("finished_card", p, action=a)
                    return
            raise RuntimeError(skill)
        halberd = (a.name in cards.SLASH and p.wearing("halberd") and len(a.targets) > 1
                   and len(p.hand) == 1 and a.cards == tuple(p.hand))
        if not self.pay(p, a):
            return False
        try:
            if a.skill == "jijiang":
                target = a.targets[0]
                helped = self.ask_jijiang(p, target, keep_on_table=True)
                if not helped:
                    if not requested:
                        p.turn.setdefault("jijiang_failed", set()).add(target)
                        self.notify("jijiang_result", p, target=target, success=False)
                    return False
                a = Action(helped.name, helped.cards, a.targets, "jijiang")
                self.notify("jijiang_result", p, target=target, success=True)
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
            if halberd:
                self.notify("invoked", p, skill="halberd", targets=a.targets)
            if recast:
                self.draw(p, 1)
            elif a.name in cards.SLOTS:
                self.equip_card(p, a.cards[0])
            elif a.name in cards.BASIC:
                basic.use(self, p, a, requested=requested)
            else:
                tricks.use(self, p, a)
        finally:
            self.finish_cards(a.cards)
        self.emit("finished_card", p, action=a)
        return True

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

    def reform(self, p):
        # Recover one HP per missed turn, or draw one card at full HP.
        # On the next turn the seat rejoins before its normal start phase.
        remaining = REST_ROUNDS - p.hp - len(p.hand)
        if remaining > 0:
            if p.lost:
                p.hp += 1
            else:
                self.draw(p, 1)
            self.notify("rest", p, remaining=remaining - 1)
        else:
            p.alive = p.face_up = True
            p.chained = False
            self.notify("rest", p, remaining=0)

    def step(self):
        if self.state != "playing":
            raise ValueError("Game is not playing")
        bonus = bool(self.extra)
        p = self.extra.popleft() if bonus else self.players[self.index]
        self.current = p
        self.turns += 1
        try:
            if self.hulao and not p.alive and p is not self.lord:
                self.reform(p)
            if p.alive:
                if p.face_up:
                    self.take_turn(p)
                else:
                    p.face_up = True
        except Transfiguration:
            self.finish_cards(tuple(self.table))
            # Clear the interrupted seat's UI without firing end-of-turn skills.
            self.notify("turn_end", p)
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
            if phase == "discard":
                # Include phase-start effects such as YongSi, plus discards
                # by other seats during nested loss triggers.
                self.phase_discards = {}
                try:
                    if self.emit("phase", p, phase=phase).get("cancel") or not p.alive:
                        continue
                    self.phase_discard(p, max(0, len(p.hand) - self.hand_limit(p)))
                    discarded = self.phase_discards
                finally:
                    self.phase_discards = None
                if p.alive:
                    self.emit("discarded", p, cards=[c for c, owner in discarded.items() if owner is p],
                              all_cards=list(discarded))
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
        self.emit("turn_end", p)

    def run(self):
        if self.state == "lobby":
            self.start()
        while self.state == "playing":
            self.step()
        return self.result
