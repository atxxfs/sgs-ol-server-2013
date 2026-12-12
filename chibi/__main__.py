import argparse
import json
from . import Game, MODES


def main():
    parser = argparse.ArgumentParser(description="Run a local QSanguosha-Chibi match")
    parser.add_argument("--mode", choices=MODES, default="05p")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--player", metavar="NICKNAME", help="Join as a local player")
    args = parser.parse_args()
    game = Game(args.mode, args.seed)
    if args.player:
        game.ready(game.join(args.player))
    for _ in range(game.capacity - len(game.players)):
        game.add_ai()
    print(json.dumps(game.run(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
