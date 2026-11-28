"""GUI / final engine integration smoke tests (run in the chessbot directory)."""
import pytest
chess = pytest.importorskip("chess")

from src.engine import LEVEL_LABELS, build_engine
from src.web_session import WebSession


def test_gui_four_choices_and_final_engine():
    assert list(LEVEL_LABELS) == ["L1", "L2", "L3", "CUSTOM"]
    desc = build_engine("CUSTOM").describe()
    assert desc["variant"] == "v3"
    assert desc["selection"] == "prior"
    assert desc["use_mcts"] is False
    assert desc["max_root_depth"] == 6


def test_web_session_human_vs_custom_and_ai_move():
    session = WebSession()
    state = session.new_game(mode="h2m", white={"kind": "human"},
        black={"kind": "engine", "level": "CUSTOM"})
    assert state["game"]["players"]["black"]["level"] == "CUSTOM"
    state = session.play_human("e2e4")
    assert state["game"]["ply"] == 1
    state = session.play_ai(time_limit=0.1)
    assert state["game"]["ply"] == 2
    assert state["game"]["last_move"] is not None


def test_web_session_ai_vs_ai_custom():
    session = WebSession()
    state = session.new_game(mode="m2m", white={"kind": "engine", "level": "L1"},
        black={"kind": "engine", "level": "CUSTOM"})
    assert state["game"]["players"]["black"]["level"] == "CUSTOM"
    state = session.play_ai(time_limit=0.1)
    assert state["game"]["ply"] == 1


def test_tk_adapter_creates_custom_game():
    from src import backend
    assert backend.new_game({"mode": "h2m", "level": "CUSTOM", "human_white": True})
    assert backend.current_controller().engines[chess.BLACK] is not None
    assert backend.current_controller()._ui_level == "CUSTOM"
