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

from .common import active, choose_many, take_judgment, wake
from ..cards import SLOTS, SLASH
from ..cards.basic import slash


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


def activate(g, p, s, ts):
    if s not in ("tiaoxin", "zhijian", "zhiba_pindian"):
        return False
    q = ts[0]
    if s == "tiaoxin":
        a = g.respond(q, ("slash",), target=p, reason="tiaoxin_slash")
        if a:
            slash(g, q, p, a)
        else:
            g.take_from(p, q, g.discard)
    elif s == "zhijian":
        c = g.choose(
            p,
            s,
            [c for c in p.hand if c.name in SLOTS and SLOTS[c.name] not in q.equip],
        )
        g.move(p, c, g.table)
        g.equip_card(q, c)
        g.draw(p, 1)
    elif not q.marks["hunzi"] or g.invoke(q, "accept_zhiba"):
        a = g.choose(p, "pindian", p.hand, target=q)
        b = g.choose(q, "pindian", q.hand, target=p)
        g.move(p, a, g.table)
        g.move(q, b, g.table)
        g.notify("pindian_result", p, target=q, cards=(a, b))
        if a.rank <= b.rank and g.invoke(q, "zhiba_obtain"):
            for c in (a, b):
                g.table.remove(c)
                q.hand.append(c)
        else:
            g.finish_cards((a, b))
    return True


def acquire(g, p, n):
    from . import GENERALS

    occupied = {q.general for q in g.players}
    pool = [
        name
        for name, row in GENERALS.items()
        if not row[4]
        and name not in occupied
        and name not in p.forms
        and name
        not in ("zuoci", "shenzhugeliang", "shenlubu", "shenzhouyu", "shenguanyu")
    ]
    acquired = g.rng.sample(pool, min(len(pool), n))
    p.forms.extend(acquired)
    g.notify("forms", p, names=acquired)


def transform(g, p, required=False):
    from . import GENERALS, LORD_SKILLS

    forbidden = LORD_SKILLS | set(
        "huashen xinsheng niepan weidi luanwu zaoxian hunzi zhiji greatyeyan mediumyeyan smallyeyan".split()
    )
    opts = [
        (n, s) for n in p.forms for s in GENERALS[n][-1].split() if s not in forbidden
    ]
    choice = g.choose(p, "huashen", opts, not required)
    if choice:
        n, s = choice
        p.skills.discard(getattr(p, "borrowed", None))
        p.borrowed = s
        p.skills.add(s)
        p.kingdom, p.female = GENERALS[n][1], GENERALS[n][3]
        g.notify("transformed", p, form=n, skill=s)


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
    g.move(p, c, g.discard, reason="discard")
    d["cancel"] = True
    if ph == "draw":
        for q in choose_many(
            g, p, "qiaobian_take", [q for q in g.others(p) if q.hand], 0, 2
        ):
            g.take_from(p, q, p.hand, equip=False)
    elif ph == "play" and moves:
        q, t, c, k = g.choose(p, "qiaobian_move", moves)
        g.move(q, c, g.table)
        if c.name in SLOTS:
            g.equip_card(t, c)
        else:
            g.table.remove(c)
            t.delayed[k] = c


def event(g, e, p, d):
    if e == "initial":
        if p.has("huashen"):
            p.forms = []
            acquire(g, p, 2)
            transform(g, p, True)
    if e == "phase":
        ph = d["phase"]
        if ph == "start":
            if wake(g, p, "zaoxian", len(p.piles["fields"]) >= 3, "jixi"):
                g.notify("invoked", p, skill="zaoxian")
                g.notify("skill_spent", p, skill="zaoxian")
            if wake(g, p, "ruoyu", all(q.hp >= p.hp for q in g.living), "jijiang", 1):
                g.heal(p)
            if p.has("zhiji") and not p.marks["zhiji"] and not p.hand:
                if p.lost and g.invoke(p, "zhiji_recover"):
                    g.heal(p)
                else:
                    g.draw(p, 2)
                wake(g, p, "zhiji", True, "guanxing")
            wake(g, p, "hunzi", p.hp == 1, "yingzi yinghun")
            if p.has("huashen"):
                transform(g, p)
        if ph in ("judge", "draw", "play", "discard") and p.has("qiaobian") and p.hand:
            qiaobian(g, p, ph, d)
        if ph == "play" and p.has("fangquan") and g.invoke(p, "fangquan"):
            p.turn["fangquan"] = d["cancel"] = True
    if e == "turn_end" and p.alive:
        if p.turn.get("fangquan") and p.hand:
            q = g.target(p, "fangquan_turn", g.others(p), friendly=True)
            if q:
                g.drop(p, 1, p.hand)
                g.extra.append(q)
        if p.has("huashen"):
            transform(g, p)
    if (
        e == "lost"
        and p.alive
        and p.has("tuntian")
        and g.current is not p
        and d["zone"] in ("hand", "equip")
        and g.invoke(p, "tuntian")
    ):
        c = g.judge(p, "tuntian", lambda c: p.suit(c) != "heart")
        if p.suit(c) != "heart":
            take_judgment(g, p, c, p.piles["fields"])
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
                c = g.choose(q, "guzheng", avail, True)
                if c:
                    g.discard.remove(c)
                    p.hand.append(c)
                    rest = [x for x in avail if x != c]
                    if rest and g.invoke(q, "guzheng_obtain", cards=tuple(rest)):
                        for x in rest:
                            g.discard.remove(x)
                            q.hand.append(x)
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
                            g.heal(p, 1, q)
                        elif suit == "diamond":
                            g.draw(p, 2)
                        elif source and source.alive:
                            if suit == "club":
                                g.drop(source, 2)
                            else:
                                source.face_up = not source.face_up
    if e == "death" and p.has("duanchang") and d["source"]:
        d["source"].skills.clear()
        d["source"].turn.pop("skills", None)
