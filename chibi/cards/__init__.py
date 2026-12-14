from .decks import PACKS
from ..model import Card

WEAPONS = dict(
    crossbow=1,
    double_sword=2,
    qinggang_sword=2,
    blade=3,
    spear=3,
    axe=3,
    halberd=4,
    kylin_bow=5,
    ice_sword=2,
    guding_blade=2,
    fan=4,
)
SLOTS = {name: "weapon" for name in WEAPONS}
SLOTS.update(
    dict.fromkeys(("eight_diagram", "vine", "silver_lion", "renwang_shield"), "armor")
)
SLOTS.update(
    dict.fromkeys(("jueying", "dilu", "zhuahuangfeidian", "hualiu"), "defense")
)
SLOTS.update(dict.fromkeys(("chitu", "dayuan", "zixing"), "offense"))
SLASH = {"slash", "fire_slash", "thunder_slash"}
BASIC = SLASH | {"jink", "peach", "analeptic"}
DELAYED = {"lightning", "indulgence", "supply_shortage"}
GLOBAL = {"savage_assault", "archery_attack", "god_salvation", "amazing_grace"}


def category(name):
    if name in BASIC:
        return "basic"
    return "equip" if name in SLOTS else "trick"


def uses_instant_trick(action):
    # Recasting Iron Chain is not a trick use. Nullification, including a
    # converted one played in response, is.
    return (category(action.name) == "trick" and action.name not in DELAYED
            and (action.name != "iron_chain" or bool(action.targets)))


def deck(hulao=False):
    cards = [
        Card(i, *row, pack)
        for i, (pack, row) in enumerate(
            (pack, row) for pack, rows in PACKS.items() for row in rows
        )
    ]
    return [c for c in cards if not hulao or c.name != "lightning"]
