"""UCT 探索系数扫描（advisor 的 A-3）：c = 0.6 / 1.0 / 1.41 / 2.0。

对每个 c 值，让 v2 与 L2 打若干局（同预算、固定开局、黑白各半），
看"探索 vs 利用"的取舍在本项目里是否显著。

跑法（chessbot/ 目录下）：
    python tools/mcts_sweep.py --games 6 --time 0.5
    python tools/mcts_sweep.py --games 20 --time 1.0 --opponent L3
输出：experiments/results/mcts_sweep_<时间戳>.csv
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time as _time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import chess  # noqa: E402

from src.config_loader import load_config  # noqa: E402
from src.engine import build_engine  # noqa: E402

OPENINGS = [
    chess.STARTING_FEN,
    "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3",
    "rnbqkbnr/pp2pppp/3p4/2p5/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 3",
    "rnbqkb1r/pppp1ppp/5n2/4p3/2P5/2N5/PP1PPPPP/R1BQKBNR w KQkq - 2 3",
    "rnbqkb1r/ppp1pppp/5n2/3p4/3P4/5N2/PPP1PPPP/RNBQKB1R w KQkq - 2 3",
]

VALUES = (0.6, 1.0, 1.41, 2.0)


def make_v2(c, cfg):
    local = dict(cfg)
    local["mcts"] = dict(cfg.get("mcts") or {})
    local["mcts"]["variant"] = "v2"
    local["mcts"]["c"] = c
    return build_engine("MCTS", cfg=local)


def play(a, b, fen, limit, max_plies=140):
    board = chess.Board(fen)
    plies = 0
    while not board.is_game_over(claim_draw=True) and plies < max_plies:
        eng = a if board.turn else b
        r = eng.choose(board.copy(), time_limit=limit)
        if r["move"] is None:
            break
        board.push(chess.Move.from_uci(r["move"]))
        plies += 1
    outcome = board.result(claim_draw=True)
    return ("1/2-1/2" if outcome == "*" else outcome), plies


def main(argv=None):
    parser = argparse.ArgumentParser(description="UCT 系数扫描")
    parser.add_argument("--games", type=int, default=6)
    parser.add_argument("--time", type=float, default=0.5)
    parser.add_argument("--opponent", default="L2")
    parser.add_argument("--out-dir", default=os.path.join(ROOT, "experiments", "results"))
    args = parser.parse_args(argv)

    cfg = load_config()
    os.makedirs(args.out_dir, exist_ok=True)
    stamp = _time.strftime("%Y%m%d_%H%M")
    rows = []

    print("对手 %s，每步 %.1f s，每组 %d 局\n" % (args.opponent, args.time, args.games))
    for c in VALUES:
        engine = make_v2(c, cfg)
        opponent = build_engine(args.opponent, cfg=cfg)
        score = 0.0
        for i in range(args.games):
            fen = OPENINGS[i % len(OPENINGS)]
            a_white = (i % 2 == 0)
            first, second = (engine, opponent) if a_white else (opponent, engine)
            outcome, plies = play(first, second, fen, args.time)
            if outcome == "1/2-1/2":
                got = 0.5
            elif outcome == "1-0":
                got = 1.0 if a_white else 0.0
            else:
                got = 0.0 if a_white else 1.0
            score += got
        rate = 100 * score / args.games
        rows.append({"c": c, "opponent": args.opponent, "games": args.games,
                     "score": score, "win_rate_pct": round(rate, 1)})
        print("  c = %-4s → 得分 %.1f/%d = %.0f%%" % (c, score, args.games, rate), flush=True)

    path = os.path.join(args.out_dir, "mcts_sweep_%s.csv" % stamp)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("\nCSV →", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
