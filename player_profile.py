"""Account profile fields and the version 232 Flash wire layouts."""

import struct
from bisect import bisect_right

# LevelConfiger.levelArray, including its special first and last boundaries.
LEVEL_SCORES = (
    50, 100, 150, 230, 330, 410, 490, 570, 690, 890, 1010, 1130,
    1250, 1400, 1700, 2000, 2300, 2600, 3000, 3600, 4000, 4400, 4800, 5300,
    6100, 6600, 7100, 7600, 8300, 9300, 9800, 10300, 10800, 11500, 12500, 13000,
    13500, 14000, 14700, 15700, 16200, 16700, 17200, 17900, 18900, 19400, 19900, 20400,
    20900, 21900, 22500, 23100, 23700, 24300, 25400, 26000, 26600, 27200, 27800, 29000,
    29600, 30200, 30800, 31400, 32700, 33500, 34300, 35100, 35900, 37300, 38100, 38900,
    39700, 40500, 42000, 42800, 43600, 44400, 45200, 46700, 47500, 48300, 49100, 49900,
    50700, 52200, 53100, 54000, 54900, 56400, 57400, 58400, 59400, 60400, 62400, 63400,
    64400, 65400, 66400, 68400, 69400, 70400, 71400, 72400, 74400, 75400, 76400, 77400,
    78400, 80400, 81400, 82400, 83400, 84400, 86400, 87400, 88400, 89400, 90400, 92400,
    93400, 94400, 95400, 96400, 98400, 99400, 100400, 101400, 102400, 104400, 105400, 106400,
    107400, 108400, 110400, 111400, 112400, 113400, 114400, 116400, 117400, 118400, 119400, 120400,
    122400, 123400, 124400, 125400, 126400, 128400, 130500, 132700, 135000, 137400, 139900, 142500,
    145200, 148000, 150900, 153900, 157000, 160200, 163500, 166900, 170400, 174000, 177700, 181500,
    185400, 189400, 193500, 197700, 202000, 206400, 210900, 215500, 220200, 225000, 229900, 234900,
)


def level_progress(score):
    if score <= LEVEL_SCORES[0]:
        return 0, score * 100 // LEVEL_SCORES[0]
    if score >= LEVEL_SCORES[-1]:
        return len(LEVEL_SCORES) - 1, 99
    level = bisect_right(LEVEL_SCORES, score)
    base = LEVEL_SCORES[level - 1]
    return level, (score - base) * 100 // (LEVEL_SCORES[level] - base)


# Order matches ClientSavePersionsetingReq. Volumes use fractions in MySQL
# and whole slider percentages on the wire.
SKILLS = (51, 52, 39, 55, 59, 41, 67)
DEFAULT_SETTINGS = {
    "AllowFriendType": 1,
    "AllowViewType": 3,
    "WindowType": 2,
    "CardType": "online",
    "DefaultOpenFigure": True,
    "AutoSetBrowserFocus": True,
    "AutoSelectCard": True,
    "AutoSelectTarget": False,
    "ShowIpSameNotice": False,
    "MusicVolume": 0.3,
    "GeneralVolume": 0.6,
    "CardVolume": 0.6,
    "SoundVolume": 0.6,
    "IsMuted": False,
    "QuickMessageMuted": False,
    "SoundFileName": "SoundP",
    "BackgroundMusicName": "BackGroundMusic02",
    **{f"SkillOption{skill}": True for skill in SKILLS},
}
OPTIONS = struct.Struct("<B24s11B24s24s7B")
CHOICES = {
    "AllowFriendType": (1, 2, 3),
    "AllowViewType": (1, 2, 3),
    "WindowType": (1, 2, 3, 4),
    "CardType": ("online", "classic"),
    "SoundFileName": ("SoundP", "Sound"),
    "BackgroundMusicName": ("", "BackGroundMusic02", "BackGroundMusic04",
                            "BackGroundMusic05", "BackGroundMusic06"),
}


