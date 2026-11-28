"""MCTS-v3 的回归测试：接口、战术、深度上报、重复局面惩罚、时间预算。"""

import chess
import pytest

from src.config_loader import load_config
from src.engine import build_engine

MATE_IN_ONE = "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1"
MIDDLEGAME = "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"
# 白方已经能把黑王困住、但也可以走一步重复局面的中局（用来测重复惩罚不崩）
REPEATABLE = "4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1"


def _engine(**overrides):
    cfg = load_config()
    cfg["mcts"] = dict(cfg.get("mcts") or {})
    cfg["mcts"]["variant"] = "v3"
    cfg["mcts"].update(overrides)
    return build_engine("MCTS", cfg=cfg)


def test_v3_five_fields_and_board_untouched():
    engine = _engine()
    board = chess.Board(MIDDLEGAME)
    before = board.fen()
    result = engine.choose(board, time_limit=0.4)
    assert set(result) >= {"move", "score", "depth", "nodes", "ms"}
    assert chess.Move.from_uci(result["move"]) in chess.Board(before).legal_moves
    assert board.fen() == before
    assert result["depth"] >= 1 and result["nodes"] >= 1


def test_v3_reports_root_search_depth():
    """depth 字段现在是"根搜索完成的深度"，1.0 s 预算下至少要能到 2。"""
    engine = _engine()
    result = engine.choose(chess.Board(MIDDLEGAME), time_limit=1.0)
    assert result["depth"] >= 2, "根搜索只到 %d 层" % result["depth"]


def test_v3_plays_mate_in_one():
    engine = _engine()
    board = chess.Board(MATE_IN_ONE)
    board.push(chess.Move.from_uci(engine.choose(board, time_limit=0.3)["move"]))
    assert board.is_checkmate()


def test_v3_respects_time_budget():
    engine = _engine()
    for budget in (0.3, 1.0):
        result = engine.choose(chess.Board(MIDDLEGAME), time_limit=budget)
        assert result["ms"] <= budget * 1000 + 400, (
            "预算 %.1f s，实际 %d ms" % (budget, result["ms"]))


def test_v3_variant_switch():
    engine = _engine()
    assert engine.evaluator_source == "src.mcts_v3"
    assert engine.describe().get("rep_penalty") is not None


def test_v3_ignores_repetition_penalty_when_zero():
    """rep_penalty=0 时不应报错，仍返回合法走法。"""
    engine = _engine(rep_penalty=0)
    result = engine.choose(chess.Board(REPEATABLE), time_limit=0.3)
    assert chess.Move.from_uci(result["move"]) in chess.Board(REPEATABLE).legal_moves
