from collections import Counter, defaultdict
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Card:
    id: int
    name: str
    suit: str
    rank: int
    pack: str


@dataclass(eq=False)
class Player:
    nickname: str
    controller: object = field(repr=False)
    ready: bool = False
    role: str = ""
    general: str = ""
    kingdom: str = ""
    female: bool = False
    hp: int = 0
    max_hp: int = 0
    alive: bool = True
    face_up: bool = True
    chained: bool = False
    skills: set = field(default_factory=set)
    hand: list = field(default_factory=list)
    equip: dict = field(default_factory=dict)
    delayed: dict = field(default_factory=dict)
    piles: dict = field(default_factory=lambda: defaultdict(list))
    marks: Counter = field(default_factory=Counter)
    turn: dict = field(default_factory=dict)
    used: Counter = field(default_factory=Counter)
    phase: str = "inactive"
    lord: "Player | None" = field(default=None, repr=False)

    def has(self, name):
        if name in self.skills or name in self.turn.get("skills", ()):
            return True
        from .generals import LORD_SKILLS

        return bool(
            name in LORD_SKILLS and self.lord and self.lord is not self
            and self.has("weidi") and self.lord.has(name)
        )

    @property
    def cards(self):
        return self.hand + list(self.equip.values())

    @property
    def area(self):
        return self.cards + list(self.delayed.values())

    @property
    def lost(self):
        return self.max_hp - self.hp

    def suit(self, card):
        return "heart" if self.has("hongyan") and card.suit == "spade" else card.suit

    def red(self, card):
        return self.suit(card) in ("diamond", "heart")

    def wearing(self, name):
        return any(card.name == name for card in self.equip.values())


@dataclass(frozen=True)
class Action:
    name: str
    cards: tuple = ()
    targets: tuple = ()
    skill: str = ""