def decode_settings(payload):
    if len(payload) not in (8, 9 + OPTIONS.size):
        raise ValueError("invalid settings size")
    values = list(struct.unpack_from("<II", payload))
    if len(payload) > 8:
        if payload[8] != 1:
            raise ValueError("unknown settings format")
        values.extend(OPTIONS.unpack_from(payload, 9))
    result = {}
    for (key, default), value in zip(DEFAULT_SETTINGS.items(), values):
        if isinstance(default, str):
            value = value.split(b"\0", 1)[0].decode("ascii")
        if key in CHOICES and value not in CHOICES[key]:
            raise ValueError(f"invalid option {key}")
        if isinstance(default, bool):
            if value not in (0, 1):
                raise ValueError(f"invalid flag {key}")
            value = bool(value)
        if isinstance(default, float):
            if value > 100:
                raise ValueError(f"invalid volume {key}")
            value /= 100
        result[key] = value
    return result


def login_settings(settings):
    values = []
    for key, default in DEFAULT_SETTINGS.items():
        value = settings.get(key, default)
        if isinstance(default, str):
            value = value.encode("ascii")
        elif isinstance(default, float):
            value = round(value * 100)
        values.append(value)
    return struct.pack("<BII", 1, *values[:2]) + OPTIONS.pack(*values[2:])


# The AS3 DetailInfo*.Read methods consume these groups in this order.
COUNTRIES = ("wei", "shu", "wu", "qun", "career")
COMMON = ("wins", "losses", "flees", "experience")
LADDER = ("score", "wins", "losses", "flees")
DETAIL = (
    ("figure", "<4Ii8I", COMMON + ("civil", "lord_games", "lord_wins",
     "loyalist_games", "loyalist_wins", "rebel_games", "rebel_wins",
     "renegade_games", "renegade_wins")),
    ("team", "<4Ii4I", COMMON + ("military", "leader_games", "leader_wins",
                                  "wing_games", "wing_wins")),
    ("duel", "<4Ii4I", COMMON + ("valor", "first_games", "first_wins",
                                  "second_games", "second_wins")),
    ("ladder_figure", "<i3I", LADDER),
    ("ladder_team", "<i3I", LADDER),
    ("ladder_duel", "<i3I", LADDER),
    ("country", "<15I", tuple(f"{side}_{stat}" for side in COUNTRIES
                               for stat in ("wins", "losses", "flees"))),
    ("assessment", "<6I", ("friend1", "friend2", "friend3", "enemy1", "enemy2", "nei")),
)


def encode_detail(stats):
    return b"".join(struct.pack(fmt, *(stats.get(group, {}).get(k, 0) for k in keys))
                    for group, fmt, keys in DETAIL)


def mode_record(stats, group):
    record = stats.get(group, {})
    if group == "country":
        return tuple(sum(record.get(f"{side}_{key}", 0) for side in COUNTRIES)
                     for key in ("wins", "losses", "flees"))
    return tuple(record.get(key, 0) for key in ("wins", "losses", "flees"))


def rates(record):
    wins, losses, flees = record
    played = wins + losses
    return (round(10000 * wins / played) if played else 0,
            round(10000 * flees / (played + flees)) if played + flees else 0)


def user_info(row):
    level, progress = level_progress(row["experience"])
    records = [mode_record(row["game_statistics"], name)
               for name in ("duel", "team", "figure", "country")]
    duel, team, figure, country = map(rates, records)
    total_win, _ = rates(tuple(map(sum, zip(*records))))
    identity = struct.pack("<I40s4IBBH", row["id"], row["nickname"].encode("gbk"),
                           0, 0, 0, 0, 1, level, total_win)
    stats = struct.pack("<4I3i2I3H2B", row["title_id"], 0, 0, row["experience"],
                        row["civil"], row["military"], row["valor"], 0, row["coins"],
                        duel[0], team[0], figure[0], progress, 0)
    avatar = struct.pack("<I64s3H", 0, b"", duel[1], team[1], figure[1])
    history = struct.pack("<3I?4I2H?I", *(r[2] for r in records[:3]), False,
                          0, 0, row["registered_at"], 0, *country, False, 0)
    return identity + stats + avatar + history


def achievements(row):
    items = row["achievements"]
    packet = bytearray(struct.pack("<40sH", row["nickname"].encode("gbk"), len(items)))
    for item in items:
        detail = item.get("detail")
        packet.extend(struct.pack("<HBB", item["id"], 4 if detail is not None else 0,
                                  item["type"]))
        if detail is not None:
            packet.extend(struct.pack("<I", detail))
    return bytes(packet)

