"""Cross-check the server against the adjacent Flash client. Run directly for a coverage report."""
import io
from pathlib import Path
import re
import struct
import unittest
import xml.etree.ElementTree as ET
import zipfile
import zlib

from chibi.cards import SLOTS, WEAPONS, deck
from chibi.game_protocol import COUNTRY, REQUESTS, SUITS
from chibi.generals import GENERALS
from chibi.wire_ids import GENERAL, PHYSICAL, SPELL


ROOT = Path(__file__).resolve().parent.parent
AS3 = ROOT / "cards"
ARCHIVE = ROOT / "_www/220/config/simplified/simplified.sgsc"
ANIMATIONS = ROOT / "_www/220/assets/skin/simplified/animation"


def swf_symbols(path):
    """Read exported class names from the local Flash asset, without playing it."""
    data = path.read_bytes()
    if data[:3] == b"CWS":
        data = data[:8] + zlib.decompress(data[8:])
    elif data[:3] != b"FWS":
        raise ValueError("Unsupported SWF header")
    # The frame rectangle holds four variable-width signed coordinates.
    bits = data[8] >> 3
    cursor = 8 + (5 + 4 * bits + 7) // 8 + 4
    while cursor < len(data):
        header, = struct.unpack_from("<H", data, cursor)
        cursor += 2
        tag, size = header >> 6, header & 63
        if tag == 0:
            break
        if size == 63:
            size, = struct.unpack_from("<I", data, cursor)
            cursor += 4
        end = cursor + size
        if tag in (56, 76):  # ExportAssets, SymbolClass
            count, = struct.unpack_from("<H", data, cursor)
            cursor += 2
            for _ in range(count):
                cursor += 2  # character ID
                stop = data.index(b"\0", cursor, end)
                yield data[cursor:stop].decode("utf-8")
                cursor = stop + 1
        cursor = end


def read_catalog():
    # GameConfigLoader's sgsenc001 bundle wraps a ZIP with a 21-byte header.
    data = bytearray(ARCHIVE.read_bytes()[21:])
    key = b"ZYXOKACYF"
    for index, offset in enumerate(range(0, len(data), 90)):
        data[offset] ^= key[index % len(key)]
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        def rows(filename, key):
            xml = ET.fromstring(archive.read(filename))
            records = {int(node.attrib[key]): node.attrib for node in xml}
            if len(records) != len(xml):
                raise ValueError(f"Duplicate {key} in {filename}")
            return records

        return rows("GeneralCards.xml", "CardID"), rows("Skills.xml", "ID"), rows("Cards.xml", "CardID")


class ClientCatalogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        skill_file = AS3 / "skill/SkillID.as"
        if not (ARCHIVE.is_file() and skill_file.is_file() and (AS3 / "general").is_dir()
                and (AS3 / "normal").is_dir()):
            raise unittest.SkipTest("The Flash source tree or simplified.sgsc is absent")
        cls.generals, cls.skills, cls.cards = read_catalog()
        cls.constants = {name: int(value) for name, value in re.findall(
            r"const\s+(\w+)\s*:\s*int\s*=\s*(\d+)", skill_file.read_text("utf-8"))}
        cls.general_files = {p.stem: p for p in (AS3 / "general").rglob("*.as")}
        cls.card_files = {p.stem: p for p in (AS3 / "normal").rglob("*.as")}
        cls.skill_files = {p.stem: p for p in (AS3 / "skill").rglob("*.as")}
        if __name__ == "__main__":
            cls.report()

    @classmethod
    def report(cls):
        locked = {i for i, s in cls.skills.items() if s.get("OfflineType") == "2"}
        equipment = {i for i, s in cls.skills.items() if s["Type"] in ("3", "4", "5", "6")}
        for label, entries, ids in (("武将", cls.generals, GENERAL.values()),
                                    ("技能", cls.skills, SPELL.values()),
                                    ("锁定技", locked, SPELL.values()),
                                    ("装备", equipment, (SPELL[k] for k in SLOTS)),
                                    ("实体牌", cls.cards, PHYSICAL)):
            print(f"{label} ID 已映射 {len(set(entries).intersection(ids))}/{len(entries)}")

        def show(label, items, prefix="未映射"):
            print(f"{prefix}{label}（{len(items)}）")
            for start in range(0, len(items), 8):
                print("  " + "、".join(items[start:start + 8]))

        groups = {"国战": [], "士兵": [], "其他": []}
        for i in sorted(cls.generals.keys() - set(GENERAL.values())):
            row = cls.generals[i]
            folder = cls.general_files[row["Class"]].parent.name
            group = {"guozhan": "国战", "shibing": "士兵"}.get(folder, "其他")
            initial = cls.registered_skills(cls.general_files[row["Class"]])
            missing = sorted(initial - set(SPELL.values()))
            details = "、".join(cls.skills[key]["Name"] for key in missing)
            if group == "其他":
                details = f"（{details or '初始技能均已映射'}）"
            else:
                details = ""
            groups[group].append(f"{i} {row['CardName']}{details}")
        for group, items in groups.items():
            show(group + "武将", items)
        for label, keys in (("锁定技", locked), ("装备", equipment)):
            show(label, [f"{i} {cls.skills[i]['Name']}" for i in sorted(keys - set(SPELL.values()))])
        versions = ROOT / "_www/220/config/FileVersion.xml"
        if versions.is_file():
            names = [node.get("name", "") for node in ET.parse(versions).iter("file")]
            missing_files = [Path(name).name for name in names if "/animation/runtime/" in name
                             and not (versions.parent.parent / name).is_file()]
            show("独立动画文件", missing_files, prefix="本地缺少的")
        for label, entries, ids in (("技能", cls.skills, SPELL.values()), ("实体牌", cls.cards, PHYSICAL)):
            show(label, [f"{i} {entries[i]['Name']}" for i in sorted(entries.keys() - set(ids))])

    @classmethod
    def registered_skills(cls, path):
        source = path.read_text("utf-8")
        keys = re.findall(r"skills\.push\(\s*Skill\.GetInstance\(\s*this\s*,\s*SkillID\.(\w+)", source)
        return {cls.constants[k] for k in keys}

    def test_client_roster_including_unavailable_generals(self):
        """Inspect every AS3 constructor, including separate modes and empty soldier classes."""
        for key, row in self.generals.items():
            with self.subTest(card=key, general=row["CardName"]):
                skills = self.registered_skills(self.general_files[row["Class"]])
                self.assertLessEqual(skills, self.skills.keys())
                for skill in skills:
                    self.assertIn(self.skills[skill]["Class"], self.skill_files)
                if key in GENERAL.values():
                    self.assertTrue(skills)
                    self.assertLessEqual(skills, set(SPELL.values()))

    def test_custom_skill_replies_are_routed_by_the_table(self):
        # Catch changes to AS3 Use() overrides as well as missing gateway IDs.
        ids_file = ROOT / "protocol/ProtocolID.as"
        if not ids_file.is_file():
            self.skipTest("ProtocolID.as is absent")
        messages = {name.replace("_", "").lower(): int(value) for name, value in re.findall(
            r"const\s+(\w+)\s*:\s*int\s*=\s*(\d+)", ids_file.read_text("utf-8"))}
        expected = {
            21209: ("ganglie", "yiji", "xuanhuo"),
            21212: ("huangtian", "zhiba"),
            21220: ("haoshi", "fangquan", "qiaobian", "quhu", "wuhun", "xuanfeng"),
        }
        for key in set(SPELL.values()):
            skill = self.skills[key]
            source = self.skill_files[skill["Class"]].read_text("utf-8")
            with self.subTest(skill=skill["Name"]):
                sends = {messages[name.lower()] for name in re.findall(r"\.Send\((\w+)", source)}
                self.assertLessEqual(sends, REQUESTS)
                self.assertEqual(sends, {mid for mid, names in expected.items()
                                         if key in {SPELL[name] for name in names}})

    def test_general_metadata_and_starting_skills(self):
        self.assertEqual(GENERAL.keys(), GENERALS.keys())
        self.assertEqual(len(GENERAL), len(set(GENERAL.values())))
        for name, (_, country, hp, female, _, _, abilities) in GENERALS.items():
            with self.subTest(general=name):
                row = self.generals[GENERAL[name]]
                self.assertEqual(tuple(int(row[k]) for k in ("Country", "HP", "Gender")),
                                 (COUNTRY[country], hp, 2 if female else 1))
                self.assertEqual(self.registered_skills(self.general_files[row["Class"]]),
                                 {SPELL[s] for s in abilities.split()})

    def test_spell_ids_and_classes(self):
        self.assertLessEqual(set(SPELL.values()), self.skills.keys())
        self.assertLessEqual(set(SPELL.values()), set(self.constants.values()))
        # The engine uses a few names that differ from the AS3 skill class.
        aliases = {"guose": "guoshe", "jiejiu": "jinjiu", "suncezhiba": "zhiba",
                   "greatyeyan": "yeyan", "mediumyeyan": "yeyan", "smallyeyan": "yeyan"}
        for name in SPELL.keys() - {card.name for card in deck()}:
            with self.subTest(skill=name):
                self.assertEqual(self.skills[SPELL[name]]["Class"].lower(), aliases.get(name, name))

    def test_physical_cards_and_equipment(self):
        cards = deck()
        self.assertEqual(len(cards), len(PHYSICAL))
        self.assertEqual(len(set(PHYSICAL)), len(PHYSICAL))
        elemental = {"fire_slash": "HuoSha", "thunder_slash": "LeiSha"}
        slots = {"weapon": 3, "armor": 4, "offense": 5, "defense": 6}
        ranges = {"armor": 0, "offense": -1, "defense": 1}
        for card in cards:
            with self.subTest(card=card, wire_id=PHYSICAL[card.id]):
                row = self.cards[PHYSICAL[card.id]]
                skill = self.skills[SPELL[card.name]]
                self.assertEqual((int(row["Color"]), int(row["Number"])), (SUITS[card.suit], card.rank))
                self.assertEqual(row["Class"], elemental.get(card.name, skill["Class"]))
                # HuoSha and LeiSha instantiate a subclass of Sha by class, sharing Sha's ID.
                if card.name in elemental:
                    self.assertEqual(skill["Class"], "Sha")
                self.assertEqual(self.registered_skills(self.card_files[skill["Class"]]), {SPELL[card.name]})
                if card.name in SLOTS:
                    slot = SLOTS[card.name]
                    distance = WEAPONS[card.name] if slot == "weapon" else ranges[slot]
                    self.assertEqual((int(skill["Type"]), int(skill["Range"])), (slots[slot], distance))

    def test_weapon_and_armor_animation_exports(self):
        pack = ANIMATIONS / "animation_equip.decode.swf"
        if not pack.is_file():
            self.skipTest("The locally decoded equipment animation bundle is absent")
        exports = set(swf_symbols(pack))
        for name, slot in SLOTS.items():
            animation = self.skills[SPELL[name]]["Class"]
            with self.subTest(card=name):
                if slot in ("weapon", "armor"):
                    self.assertIn(animation, exports)
                else:
                    self.assertNotIn(animation, exports)
        self.assertIn("TengJiaHurt", exports)


if __name__ == "__main__":
    unittest.main()
