"""Targeted regressions for the 2026-11-26 tactical MCTS integration.

Run from chessbot/: pytest -q tests/test_mcts_v2_logic.py
"""
import time

import chess
import pytest

from src import mcts_v2


def _child(parent, uci):
    board = parent.board.copy(stack=False)
    move = chess.Move.from_uci(uci)
    assert move in board.legal_moves
    board.push(move)
    return mcts_v2._Node(board, move=move, parent=parent, prior=0.5)


def test_opponent_node_minimizes_root_player_reward():
    root = mcts_v2._Node(chess.Board())
    opponent = _child(root, "e2e4")
    good_for_root = _child(opponent, "e7e5")
    bad_for_root = _child(opponent, "g8f6")
    root.children, root.untried = [opponent], []
    opponent.children, opponent.untried = [good_for_root, bad_for_root], []
    for node in (good_for_root, bad_for_root):
        node.untried = []
        node.visits = 10
    good_for_root.value = 9.0
    bad_for_root.value = 1.0
    opponent.visits = 20
    root.visits = 20
    engine = mcts_v2.MCTS(c=0.001)
    assert engine._select(root) is bad_for_root


def test_internal_node_with_existing_child_can_still_expand():
    root = mcts_v2._Node(chess.Board())
    opponent = _child(root, "e2e4")
    already_expanded = _child(opponent, "e7e5")
    root.children, root.untried = [opponent], []
    opponent.children = [already_expanded]
    opponent.untried.remove(already_expanded.move)
    assert opponent.untried  # many Black replies remain
    engine = mcts_v2.MCTS()
    assert engine._select(root) is opponent
    expanded = engine._expand(opponent)
    assert expanded.parent is opponent
    assert expanded.prior > 0.0
    assert expanded.move != already_expanded.move


def test_check_at_leaf_searches_evasions_even_when_qsearch_disabled(monkeypatch):
    # Black rook checks e1; White has legal ways to answer.
    board = chess.Board("4k3/8/8/8/8/8/4r3/4K3 w - - 0 1")
    assert board.is_check() and list(board.legal_moves)

    def checked_eval(position):
        if position.is_check():
            raise AssertionError("stand-pat evaluation while in check")
        return 0

    monkeypatch.setattr(mcts_v2, "_eval_side", checked_eval)
    assert isinstance(mcts_v2._alpha_beta(board, 0, -mcts_v2.INF,
                                           mcts_v2.INF, use_qs=False), int)


def test_root_candidates_survive_partial_deep_timeout(monkeypatch):
    board = chess.Board()
    moves = list(board.legal_moves)[:3]
    completed = 0

    def fake_search(position, depth, alpha, beta, **kwargs):
        nonlocal completed
        if depth == 1:
            return 0
        completed += 1
        if completed > 1:
            raise mcts_v2._Timeout
        return -200

    monkeypatch.setattr(mcts_v2, "_alpha_beta", fake_search)
    engine = mcts_v2.MCTS(root_depth=3, max_root_depth=3,
                          root_candidates=3, tactical_guard=False)
    scores = engine._score_root(board, moves,
                                deadline=time.perf_counter() + 60, reserve=0)
    assert len(scores) == 3
    assert {m for _, m in scores} == set(moves)
    assert scores[0][0] == 200


def test_expired_deadline_rejects_leaf_evaluation():
    engine = mcts_v2.MCTS()
    with pytest.raises(mcts_v2._Timeout):
        engine._leaf_value(chess.Board(), chess.WHITE,
                           deadline=time.perf_counter() - 1)


def test_default_variant_is_still_v1():
    from src.config_loader import load_config
    from src.engine import build_engine
    cfg = load_config()
    assert cfg["mcts"]["variant"] == "v1"
    assert build_engine("MCTS", cfg=cfg).evaluator_source == "src.mcts"
