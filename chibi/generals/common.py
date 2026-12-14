from ..model import Action


def active(skill, *targets):
    return Action("@" + skill, targets=tuple(targets))


def choose_many(g, p, skill, options, minimum, maximum):
    pool = list(options)
    picked = []
    while pool and len(picked) < maximum:
        card = g.choose(p, skill, pool, len(picked) >= minimum)
        if card is None:
            break
        pool.remove(card)
        picked.append(card)
    return picked


def skip(p, *phases):
    p.turn.setdefault("skip", set()).update(phases)


def take_judgment(g, p, c, dest):
    if c in g.discard:
        g.discard.remove(c)
        dest.append(c)


def peek(g, p, count, hearts=False):
    top = g.take_many(count)
    g.notify("show_cards", p, cards=top, skill="xinzhan" if hearts else "guanxing")
    if hearts:
        taken = choose_many(
            g, p, "xinzhan_hearts", [c for c in top if c.suit == "heart"], 0, len(top)
        )
        for c in taken:
            top.remove(c)
        if taken:
            g.notify("show_hearts", p, cards=taken)
            p.hand.extend(taken)
    chosen = choose_many(g, p, "deck_top", top, len(top) if hearts else 0, len(top))
    for c in chosen:
        top.remove(c)
    bottom = choose_many(g, p, "deck_bottom", top, len(top), len(top))
    g.pile[:0] = list(reversed(bottom))
    g.pile.extend(reversed(chosen))
    g.notify("peek_result", p, skill="xinzhan" if hearts else "guanxing",
             top=len(chosen), bottom=len(bottom))


def wake(g, p, name, condition, skills, delta=-1):
    if p.has(name) and not p.marks[name] and condition:
        g.notify("invoked", p, skill=name)
        p.marks[name] = 1
        # ZhiJi must resolve the choice against the old maximum HP.
        if name == "zhiji":
            if p.lost and g.choose(p, "zhiji_recover", (True,), True):
                g.heal(p, source=p, skill=name)
            else:
                g.draw(p, 2)
        g.change_max_hp(p, delta, skill=name)
        p.skills.update(skills.split())
        g.notify("skill_spent", p, skill=name)
        return True
    return False
