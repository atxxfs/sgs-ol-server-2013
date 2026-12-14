"""Little-endian payloads for the v232 Flash table. The gateway owns framing."""
from dataclasses import dataclass
import struct

from .model import Action, Card, Player
from .cards import SLASH, SLOTS, WEAPONS
from .wire_ids import GENERAL, PHYSICAL, SPELL

COUNTRY = {"wei": 1, "shu": 2, "wu": 3, "qun": 4, "god": 5}
SUITS = {"heart": 1, "diamond": 2, "spade": 3, "club": 4}
FIGURES = {"lord": 1, "loyalist": 2, "rebel": 3, "renegade": 4}
MOVE = struct.Struct("<4B2HB3H")
USE_SPELL = struct.Struct("<3B2I4H")
REQUESTS = {21209, 21210, 21211, 21212, 21219, 21220, 21221, 21225, 21256}
INVALID = object()
NO_SEAT = 255


def words(values):
    return struct.pack(f"<{len(values)}H", *values)


def card_id(card):
    return PHYSICAL[card.id]


def spell_id(name):
    return SPELL.get(name, SPELL.get(name.split("_")[0], 0))


def action_spell(action):
    return spell_id(action.skill or action.name.lstrip("@"))


def claim(action):
    return SPELL[action.name], {"fire_slash": 6, "thunder_slash": 7}.get(action.name, 0)


def valid_cost(game, p, action, ids):
    """Check costs sent together with the active skill before committing to it."""
    owned = {card_id(c): c for c in p.cards}
    if len(set(ids)) != len(ids) or any(i not in owned for i in ids):
        return False
    paid = [owned[i] for i in ids]
    n = len(paid)
    skill = action.name[1:]
    if skill in ("rende", "zhiheng", "jujian"):
        return n > 0 and (skill != "jujian" or n <= 3) and (skill != "rende" or all(c in p.hand for c in paid))
    if skill in ("qingnang", "jieyin", "lijian"):
        return n == (2 if skill == "jieyin" else 1) and (skill == "lijian" or all(c in p.hand for c in paid))
    if skill == "dimeng":
        a, b = action.targets
        return n == abs(len(a.hand) - len(b.hand))
    if skill == "qiangxi":
        return not n or (n == 1 and paid[0].name in WEAPONS and (
            paid[0] not in p.equip.values() or game.distance(p, action.targets[0]) <= 1))
    if skill == "huangtian":
        return n == 1 and paid[0] in p.hand and paid[0].name in ("jink", "lightning")
    if skill == "zhijian":
        return n == 1 and paid[0] in p.hand and paid[0].name in SLOTS and SLOTS[paid[0].name] not in action.targets[0].equip
    if skill == "mingce":
        return n == 1 and (paid[0].name in SLOTS or paid[0].name in SLASH)
    if skill == "xuanhuo":
        return n == 1 and paid[0] in p.hand and p.suit(paid[0]) == "heart"
    if skill in ("greatyeyan", "mediumyeyan"):
        return n == 4 and len({p.suit(c) for c in paid}) == 4
    return not n


def option_packet(seat, kind, spell, values):
    return struct.pack("<BBHB", seat, kind, spell, len(values)) + words(values)


def yeyan_reply(reply, targets, opts, seats):
    data = reply.params
    if reply.kind or reply.spell or len(data) < 2:
        return INVALID
    nt, nc = data[:2]
    if nt != len(targets) or nc not in (0, 4) or len(data) != 2 + nt * 2 + nc:
        return INVALID
    pairs = list(zip(data[2:2 + nt * 2:2], data[3:2 + nt * 2:2]))
    if tuple(i for i, _ in pairs) != targets:
        return INVALID
    pairs.sort(key=lambda pair: -pair[1])
    damage = tuple(n for _, n in pairs)
    if not nc and damage and all(n == 1 for n in damage):
        name = "@smallyeyan"
    elif nc and damage == (3,):
        name = "@greatyeyan"
    elif nc and damage in ((2,), (2, 1)):
        name = "@mediumyeyan"
    else:
        return INVALID
    target_ids = tuple(i for i, _ in pairs)
    for action in opts:
        if action.name == name and tuple(seats[q] for q in action.targets) == target_ids:
            return action, tuple(data[2 + nt * 2:])
    return INVALID


