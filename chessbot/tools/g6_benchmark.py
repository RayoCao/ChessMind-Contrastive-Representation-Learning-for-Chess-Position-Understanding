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
import csv
import json
import random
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

# 由 --variant / --mcts 填，make_engine 读取（避免层层传参）
OVERRIDES = {}


def make_engine(kind, cfg):
    if kind in ("v1", "v2", "v2_noguard"):
        local = dict(cfg)
        local["mcts"] = dict(cfg.get("mcts") or {})
        local["mcts"]["variant"] = "v1" if kind == "v1" else OVERRIDES.get("variant", "v2")
        for key, value in OVERRIDES.items():
            if key != "variant":
                local["mcts"][key] = value
        if kind == "v2_noguard":
            # A no-guard ablation must stay no-guard even if CLI overrides are set.
            local["mcts"]["tactical_guard"] = False
        return build_engine("MCTS", cfg=local)
    return build_engine(kind, cfg=cfg)


def is_drawn(board, plies, max_plies=200):
    """显式判和，不用 is_game_over(claim_draw=True)。

    原因（2026-11-27 实测）：python-chess 的 can_claim_threefold_repetition()
    在"下一步走完才会三次重复"时也返回 True，于是对局会比真实终局早一步被判和，
    把本来还能赢的局面记成和棋。这里的口径是"盘面上已经三次重复"才算和。
    """
    return (board.is_stalemate() or board.is_insufficient_material()
            or board.is_seventyfive_moves() or board.is_fivefold_repetition()
            or board.is_fifty_moves() or board.is_repetition(3)
            or plies >= max_plies)


def play(white, black, fen, limit, max_plies=200):
    board = chess.Board(fen)
    plies = 0
    nodes_w = nodes_b = ms_w = ms_b = 0
    error = ""
    while plies < max_plies and not board.is_checkmate() and not is_drawn(board, plies):
        eng = white if board.turn else black
        try:
            r = eng.choose(board.copy(), time_limit=limit)
        except Exception as exc:                      # noqa: BLE001
            error = repr(exc)[:80]
            break
        if r["move"] is None:
            error = "engine returned no move"
            break
        try:
            if not isinstance(r, dict):
                raise TypeError("engine result must be a dict")
            for field in ("move", "score", "depth", "nodes", "ms"):
                if field not in r:
                    raise ValueError("missing engine field: %s" % field)
            # Validate all statistics before modifying the live board.
            nodes, elapsed = int(r["nodes"]), int(r["ms"])
            if nodes < 0 or elapsed < 0:
                raise ValueError("negative nodes/time")
            move = chess.Move.from_uci(r["move"])
            if move not in board.legal_moves:
                raise ValueError("engine returned illegal move %s" % move.uci())
            board.push(move)
        except Exception as exc:                      # noqa: BLE001
            error = "invalid engine result: %r" % exc
            break
        # push 之后 board.turn 已经换成对手：白方刚走完时 turn == BLACK(False)
        if not board.turn:
            nodes_w += nodes; ms_w += elapsed
        else:
            nodes_b += nodes; ms_b += elapsed
        plies += 1
    if error:
        # 引擎异常不能算成正常和棋（2026-11-27 修）
        return "error", plies, nodes_w, nodes_b, ms_w, ms_b, error, board
    if board.is_checkmate():
        result = "1-0" if board.turn == chess.BLACK else "0-1"
    else:
        result = "1/2-1/2"
    return result, plies, nodes_w, nodes_b, ms_w, ms_b, error, board


def termination_reason(board, plies, max_plies=200):
    """和棋到底为什么和：判死 / 逼和 / 子力不足 / 五十步 / 重复 / 到步数上限。

    python-chess 的 is_game_over(claim_draw=True) 还会因"七十五步"和"五次重复"
    自动终局，这两条也必须判，否则会被归成 other（2026-11-27 实测踩到）。
    """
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
    if board.is_repetition(2):
        return "twofold_repetition"
    return "other"


def write_pgn(board, path, white_name, black_name, result):
    try:
        game = chess.pgn.Game.from_board(board)
        game.headers["White"] = white_name
        game.headers["Black"] = black_name
        game.headers["Result"] = result
        with open(path, "w", encoding="utf-8") as f:
            f.write(str(game))
        return True
    except Exception:                                 # noqa: BLE001
        return False


