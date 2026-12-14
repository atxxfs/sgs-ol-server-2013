from .ai_values import KEEP, PRIORITY, VALUE
from .cards import BASIC, SLASH, SLOTS
from .model import Action, Card, Player


def defense(p):
    return min(p.hp * 2 + len(p.hand), p.hp * 3) + 2 * ("armor" in p.equip)


def keep(c):
    return KEEP.get(c.name, 2.2 if c.name in SLOTS else 2.8)


def observe(g, p, targets, hostility):
    for q in targets:
        if q is p:
            continue
        stance = 1 if q is g.lord else max(-1, min(1, g.intent.get(q, 0) / 3))
        g.intent[p] = max(-12, min(12, g.intent.get(p, 0) - hostility * stance))


class SmartAI:
    def enemy(self, g, p, q):
        if q is p:
            return -5
        if g.hulao:
            return 5 if (q is g.lord) != (p is g.lord) else -5
        others = g.others(p)
        rebels = [t for t in others if t.role == "rebel"]
        loyalists = [t for t in others if t.role == "loyalist"]
        renegades = [t for t in others if t.role == "renegade"]
        supporters = [t for t in others if t.role != "rebel"]
        royalty = g.intent.get(q, 0)
        if p.role == "renegade":
            if len(others) == 1:
                return 5
            if not rebels:
                return (3.1 if q.hp > 2 else -1) if q is g.lord else 5
            if len(rebels) > len(supporters):
                return 5 if q.role == "rebel" else -1
            if len(rebels) < len(supporters):
                if q is g.lord:
                    return 3.1 if q.hp > 2 else -1
                return -1 if q.role == "rebel" else 5
            loyal_hp = sum(t.hp for t in supporters)
            rebel_hp = sum(t.hp for t in rebels)
            if loyal_hp <= rebel_hp:
                return 5 if q.role == "rebel" else -1
            if q.role == "rebel":
                return 3.1
            if q is g.lord:
                return 5 if len(supporters) == 1 else 4 if q.hp >= 3 else -1
            return 5
        if p.role == "rebel":
            if q is g.lord:
                return 5
            if not rebels and q.role == "renegade":
                return -1 if len(others) > 2 or p.hp + q.hp <= g.lord.hp else 3.1
            if rebels and not loyalists:
                return 3.1 if q.role == "renegade" else -2
            return 5 if royalty > 0 else -1 if royalty < 0 else 0.3
        if q is g.lord:
            return -2
        if not rebels:
            return 5 if q.role == "renegade" else -2
        if p.role == "lord":
            if len(others) == 1:
                return 5
            if not loyalists:
                return 5 if q.role == "rebel" else 3.1 if len(others) == 2 else -1
            if renegades and len(rebels) + 1 == len(loyalists):
                return 5 if q.role == "rebel" else 4 if q.role == "renegade" else -2
        elif len(supporters) <= len(rebels):
            return 5 if q.role == "rebel" else -1
        return -2 if royalty > 0 else 5 if royalty < 0 else 0.6

    def score(self, g, p, a):
        n = a.name.lstrip("@")
        ts = a.targets
        q = ts[0] if ts else p
        enemy = self.enemy(g, p, q)
        score = PRIORITY.get(n, 2.0)
        if n in SLOTS:
            return score + 2 if SLOTS[n] not in p.equip else -1
        if n == "peach":
            return 8
        if n == "ex_nihilo":
            return 8.5
        if n == "analeptic":
            return (
                6
                if any(c.name in SLASH for c in p.hand) and not p.used["slash"]
                else -1
            )
        if n in ("amazing_grace", "lightning"):
            return 0.4
        if n == "god_salvation":
            return sum(-self.enemy(g, p, t) for t in g.living if t.lost)
        if n in ("savage_assault", "archery_attack"):
            return sum(
                self.enemy(g, p, t)
                for t in g.others(p)
                if not (
                    t.wearing("vine")
                    or t.has("wuyan")
                    or (
                        n == "savage_assault" and (t.has("huoshou") or t.has("juxiang"))
                    )
                )
            )
        if n == "iron_chain":
            return (
                0.9
                if not ts
                else sum((1 if not t.chained else -1) * self.enemy(g, p, t) for t in ts)
            )
        if n in ("kurou", "qiangxi", "greatyeyan", "mediumyeyan") and p.hp <= (
            3 if "yeyan" in n else 1
        ):
            return -5
        if n == "kurou":
            return 1 if p.hp > 2 else -1
        if n in ("ganlu", "dimeng"):
            a, b = ts
            diff = (
                (len(a.equip) - len(b.equip))
                if n == "ganlu"
                else (len(a.hand) - len(b.hand))
            )
            return diff * (self.enemy(g, p, a) - self.enemy(g, p, b)) - (
                abs(diff) if n == "dimeng" else 0
            )
        if n in (
            "rende",
            "huangtian",
            "jieyin",
            "qingnang",
            "mingce",
            "jujian",
            "zhijian",
        ):
            return (
                score - enemy if enemy < 0 and (n != "rende" or len(p.hand) > 2) else -1
            )
        if n in SLASH:
            gain = 0
            for t in ts:
                black = a.cards and all(not p.red(c) for c in a.cards)
                if (
                    t.wearing("vine")
                    and n == "slash"
                    and not p.wearing("fan")
                    or t.wearing("renwang_shield")
                    and black
                ) and not p.wearing("qinggang_sword"):
                    continue
                if (
                    t.has("yizhong")
                    and "armor" not in t.equip
                    and black
                    or t.turn.get("zhichi")
                ):
                    continue
                gain += self.enemy(g, p, t) * (1 + 1 / max(1, defense(t)))
            return score + gain if gain > 0 else -1
        if ts:
            if q.has("wuyan") and n in (
                "duel",
                "fire_attack",
                "snatch",
                "dismantlement",
            ):
                return -1
            return score + enemy + 1 / max(1, defense(q)) if enemy > 0 else -1
        return score

    def __call__(self, g, p, prompt, opts, optional, ctx):
        if not opts:
            return None
        if prompt in ("tuxi", "qiaobian_take"):
            enemies = [group for group in opts if all(self.enemy(g, p, q) > 0 for q in group)]
            return max(enemies, key=lambda group: sum(self.enemy(g, p, q) for q in group), default=None)
        if prompt == "fangquan_turn":
            return min(opts, key=lambda choice: (self.enemy(g, p, choice[1]), keep(choice[0])))
        if prompt in ("axe", "ganglie_discard"):
            return min(opts, key=lambda pair: sum(map(keep, pair)))
        if prompt == "buqu_remove":
            return max(opts, key=lambda group: len({c.rank for c in p.piles["buqu"] if c not in group}))
        first = opts[0]
        target = ctx.get("target")
        enemy = self.enemy(g, p, target) if target else 0
        if prompt == "general":
            return g.rng.choice(opts)
        if prompt == "play":

            def quality(a):
                penalty = sum(keep(c) * 0.04 for c in a.cards)
                if a.skill == "guhuo" and a.name != a.cards[0].name:
                    penalty += 4
                return self.score(g, p, a) - penalty

            best = max(opts, key=quality)
            return best if quality(best) > 0 else None
        if prompt == "gongxin":
            return max((c for c in opts if c is not None), key=keep, default=None)
        if prompt == "liuli":
            return max(opts, key=lambda pair: (self.enemy(g, p, pair[1]), -keep(pair[0])))
        if prompt in ("tianxiang", "shensu"):
            return max(opts, key=lambda choice: (self.enemy(g, p, choice[-1]), -sum(map(keep, choice[:-1]))))
        if prompt == "yiji_cards":
            if any(self.enemy(g, p, q) < 0 for q in g.others(p)):
                return min(opts, key=lambda group: sum(map(keep, group)))
            return None
        if isinstance(first, Action):
            if (
                prompt == "assist" and self.enemy(g, p, ctx.get("source") or target) > 0
                or prompt == "nullification_bad" and enemy > 0
                or prompt == "nullification_good"
                and enemy <= 0
            ):
                return None
            if (
                prompt == "response"
                and target
                and target.hp <= 0
                and enemy > 0
                and all(a.name in ("peach", "analeptic") for a in opts)
            ):
                return None
            return min(
                opts,
                key=lambda a: (
                    sum(keep(c) for c in a.cards)
                    + (5 if a.skill == "guhuo" and a.cards[0].name != a.name else 0)
                ),
            )
        if isinstance(first, Player):
            helpful = ctx.get("friendly", False) or prompt in (
                "yiji_give",
                "jieming",
                "dawu",
            )
            if prompt == "leiji":
                opts = tuple(
                    q
                    for q in opts
                    if not q.has("hongyan") and not q.wearing("silver_lion")
                )
                if not opts:
                    return None
            score = lambda t: self.enemy(g, p, t) * (-1 if helpful else 1)
            t = max(opts, key=score)
            return t if not optional or score(t) > 0 else None
        if prompt in ("guicai", "guidao"):
            good = ctx["good"]
            desired = self.enemy(g, p, ctx["judge"]) < 0
            better = [c for c in opts if bool(good(c)) == desired]
            return (
                min(better, key=keep)
                if bool(good(ctx["old"])) != desired and better
                else None
            )
        if isinstance(first, Card):
            if prompt == "pindian":
                return max(opts, key=lambda c: c.rank)
            if prompt.startswith("qiaobian_") and prompt != "qiaobian_draw":
                return None
            if prompt in (
                "amazing_grace",
                "shelie_take",
                "deck_top",
                "qixing_take",
                "xinzhan_hearts",
            ):
                return max(opts, key=keep)
            if (
                optional
                and prompt
                in (
                    "rende",
                    "qixing_take",
                    "zhiheng",
                    "jujian",
                )
                and min(map(keep, opts)) >= 3
            ):
                return None
            return min(opts, key=keep)
        if first is True:
            if prompt == "question":
                return (
                    True if enemy > 0 and p.hp > 1 and g.rng.random() < 0.35 else None
                )
            if prompt == "fangquan":
                return (
                    True
                    if len(p.hand) <= g.hand_limit(p)
                    and any(self.enemy(g, p, q) < 0 for q in g.others(p))
                    else None
                )
            if prompt == "luoyi":
                return (
                    True
                    if any(c.name == "duel" or c.name in SLASH for c in p.hand)
                    and any(
                        self.enemy(g, p, q) > 0 and g.distance(p, q) <= g.reach(p)
                        for q in g.others(p)
                    )
                    else None
                )
            if prompt == "ice_sword":
                return (
                    True
                    if enemy > 0
                    and target.hp > 1
                    and (len(target.hand) > 1 or "armor" in target.equip)
                    else None
                )
            if prompt == "qiaobian":
                return None
            if prompt == "weapon_recast":
                return True if "weapon" in p.equip else None
            if prompt in ("buyi", "songwei", "baonue"):
                return True if enemy <= 0 else None
            return True
        return first
