from itertools import combinations

from . import BASIC, SLASH
from .equipment import ignores_armor


def use(g, p, a, *, requested=False):
    if a.name == "peach":
        g.heal(p, 1, p, skill=a.name)
    elif a.name == "analeptic":
        p.used["analeptic"] += 1
        p.turn["drank"] = True
    elif a.name in SLASH:
        if not requested:
            p.used["slash"] += 1
        if not requested and p.used["slash"] >= 2 and p.phase == "play":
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
    from ..actions import target_blocker, targetable

    if not q.alive:
        return
    blocker = target_blocker(p, q, a)
    if blocker:
        g.notify("invoked", q, skill=blocker)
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
    if g.emit("targeted", q, source=p, action=a).get("cancel"):
        return
    # The double sword triggers when designating the target, even if the
    # slash is subsequently stopped by the target's armor.
    if (
        p.wearing("double_sword")
        and p.female != q.female
        and g.invoke(p, "double_sword", target=q)
    ):
        c = g.choose(q, "double_sword_discard", q.hand, True, source=p, target=p)
        if c:
            g.move(q, c, g.discard, reason="discard", move_skill="double_sword", move_source=p)
        else:
            g.draw(p, 1)
    if p.wearing("qinggang_sword") and ("armor" in q.equip or q.has("bazhen")):
        g.notify("invoked", p, skill="qinggang_sword", target=q)
    if q.turn.get("zhichi"):
        g.notify("invoked", q, skill="zhichi")
        return
    if q.has("xiangle"):
        g.notify("invoked", q, skill="xiangle", target=p)
        basic = [c for c in p.hand if c.name in BASIC or p.has("wushen") and p.suit(c) == "heart"]
        c = g.choose(p, "xiangle", basic, True, source=q, target=q)
        if not c:
            return
        g.move(p, c, g.discard, reason="discard", move_skill="xiangle", move_source=q)
    nature = {"fire_slash": "fire", "thunder_slash": "thunder"}.get(a.name, "normal")
    ignored = ignores_armor(g, p, q, slash=True)
    black = bool(a.cards) and all(not p.red(c) for c in a.cards)
    if not ignored and q.wearing("renwang_shield") and black:
        g.notify("invoked", q, skill="renwang_shield")
        return
    if not ignored and q.wearing("vine") and nature == "normal":
        g.notify("invoked", q, skill="vine")
        return
    if q.has("yizhong") and "armor" not in q.equip and black:
        g.notify("invoked", q, skill="yizhong")
        return
    locked = (
        p.has("liegong")
        and p.phase == "play"
        and (len(q.hand) >= p.hp or len(q.hand) <= g.reach(p))
        and g.invoke(p, "liegong")
    )
    if p.has("tieji") and g.invoke(p, "tieji"):
        locked |= p.red(g.judge(p, "tieji", p.red))
    count = 1
    if not locked:
        if p.has("wushuang"):
            g.notify("invoked", p, skill="wushuang", target=q)
            count = 2
        elif p.has("roulin") and q.female:
            g.notify("invoked", p, skill="roulin", target=q)
            count = 2
        elif q.has("roulin") and p.female:
            g.notify("invoked", q, skill="roulin", target=p)
            count = 2
    if not locked and all(
        g.respond(q, ("jink",), target=p, armor=not ignored) for _ in range(count)
    ):
        if p.has("mengjin") and q.cards and g.invoke(p, "mengjin"):
            g.take_from(p, q, g.discard, skill="mengjin")
        cost = None
        if p.wearing("axe"):
            cost = g.choose(p, "axe", combinations((c for c in p.cards if c != p.equip["weapon"]), 2),
                            True, target=q)
        if cost:
            g.notify("invoked", p, skill="axe", cards=cost)
            g.discard_batch(p, cost, move_skill="axe")
        else:
            if p.wearing("blade"):
                g.ask_slash(p, "blade", q, source=p)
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
            g.move(q, c, g.discard, reason="discard", move_skill="kylin_bow", move_source=p)
    if p.wearing("guding_blade") and not q.hand:
        g.notify("invoked", p, skill="guding_blade", target=q)
        bonus += 1
    g.damage(p, q, 1 + bonus, nature, a)
