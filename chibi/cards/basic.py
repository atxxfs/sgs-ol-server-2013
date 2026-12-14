from itertools import combinations

from . import BASIC, SLASH
from ..model import Action


from .equipment import ignores_armor


def use(g, p, a):
    if a.name == "peach":
        g.heal(p, 1, p)
    elif a.name == "analeptic":
        p.used["analeptic"] += 1
        p.turn["drank"] = True
    elif a.name in SLASH:
        p.used["slash"] += 1
        if p.used["slash"] >= 2 and p.phase == "play":
            if p.has("paoxiao"):
                g.notify("invoked", p, skill="paoxiao")
            if p.wearing("crossbow"):
                g.notify("invoked", p, skill="crossbow")
        p.used["attacked"] += 1
        bonus = int(p.turn.pop("drank", False)) + int(bool(p.turn.get("luoyi")))
        for q in a.targets:
            if q.alive:
                slash(g, p, q, a, bonus)


def slash(g, p, q, a, bonus=0):
    from ..actions import targetable

    if not q.alive or not targetable(p, q, a):
        return
    g.notify("slash_target", p, action=a)
    if q.has("liuli") and q.cards:
        redirects = [
            (cost, t)
            for cost in q.cards for t in g.others(q)
            if t is not p and targetable(p, t, a)
            and g.distance(q, t, without=cost) <= g.reach(q, without=cost)
        ]
        choice = g.choose(q, "liuli", redirects, True, source=p)
        if choice:
            cost, t = choice
            g.notify("invoked", q, skill="liuli", cards=(cost,), target=t)
            g.move(q, cost, g.discard, reason="discard")
            q = t
    if g.emit("targeted", q, source=p, action=a).get("cancel") or q.turn.get("zhichi"):
        return
    if q.has("xiangle"):
        c = g.choose(p, "xiangle", [c for c in p.hand if c.name in BASIC], True)
        if not c:
            return
        g.move(p, c, g.discard, reason="discard")
    nature = {"fire_slash": "fire", "thunder_slash": "thunder"}.get(a.name, "normal")
    ignored = ignores_armor(p, q)
    black = bool(a.cards) and all(not p.red(c) for c in a.cards)
    if not ignored and (
        q.wearing("renwang_shield")
        and black
        or q.wearing("vine")
        and nature == "normal"
    ):
        return
    if q.has("yizhong") and "armor" not in q.equip and black:
        return
    if (
        p.wearing("double_sword")
        and p.female != q.female
        and g.invoke(p, "double_sword", target=q)
    ):
        c = g.choose(q, "double_sword_discard", q.hand, True, target=p)
        if c:
            g.move(q, c, g.discard, reason="discard")
        else:
            g.draw(p, 1)
    locked = (
        p.has("liegong")
        and p.phase == "play"
        and (len(q.hand) >= p.hp or len(q.hand) <= g.reach(p))
        and g.invoke(p, "liegong")
    )
    if p.has("tieji") and g.invoke(p, "tieji"):
        locked |= p.red(g.judge(p, "tieji", p.red))
    count = (
        2
        if p.has("wushuang")
        or p.has("roulin")
        and q.female
        or q.has("roulin")
        and p.female
        else 1
    )
    if not locked and all(
        g.respond(q, ("jink",), target=p, armor=not ignored) for _ in range(count)
    ):
        if p.has("mengjin") and q.cards and g.invoke(p, "mengjin"):
            g.take_from(p, q, g.discard)
        cost = None
        if p.wearing("axe"):
            cost = g.choose(p, "axe", combinations((c for c in p.cards if c != p.equip["weapon"]), 2),
                            True, target=q)
        if cost:
            g.notify("invoked", p, skill="axe", cards=cost)
            g.discard_batch(p, cost)
        else:
            if p.wearing("blade") and q.alive:
                nxt = g.respond(p, ("slash",), target=q, reason="blade")
                if nxt:
                    slash(g, p, q, nxt)
            return
    if not q.alive:
        return
    if p.wearing("ice_sword") and q.cards and g.invoke(p, "ice_sword", target=q):
        for _ in range(2):
            g.take_from(p, q, g.discard, skill="ice_sword")
        return
    horses = [c for k, c in q.equip.items() if k in ("offense", "defense")]
    if p.wearing("kylin_bow") and horses and g.invoke(p, "kylin_bow", target=q):
        c = g.choose(p, "kylin_horse", horses, target=q)
        if c:
            g.move(q, c, g.discard, reason="discard")
    g.damage(p, q, 1 + bonus + int(p.wearing("guding_blade") and not q.hand), nature, a)
