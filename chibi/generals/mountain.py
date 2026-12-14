"""General definitions from mountainpackage.cpp."""

GENERALS = [
    ("zhanghe", "wei", 4, False, False, False, "qiaobian"),
    ("dengai", "wei", 4, False, False, False, "tuntian zaoxian"),
    ("liushan", "shu", 3, False, False, True, "xiangle fangquan ruoyu"),
    ("jiangwei", "shu", 4, False, False, False, "tiaoxin zhiji"),
    ("sunce", "wu", 4, False, False, True, "jiang hunzi suncezhiba"),
    ("erzhang", "wu", 3, False, False, False, "zhijian guzheng"),
    ("caiwenji", "qun", 3, True, False, False, "beige duanchang"),
    ("zuoci", "qun", 3, False, False, False, "huashen xinsheng"),
]

from itertools import permutations
from .common import active, peek, take_judgment, wake
from .forest import yinghun
from ..cards import SLOTS, SLASH


def actions(g, p):
    for q in g.others(p):
        if (
            p.has("tiaoxin")
            and not p.used["tiaoxin"]
            and g.distance(q, p) <= g.reach(q)
        ):
            yield active("tiaoxin", q)
        if p.has("zhijian") and any(
            c.name in SLOTS and SLOTS[c.name] not in q.equip for c in p.hand
        ):
            yield active("zhijian", q)
        if (
            q.has("suncezhiba")
            and p.kingdom == "wu"
            and not p.used["zhiba_pindian"]
            and p.hand
            and q.hand
        ):
            yield active("zhiba_pindian", q)


def activate(g, p, s, ts, cost=None):
    if s not in ("tiaoxin", "zhijian", "zhiba_pindian"):
        return False
    q = ts[0]
    if s == "tiaoxin":
        if not g.ask_slash(q, "tiaoxin_slash", p, source=p):
            g.take_from(p, q, g.discard, skill=s)
    elif s == "zhijian":
        c = cost[0] if cost else g.choose(
            p,
            s,
            [c for c in p.hand if c.name in SLOTS and SLOTS[c.name] not in q.equip],
        )
        g.move(p, c, g.table)
        g.equip_card(q, c)
        g.draw(p, 1)
    elif not q.marks["hunzi"] or g.choose(q, "accept_zhiba", (True,), True, source=p, target=p):
        a, b = g.compare_cards(p, q, skill="zhiba")
        if a.rank <= b.rank and g.choose(q, "zhiba_obtain", (True,), True, source=p, target=p):
            for c in (a, b):
                g.table.remove(c)
                q.hand.append(c)
        else:
            g.finish_cards((a, b))
    else:
        g.notify("zhiba_refused", q, target=p)
    return True


def acquire(g, p, n):
    from . import GENERALS

    occupied = {q.general for q in g.players}
    # HuaShenCardsWindow only has tabs for the four ordinary kingdoms.
    pool = [
        name
        for name, row in GENERALS.items()
        if row[1] != "god" and not row[4] and name != "zuoci"
        and name not in occupied
        and name not in p.forms
    ]
    acquired = g.rng.sample(pool, min(len(pool), n))
    if acquired:
        p.forms.extend(acquired)
        g.notify("forms", p, names=acquired)


def transform(g, p, required=False):
    from . import GENERALS, LORD_SKILLS

    forbidden = LORD_SKILLS | {"huashen", "xinsheng", "niepan", "weidi", "luanwu", "zaoxian", "hunzi", "zhiji"}
    opts = [
        (n, s) for n in p.forms if GENERALS[n][1] != "god" and not GENERALS[n][4]
        for s in GENERALS[n][-1].split() if s not in forbidden
    ]
    # The skill picker has no cancel button. Ask before opening it on later turns.
    if not opts or (not required and not g.choose(p, "huashen_invoke", (True,), True, source=p)):
        return
    g.notify("invoked", p, skill="huashen")
    n, s = g.choose(p, "huashen", opts)
    previous = getattr(p, "borrowed", None)
    if previous != s and previous in ("tuntian", "buqu"):
        pile = p.piles["fields" if previous == "tuntian" else "buqu"]
        for card in tuple(pile):
            g.move(p, card, g.discard, move_skill=previous, move_source=p)
    p.skills.discard(previous)
    p.borrowed = s
    p.skills.add(s)
    p.kingdom, p.female = GENERALS[n][1], GENERALS[n][3]
    g.emit("transformed", p, form=n, skill=s)
    if previous == "buqu" and s != previous and p.hp <= 0:
        g.check_hp(p, None)


