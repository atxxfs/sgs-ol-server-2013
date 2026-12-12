from .model import Action, Card, Player


def label(item):
    if isinstance(item, Player):
        return item.nickname
    if isinstance(item, Card):
        return f"{item.name} ({item.suit} {item.rank}, #{item.id})"
    if isinstance(item, Action):
        cost = ", ".join(map(label, item.cards))
        targets = ", ".join(map(label, item.targets))
        return f"{item.name} {cost} {targets}".strip()
    if isinstance(item, tuple):
        return " / ".join(map(label, item))
    return str(item)


def local_choice(game, player, prompt, options, optional, context):
    print(f"{player.nickname} [{player.role}] {prompt}")
    if "visible_cards" in context:
        print("Visible cards: " + ", ".join(map(label, context["visible_cards"])))
    for i, option in enumerate(options, 1):
        print(f"{i}. {label(option)}")
    while True:
        answer = input("Number (Enter to pass): " if optional else "Number: ").strip()
        if optional and not answer:
            return None
        if answer.isdecimal() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]
