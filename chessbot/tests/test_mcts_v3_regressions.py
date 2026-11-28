"""Additional regression tests for the 2026-11-28 v3 integration patch.

Runs in the normal project environment with python-chess installed.
"""
import chess

from src.mcts_v3 import MCTS, _Node, _alpha_beta, _qsearch, MATE, INF


def test_root_candidates_do_not_get_reexpanded(monkeypatch):
    engine = MCTS(simulations=12, root_candidates=2, tactical_guard=False,
                  root_depth=2, max_root_depth=2, leaf_depth=0)
    board = chess.Board()
    moves = list(board.legal_moves)
    chosen = moves[:2]
    monkeypatch.setattr(engine, "_score_root", lambda *_: (
        [], [(50, chosen[0]), (40, chosen[1])], 1))
    monkeypatch.setattr(engine, "_leaf_value", lambda *_args, **_kw: 0.5)
    captured = []
    monkeypatch.setattr(engine, "_store_cache", lambda _b, root: captured.append(root))

    result = engine.choose(board, time_limit=2.0)
    assert result["nodes"] == 12
    assert captured
    root = captured[0]
    assert root.untried == []
    assert len(root.children) == 2
    assert [node.move for node in root.children] == chosen
    assert len(set(child.move for child in root.children)) == 2
    assert all(child.prior > 0 for child in root.children)


def test_internal_expansion_keeps_positive_puct_prior():
    board = chess.Board()
    node = _Node(board)
    engine = MCTS()
    a = engine._expand(node)
    b = engine._expand(node)
    assert a.prior > 0 and b.prior > 0
    assert abs(a.prior - b.prior) < 1e-12


def test_qsearch_at_cap_must_consider_legal_check_evasions(monkeypatch):
    # Black queen checks white king; the direct static score is deliberately
    # different from evaluating any legal evasion.
    board = chess.Board("4k3/8/8/8/8/8/8/1q2K3 w - - 0 1")
    assert board.is_check() and list(board.legal_moves)
    import src.mcts_v3 as mod
    monkeypatch.setattr(mod, "_eval_side", lambda b: 123 if b.turn else -99)
    score = _qsearch(board, -INF, INF, depth=2, max_depth=2)
    assert score == 99


def test_alpha_beta_depth_zero_detects_checkmate_without_qs():
    board = chess.Board()
    for uci in ("f2f3", "e7e5", "g2g4", "d8h4"):
        board.push_uci(uci)
    assert board.is_checkmate()
    assert _alpha_beta(board, 0, -INF, INF, ply=2, use_qs=False) == -MATE + 2


def test_alpha_beta_depth_zero_detects_stalemate_without_qs():
    board = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert board.is_stalemate()
    assert _alpha_beta(board, 0, -INF, INF, use_qs=False) == 0


def test_g6_pgn_call_names_actual_v3_variant_and_swaps_colors(monkeypatch, tmp_path):
    import tools.g6_benchmark as g6
    monkeypatch.setattr(g6, "make_engine", lambda kind, cfg: kind)
    monkeypatch.setattr(g6, "play", lambda *_args: (
        "1-0", 2, 1, 2, 3, 4, "", chess.Board()))
    monkeypatch.setattr(g6, "termination_reason", lambda *_args: "checkmate")
    calls = []
    monkeypatch.setattr(g6, "write_pgn", lambda *args: calls.append(args) or True)
    monkeypatch.setattr(g6, "OVERRIDES", {"variant": "v3"})

    rows = g6.run_group("G6C", 2, 0.1, {}, 20261128,
                        [chess.STARTING_FEN], str(tmp_path))
    assert len(rows) == 2
    assert [(r["white"], r["black"]) for r in rows] == [
        ("v3", "L3"), ("L3", "v3")]
    assert [len(args) for args in calls] == [5, 5]
    assert [(args[2], args[3]) for args in calls] == [
        ("v3", "L3"), ("L3", "v3")]


def test_g6_illegal_engine_move_is_an_error():
    import tools.g6_benchmark as g6

    class Illegal:
        def choose(self, *_args, **_kwargs):
            return {"move": "a1a8", "nodes": 1, "ms": 1}

    result, _plies, *_rest = g6.play(
        Illegal(), Illegal(), chess.STARTING_FEN, 0.1, max_plies=2)
    assert result == "error"