def qiaobian(g, p, ph, d):
    moves = []
    if ph == "play":
        for q in g.living:
            for t in g.others(q):
                moves.extend(
                    (q, t, c, k) for k, c in q.equip.items() if k not in t.equip
                )
                moves.extend(
                    (q, t, c, k)
                    for k, c in q.delayed.items()
                    if k not in t.delayed
                    and not (t.has("qianxun") and k == "indulgence")
                    and not (t.has("weimu") and not q.red(c))
                )
    c = g.choose(p, "qiaobian_" + ph, p.hand, True)
    if not c:
        return
    g.notify("invoked", p, skill="qiaobian", cards=(c,))
    g.move(p, c, g.discard, reason="discard", move_skill="qiaobian", move_source=p)
    d["cancel"] = True
    if ph == "draw":
        available = [q for q in g.others(p) if q.hand]
        groups = [(q,) for q in available] + list(permutations(available, 2))
        targets = g.choose(p, "qiaobian_take", groups, True)
        if targets:
            g.notify("skill_option", p, skill="qiaobian", targets=targets)
            for q in targets:
                if p.alive and q.alive and q.hand:
                    g.move(q, g.rng.choice(q.hand), p.hand, reason="transfer", move_skill="qiaobian", move_source=p)
    elif ph == "play" and moves:
        choice = g.choose(p, "qiaobian_move", moves, True)
        if choice:
            q, t, c, k = choice
            area = t.equip if c in q.equip.values() else t.delayed
            # One zone-to-zone move keeps the original equip/judgment identity.
            g.move(q, c, area, slot=k, reason="transfer", move_skill="qiaobian", move_source=p)


def event(g, e, p, d):
    if e == "initial":
        if p.has("huashen"):
            p.forms = []
            acquire(g, p, 2)
            transform(g, p, True)
    if e == "phase":
        ph = d["phase"]
        if ph == "start":
            wake(g, p, "zaoxian", len(p.piles["fields"]) >= 3, "jixi")
            if wake(g, p, "ruoyu", all(q.hp >= p.hp for q in g.living), "jijiang", 1):
                g.heal(p, source=p, skill="ruoyu")
            # The normal start-phase handlers ran before these skills were gained.
            if wake(g, p, "zhiji", not p.hand, "guanxing") and g.invoke(p, "guanxing"):
                peek(g, p, min(5, len(g.living)))
            if wake(g, p, "hunzi", p.hp == 1, "yingzi yinghun"):
                yinghun(g, p)
            if p.has("huashen"):
                transform(g, p)
        if ph in ("judge", "draw", "play", "discard") and p.has("qiaobian") and p.hand:
            qiaobian(g, p, ph, d)
        if ph == "play" and p.has("fangquan") and g.invoke(p, "fangquan"):
            p.turn["fangquan"] = d["cancel"] = True
    if e == "turn_end" and p.alive:
        if p.turn.get("fangquan") and p.hand:
            choice = g.choose(p, "fangquan_turn", ((c, q) for c in p.hand for q in g.others(p)), True)
            if choice:
                c, q = choice
                g.notify("skill_option", p, skill="fangquan", targets=(q,))
                g.move(p, c, g.discard, reason="discard", move_skill="fangquan", move_source=p)
                g.extra.append(q)
        if p.has("huashen"):
            transform(g, p)
    if (
        e == "lost"
        and p.alive
        and p.has("tuntian")
        and g.current is not p
        and d["zone"] in ("hand", "equip")
        and ("batch" not in d or d["card"] == d["batch"][-1])
        and g.invoke(p, "tuntian")
    ):
        c = g.judge(p, "tuntian", lambda c: p.suit(c) != "heart")
        if p.suit(c) != "heart":
            take_judgment(g, p, c, p.piles["fields"])
            g.notify("field_added", p, move_skill="tuntian", move_source=p)
    if e in ("targeted", "used") and p.has("jiang"):
        a = d["action"]
        if (
            a.name == "duel"
            or a.name in SLASH
            and a.cards
            and all((d.get("source") or p).red(c) for c in a.cards)
        ) and g.invoke(p, "jiang"):
            g.draw(p, 1)
    if e == "discarded":
        for q in g.others(p):
            avail = [c for c in d["cards"] if c in g.discard]
            if q.has("guzheng") and avail:
                group = [c for c in d.get("all_cards", avail) if c in g.discard]
                c = g.choose(q, "guzheng", avail, True, target=p, discarded=group)
                if c:
                    g.notify("invoked", q, skill="guzheng", target=p)
                    g.discard.remove(c)
                    p.hand.append(c)
                    g.notify("returned", q, move_skill="guzheng", move_source=q)
                    rest = [x for x in group if x != c]
                    if rest and g.choose(q, "guzheng_obtain", (True,), True, cards=tuple(rest)):
                        for x in rest:
                            g.discard.remove(x)
                            q.hand.append(x)
                        g.notify("obtained", q, move_skill="guzheng", move_source=q)
    if e == "damaged":
        if p.has("xinsheng"):
            for _ in range(d["amount"]):
                if g.invoke(p, "xinsheng"):
                    acquire(g, p, 1)
        if d["action"] and d["action"].name in SLASH:
            for q in g.order():
                if q.has("beige"):
                    c = g.choose(q, "beige", q.cards, True, target=p, source=d["source"])
                    if c:
                        g.notify("invoked", q, skill="beige", target=p, cards=(c,))
                        g.move(q, c, g.discard, reason="discard")
                        source = d["source"]
                        suit = p.suit(g.judge(p, "beige", lambda c: True, source=source))
                        if suit == "heart":
                            g.heal(p, 1, q, skill="beige")
                        elif suit == "diamond":
                            g.draw(p, 2)
                        elif source and source.alive:
                            if suit == "club":
                                g.drop(source, 2, prompt="beige_discard", source=q)
                            else:
                                source.face_up = not source.face_up
    if e == "death" and p.has("duanchang") and d["source"]:
        killer = d["source"]
        killer.marks["duanchang"] = 1
        killer.skills.clear()
        killer.turn.pop("skills", None)
        g.notify("invoked", p, skill="duanchang", target=killer)
