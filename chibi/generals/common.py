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
        for c in choose_many(
            g, p, "xinzhan_hearts", [c for c in top if c.suit == "heart"], 0, len(top)
        ):
            top.remove(c)
            p.hand.append(c)
    chosen = choose_many(g, p, "deck_top", top, len(top) if hearts else 0, len(top))
    for c in chosen:
        top.remove(c)
    bottom = choose_many(g, p, "deck_bottom", top, len(top), len(top))
    g.pile[:0] = list(reversed(bottom))
    g.pile.extend(reversed(chosen))


def wake(g, p, name, condition, skills, delta=-1):
    if p.has(name) and not p.marks[name] and condition:
        p.marks[name] = 1
        p.max_hp += delta
        p.hp = min(p.hp, p.max_hp)
        p.skills.update(skills.split())
        return True
    return False
