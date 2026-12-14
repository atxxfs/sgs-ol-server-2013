from . import DELAYED, GLOBAL
from ..model import Action
from .basic import slash


def cancelled(g, p, q, a):
    positive = True
    source = p or q
    cause = a.name
    while True:
        reason = ("nullification_good" if
                  (a.name in ("ex_nihilo", "amazing_grace", "god_salvation")) == positive
                  else "nullification_bad")
        if g.nullification_window:
            winner = g.nullification_window(source, q, cause, reason)
            if not winner:
                return not positive
            source, cause = winner, "nullification"
            positive = not positive
            continue
        for who in g.order():
            if g.respond(
                who,
                ("nullification",),
                target=q,
                reason=reason,
            ):
                positive = not positive
                break
        else:
            return not positive


def use(g, p, a):
    from ..actions import targetable

    n = a.name
    if n == "iron_chain" and not a.targets:
        g.draw(p, 1)
        return
    if n in DELAYED:
        q = a.targets[0]
        c = a.cards[0]
        g.table.remove(c)
        q.delayed[n] = c
        g.notify("placed_delayed", p, action=a)
        return
    targets = (
        g.order(p)
        if n in ("amazing_grace", "god_salvation")
        else g.others(p)
        if n in GLOBAL
        else a.targets if n == "iron_chain"
        else a.targets[:1] or (p,)
    )
    revealed = g.take_many(len(targets)) if n == "amazing_grace" else []
    if revealed:
        g.notify("show_cards", p, cards=revealed, skill=n)
    try:
        for q in targets:
            if not q.alive or not targetable(p, q, a):
                continue
            if q is not p and (q.has("wuyan") or p.has("wuyan")):
                g.notify("invoked", p if p.has("wuyan") else q, skill="wuyan")
                continue
            if q.turn.get("zhichi"):
                continue
            if n in ("savage_assault", "archery_attack") and q.wearing("vine"):
                continue
            if n == "savage_assault" and (q.has("huoshou") or q.has("juxiang")):
                continue
            if n == "god_salvation" and not q.lost:
                continue
            if g.emit("targeted", q, source=p, action=a, count=len(targets)).get(
                "cancel"
            ) or cancelled(g, p, q, a):
                continue
            if n == "amazing_grace":
                c = g.choose(q, n, revealed)
                revealed.remove(c)
                q.hand.append(c)
            elif n == "god_salvation":
                g.heal(q, 1, p)
            elif n == "ex_nihilo":
                g.draw(q, 2)
            elif n == "iron_chain":
                q.chained = not q.chained
            elif n in ("savage_assault", "archery_attack"):
                source = (
                    next((t for t in g.living if t.has("huoshou")), p)
                    if n == "savage_assault"
                    else p
                )
                if not g.respond(
                    q, ("slash" if n == "savage_assault" else "jink",), target=source
                ):
                    g.damage(source, q, action=a)
            elif n == "duel":
                duel(g, p, q, a)
            elif n in ("snatch", "dismantlement"):
                g.take_from(p, q, p.hand if n == "snatch" else g.discard, delayed=True)
            elif n == "collateral":
                t = a.targets[1]
                hit = (
                    g.respond(q, ("slash",), target=t, reason="collateral")
                    if t.alive
                    else None
                )
                if hit:
                    slash(g, q, t, hit)
                elif "weapon" in q.equip:
                    g.move(q, q.equip["weapon"], p.hand)
            elif n == "fire_attack" and q.hand:
                shown = g.choose(q, "show", q.hand, target=q)
                g.notify("shown", q, card=shown, skill=n)
                c = g.choose(
                    p,
                    "fire_attack_cost",
                    [c for c in p.hand if p.suit(c) == q.suit(shown)],
                    True,
                )
                if c:
                    g.move(p, c, g.discard, reason="discard")
                    g.damage(p, q, 1, "fire", a)
    finally:
        g.discard.extend(revealed)


def duel(g, p, q, a):
    attacker, defender = p, q
    while attacker.alive and defender.alive:
        if attacker is not p and attacker.has("wushuang"):
            g.notify("invoked", attacker, skill="wushuang", target=defender)
        if not all(
            g.respond(defender, ("slash",), target=attacker)
            for _ in range(1 + attacker.has("wushuang"))
        ):
            g.damage(
                attacker, defender, 1 + int(bool(attacker.turn.get("luoyi"))), action=a
            )
            break
        attacker, defender = defender, attacker


def judgments(g, p):
    for n in reversed(list(p.delayed)):
        if not p.alive or n not in p.delayed:
            continue
        c = p.delayed.pop(n)
        g.table.append(c)
        try:
            a = Action(n, (c,), (p,))
            g.notify("delayed_trick", p, action=a)
            if n == "lightning":
                hit = lambda x: p.suit(x) == "spade" and 2 <= x.rank <= 9
                if not cancelled(g, None, p, a) and hit(
                    g.judge(p, n, lambda x: not hit(x), harmful=True)
                ):
                    g.damage(None, p, 3, "thunder", a)
                else:
                    from ..actions import targetable

                    for q in g.others(p):
                        if n not in q.delayed and targetable(p, q, a):
                            g.table.remove(c)
                            q.delayed[n] = c
                            break
            elif not cancelled(g, None, p, a):
                good = lambda x: p.suit(x) == ("heart" if n == "indulgence" else "club")
                if not good(g.judge(p, n, good, harmful=True)):
                    p.turn.setdefault("skip", set()).add(
                        "play" if n == "indulgence" else "draw"
                    )
        finally:
            g.finish_cards((c,))
