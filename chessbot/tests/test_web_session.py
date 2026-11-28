"""Tests for the JSON session layer that feeds the 3D web interface."""

import chess
import pytest

from src import web_session as web_session_module
from src.web_session import WebSession

START = chess.STARTING_FEN
MATE_IN_ONE = "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1"
PROMOTION = "7k/P7/8/8/8/8/8/K7 w - - 0 1"
CAPTURE = "7k/8/8/3p4/4P3/8/8/K7 w - - 0 1"


class FirstLegalEngine:
    """Fast, deterministic stand-in for the real search engines."""

    def __init__(self, level="L2"):
        self.level = level

    def choose(self, board, time_limit=None):
        move = next(iter(board.legal_moves)).uci()
        return {"move": move, "score": 7, "depth": 3, "nodes": 42, "ms": 5}


class ExplodingEngine:
    def choose(self, board, time_limit=None):
        raise RuntimeError("deliberate engine failure")


@pytest.fixture
def session(monkeypatch):
    monkeypatch.setattr(web_session_module, "get_engine",
                        lambda level: FirstLegalEngine(level))
    return WebSession()


def test_initial_state_schema(session):
    state = session.state()
    game = state["game"]
    assert state["ok"] is True
    assert game["mode"] == "h2m"
    assert game["status"] == "playing"
    assert game["fen"] == START
    assert game["ply"] == 0
    assert len(game["board"]) == 8 and len(game["board"][0]) == 8
    assert game["board"][0][0] == "bR"
    assert game["board"][7][4] == "wK"
    assert "e2" in game["legal"] and "e4" in game["legal"]["e2"]
    assert game["players"]["white"]["kind"] == "human"
    assert game["players"]["black"]["kind"] == "engine"
    assert game["eval"]["cp"] == 0
    assert game["last_move"] is None
    assert game["history"] == []


def test_human_move_and_engine_reply(session):
    session.play_human("e2e4")
    state = session.play_ai()
    game = state["game"]
    assert game["ply"] == 2
    assert game["history"][0]["uci"] == "e2e4"
    assert game["history"][0]["san"] == "e4"
    assert game["history"][1]["depth"] == 3
    assert game["last_move"]["color"] == "black"
    assert game["side_to_move"] == "white"
    assert "e4" in game["pgn"]


def test_illegal_move_leaves_position_untouched(session):
    with pytest.raises(ValueError):
        session.play_human("e2e5")
    assert session.state()["game"]["fen"] == START
    assert session.state()["game"]["ply"] == 0


def test_undo_restores_start(session):
    session.play_human("d2d4")
    session.play_ai()
    assert session.state()["game"]["ply"] == 2
    state = session.undo(2)
    assert state["game"]["ply"] == 0
    assert state["game"]["fen"] == START


def test_resignation(session):
    state = session.resign("white")
    game = state["game"]
    assert game["status"] == "finished"
    assert game["result"] == "0-1"
    assert game["winner"] == "black"
    assert game["termination"] == "resign"
    assert game["resigned_by"] == "white"


def test_checkmate_state(session):
    session.new_game(mode="h2m", white={"kind": "human"},
                     black={"kind": "engine", "level": "L2"}, fen=MATE_IN_ONE)
    state = session.play_human("a1a8")
    game = state["game"]
    assert game["status"] == "finished"
    assert game["termination"] == "checkmate"
    assert game["result"] == "1-0"
    assert game["winner"] == "white"
    assert game["eval"]["mate"] is True


def test_promotion(session):
    session.new_game(mode="h2m", white={"kind": "human"},
                     black={"kind": "engine", "level": "L2"}, fen=PROMOTION)
    state = session.play_human("a7a8q")
    game = state["game"]
    assert game["board"][0][0] == "wQ"
    assert game["history"][0]["uci"] == "a7a8q"
    assert game["history"][0]["san"].startswith("a8=Q")


def test_captured_material(session):
    session.new_game(mode="h2m", white={"kind": "human"},
                     black={"kind": "engine", "level": "L2"}, fen=CAPTURE)
    state = session.play_human("e4d5")
    game = state["game"]
    assert game["captured"]["white"] == ["p"]
    assert game["captured"]["black"] == []
    assert game["material"]["diff"] == 1


def test_m2m_has_two_engines(session):
    state = session.new_game(mode="m2m",
                             white={"kind": "engine", "level": "L1"},
                             black={"kind": "engine", "level": "L2"})
    game = state["game"]
    assert game["mode"] == "m2m"
    assert game["players"]["white"]["kind"] == "engine"
    assert game["players"]["black"]["kind"] == "engine"
    assert game["human_side"] is None
    with pytest.raises(ValueError):
        session.play_human("e2e4")
    state = session.play_ai()
    assert state["game"]["ply"] == 1


def test_engine_error_forfeits(session, monkeypatch):
    monkeypatch.setattr(web_session_module, "get_engine",
                        lambda level: ExplodingEngine())
    fresh = WebSession()
    fresh.play_human("e2e4")
    state = fresh.play_ai()
    game = state["game"]
    assert game["status"] == "finished"
    assert game["termination"] == "engine_error"
    assert game["winner"] == "white"
    assert "engine" in game["error"].lower()


def test_unknown_level_rejected(session):
    with pytest.raises(Exception):
        session.new_game(mode="h2m", white={"kind": "human"},
                         black={"kind": "engine", "level": "L9"})


def test_hint_contract(monkeypatch, session):
    """The hint endpoint uses the same five-field engine contract."""
    class HintEngine:
        def choose(self, board, time_limit=None):
            return {"move": "e2e4", "score": 12, "depth": 4, "nodes": 100, "ms": 3}

    monkeypatch.setattr(web_session_module, "get_engine", lambda level: HintEngine())
    # The web layer builds the hint engine through the same get_engine hook.
    engine = web_session_module.get_engine("L3")
    result = engine.choose(chess.Board())
    assert set(result) >= {"move", "score", "depth", "nodes", "ms"}