def opening_for(game_index, openings):
    """第 game_index 局（0 基）用哪个开局。

    每两个连续对局用同一个开局、黑白互换；旧版用 `i % len` 导致第 1 局和第 11 局同色
    （2026-11-27 修）。
    """
    return openings[(game_index // 2) % len(openings)]



def load_openings_file(path):
    """Load an explicit set of distinct FEN positions for a new G6 test.

    Accept either a JSON array of FEN strings or the same `opening_fens`
    object used by the official G2 v2 opening configuration.
    """
    with open(path, "r", encoding="utf-8-sig") as handle:
        payload = json.load(handle)
    if isinstance(payload, dict):
        payload = payload.get("opening_fens")
    if not isinstance(payload, list) or not payload:
        raise ValueError("opening file must be a nonempty JSON array or contain 'opening_fens'")
    positions = []
    for i, fen in enumerate(payload, 1):
        if not isinstance(fen, str) or not fen.strip():
            raise ValueError(f"opening {i} must be a FEN string")
        board = chess.Board(fen)
        if not board.is_valid():
            raise ValueError(f"opening {i} is not a valid legal position: {fen}")
        positions.append(board.fen())
    if len(set(positions)) != len(positions):
        raise ValueError("opening file contains duplicate FEN positions")
    return positions


def check_distinct_pairs(games, openings):
    """Prevent accidentally counting the same opening/color pair twice.

    A deterministic engine may reproduce an identical PGN even if the Python
    global random seed changes. For N openings, test at most 2*N games.
    """
    if games < 1:
        raise ValueError("--games must be positive")
    if games % 2:
        raise ValueError("--games must be even for FEN/colour paired experiments")
    if games > 2 * len(openings):
        raise ValueError(
            f"{games} games with {len(openings)} openings would reuse an opening/color pair. "
            f"Use --games {2 * len(openings)} or provide at least {games // 2} "
            "distinct FENs via --opening-file. Changing --seed alone does not ensure a new game."
        )


def display_kind(kind):
    """Name the algorithm actually used in this experiment."""
    variant = str(OVERRIDES.get("variant", "v2"))
    if kind == "v1":
        return "v1"
    if kind == "v2_noguard":
        return variant + "_noguard"
    if kind == "v2":
        return variant
    return kind


def run_group(group, games, limit, cfg, seed, openings, pgn_dir):
    a_kind, b_kind = GROUPS[group]
    rows = []
    for i in range(games):
        # Each game is an independent trial: do not carry MCTS visit caches
        # from another game; make the random state reproducible.
        random.seed(int(seed) + i)
        a, b = make_engine(a_kind, cfg), make_engine(b_kind, cfg)
        # 每个开局成对出现、黑白互换（旧版按 i % len 取，第 1 局和第 11 局同色 —— 2026-11-27 修）
        fen = opening_for(i, openings)
        a_white = (i % 2 == 0)
        white, black = (a, b) if a_white else (b, a)
        result, plies, nw, nb, mw, mb, err, board = play(white, black, fen, limit)
        pgn_path = os.path.join(pgn_dir, "%s_game%02d.pgn" % (group, i + 1))
        white_label = display_kind(a_kind if a_white else b_kind)
        black_label = display_kind(b_kind if a_white else a_kind)
        wrote = write_pgn(board, pgn_path, white_label, black_label,
                          result if result != "error" else "*")
        rows.append({
            "group": group,
            "game_id": i + 1,
            "white": white_label,
            "black": black_label,
            "result": result,
            "termination": termination_reason(board, plies) if result != "error" else "engine_error",
            "plies": plies,
            "nodes_w": nw, "nodes_b": nb,
            "ms_w": mw, "ms_b": mb,
            "seed": seed,
            "game_seed": int(seed) + i,
            "opening_id": i // 2 + 1,
            "opening_fen": fen,
            "error": err,
            "pgn": os.path.basename(pgn_path) if wrote else "",
            "variant_b": OVERRIDES.get("variant", "v2"),
            "selection": OVERRIDES.get("selection", cfg.get("mcts", {}).get("selection", "")),
        })
        print("  %s 第%d局 %s(白) vs %s(黑) → %s（%s），%d 半回合"
              % (group, i + 1, rows[-1]["white"], rows[-1]["black"], result,
                 rows[-1]["termination"], plies), flush=True)

    valid = [r for r in rows if r["result"] != "error"]
    names = [display_kind(a_kind), display_kind(b_kind)]
    score = {name: 0.0 for name in names}
    for r in valid:
        if r["result"] == "1/2-1/2":
            for name in names:
                score[name] += 0.5
        else:
            winner = r["white"] if r["result"] == "1-0" else r["black"]
            score[winner] += 1.0
    dropped = len(rows) - len(valid)
    if valid:
        print("  %s：%s | %s（有效 %d 局；异常 %d 局）\n" % (
            group,
            "、".join("%s %.1f/%.0f%%" % (name, score[name], 100 * score[name] / len(valid))
                     for name in names),
            "配对结果", len(valid), dropped), flush=True)
    else:
        print("  %s：全部 %d 局异常，没有有效对局\n" % (group, dropped), flush=True)
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description="G6 改进版 MCTS 验证")
    parser.add_argument("--group", default="G6A", choices=list(GROUPS) + ["all"])
    parser.add_argument("--games", type=int, default=20)
    parser.add_argument("--time", type=float, default=1.0, help="每步秒数（同预算）")
    parser.add_argument("--seed", type=int, default=20261126)
    parser.add_argument("--openings", default="tuned", choices=("tuned", "heldout"))
    parser.add_argument("--opening-file", default=None,
                        help="JSON with distinct opening FENs (array or opening_fens object)")
    parser.add_argument("--out-dir", default=os.path.join(ROOT, "experiments", "results"))
    parser.add_argument("--pgn-dir", default=os.path.join(ROOT, "experiments", "pgn"))
    parser.add_argument("--variant", default="v2", choices=("v1", "v2", "v3"),
                        help="MCTS 一侧用哪一版实现")
    parser.add_argument("--mcts", nargs="*", default=[],
                        help="覆盖 mcts 配置，例如 --mcts selection=prior root_candidates=12")
    args = parser.parse_args(argv)

    OVERRIDES.clear()
    OVERRIDES["variant"] = args.variant
    for item in args.mcts:
        key, _, raw = item.partition("=")
        low = raw.strip().lower()
        if low in ("true", "false"):
            value = (low == "true")
        else:
            try:
                value = int(raw)
            except ValueError:
                try:
                    value = float(raw)
                except ValueError:
                    value = raw.strip()
        OVERRIDES[key.strip()] = value

    cfg = load_config()
    groups = list(GROUPS) if args.group == "all" else [args.group]
    openings = (load_openings_file(args.opening_file) if args.opening_file
                else OPENINGS_TUNED if args.openings == "tuned" else OPENINGS_HELDOUT)
    check_distinct_pairs(args.games, openings)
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
