"""G6：改进版 MCTS 的验证实验（不覆盖原有 G1–G5 的官方 CSV）。

四组（对应 advisor 的 G6-A/B/C/D）：
  G6A  v1 vs v2                  新设计有没有实质提升
  G6B  v2 vs L2                  能不能达到中间难度
  G6C  v2 vs L3                  能不能挑战最强传统引擎
  G6D  v2(无战术模块) vs v2(有)   战术模块本身的贡献（消融）

协议与官方 G1–G5 一致：固定开局轮换、黑白各半、每步同一时间预算、seed 固定、
200 半回合判和、异常局记 error。另外每局存 PGN，便于定位失败原因。

跑法（chessbot/ 目录下）：
    python tools/g6_benchmark.py --group G6A --games 20 --time 1.0
    python tools/g6_benchmark.py --group all --games 20 --time 1.0
    python tools/g6_benchmark.py --group G6C --games 40 --time 1.0 --openings heldout
输出：experiments/results/g6_<组>_<时间戳>.csv 与 experiments/pgn/g6_<组>_<时间戳>/
"""

from __future__ import annotations

import argparse
import random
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
import chess.pgn  # noqa: E402

from src.config_loader import load_config  # noqa: E402
from src.engine import build_engine  # noqa: E402
from src.game import GameController  # noqa: E402

# 参与调参的开局（与官方 G1–G5 同款）
OPENINGS_TUNED = [
    chess.STARTING_FEN,
    "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3",
    "rnbqkbnr/pp2pppp/3p4/2p5/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 3",
    "rnbqkbnr/ppp2ppp/4p3/3p4/2PP4/8/PP2PPPP/RNBQKBNR w KQkq - 0 3",
    "rnbqkb1r/pppppp1p/5np1/8/2PP4/8/PP2PPPP/RNBQKBNR w KQkq - 0 3",
    "rnbqkb1r/pppp1ppp/5n2/4p3/2P5/2N5/PP1PPPPP/R1BQKBNR w KQkq - 2 3",
    "rnbqkbnr/ppp2ppp/4p3/3p4/3PP3/8/PPP2PPP/RNBQKBNR w KQkq - 0 3",
    "rnbqkbnr/pp2pppp/2p5/3p4/3PP3/8/PPP2PPP/RNBQKBNR w KQkq - 0 3",
    "rnbqkb1r/ppp1pppp/5n2/3p4/3P4/5N2/PPP1PPPP/RNBQKB1R w KQkq - 2 3",
    "rnbqkb1r/pppp1ppp/4pn2/8/2P5/5N2/PP1PPPPP/RNBQKB1R w KQkq - 0 3",
]

# 未参与调参的开局（"留出集"，最终测试用，避免过拟合）
OPENINGS_HELDOUT = [
    "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
    "rnbqkbnr/pp1ppppp/8/2p5/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
    "rnbqkb1r/pppppppp/5n2/8/3P4/8/PPP1PPPP/RNBQKBNR w KQkq - 0 2",
    "rnbqkbnr/pppp1ppp/8/4p3/2P5/8/PP1PPPPP/RNBQKBNR w KQkq - 0 2",
    "rnbqkbnr/ppp1pppp/8/3p4/3P4/8/PPP1PPPP/RNBQKBNR w KQkq - 0 2",
    "rnbqkb1r/pppp1ppp/5n2/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3",
    "rnbqkbnr/pp2pppp/8/2pp4/3PP3/8/PPP2PPP/RNBQKBNR w KQkq - 0 3",
    "rnbqkb1r/ppp2ppp/4pn2/3p4/2PP4/5N2/PP2PPPP/RNBQKB1R w KQkq - 0 3",
]

GROUPS = {
    "G6A": ("v1", "v2"),
    "G6B": ("v2", "L2"),
    "G6C": ("v2", "L3"),
    "G6D": ("v2_noguard", "v2"),
}


def make_engine(kind, cfg):
    if kind in ("v1", "v2", "v2_noguard"):
        local = dict(cfg)
        local["mcts"] = dict(cfg.get("mcts") or {})
        local["mcts"]["variant"] = "v1" if kind == "v1" else "v2"
        if kind == "v2_noguard":
            local["mcts"]["tactical_guard"] = False
        return build_engine("MCTS", cfg=local)
    return build_engine(kind, cfg=cfg)


