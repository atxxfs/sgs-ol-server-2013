"""Equipment installation, conversion and armor effects."""

from . import SLOTS
from ..model import Action


def armor_disabled(g, target):
    # Wuqian disables the target's armor for the entire turn, even against
    # another player's attack. Xianzhen and Qinggang only benefit the attacker.
    return bool(g.current and target in g.current.turn.get("wuqian", ()))


def ignores_armor(g, source, target, *, slash=False):
    return armor_disabled(g, target) or bool(source and (
        source.turn.get("xianzhen") is target
        or target in source.turn.get("wuqian", ())
        or slash and source.wearing("qinggang_sword")
    ))


def lost_armor(g, p, card, **movement):
    if card.name == "silver_lion" and p.alive and not armor_disabled(g, p):
        # TableGameArea checks HasSkill before playing the animation. Send
        # the spell before Match.sync tells the client the armor has left.
        g.notify("invoked", p, skill=card.name, equip=card, **movement)
        g.heal(p, source=p, skill=card.name)


def fan(g, p, action, target):
    if (action.name == "slash" and not action.skill and p.wearing("fan")
            and action.cards and action.cards[0].name == "slash"
            and g.choose(p, "fan", (True,), True, attack=action, source=p, target=target)):
        return Action("fire_slash", action.cards, action.targets, "fan")
    return action


def install(g, p, c):
    slot = SLOTS[c.name]
    if slot in p.equip:
        g.move(p, p.equip[slot], g.discard, reason="discard")
    g.table.remove(c)
    p.equip[slot] = c


def exchange(g, source, left, right):
    """Ganlu moves both sets before either player can react to losing cards."""
    groups = [(left, right, tuple(left.equip.values())), (right, left, tuple(right.equip.values()))]
    movement = dict(move_skill="ganlu", move_source=source)
    for owner, _, group in groups:
        owner.equip.clear()
        g.table.extend(group)
    for owner, _, group in groups:
        for card in group:
            lost_armor(g, owner, card, **movement)
    # Flash must remove both old sets before it can fill the same slots.
    g.notify("equipment_exchange", source, **movement)
    for _, recipient, group in groups:
        for card in group:
            install(g, recipient, card)
    for owner, recipient, group in groups:
        for card in group:
            g.emit("lost", owner, zone="equip", card=card, reason="transfer", dest=recipient.equip,
                   batch=group, last_in_batch=card == group[-1], **movement)