@dataclass(frozen=True)
class Reply:
    seat: int
    cards: tuple = ()
    targets: tuple = ()
    spell: int = 0
    params: tuple = ()
    kind: int = 0
    from_seat: int = NO_SEAT
    to_seat: int = NO_SEAT


def decode(mid, body):
    """Validate the entire variable-length tail before exposing a choice."""
    if mid == 21225:
        return Reply(NO_SEAT, params=struct.unpack("<H", body))
    if mid == 21256:
        seat, general, country = struct.unpack("<BHB", body)
        return Reply(seat, params=(general, country))
    if mid == 21219:
        seat, kind = struct.unpack("<BH", body)
        return Reply(seat, kind=kind)
    if mid == 21221:
        seat, color = struct.unpack("<Bb", body)
        return Reply(seat, params=(color,))
    if mid == 21209:
        _, _, owner, receiver, _, _, seat, spell, count, n = MOVE.unpack_from(body)
        if n != count:
            raise ValueError("inconsistent card count")
        return Reply(seat, struct.unpack(f"<{n}H", body[MOVE.size:]), spell=spell,
                     from_seat=owner, to_seat=receiver)
    if mid == 21210:
        seat, card, nt, np = struct.unpack_from("<BHBB", body)
        values = struct.unpack(f"<{nt + np}B", body[5:])
        return Reply(seat, (card,), values[:nt], params=values[nt:])
    if mid == 21211:
        seat, nc, nt = struct.unpack_from("<BBB", body)
        values = struct.unpack(f"<{nc + nt}H", body[3:])
        return Reply(seat, values[:nc], values[nc:])
    if mid == 21212:
        seat, nt, nc, a, b, spell, owner, general, index = USE_SPELL.unpack_from(body)
        values = struct.unpack(f"<{nt + nc}H", body[USE_SPELL.size:])
        return Reply(seat, values[nt:], values[:nt], spell, (a, b))
    if mid == 21220:
        seat, kind, spell, n = struct.unpack_from("<BBHB", body)
        tail = body[5:]
        # CGsRoleSpellOptRep writes an extra zero byte for a null Datas array.
        if not n and tail == b"\0":
            tail = b""
        return Reply(seat, spell=spell, params=struct.unpack(f"<{n}H", tail), kind=kind)
    raise ValueError("unknown game reply")


def spell_packet(seat, spell, general, cards=(), targets=(), params=(0, 0), owner=None):
    return USE_SPELL.pack(seat, len(targets), len(cards), *params, spell,
                          seat if owner is None else owner, general, 0) + words(targets) + words(cards)


