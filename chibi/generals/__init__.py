from . import standard, wind, fire, forest, mountain, god, sp, yjcm

PACKAGES = (standard, wind, fire, forest, mountain, god, sp, yjcm)
GENERALS = {row[0]: row for package in PACKAGES for row in package.GENERALS}
LORD_SKILLS = set(
    "hujia jijiang jiuyuan huangtian xueyi songwei baonue ruoyu suncezhiba".split()
)
