"""Only the final v3 custom engine is exposed to the user."""
import chess
import pytest

from src.engine import LEVEL_LABELS, build_engine, EngineError, normalize_level
from src.config_loader import load_config
from src.game import GameController


def test_public_list_contains_only_one_custom_engine():
    assert list(LEVEL_LABELS) == ["L1", "L2", "L3", "CUSTOM"]
    assert "MCTS" not in LEVEL_LABELS
    assert "V3" not in LEVEL_LABELS
    assert normalize_level("自创") == "CUSTOM"
    assert normalize_level("v3") == "CUSTOM"


def test_final_custom_has_prior_only_profile():
    e = build_engine("CUSTOM")
    desc = e.describe()
    assert desc["engine"] == "CUSTOM"
    assert desc["variant"] == "v3"
    assert desc["evaluator"] == "src.mcts_v3"
    for k,v in {"selection":"prior", "use_mcts":False, "root_depth":3,
                "max_root_depth":6, "deep_top":8, "root_candidates":8,
                "rep_penalty":60}.items():
        assert desc[k] == v, (k, desc[k])
    assert e._impl.use_mcts is False


def test_custom_makes_legal_move_and_preserves_board():
    b=chess.Board("r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4")
    before=b.fen()
    r=build_engine("CUSTOM").choose(b, time_limit=0.25)
    assert set(r) == {"move", "score", "depth", "nodes", "ms"}
    assert chess.Move.from_uci(r["move"]) in b.legal_moves
    assert b.fen() == before
    assert r["nodes"] == 0  # Prior-only has no MCTS simulations


def test_game_controller_supports_custom():
    g=GameController.from_levels(white_level=None, black_level="CUSTOM")
    assert g.make_uci_move("e2e4")
    move=g.play_engine_turn(time_limit=0.25)
    assert move is not None, g.error
    assert move["source"] == "engine"
    assert len(g.move_records) == 2


def test_g3_legacy_mcts_remains_reproducible_but_hidden_from_ui():
    cfg=load_config()
    assert cfg["mcts"]["variant"] == "v1"
    original=build_engine("MCTS")
    assert original.describe()["variant"] == "v1"
    assert original.name == "MCTS"
    assert "MCTS" not in LEVEL_LABELS


def test_custom_missing_or_wrong_config_rejected():
    cfg=load_config()
    cfg.pop("custom_v3")
    with pytest.raises(EngineError, match="custom_v3"):
        build_engine("CUSTOM", cfg=cfg)
    cfg["custom_v3"]={"variant":"v3", "use_mcts":True, "selection":"hybrid"}
    with pytest.raises(EngineError, match="prior-only"):
        build_engine("CUSTOM", cfg=cfg)
