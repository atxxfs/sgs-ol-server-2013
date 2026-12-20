"""Little-endian payloads for the v232 Flash table. The gateway owns framing."""
from dataclasses import dataclass, replace
import struct

from .model import Action, Card, Player
from .cards import SLASH, SLOTS, WEAPONS
from .wire_ids import GENERAL, PHYSICAL, SPELL

COUNTRY = {"wei": 1, "shu": 2, "wu": 3, "qun": 4, "god": 5}
SUITS = {"heart": 1, "diamond": 2, "spade": 3, "club": 4}
FIGURES = {"lord": 1, "loyalist": 2, "rebel": 3, "renegade": 4}
MOVE = struct.Struct("<4B2HB3H")
USE_SPELL = struct.Struct("<3B2I4H")
REQUESTS = {21209, 21210, 21211, 21212, 21219, 21220, 21221, 21225, 21256, 21258, 21261}
INVALID = object()
NO_SEAT = 255


def figure(game, seat):
    # The league shares one win condition, but PlayerSeatFigures gives
    # each position its own public identity (LvBu, XianFeng, ZhongJian, DaJiang).
    return seat + 1 if game.hulao else FIGURES[game.players[seat].role]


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
    if skill == "rende":
        return n > 0 and (not game.hulao or n + p.used["given"] <= 2) and all(c in p.hand for c in paid)
    if skill in ("zhiheng", "jujian"):
        return n <= 3 if skill == "jujian" else n > 0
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
        return n == 4 and all(c in p.hand for c in paid) and len({p.suit(c) for c in paid}) == 4
    return not n


def option_packet(seat, kind, spell, values):
    return struct.pack("<BBHB", seat, kind, spell, len(values)) + words(values)


def valid_preview(values, count, gongxin=False):
    if len(values) == 1:
        return values[0] == 0 or (gongxin and values[0] == 255)
    if len(values) != (4 if gongxin else 3) or (gongxin and values[3] > 1):
        return False
    return values[0] < count and values[1] < 2 * count and values[2] < count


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
        if action.name != name:
            continue
        ids = tuple(seats[q] for q in action.targets)
        if ids == target_ids or (name == "@smallyeyan" and sorted(ids) == sorted(target_ids)):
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
    if mid == 21258:
        if body:
            raise ValueError("wait request has no payload")
        return Reply(NO_SEAT)
    if mid == 21261:
        kind, seat, msg, n = struct.unpack_from("<BBIB", body)
        if kind or msg or n not in (2, 8):
            raise ValueError("invalid QiXing operation")
        return Reply(seat, params=struct.unpack(f"<{n // 2}H", body[7:]))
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


# GsCRoleOptTargetNtf.Type selects the actual Flash widget. Several skills
# have a separate second step that is not an ordinary trigger enquiry.
OPTION_KINDS = {
    "haoshi_give": 3, "enyuan": 3, "show": 3, "gongxin": 3, "buyi_show": 3,
    "fire_attack_cost": 4, "beige_discard": 4, "double_sword_discard": 5,
    "deck_top": 6, "deck_bottom": 6, "xinzhan_hearts": 6,
    "amazing_grace": 9, "kylin_horse": 10, "yiji_cards": 11,
    "ganglie_discard": 12, "fanjian": 14, "buqu_remove": 15, "question": 16,
    "hujia_assist": 17, "quhu": 19, "qiaobian_take": 19, "xuanhuo_give": 19,
    "xuanfeng_again": 19, "pindian": 20, "bazhen": 21, "draw_1v3": 22,
    "xiuluo_judge": 23, "zhiba_obtain": 25, "yinghun_discard": 2, "yongsi_discard": 2,
    **dict.fromkeys(("qiaobian_move", "fangquan_turn", "xiangle", "wuhun", "zhiji_recover",
                     "yinghun_choice", "benghuai", "qinyin", "wumou_mark", "mingce_slash",
                     "songwei", "baonue", "accept_zhiba", "huashen", "shelie_take",
                     "qixing_take", "guzheng", "luoying_cards", "shenfen_discard"), 24),
}

