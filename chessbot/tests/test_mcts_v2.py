"""MCTS-v2 的回归测试：接口、战术正确性、性能门槛、v1/v2 可切换。"""

import time

import chess
import pytest

from src.config_loader import load_config
from src.engine import build_engine

MATE_IN_ONE = "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1"
MIDDLEGAME = "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"


def _engine(variant, **overrides):
    cfg = load_config()
    cfg["mcts"] = dict(cfg.get("mcts") or {})
    cfg["mcts"]["variant"] = variant
    cfg["mcts"].update(overrides)
    return build_engine("MCTS", cfg=cfg)


def test_v2_returns_five_fields_and_leaves_board_untouched():
    engine = _engine("v2")
    board = chess.Board(MIDDLEGAME)
    before = board.fen()
    result = engine.choose(board, time_limit=0.3)
    assert set(result) >= {"move", "score", "depth", "nodes", "ms"}
    assert chess.Move.from_uci(result["move"]) in chess.Board(before).legal_moves
    assert board.fen() == before
    assert result["nodes"] > 0 and result["ms"] >= 0


def test_v2_plays_mate_in_one():
    engine = _engine("v2")
    board = chess.Board(MATE_IN_ONE)
    result = engine.choose(board, time_limit=0.3)
    board.push(chess.Move.from_uci(result["move"]))
    assert board.is_checkmate()


def test_v2_respects_the_time_budget():
    """v2 现在把预算花在根节点的浅层 αβ 上（不是纯模拟），所以用"是否超时"来卡。

    历史：纯模拟版 v2 每 1 s 能跑 390 次模拟（v1 只有 63 次），
    但把叶值换成 αβ 之后 nodes 的含义变了，不再拿模拟数做断言。
    """
    v2 = _engine("v2")
    board = chess.Board(MIDDLEGAME)
    for budget in (0.3, 0.8):
        result = v2.choose(board.copy(), time_limit=budget)
        assert result["ms"] <= budget * 1000 + 400, (
            "预算 %.1f s，实际用了 %d ms" % (budget, result["ms"]))
        assert chess.Move.from_uci(result["move"]) in board.legal_moves


def test_v2_simulation_rate_beats_v1_when_leaf_is_static():
    """把叶值退回静态评估（leaf_depth=0, root_qs=false）时，吞吐必须是 v1 的数倍。

    这条守的是"工程修复"本身：去掉三次重复判定、不存棋谱栈之后，
    纯模拟版每秒能跑的模拟次数应显著高于原版。
    """
    v1 = _engine("v1")
    v2 = _engine("v2", leaf_depth=0, leaf_qs=False, root_qs=False, root_depth=2)
    board = chess.Board(MIDDLEGAME)
    n1 = v1.choose(board.copy(), time_limit=0.6)["nodes"]
    n2 = v2.choose(board.copy(), time_limit=0.6)["nodes"]
    assert n2 > 2 * n1, "v2 只有 %d 次模拟，v1 有 %d 次，性能修复没生效" % (n2, n1)


def test_variant_switch_selects_module():
    assert _engine("v1").evaluator_source == "src.mcts"
    assert _engine("v2").evaluator_source == "src.mcts_v2"


def test_tactical_guard_can_be_disabled():
    engine = _engine("v2", tactical_guard=False)
    result = engine.choose(chess.Board(MIDDLEGAME), time_limit=0.2)
    assert chess.Move.from_uci(result["move"]) in chess.Board(MIDDLEGAME).legal_moves
