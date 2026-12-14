"""Match a Flash play request against the engine's current legal actions."""

from . import game_protocol as wire
from .cards import SLASH


def bot_skill_cost(ai, game, p, action, pool, minimum):
    """Select the payment before broadcasting UseSpell, without sending selection dialogs."""
    skill = action.name[1:]
    maximum = minimum
    if skill == "dimeng":
        a, b = action.targets
        minimum = maximum = abs(len(a.hand) - len(b.hand))
    elif skill == "rende":
        maximum = 2 - p.used["given"] if game.hulao else len(pool)
    elif skill == "jujian":
        maximum = 3
    elif skill == "zhiheng":
        maximum = len(pool)
    elif skill in ("greatyeyan", "mediumyeyan"):
        return [ai(game, p, skill, tuple(c for c in p.hand if p.suit(c) == suit), False, {})
                for suit in wire.SUITS]
    elif skill in ("qiangxi", "huangtian", "zhijian", "xuanhuo", "mingce"):
        # Reuse the human checks, including range and occupied equipment slots.
        pool = [c for c in pool if wire.valid_cost(game, p, action, (wire.card_id(c),))]
        if skill == "qiangxi":
            minimum = 0
    elif skill not in ("lijian", "jieyin", "qingnang"):
        return None

    # Match choose_many's mandatory first picks and optional subsequent picks.
    available = list(pool)
    picked = []
    while available and len(picked) < maximum:
        card = ai(game, p, skill, tuple(available), len(picked) >= minimum, {})
        if card is None:
            break
        available.remove(card)
        picked.append(card)
    return picked


def match_play(mid, reply, p, opts, seats, invalid):
    if mid not in (21210, 21212) or reply.seat != seats[p]:
        return invalid
    if len(set(reply.targets)) != len(reply.targets) or len(set(reply.cards)) != len(reply.cards):
        return invalid
    paid = sorted(reply.cards)
    for action in opts:
        active = action.name.startswith("@")
        if (mid == 21212) != bool(active or action.skill):
            continue
        if mid == 21212 and wire.action_spell(action) != reply.spell:
            continue
        if action.skill == "guhuo" and reply.params != wire.claim(action):
            continue
        # Variable-cost skills are checked by valid_cost before the choice is
        # committed. Some actions (Mingce) have card-dependent legal targets.
        if (not active or action.cards) and sorted(map(wire.card_id, action.cards)) != paid:
            continue
        targets = tuple(seats[q] for q in action.targets)
        if targets == reply.targets:
            return action
        if action.name in SLASH or action.name in ("iron_chain", "@dimeng", "@ganlu"):
            # Resolve simultaneous effects in turn order regardless of click order.
            # Collateral, Lijian and Mingce have distinct roles for the two seats.
            if set(targets) == set(reply.targets):
                return action
        elif not targets and reply.targets == (seats[p],):
            return action
        elif action.name == "lightning" and targets == (seats[p],) and not reply.targets:
            return action
    return invalid
