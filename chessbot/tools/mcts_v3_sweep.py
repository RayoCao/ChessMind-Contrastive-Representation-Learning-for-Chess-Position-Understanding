"""v3 改进项的逐项对照实验（advisor 要求的 1/2/3/5 四项）。

对每个配置：
  · 在 6 个固定局面上量"实际完成深度 / 模拟数 / 耗时"；
  · 与 L3 打 N 局（同预算、固定开局、黑白各半），记录得分；
输出一张 CSV，便于逐项比较。

跑法（chessbot/ 目录下）：
    python tools/mcts_v3_sweep.py --games 4 --time 1.0
    python tools/mcts_v3_sweep.py --games 4 --time 1.0 --opponent L3 --openings heldout
"""

from __future__ import annotations

import argparse
import csv
import os
import statistics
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

POSITIONS = [
    chess.STARTING_FEN,
    "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4",
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "r1bqk2r/pp2bppp/2n1pn2/3p4/3P4/2N1PN2/PP3PPP/R1BQKB1R w KQkq - 0 1",
    "r2qkb1r/pp2pppp/2n2n2/2pp4/3P1B2/2P1PN2/PP3PPP/RN1QKB1R w KQkq - 0 1",
    "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
]

OPENINGS_TUNED = [
    chess.STARTING_FEN,
    "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3",
    "rnbqkbnr/pp2pppp/3p4/2p5/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 3",
    "rnbqkb1r/pppp1ppp/5n2/4p3/2P5/2N5/PP1PPPPP/R1BQKBNR w KQkq - 2 3",
    "rnbqkb1r/ppp1pppp/5n2/3p4/3P4/5N2/PPP1PPPP/RNBQKB1R w KQkq - 2 3",
]
OPENINGS_HELDOUT = [
    "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
    "rnbqkbnr/pp1ppppp/8/2p5/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
    "rnbqkb1r/pppppppp/5n2/8/3P4/8/PPP1PPPP/RNBQKBNR w KQkq - 0 2",
    "rnbqkbnr/pppp1ppp/8/4p3/2P5/8/PP1PPPPP/RNBQKBNR w KQkq - 0 2",
    "rnbqkbnr/ppp1pppp/8/3p4/3P4/8/PPP1PPPP/RNBQKBNR w KQkq - 0 2",
]

# 逐项配置：一次只改一个维度（advisor 要求）
CONFIGS = [
    ("v2-control", {"variant": "v2"}),
    ("v3-fixonly", {"variant": "v3", "rep_penalty": 0, "leaf_qs_tactical": False}),
    ("v3-rep", {"variant": "v3", "rep_penalty": 60, "leaf_qs_tactical": False}),
    ("v3-leafqs", {"variant": "v3", "rep_penalty": 0, "leaf_qs_tactical": True}),
    ("v3-id4", {"variant": "v3", "rep_penalty": 0, "leaf_qs_tactical": False,
                "max_root_depth": 4}),
    ("v3-top12", {"variant": "v3", "rep_penalty": 0, "leaf_qs_tactical": False,
                  "root_candidates": 12}),
    ("v3-prior", {"variant": "v3", "rep_penalty": 0, "leaf_qs_tactical": False,
                  "selection": "prior"}),
    ("v3-visits", {"variant": "v3", "rep_penalty": 0, "leaf_qs_tactical": False,
                   "selection": "visits"}),
]


def make_engine(over, cfg):
    local = dict(cfg)
    local["mcts"] = dict(cfg.get("mcts") or {})
    local["mcts"].update(over)
    return build_engine("MCTS", cfg=local)


def measure(engine, budget):
    depths, nodes, times = [], [], []
    for fen in POSITIONS:
        r = engine.choose(chess.Board(fen), time_limit=budget)
        depths.append(r["depth"]); nodes.append(r["nodes"]); times.append(r["ms"])
    return statistics.mean(depths), statistics.mean(nodes), max(times)


def play(a, b, fen, limit, max_plies=160):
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


def match(engine, opponent, games, limit, openings):
    score = 0.0
    for i in range(games):
        fen = openings[i % len(openings)]
        a_white = (i % 2 == 0)
        first, second = (engine, opponent) if a_white else (opponent, engine)
        outcome, plies = play(first, second, fen, limit)
        if outcome == "1/2-1/2":
            got = 0.5
        elif outcome == "1-0":
            got = 1.0 if a_white else 0.0
        else:
            got = 0.0 if a_white else 1.0
        score += got
    return score


def main(argv=None):
    parser = argparse.ArgumentParser(description="v3 改进项逐项对照")
    parser.add_argument("--games", type=int, default=4)
    parser.add_argument("--time", type=float, default=1.0)
    parser.add_argument("--opponent", default="L3")
    parser.add_argument("--openings", default="tuned", choices=("tuned", "heldout"))
    parser.add_argument("--out-dir", default=os.path.join(ROOT, "experiments", "results"))
    args = parser.parse_args(argv)

    cfg = load_config()
    openings = OPENINGS_TUNED if args.openings == "tuned" else OPENINGS_HELDOUT
    opponent = build_engine(args.opponent, cfg=cfg)
    os.makedirs(args.out_dir, exist_ok=True)
    stamp = _time.strftime("%Y%m%d_%H%M")
    rows = []

    print("对手 %s；每步 %.1f s；每组 %d 局；开局 %s\n"
          % (args.opponent, args.time, args.games, args.openings))
    for name, over in CONFIGS:
        engine = make_engine(over, cfg)
        depth, nodes, worst = measure(engine, args.time)
        score = match(engine, opponent, args.games, args.time, openings)
        rows.append({
            "config": name,
            "depth_avg": round(depth, 2),
            "nodes_avg": round(nodes, 1),
            "ms_max": worst,
            "opponent": args.opponent,
            "games": args.games,
            "score": score,
            "win_rate_pct": round(100 * score / args.games, 1),
        })
        print("  %-12s 深度 %.2f 模拟 %6.1f 最慢 %4d ms | 对 %s %.1f/%d = %.0f%%"
              % (name, depth, nodes, worst, args.opponent, score, args.games,
                 100 * score / args.games), flush=True)

    path = os.path.join(args.out_dir, "mcts_v3_sweep_%s_%s.csv" % (args.openings, stamp))
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("\nCSV →", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