def prompt_packet(seconds, seat, prompt, opts, context, source, cause):
    target = context.get("target_seat", seat)
    if prompt == "general":
        return 21224, struct.pack("<BIH", 1, seconds, 0) + b"".join(
            struct.pack("<H?", GENERAL[n], True) for n in opts)
    if prompt == "kingdom":
        return 21255, bytes((seat, seconds))
    if prompt == "play":
        return 21214, struct.pack("<IBB", seconds, seat, 1)
    if prompt == "discard":
        return 21214, struct.pack("<IBBI", seconds, seat, 2, 1)
    if prompt == "tuxi":
        return 21217, struct.pack("<IBBBHH", seconds, seat, NO_SEAT, seat, 0, SPELL["tuxi"])
    names = context.get("names", ())
    if prompt == "leiji":
        return 21217, struct.pack("<IBBBHH", seconds, seat, NO_SEAT, seat, SPELL["jink"], SPELL["leiji"])
    if prompt in ("beige", "tianxiang", "shensu"):
        return 21217, struct.pack("<IBBBHH", seconds, seat, target if prompt == "beige" else NO_SEAT,
                                  source, cause, SPELL[prompt])
    if prompt == "huashen":
        source = seat
    if prompt in ("guicai", "guidao", "axe", "blade", "liuli"):
        return 21217, struct.pack("<IBBBHH", seconds, seat, target, source,
                                  SPELL.get(context.get("judge_reason"), cause), SPELL[prompt])
    skill = SPELL.get(context.get("skill"), spell_id(prompt) or cause)
    if prompt == "kylin_horse":
        skill = SPELL["kylin_bow"]
    if prompt == "double_sword_discard":
        skill = SPELL["double_sword"]
    kind = {"choose_card": 2 if context.get("skill") == "ice_sword" else 1,
            "amazing_grace": 9, "pindian": 20, "kylin_horse": 10,
            "double_sword_discard": 5, "ganglie_discard": 12, "question": 16, "buqu_remove": 15,
            "show": 3, "fire_attack_cost": 4, "yiji_cards": 11, "benghuai": 24,
            "deck_top": 6, "deck_bottom": 6, "xinzhan_hearts": 6,
            "gongxin": 3, "huashen": 24, "qiaobian_move": 24,
            "yinghun_choice": 24, "qinyin": 24, "wumou_mark": 24, "mingce_slash": 24,
            "songwei": 24, "baonue": 24}.get(prompt)
    if names:
        if names[0] in ("peach", "nullification"):
            return 21217, struct.pack("<IBBBHH", seconds, seat, target, source,
                                      cause, SPELL[names[0]])
        kind = 7 if names[0] == "jink" else 8
        skill = (SPELL["hujia" if names[0] == "jink" else "jijiang"] if prompt == "assist"
                 else cause or SPELL[names[0]])
    if kind is None:
        if isinstance(opts[0], Player):
            kind = 19
        elif isinstance(opts[0], str) and opts[0] in SUITS:
            kind = 14
        elif isinstance(opts[0], bool):
            return 21217, struct.pack("<IBBBHH", seconds, seat, target, source, cause, skill)
        else:
            kind = 24
    return 21215, struct.pack("<IBBBHHI", seconds, seat, target, source, skill, kind, 0)


