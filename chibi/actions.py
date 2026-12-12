from itertools import combinations
from .cards import BASIC, DELAYED, GLOBAL, SLASH, SLOTS, category
from .generals import PACKAGES
from .model import Action


def forms(g, p):
    for c in p.cards:
        hand = c in p.hand
        red, suit = p.red(c), p.suit(c)
        if hand and p.has("guhuo"):
            for name in sorted(
                BASIC
                | GLOBAL
                | {
                    "iron_chain",
                    "duel",
                    "collateral",
                    "dismantlement",
                    "fire_attack",
                    "nullification",
                    "ex_nihilo",
                    "snatch",
                }
            ):
                yield Action(name, (c,), skill="guhuo")
        if hand:
            forced = (p.has("wushen") and suit == "heart") or (
                p.has("jiejiu") and c.name == "analeptic"
            )
            yield Action("slash" if forced else c.name, (c,))
        conversions = (
            ("wusheng", red, "slash"),
            ("longdan", hand and c.name == "jink", "slash"),
            ("longdan", hand and c.name in SLASH, "jink"),
            ("qingguo", hand and not red, "jink"),
            ("qixi", not red, "dismantlement"),
            ("guose", suit == "diamond", "indulgence"),
            ("jijiu", red and g.current is not p, "peach"),
            ("huoji", hand and red, "fire_attack"),
            ("kanpo", hand and not red, "nullification"),
            ("lianhuan", hand and suit == "club", "iron_chain"),
            ("jiuchi", hand and suit == "spade", "analeptic"),
            ("duanliang", not red and category(c.name) != "trick", "supply_shortage"),
            (
                "shuangxiong",
                hand and "shuangxiong" in p.turn and red != p.turn["shuangxiong"],
                "duel",
            ),
        )
        for skill, valid, name in conversions:
            if valid and p.has(skill):
                yield Action(name, (c,), skill=skill)
    if p.has("jixi"):
        for c in p.piles["fields"]:
            yield Action("snatch", (c,), skill="jixi")
    if p.has("jiushi") and p.face_up:
        yield Action("analeptic", skill="jiushi")
    if p.wearing("spear") or p.has("luanji"):
        for a, b in combinations(p.hand, 2):
            if p.wearing("spear"):
                yield Action("slash", (a, b), skill="spear")
            if p.has("luanji") and p.suit(a) == p.suit(b):
                yield Action("archery_attack", (a, b), skill="luanji")
    if p.has("longhun"):
        for suit, name in (
            ("heart", "peach"),
            ("diamond", "fire_slash"),
            ("club", "jink"),
            ("spade", "nullification"),
        ):
            for cost in combinations(
                [c for c in p.cards if p.suit(c) == suit], max(1, p.hp)
            ):
                yield Action(name, cost, skill="longhun")


def permitted(p, a):
    return all(category(c.name) not in p.turn.get("jilei", ()) for c in a.cards)


def responses(g, p, names):
    return [
        a
        for a in forms(g, p)
        if permitted(p, a)
        and (a.name in names or (a.name in SLASH and "slash" in names))
    ]


def targetable(p, q, a):
    n = a.name
    if q.has("kongcheng") and not q.hand and (n in SLASH or n == "duel"):
        return False
    if q.has("qianxun") and n in ("snatch", "indulgence"):
        return False
    return not (
        q.has("weimu")
        and category(n) == "trick"
        and a.cards
        and all(not p.red(c) for c in a.cards)
    )


def legal_actions(g, p):
    others = g.others(p)
    from itertools import chain

    help_slash = (
        (Action("slash", skill="jijiang"),)
        if p.has("jijiang")
        and not p.turn.get("jijiang_failed")
        and any(q.kingdom == "shu" for q in others)
        else ()
    )
    for a in chain(forms(g, p), help_slash):
        if not permitted(p, a):
            continue
        n = a.name

        def with_targets(group):
            return Action(n, a.cards, tuple(group), a.skill)

        if n in ("jink", "nullification"):
            continue
        if n in SLOTS or n in GLOBAL or n == "ex_nihilo":
            yield a
        elif n == "peach" and p.lost or n == "analeptic" and not p.used["analeptic"]:
            yield a
        elif n == "lightning" and n not in p.delayed and targetable(p, p, a):
            yield with_targets([p])
        elif n in SLASH:
            if p.turn.get("no_slash"):
                continue
            unlimited = (
                p.has("paoxiao")
                or p.wearing("crossbow")
                and p.equip["weapon"] not in a.cards
            )
            reach = g.reach(p) if p.equip.get("weapon") not in a.cards else 1
            num = 1 + int(p.turn.get("tianyi", False))
            maximum = num
            if (
                p.has("shenji")
                and "weapon" not in p.equip
                or p.wearing("halberd")
                and set(p.hand) == set(a.cards)
            ):
                maximum += 2
            legal = []
            for q in others:
                special = p.turn.get("xianzhen") is q
                if not targetable(p, q, a) or not (
                    unlimited or special or p.used["slash"] < num
                ):
                    continue
                if (
                    special
                    or p.turn.get("tianyi")
                    or (p.has("wushen") and a.cards and p.suit(a.cards[0]) == "heart")
                    or g.distance(p, q) + int(p.equip.get("offense") in a.cards)
                    <= reach
                ):
                    legal.append(q)
            for size in range(1, min(maximum, len(legal)) + 1):
                for group in combinations(legal, size):
                    yield with_targets(group)
        elif n == "iron_chain":
            if a.skill != "guhuo":
                yield a
            valid = [q for q in g.order() if targetable(p, q, a)]
            for size in (1, 2):
                for group in combinations(valid, size):
                    yield with_targets(group)
        elif n == "collateral":
            for q in others:
                if "weapon" in q.equip and targetable(p, q, a):
                    for t in g.others(q):
                        if targetable(q, t, Action("slash")) and g.distance(
                            q, t
                        ) <= g.reach(q):
                            yield with_targets([q, t])
        elif n in (
            "duel",
            "dismantlement",
            "snatch",
            "fire_attack",
            "indulgence",
            "supply_shortage",
        ):
            for q in g.order() if n == "fire_attack" else others:
                if (
                    not targetable(p, q, a)
                    or n == "fire_attack"
                    and q is p
                    and len(p.hand) < 2
                ):
                    continue
                if (
                    n in ("dismantlement", "snatch")
                    and not q.area
                    or n == "fire_attack"
                    and not q.hand
                ):
                    continue
                if n in DELAYED and n in q.delayed:
                    continue
                if (
                    n in ("snatch", "supply_shortage")
                    and not p.has("qicai")
                    and g.distance(p, q)
                    > 1 + int(n == "supply_shortage" and p.has("duanliang"))
                ):
                    continue
                yield with_targets([q])
    for module in PACKAGES:
        if hasattr(module, "actions"):
            yield from module.actions(g, p)
