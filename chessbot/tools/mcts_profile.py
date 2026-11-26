"""MCTS v1 vs v2 的性能对比：每秒模拟次数、单次成本、热点函数。

用途：
  · 论文 VI-C 的实测数字（"77% 时间花在三次重复判定上"就来自这里的 profile）；
  · 改动 MCTS 后快速回归，确认吞吐没有退化。

跑法（chessbot/ 目录下）：
    python tools/mcts_profile.py
    python tools/mcts_profile.py --budget 1.5 --positions 4
"""

from __future__ import annotations

import argparse
import cProfile
import io
import os
import pstats
import sys
import time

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
    ("开局", chess.STARTING_FEN),
    ("意大利", "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"),
    ("Kiwipete", "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"),
    ("残局", "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1"),
]


def engine_for(variant, cfg):
    local = dict(cfg)
    local["mcts"] = dict(cfg.get("mcts") or {})
    local["mcts"]["variant"] = variant
    return build_engine("MCTS", cfg=local)


def main(argv=None):
    parser = argparse.ArgumentParser(description="MCTS v1/v2 吞吐与热点")
    parser.add_argument("--budget", type=float, default=1.0, help="每步预算（秒）")
    parser.add_argument("--positions", type=int, default=4)
    parser.add_argument("--profile", default="v1", help="对哪个版本做 cProfile（v1/v2/none）")
    args = parser.parse_args(argv)

    cfg = load_config()
    engines = {"v1": engine_for("v1", cfg), "v2": engine_for("v2", cfg)}

    print("每步预算 %.1f s；节点数 = v1 的模拟次数 / v2 的模拟次数\n" % args.budget)
    print("%-9s %-4s %8s %8s %10s" % ("局面", "版本", "模拟次数", "耗时(ms)", "单次(ms)"))
    for name, fen in POSITIONS[: args.positions]:
        for variant, eng in engines.items():
            board = chess.Board(fen)
            r = eng.choose(board, time_limit=args.budget)
            per = r["ms"] / max(1, r["nodes"])
            print("%-9s %-4s %8d %8d %10.2f" % (name, variant, r["nodes"], r["ms"], per))

    if args.profile in ("v1", "v2"):
        mod = __import__("src.mcts" if args.profile == "v1" else "src.mcts_v2",
                         fromlist=["MCTS"])
        eng = engines[args.profile]
        board = chess.Board(POSITIONS[2][1])
        pr = cProfile.Profile()
        pr.enable()
        eng.choose(board, time_limit=args.budget)
        pr.disable()
        buf = io.StringIO()
        pstats.Stats(pr, stream=buf).sort_stats("tottime").print_stats(8)
        print("\n=== %s 的 cProfile（前 8 个热点）" % args.profile)
        print(buf.getvalue())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
