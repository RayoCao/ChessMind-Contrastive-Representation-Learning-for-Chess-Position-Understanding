"""针对 2026-11-27 代码审查的定点测试（每条对应一个被指出的问题）。

1. _select 在还有未展开走法时必须停下
2. _select 在对手回合最小化根玩家收益
3. _qsearch 被将军时搜应将、depth=0 先判终局
4. _deepen 不再深浅混排
5. rep_penalty 扣分后重排序（prior 才会生效）
6. prior-only（use_mcts=False）不跑 MCTS
7. G6 开局成对黑白互换
8. 引擎异常计为 error，不算和棋
"""

import importlib.util
import os
import sys

import chess
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.config_loader import load_config          # noqa: E402
from src.engine import build_engine                # noqa: E402
from src.mcts_v3 import MCTS, _Node, _qsearch, MATE  # noqa: E402

MIDDLEGAME = "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"


def make(**over):
    cfg = load_config()
    cfg["mcts"] = dict(cfg.get("mcts") or {})
    cfg["mcts"]["variant"] = "v3"
    cfg["mcts"].update(over)
    return build_engine("MCTS", cfg=cfg), cfg


def raw_mcts(**over):
    cfg = load_config().get("mcts") or {}
    cfg = dict(cfg)
    cfg.update(over)
    cfg.pop("variant", None)
    return MCTS(**cfg)


# 1) 还有未展开走法 → 必须停在原地（交给 _expand）
def test_select_stops_when_untried_moves_remain():
    mcts = raw_mcts()
    board = chess.Board(MIDDLEGAME)
    mcts._root_player = board.turn
    root = _Node(board)
    assert root.untried, "起始节点应当有未展开走法"
    assert mcts._select(root) is root


# 2) 对手回合应当最小化根玩家收益（对手的选择发生在子节点）
def test_select_minimizes_at_opponent_node():
    mcts = raw_mcts(c=0.001)
    board = chess.Board(MIDDLEGAME)
    mcts._root_player = board.turn               # 白方是根玩家
    root = _Node(board)
    root.untried = []
    only = chess.Move.from_uci("e2e4")
    root_child = _Node(chess.Board("4k3/8/8/8/8/8/8/4K2R b - - 0 1"), move=only,
                       parent=root, prior=0.5)
    root.children = [root_child]
    root.visits = 41
    # 对手（黑）回合：两个孙节点分别是"根玩家收益 0.9 / 0.1"
    good = _Node(chess.Board("4k3/8/8/8/8/8/8/4K2R w - - 0 1"), move=only,
                 parent=root_child, prior=0.5)
    bad = _Node(chess.Board("4k3/8/8/8/8/8/8/4K2R w - - 0 1"), move=only,
                parent=root_child, prior=0.5)
    good.visits, good.value = 10, 9.0
    bad.visits, bad.value = 10, 1.0
    root_child.children = [good, bad]
    root_child.untried = []
    root_child.visits = 21
    assert root_child.board.turn == chess.BLACK   # 轮到对手
    picked = mcts._select(root)
    assert picked is bad, "对手回合应当选让根玩家收益最低的分支"


# 3) qsearch 终局与应将
def test_qsearch_scores_checkmate_immediately():
    board = chess.Board("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1")
    board.push(chess.Move.from_uci("a1a8"))       # 一步杀
    assert board.is_checkmate()
    assert _qsearch(board, -10**9, 10**9) <= -MATE + 2


def test_qsearch_searches_evasions_when_in_check():
    """被将军时必须搜"全部应将"（含不吃子的王步），结果应等于各应将的最大值。"""
    board = chess.Board("4k3/8/8/8/8/8/8/1q2K3 w - - 0 1")   # 白王被后将
    assert board.is_check()
    evasions = list(board.legal_moves)
    assert evasions, "应当有应将"
    scores = []
    for move in evasions:
        board.push(move)
        try:
            scores.append(-_qsearch(board, -10**9, 10**9))
        finally:
            board.pop()
    best_evasion = max(scores)
    got = _qsearch(board, -10**9, 10**9)
    assert abs(got - best_evasion) <= 30, (
        "qsearch 返回 %d，但最佳应将值 %d —— 说明没有正确搜应将" % (got, best_evasion))


