from . import DELAYED, GLOBAL
from ..model import Action
from .equipment import ignores_armor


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
    from ..actions import target_blocker

    n = a.name
    if n == "iron_chain" and not a.targets:
        g.draw(p, 1)
        return
    if n in DELAYED:
        q = a.targets[0]
        blocker = target_blocker(p, q, a)
        if blocker:
            g.notify("invoked", q, skill=blocker)
            return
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
    damage_source = p
    if n == "savage_assault":
        # The damage source is chosen for the whole card, even if Meng Huo
        # sits after the first victim. The card user still opens the responses.
        damage_source = next((t for t in g.order(p) if t.has("huoshou")), p)
        if damage_source is not p:
            g.notify("invoked", damage_source, skill="huoshou")
    wuyan_announced = False
    try:
        for q in targets:
            if not q.alive:
                continue
            blocker = target_blocker(p, q, a)
            if blocker:
                g.notify("invoked", q, skill=blocker)
                continue
            if n == "savage_assault" and (q.has("huoshou") or q.has("juxiang")):
                if q is not damage_source:
                    g.notify("invoked", q, skill="huoshou" if q.has("huoshou") else "juxiang")
                continue
            if q is not p and (q.has("wuyan") or p.has("wuyan")):
                if not wuyan_announced:
                    g.notify("invoked", p if p.has("wuyan") else q, skill="wuyan")
                    wuyan_announced = p.has("wuyan")
                continue
            if q.turn.get("zhichi"):
                g.notify("invoked", q, skill="zhichi")
                continue
            if (n in ("savage_assault", "archery_attack") and q.wearing("vine")
                    and not ignores_armor(g, p, q)):
                g.notify("invoked", q, skill="vine")
                continue
            if n == "god_salvation" and not q.lost:
                continue
            if g.emit("targeted", q, source=p, action=a, count=len(targets)).get(
                "cancel"
            ) or (a.skill != "lijian" and cancelled(g, p, q, a)):
                continue
            if n == "amazing_grace":
                c = g.choose(q, n, revealed)
                revealed.remove(c)
                q.hand.append(c)
            elif n == "god_salvation":
                g.heal(q, 1, p, skill=n)
            elif n == "ex_nihilo":
                g.draw(q, 2)
            elif n == "iron_chain":
                q.chained = not q.chained
            elif n in ("savage_assault", "archery_attack"):
                if not g.respond(
                    q, ("slash" if n == "savage_assault" else "jink",), target=p,
                    armor=not ignores_armor(g, p, q),
                ):
                    g.damage(damage_source, q, action=a)
            elif n == "duel":
                duel(g, p, q, a)
            elif n in ("snatch", "dismantlement"):
                g.take_from(p, q, p.hand if n == "snatch" else g.discard, delayed=True)
            elif n == "collateral":
                t = a.targets[1]
                if not g.ask_slash(q, "collateral", t, source=p) and "weapon" in q.equip:
                    g.move(q, q.equip["weapon"], p.hand, reason="transfer", move_skill=n, move_source=p)
            elif n == "fire_attack" and q.hand:
                shown = g.choose(q, "show", q.hand, target=q, source=p)
                g.notify("shown", q, card=shown, skill=n)
                if shown.suit == "spade" and q.has("hongyan"):
                    g.notify("invoked", q, skill="hongyan")
                c = g.choose(
                    p,
                    "fire_attack_cost",
                    [c for c in p.hand if p.suit(c) == q.suit(shown)],
                    True,
                    target=q, source=q,
                )
                if c:
                    if c.suit == "spade" and p.has("hongyan"):
                        g.notify("invoked", p, skill="hongyan")
                    g.move(p, c, g.discard, reason="discard", move_skill=n, move_source=p)
                    g.damage(p, q, 1, "fire", a)
    finally:
        g.discard.extend(revealed)


def duel(g, p, q, a):
    attacker, defender = p, q
    announced = set()
    while attacker.alive and defender.alive:
        if attacker.has("wushuang") and attacker not in announced:
            g.notify("invoked", attacker, skill="wushuang", target=defender)
            announced.add(attacker)
        if not all(
            # TableGameArea swaps the two seat fields for a duel response.
            g.respond(defender, ("slash",), target=attacker, source=defender)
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
