"""用 PGN 复核每局的终止原因（比 CSV 里的记录更准，CSV 的 termination 列可能是旧逻辑）。

用法：
    python tools/pgn_analyze.py experiments/pgn/run_20261127_1900
"""

from __future__ import annotations

import argparse
import collections
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import chess
import chess.pgn


def classify(board: chess.Board, plies: int, max_plies: int = 200) -> str:
    if board.is_checkmate():
        return "checkmate"
    if plies >= max_plies:
        return "max_plies"
    if board.is_stalemate():
        return "stalemate"
    if board.is_insufficient_material():
        return "insufficient_material"
    if board.is_seventyfive_moves():
        return "seventyfive_moves"
    if board.is_fivefold_repetition():
        return "fivefold_repetition"
    if board.is_fifty_moves():
        return "fifty_moves"
    if board.is_repetition(3):
        return "threefold_repetition"
    return "other"


def main(argv=None):
    parser = argparse.ArgumentParser(description="PGN 终止原因统计")
    parser.add_argument("pgn_dir")
    args = parser.parse_args(argv)

    files = sorted(f for f in os.listdir(args.pgn_dir) if f.endswith(".pgn"))
    reasons = collections.Counter()
    draws = collections.Counter()
    lengths = []
    print("目录：%s（%d 局）" % (args.pgn_dir, len(files)))
    for name in files:
        with open(os.path.join(args.pgn_dir, name), encoding="utf-8") as f:
            game = chess.pgn.read_game(f)
        if game is None:
            continue
        board = game.board()
        plies = 0
        for move in game.mainline_moves():
            board.push(move)
            plies += 1
        reason = classify(board, plies)
        result = game.headers.get("Result", "?")
        reasons[reason] += 1
        lengths.append(plies)
        if result == "1/2-1/2":
            draws[reason] += 1
        print("  %-22s %-8s %-24s %3d plies" % (name, result, reason, plies))

    print("\n终止原因分布：", dict(reasons))
    if draws:
        print("和棋原因分布：", dict(draws))
    if lengths:
        print("平均长度：%.0f 半回合" % (sum(lengths) / len(lengths)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