ASK_TARGET = {"leiji", "shensu", "tianxiang", "jieming", "fangzhu", "yinghun", "xuanfeng",
              "kuangfeng", "dawu", "qiaobian_draw", "qiaobian_judge", "qiaobian_play",
              "qiaobian_discard", "xiuluo"}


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
    if prompt in ASK_TARGET or prompt == "beige":
        if prompt == "leiji":
            source, cause = seat, SPELL["jink"]
        return 21217, struct.pack("<IBBBHH", seconds, seat, target if prompt == "beige" else NO_SEAT,
                                  source, cause, spell_id(prompt))
    if prompt in ("huashen", "yinghun_choice"):
        source = seat
    if prompt in ("songwei", "baonue"):
        source = target
    if prompt == "xiuluo_judge":
        context = dict(context, param=SUITS[context["suit"]])
    if prompt in ("blade", "fan"):
        cause = SPELL["slash"]
    if prompt in ("guicai", "guidao", "axe", "blade", "liuli"):
        return 21217, struct.pack("<IBBBHH", seconds, seat, target, source,
                                  SPELL.get(context.get("judge_reason"), cause), SPELL[prompt])
    aliases = {"kylin_horse": "kylin_bow", "double_sword_discard": "double_sword",
               "fire_attack_cost": "fire_attack", "show": "fire_attack", "accept_zhiba": "zhiba"}
    skill = SPELL.get(context.get("skill"), spell_id(aliases.get(prompt, prompt)) or cause)
    if prompt == "draw_1v3":
        # TableSelfSeatUI uses Param to name the defeated ally.
        skill, source = 0, target
        context = dict(context, param=target)
    kind = OPTION_KINDS.get(prompt)
    if prompt == "choose_card":
        kind = 1 if context.get("delayed", context.get("skill") is None) else 2
        if context.get("skill"):
            source = seat
    if names:
        if names[0] in ("peach", "nullification"):
            return 21217, struct.pack("<IBBBHH", seconds, seat, target, source,
                                      cause, SPELL[names[0]])
        kind = 7 if names[0] == "jink" else 8
        skill = (SPELL["hujia" if names[0] == "jink" else "jijiang"] if prompt == "assist"
                 else cause or SPELL[names[0]])
        if prompt == "luanwu":
            skill, target = SPELL["luanwu"], NO_SEAT
        if prompt == "tiaoxin_slash":
            skill = SPELL["tiaoxin"]
        if prompt == "collateral":
            skill = SPELL["collateral"]
    if kind is None:
        if isinstance(opts[0], Player):
            kind = 19
        elif isinstance(opts[0], str) and opts[0] in SUITS:
            kind = 14
        elif isinstance(opts[0], bool):
            return 21217, struct.pack("<IBBBHH", seconds, seat, target, source, cause, skill)
        else:
            kind = 24
    return 21215, struct.pack("<IBBBHHI", seconds, seat, target, source, skill, kind, context.get("param", 0))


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
    if prompt == "draw_1v3":
        if mid == 21220 and reply.kind == 16 and reply.spell == 0:
            return {(1,): True, (0,): None}.get(reply.params, INVALID)
        return INVALID
    if prompt in ("play", "luanwu", "collateral", "tiaoxin_slash", "blade"):
        from .play_protocol import match_play
        if prompt in ("collateral", "tiaoxin_slash", "blade") and not reply.targets and response_targets:
            reply = replace(reply, targets=response_targets[:1])
        return match_play(mid, reply, p, opts, seats, INVALID)
    if prompt in ASK_TARGET or prompt in ("beige", "liuli"):
        if mid != 21212 or reply.spell != spell_id(prompt):
            return INVALID
        if prompt in ("leiji", "fangzhu", "jieming", "yinghun", "xuanfeng") and reply.cards:
            return INVALID
        if prompt.startswith("qiaobian_") and reply.targets:
            return INVALID
    if prompt == "qiaobian_take":
        if mid == 21220 and not reply.kind and reply.spell == SPELL["qiaobian"]:
            return next((group for group in opts if tuple(seats[q] for q in group) == reply.params), INVALID)
        return INVALID
    if prompt == "qiaobian_move":
        if mid == 21209:
            return next((o for o in opts if (seats[o[0]], seats[o[1]], (card_id(o[2]),)) ==
                         (reply.from_seat, reply.to_seat, reply.cards)), INVALID)
        return INVALID
    if prompt == "fangquan_turn":
        if mid == 21220 and not reply.kind and reply.spell == SPELL["fangquan"]:
            return next((o for o in opts if (card_id(o[0]), seats[o[1]]) == reply.params), INVALID)
        return INVALID
    if prompt == "xuanfeng_again":
        if mid == 21220 and not reply.kind and reply.spell == SPELL["xuanfeng"]:
            return next((q for q in opts if reply.params == (seats[q],)), INVALID)
        return INVALID
    if prompt in ("xiangle", "enyuan", "double_sword_discard", "fire_attack_cost", "show"):
        if mid != 21209 or reply.from_seat != seats[p]:
            return INVALID
    if prompt in ("choose_card", "kylin_horse", "buyi_show", "amazing_grace", "yiji_cards",
                  "xiuluo_judge", "luoying_cards", "shelie_take", "deck_top", "deck_bottom",
                  "xinzhan_hearts", "gongxin") and mid != 21209:
        return INVALID
    if prompt in ("pindian", "qixing_take", "huashen", "haoshi_give", "guzheng") and mid != 21220:
        return INVALID
    if prompt == "xuanhuo_give":
        return INVALID  # Match checks the original card as well as the recipient.
    if prompt == "yiji_cards":
        return next((o for o in opts if sorted(map(card_id, o)) == sorted(reply.cards)), INVALID)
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
    if prompt in ("quhu", "wuhun"):
        if mid == 21220 and reply.kind == reply.spell == 0:
            return next((q for q in opts if reply.params == (seats[q],)), INVALID)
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
            from .generals import GENERALS
            return next((o for o in opts if (GENERAL[o[0]], SPELL[o[1]], COUNTRY[GENERALS[o[0]][1]]) == reply.params), INVALID)
        if len(reply.params) != 1:
            return INVALID
        value, = reply.params
        if prompt == "pindian" and reply.kind == reply.spell == 0:
            return next((c for c in opts if card_id(c) == value), INVALID)
        if prompt == "question" and reply.kind == 2 and reply.spell == SPELL["guhuo"]:
            return {0: None, 1: True}.get(value, INVALID)
        if prompt in ("bazhen", "hujia_assist") and reply.kind == (3 if prompt == "hujia_assist" else 0):
            if reply.spell == spell_id(prompt):
                return {0: None, 1: True}.get(value, INVALID)
            return INVALID
        expected = SPELL["zhiba"] if prompt == "accept_zhiba" else spell_id(prompt) or cause
        if reply.spell != expected:
            return INVALID
        if reply.kind == 1 and prompt == "fanjian":
            return next((s for s in opts if SUITS[s] == value), INVALID)
        if reply.kind == 16:
            if prompt == "zhiji_recover":
                return {1: True, 2: None}.get(value, INVALID)
            alternatives = {"benghuai": ("hp", "max_hp"), "qinyin": ("lose", "heal"),
                            "yinghun_choice": ("discard_more", "draw_more"),
                            "mingce_slash": (True, None)}
            if prompt in alternatives and value in (0, 1):
                choice = alternatives[prompt][value]
                return choice if choice in opts or (optional and choice is None) else INVALID
            if prompt in ("songwei", "baonue", "wumou_mark", "zhiba_obtain", "accept_zhiba") and value in (0, 1):
                return True if value else None
        return INVALID
    if mid not in (21209, 21210, 21212):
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
            if not targets and len(reply.targets) == 1 and reply.targets[0] in response_targets:
                return opt
            if targets == reply.targets or (not targets and reply.targets == (seats[p],)):
                return opt
        elif opt is True and mid == 21212 and reply.spell == (spell_id(prompt) or cause) and not reply.cards:
            return opt
        elif isinstance(opt, Card) and mid in (21209, 21212) and reply.cards == (card_id(opt),):
            return opt
        elif isinstance(opt, Player) and mid == 21212 and reply.targets == (seats[opt],):
            return opt
        elif opt == "hand" and mid == 21209 and reply.cards == (0,):
            return opt
        elif isinstance(opt, tuple) and mid == 21212:
            cards = tuple(card_id(c) for c in opt if isinstance(c, Card))
            targets = tuple(seats[q] for q in opt if isinstance(q, Player))
            if (cards or targets) and cards == reply.cards and targets == reply.targets:
                return opt
    return INVALID
