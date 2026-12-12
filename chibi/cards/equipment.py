"""Equipment installation, replacement, weapon recast and armor negation."""

from . import SLOTS, WEAPONS


def ignores_armor(p, q):
    return p and (
        p.wearing("qinggang_sword")
        or p.turn.get("xianzhen") is q
        or q in p.turn.get("wuqian", ())
    )


def install(g, p, c):
    slot = SLOTS[c.name]
    if slot in p.equip:
        g.move(p, p.equip[slot], g.discard, reason="discard")
    g.table.remove(c)
    p.equip[slot] = c


def use(g, p, a):
    if g.hulao and a.name in WEAPONS and g.invoke(p, "weapon_recast", card=a.cards[0]):
        g.draw(p, 1)
    else:
        install(g, p, a.cards[0])