# 4) _deepen 不混排：关闭加深时返回的 deep 与输入一致，rest 为空
def test_deepen_does_not_mix_depths():
    mcts = raw_mcts(max_root_depth=3, root_depth=3)
    board = chess.Board(MIDDLEGAME)
    deep = [(10, chess.Move.from_uci("e2e4")), (5, chess.Move.from_uci("d2d4"))]
    out, rest, depth = mcts._deepen(board, deep, deadline=1e18, reserve=0.0)
    assert out == deep and rest == [] and depth == 3


# 5) rep_penalty 扣分后要重排序
def test_rep_penalty_resorts_candidates():
    mcts = raw_mcts(rep_penalty=60)
    board = chess.Board("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1")
    # 先制造一次重复：Ra1-a2, Ke8-d8, Ra2-a1, Kd8-e8 → 回到原局面（第 2 次）
    for san_move in ("a1a2", "e8d8", "a2a1", "d8e8"):
        board.push(chess.Move.from_uci(san_move))
    first = chess.Move.from_uci("a1a8")
    second = chess.Move.from_uci("e1f1")
    board.push(chess.Move.from_uci("a1a2"))
    board.pop()
    candidates = [(100, first), (90, second)]
    out = mcts._apply_rep_penalty(board, candidates)
    cps = [cp for cp, _ in out]
    assert cps == sorted(cps, reverse=True), "扣分后必须重新按分数排序"


# 6) prior-only 基线：不跑 MCTS
def test_prior_only_runs_no_simulations():
    engine, _ = make(selection="prior", use_mcts=False)
    result = engine.choose(chess.Board(MIDDLEGAME), time_limit=0.5)
    assert result["nodes"] == 0
    assert result["depth"] >= 1
    assert chess.Move.from_uci(result["move"]) in chess.Board(MIDDLEGAME).legal_moves


# 7) G6 开局成对互换
def test_g6_openings_pair_with_swapped_colors():
    spec = importlib.util.spec_from_file_location(
        "g6", os.path.join(ROOT, "tools", "g6_benchmark.py"))
    g6 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g6)
    openings = g6.OPENINGS_TUNED
    assert g6.opening_for(0, openings) == g6.opening_for(1, openings)
    assert g6.opening_for(0, openings) != g6.opening_for(2, openings)
    # 第 1 局与第 11 局不再是同一个开局（旧版 bug）
    assert g6.opening_for(0, openings) != g6.opening_for(10, openings)


# 8) 引擎异常记 error，不计和棋
def test_g6_engine_error_is_not_a_draw():
    spec = importlib.util.spec_from_file_location(
        "g6b", os.path.join(ROOT, "tools", "g6_benchmark.py"))
    g6 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g6)

    class Boom:
        def choose(self, board, time_limit=None):
            raise RuntimeError("boom")

    result, plies, *_rest = g6.play(Boom(), Boom(), chess.STARTING_FEN, 0.1, max_plies=10)
    assert result == "error"


# 9) 白黑耗时/节点归属不能反（白走完 → turn 变 False）
def test_g6_attribution_white_black_not_swapped():
    spec = importlib.util.spec_from_file_location(
        "g6c", os.path.join(ROOT, "tools", "g6_benchmark.py"))
    g6 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g6)

    class Stamp:
        """假引擎：每次都走第一个合法着，并上报固定的 nodes/ms。"""

        def __init__(self, tag, nodes, ms):
            self.tag, self.nodes, self.ms = tag, nodes, ms

        def choose(self, board, time_limit=None):
            move = next(iter(board.legal_moves))
            return {"move": move.uci(), "score": 0, "depth": 1,
                    "nodes": self.nodes, "ms": self.ms}

    white = Stamp("w", nodes=11, ms=100)
    black = Stamp("b", nodes=22, ms=200)
    result, plies, nw, nb, mw, mb, err, _board = g6.play(
        white, black, chess.STARTING_FEN, 0.1, max_plies=6)
    assert err == ""
    assert nw == 11 * 3 and mw == 100 * 3, "白方统计错了：nodes=%s ms=%s" % (nw, mw)
    assert nb == 22 * 3 and mb == 200 * 3, "黑方统计错了：nodes=%s ms=%s" % (nb, mb)