def match_reply(mid, reply, prompt, p, opts, optional, seats, cause, response_targets=()):
    if prompt == "general":
        if mid == 21225:
            return next((n for n in opts if GENERAL[n] == reply.params[0]), INVALID)
        return INVALID
    if prompt == "kingdom":
        if mid == 21256 and reply.params[0] == GENERAL[p.general]:
            return next((n for n in opts if COUNTRY[n] == reply.params[1]), INVALID)
        return INVALID
    if mid == 21219:
        if optional and reply.kind == (1 if prompt == "play" else 2):
            return None
        return INVALID
    if prompt == "tuxi":
        if mid == 21212 and reply.spell == SPELL["tuxi"] and not reply.cards:
            return next((group for group in opts if tuple(seats[q] for q in group) == reply.targets), INVALID)
        return INVALID
    if prompt == "ganglie_discard":
        if mid != 21209 or reply.from_seat != seats[p] or len(reply.cards) != 2:
            return INVALID
        return next((pair for pair in opts if set(map(card_id, pair)) == set(reply.cards)), INVALID)
    if prompt == "buqu_remove":
        if mid != 21209 or reply.from_seat != seats[p]:
            return INVALID
        return next((group for group in opts if sorted(map(card_id, group)) == sorted(reply.cards)), INVALID)
    if prompt == "leiji" and (mid != 21212 or reply.spell != SPELL["leiji"] or reply.cards):
        return INVALID
    if prompt in ("beige", "tianxiang", "shensu") and (mid != 21212 or reply.spell != SPELL[prompt]):
        return INVALID
    if prompt == "quhu":
        if mid == 21220 and reply.kind == reply.spell == 0:
            return next((q for q in opts if reply.params == (seats[q],)), INVALID)
        return INVALID
    if prompt == "liuli" and (mid != 21212 or reply.spell != SPELL["liuli"]):
        return INVALID
    if prompt in ("guicai", "guidao", "axe"):
        if mid != 21212 or reply.spell != SPELL[prompt]:
            return INVALID
        if prompt == "axe":
            return next((pair for pair in opts if sorted(map(card_id, pair)) == sorted(reply.cards)), INVALID)
        return next((c for c in opts if reply.cards == (card_id(c),)), INVALID)
    if mid == 21221:
        if prompt == "fanjian":
            return next((n for n in opts if SUITS.get(n) == reply.params[0]), INVALID)
        return INVALID
    if mid == 21220:
        if prompt == "huashen" and reply.kind == 0 and reply.spell == SPELL["huashen"] and len(reply.params) == 3:
            return next((o for o in opts if (GENERAL[o[0]], SPELL[o[1]]) == reply.params[:2]), INVALID)
        if len(reply.params) != 1:
            return INVALID
        value, = reply.params
        if prompt == "pindian" and reply.kind in (0, 11):
            return next((c for c in opts if card_id(c) == value), INVALID)
        if prompt == "question" and reply.kind == 2 and reply.spell == SPELL["guhuo"]:
            return {0: None, 1: True}.get(value, INVALID)
        if reply.spell != (spell_id(prompt) or cause):
            return INVALID
        if reply.kind == 1 and prompt == "fanjian":
            return next((s for s in opts if SUITS[s] == value), INVALID)
        if reply.kind == 16:
            alternatives = {"benghuai": ("hp", "max_hp"), "qinyin": ("lose", "heal"),
                            "yinghun_choice": ("discard_more", "draw_more"),
                            "mingce_slash": (True, None)}
            if prompt in alternatives and value in (0, 1):
                choice = alternatives[prompt][value]
                return choice if choice in opts or (optional and choice is None) else INVALID
            if opts == (True,) and value in (0, 1):
                return True if value else None
            return next((q for q in opts if isinstance(q, Player) and seats[q] == value), INVALID)
        return INVALID
    if mid not in (21209, 21210, 21211, 21212, 21220):
        return INVALID
    for opt in opts:
        if isinstance(opt, Action):
            if mid not in (21210, 21212):
                continue
            if (mid == 21212) != bool(opt.skill or opt.name.startswith("@")):
                continue
            if mid == 21212 and action_spell(opt) != reply.spell:
                continue
            if opt.skill == "guhuo" and reply.params != claim(opt):
                continue
            if not opt.name.startswith("@") and sorted(map(card_id, opt.cards)) != sorted(reply.cards):
                continue
            targets = tuple(seats[q] for q in opt.targets)
            if opt.name == "iron_chain":
                if len(targets) == len(reply.targets) and set(targets) == set(reply.targets):
                    return opt
                continue
            if prompt == "play" and opt.name == "lightning" and targets == (seats[p],) and not reply.targets:
                return opt
            if not targets and len(reply.targets) == 1 and reply.targets[0] in response_targets:
                return opt
            if targets == reply.targets or (not targets and reply.targets == (seats[p],)):
                return opt
        elif opt is True and mid == 21212 and reply.spell == (spell_id(prompt) or cause):
            return opt
        elif isinstance(opt, Card) and reply.cards == (card_id(opt),):
            return opt
        elif isinstance(opt, Player) and reply.targets == (seats[opt],):
            return opt
        elif opt == "hand" and mid == 21209 and reply.cards == (0,):
            return opt
        elif isinstance(opt, tuple):
            cards = tuple(card_id(c) for c in opt if isinstance(c, Card))
            targets = tuple(seats[q] for q in opt if isinstance(q, Player))
            if prompt == "qiaobian_move" and mid == 21209 and cards == reply.cards and targets == (
                    reply.from_seat, reply.to_seat):
                return opt
            if (cards or targets) and cards == reply.cards and targets == reply.targets:
                return opt
    return INVALID
