"""MCTS v1 / v2 的代码层验收：接口、时间预算、可复现、战术正确性、吞吐。

跑法（chessbot/ 目录下）：
    python tools/mcts_audit.py
输出：终端表格（不写文件），用于回归和论文附录的"实现验证"一节。
"""

from __future__ import annotations

import os
import sys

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

POSITIONS = {
    "开局": chess.STARTING_FEN,
    "意大利": "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4",
    "Kiwipete": "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "残局": "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
}

MATE_CANDIDATES = [
    "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1",
    "7k/6pp/8/8/8/8/6PP/5RK1 w - - 0 1",
    "5rk1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 1",
    "6k1/5p1p/6p1/8/8/8/8/4R1K1 w - - 0 1",
    "r5k1/5ppp/8/8/8/8/5PPP/6K1 w - - 0 1",
    "6k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 1",
]

BLUNDER_FEN = "1r2k3/1p6/8/8/8/1Q6/8/4K3 w - - 0 1"


def engine(variant, **over):
    cfg = load_config()
    cfg["mcts"] = dict(cfg.get("mcts") or {})
    cfg["mcts"]["variant"] = variant
    cfg["mcts"].update(over)
    return build_engine("MCTS", cfg=cfg)


def mates_in_one(fen):
    board = chess.Board(fen)
    for move in board.legal_moves:
        board.push(move)
        ok = board.is_checkmate()
        board.pop()
        if ok:
            return move.uci()
    return None


def main():
    v1, v2 = engine("v1"), engine("v2")

    print("=== 1) 参数装配")
    print("   v2:", {k: v2.describe().get(k) for k in
                    ("variant", "tactical_guard", "root_candidates", "root_depth", "root_qs")})
    print("   v1:", {k: v1.describe().get(k) for k in ("variant", "simulations", "rollout_depth", "c")})

    print("\n=== 2) 五字段 / 合法性 / 不改盘面")
    bad = 0
    for name, fen in POSITIONS.items():
        board = chess.Board(fen)
        before = board.fen()
        r = v2.choose(board, time_limit=0.3)
        if not (all(k in r for k in ("move", "score", "depth", "nodes", "ms"))
                and chess.Move.from_uci(r["move"]) in chess.Board(before).legal_moves
                and board.fen() == before):
            bad += 1
    print("   通过 %d/%d" % (len(POSITIONS) - bad, len(POSITIONS)))

    print("\n=== 3) 时间预算")
    for budget in (0.3, 1.0):
        worst = max(v2.choose(chess.Board(fen), time_limit=budget)["ms"]
                    for fen in POSITIONS.values())
        print("   预算 %.1f s → 最慢 %d ms" % (budget, worst))

    print("\n=== 4) 可复现（同局面跑两次）")
    for name, eng in (("v1", v1), ("v2", v2)):
        same = 0
        for fen in list(POSITIONS.values())[:3]:
            a = eng.choose(chess.Board(fen), time_limit=0.5)
            b = eng.choose(chess.Board(fen), time_limit=0.5)
            same += int(a["move"] == b["move"])
        print("   %s：%d/3 两次走法一致" % (name, same))

    print("\n=== 5) 一步杀识别（只统计真有一杀的 3 个局面）")
    real = [fen for fen in MATE_CANDIDATES if mates_in_one(fen)]
    for name, eng in (("v1", v1), ("v2", v2)):
        hit = 0
        for fen in real:
            b = chess.Board(fen)
            b.push(chess.Move.from_uci(eng.choose(b, time_limit=0.3)["move"]))
            hit += int(b.is_checkmate())
        print("   %s：%d/%d" % (name, hit, len(real)))

    print("\n=== 6) 送后陷阱（Qxb7?? 被 Rxb7）")
    for name, eng in (("v1", v1), ("v2", v2)):
        b = chess.Board(BLUNDER_FEN)
        move = eng.choose(b, time_limit=0.5)["move"]
        print("   %s 走 %s" % (name, move))

    print("\n=== 7) 吞吐（纯模拟模式，1.0 s）")
    fast_v1 = engine("v1")
    fast_v2 = engine("v2", leaf_depth=0, leaf_qs=False, root_qs=False,
                     root_depth=2, selection="visits")
    for name, eng in (("v1", fast_v1), ("v2", fast_v2)):
        runs = [eng.choose(chess.Board(fen), time_limit=1.0)["nodes"]
                for fen in list(POSITIONS.values())[:3]]
        print("   %-3s 模拟数 %s（均 %.0f）" % (name, runs, sum(runs) / 3))


if __name__ == "__main__":
    main()