def pairing(game_index, opening_count):
    """Paired-color protocol: one identical opening, both color assignments.

    For 10 openings and 20 games, each FEN is used exactly twice with
    reversed colors. The arrangement repeats in subsequent 20-game blocks.
    """
    if game_index < 0 or opening_count < 1:
        raise ValueError("invalid game index or opening count")
    return (game_index // 2) % opening_count, (game_index % 2 == 0)


def result_points(result, side_is_white):
    """Points for a named engine; draws count as 0.5."""
    if result == "1/2-1/2":
        return 0.5
    if result == "1-0":
        return 1.0 if side_is_white else 0.0
    if result == "0-1":
        return 0.0 if side_is_white else 1.0
    raise ValueError("unexpected match result: %r" % result)


def play(white, black, fen, limit, max_plies=200):
    """Reuse the SAME GameController as official G1–G5 experiments.

    Unlike manually pushing moves, this validates the engine contract,
    attributes each side's nodes/ms to the right color, records forfeits
    as engine_error, and preserves the source FEN in move history.
    """
    game = GameController(white_engine=white, black_engine=black,
                          fen=fen, max_plies=max_plies)
    summary = game.run_ai_vs_ai(time_limit=limit)
    board = game.board.get_chess_board()  # includes actual move stack for PGN
    return summary, board


def write_pgn(board, path, white_name, black_name, summary):
    """Write all moves and their actual termination reason, including cap/error."""
    try:
        game = chess.pgn.Game.from_board(board)
        game.headers["White"] = white_name
        game.headers["Black"] = black_name
        game.headers["Result"] = summary["result"]
        game.headers["Termination"] = summary["termination"]
        if summary.get("error"):
            game.headers["Error"] = summary["error"][:180]
        with open(path, "w", encoding="utf-8") as f:
            f.write(str(game))
        return True
    except Exception:
        return False


def run_group(group, games, limit, cfg, seed, openings, pgn_dir):
    if games < 1:
        raise ValueError("games must be positive")
    a_kind, b_kind = GROUPS[group]
    rows = []
    for i in range(games):
        # Set the seed BEFORE engine creation; note that wall-clock search
        # deadlines can still make full move-by-move reproducibility imperfect.
        game_seed = seed + i
        random.seed(game_seed)
        a, b = make_engine(a_kind, cfg), make_engine(b_kind, cfg)
        opening_index, a_white = pairing(i, len(openings))
        fen = openings[opening_index]
        white, black = (a, b) if a_white else (b, a)
        white_kind = a_kind if a_white else b_kind
        black_kind = b_kind if a_white else a_kind
        summary, board = play(white, black, fen, limit)
        pgn_path = os.path.join(pgn_dir, "%s_game%02d.pgn" % (group, i + 1))
        wrote = write_pgn(board, pgn_path, white_kind, black_kind, summary)
        rows.append({
            "group": group,
            "game_id": i + 1,
            "opening_id": opening_index + 1,
            "opening_fen": fen,
            "white": white_kind,
            "black": black_kind,
            "result": summary["result"],
            "termination": summary["termination"],
            "plies": summary["plies"],
            "nodes_w": summary["white_nodes"],
            "nodes_b": summary["black_nodes"],
            "ms_w": summary["white_ms"],
            "ms_b": summary["black_ms"],
            "seed": game_seed,
            "error": summary.get("error", ""),
            "pgn": os.path.basename(pgn_path) if wrote else "",
        })
        print("  %s 第%d局 开局%d %s(白) vs %s(黑) → %s [%s]，%d 半回合"
              % (group, i + 1, opening_index + 1, white_kind, black_kind,
                 summary["result"], summary["termination"], summary["plies"]),
              flush=True)
    score = sum(result_points(r["result"], r["white"] == b_kind) for r in rows)
    errors = sum(r["termination"] == "engine_error" for r in rows)
    caps = sum(r["termination"] == "ply_limit" for r in rows)
    print("  %s：%s 得分 %.1f/%d (%.1f%%)；engine_error=%d，ply_limit=%d\n"
          % (group, b_kind, score, games, 100 * score / games, errors, caps),
          flush=True)
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description="G6 改进版 MCTS 验证（成对开局/正确记账）")
    parser.add_argument("--group", default="G6A", choices=list(GROUPS) + ["all"])
    parser.add_argument("--games", type=int, default=20)
    parser.add_argument("--time", type=float, default=1.0, help="两方相同每步秒数")
    parser.add_argument("--seed", type=int, default=20261126)
    parser.add_argument("--openings", default="tuned", choices=("tuned", "heldout"))
    parser.add_argument("--out-dir", default=os.path.join(ROOT, "experiments", "results"))
    parser.add_argument("--pgn-dir", default=os.path.join(ROOT, "experiments", "pgn"))
    args = parser.parse_args(argv)
    if args.games < 1 or args.time <= 0:
        parser.error("--games and --time must be positive")
    cfg = load_config()
    groups = list(GROUPS) if args.group == "all" else [args.group]
    openings = OPENINGS_TUNED if args.openings == "tuned" else OPENINGS_HELDOUT
    os.makedirs(args.out_dir, exist_ok=True)
    stamp = _time.strftime("%Y%m%d_%H%M%S")
    pgn_dir = os.path.join(args.pgn_dir, "run_%s" % stamp)
    os.makedirs(pgn_dir, exist_ok=True)
    for group in groups:
        rows = run_group(group, args.games, args.time, cfg, args.seed, openings, pgn_dir)
        path = os.path.join(args.out_dir, "g6_%s_%s.csv" % (group.lower(), stamp))
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        print("CSV →", path, flush=True)
    print("PGN →", pgn_dir, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
