"""Session layer for the ChessMind web app.

This module is the bridge between the browser front-end and the existing
engine/game stack (``src/game.py`` + ``src/engine.py``).  It owns *one* live
game and converts it into plain JSON-friendly dictionaries.  No chess rules
are implemented here.

The public surface is intentionally small::

    session = WebSession()
    session.new_game(mode="h2m", white={"kind": "human"}, black={"kind": "engine", "level": "L2"})
    session.play_human("e2e4")
    session.play_ai()
    session.state()

Every method returns the same fully-materialised snapshot so the browser never
has to stitch partial updates together.
"""

from __future__ import annotations

import chess
import time

from .board import ChessBoard
from .engine import LEVEL_LABELS, build_engine, normalize_level
from .game import GameController

# Human-readable names for the four bots shown in the UI.
LEVEL_BLURBS = {
    "L1": "Minimax · depth 2 · no pruning",
    "L2": "Alpha-beta · depth 3 · MVV-LVA ordering",
    "L3": "Negamax + TT + quiescence · depth 5",
    "CUSTOM": "Enhanced Alpha-Beta · iterative deepening · depth up to 6",
}

VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3,
         chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}

TERMINATION_LABELS = {
    "checkmate": "Checkmate",
    "stalemate": "Stalemate",
    "insufficient_material": "Insufficient material",
    "seventyfive_moves": "75-move rule",
    "fivefold_repetition": "Fivefold repetition",
    "fifty_moves": "50-move rule",
    "threefold_repetition": "Threefold repetition",
    "ply_limit": "Move cap reached",
    "resign": "Resignation",
    "engine_error": "Engine error",
    "rules": "Draw by rule",
}

# Engines are stateless between ``choose`` calls, so one instance per level can
# serve the whole session without rebuilding its evaluator / cached weights.
_ENGINE_CACHE: dict[str, object] = {}


def get_engine(level: str):
    key = normalize_level(level)
    engine = _ENGINE_CACHE.get(key)
    if engine is None:
        engine = build_engine(key)
        _ENGINE_CACHE[key] = engine
    return engine


def _player_spec(kind: str, level: str | None) -> dict:
    if kind == "human":
        return {"kind": "human", "level": None, "label": "Human"}
    level = normalize_level(level or "L2")
    if level not in LEVEL_LABELS:
        raise ValueError("not a selectable GUI engine: %s" % level)
    return {"kind": "engine", "level": level, "label": LEVEL_LABELS[level]}


class WebSession:
    """One interactive game plus its presentation metadata."""

    def __init__(self) -> None:
        self.controller: GameController | None = None
        self.mode = "h2m"
        self.players: dict[str, dict] = {}
        self.starting_fen = chess.STARTING_FEN
        self.resigned_by: str | None = None
        self.created_at = time.time()
        self.last_move_time_ms = 0
        self._game_id = 0
        self.new_game(
            mode="h2m",
            white={"kind": "human"},
            black={"kind": "engine", "level": "L2"},
        )

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #
    def new_game(self, *, mode: str, white: dict, black: dict,
                 fen: str | None = None) -> dict:
        mode = "m2m" if str(mode).lower() == "m2m" else "h2m"
        white_spec = _player_spec(white.get("kind", "human"), white.get("level"))
        black_spec = _player_spec(black.get("kind", "engine"), black.get("level"))

        if mode == "m2m":
            if white_spec["kind"] != "engine":
                white_spec = _player_spec("engine", white.get("level") or "L1")
            if black_spec["kind"] != "engine":
                black_spec = _player_spec("engine", black.get("level") or "L2")
        else:
            # Exactly one human side; default to White if the caller is creative.
            if white_spec["kind"] == "human" and black_spec["kind"] == "human":
                black_spec = _player_spec("engine", "L2")
            if white_spec["kind"] != "human" and black_spec["kind"] != "human":
                white_spec = _player_spec("human", None)

        start_fen = fen or chess.STARTING_FEN
        # Validate before mutating anything.
        ChessBoard(start_fen)

        white_engine = (get_engine(white_spec["level"])
                        if white_spec["kind"] == "engine" else None)
        black_engine = (get_engine(black_spec["level"])
                        if black_spec["kind"] == "engine" else None)
        self.controller = GameController(white_engine, black_engine,
                                         fen=start_fen, max_plies=240)
        self.mode = mode
        self.players = {"white": white_spec, "black": black_spec}
        self.starting_fen = start_fen
        self.resigned_by = None
        self.created_at = time.time()
        self.last_move_time_ms = 0
        self._game_id += 1
        return self.state()

    # ------------------------------------------------------------------ #
    # Moves
    # ------------------------------------------------------------------ #
    @property
    def turn(self) -> str:
        return "w" if self.controller.turn else "b"

    def side_to_move(self) -> str:
        return "white" if self.controller.turn else "black"

    def human_side(self) -> str | None:
        for side, spec in self.players.items():
            if spec["kind"] == "human":
                return side
        return None

    def is_human_turn(self) -> bool:
        side = self.side_to_move()
        return self.players[side]["kind"] == "human" and not self.is_finished()

    def play_human(self, uci: str) -> dict:
        if self.controller is None:
            raise ValueError("no active game")
        if self.is_finished():
            raise ValueError("the game is already over")
        if not self.is_human_turn():
            raise ValueError("not the human player's turn")
        if not isinstance(uci, str) or len(uci) not in (4, 5):
            raise ValueError("moves must be UCI strings like 'e2e4'")
        if not self.controller.make_uci_move(uci):
            raise ValueError("illegal move: %s" % uci)
        self.last_move_time_ms = 0
        return self.state()

    def play_ai(self, time_limit: float | None = None) -> dict:
        """Let the engine whose turn it is move once. Returns the new state."""
        if self.controller is None:
            raise ValueError("no active game")
        side = self.side_to_move()
        if self.players[side]["kind"] != "engine":
            raise ValueError("it is the human player's turn")
        if self.is_finished():
            raise ValueError("the game is already over")
        started = time.perf_counter()
        record = self.controller.play_engine_turn(time_limit=time_limit)
        self.last_move_time_ms = int((time.perf_counter() - started) * 1000)
        state = self.state()
        state["last_engine_record"] = record
        return state

    def undo(self, plies: int = 2) -> dict:
        if self.controller is None:
            raise ValueError("no active game")
        plies = max(1, min(int(plies), len(self.controller.move_records)))
        if not self.controller.move_records:
            raise ValueError("nothing to undo")
        if self.resigned_by:
            self.resigned_by = None
            # A resignation has no board move to undo; simply resume.
            return self.state()
        self.controller.undo_move(plies)
        return self.state()

    def resign(self, side: str | None = None) -> dict:
        if self.controller is None:
            raise ValueError("no active game")
        if self.is_finished():
            return self.state()
        side = side or self.human_side() or self.side_to_move()
        self.resigned_by = side
        return self.state()

    # ------------------------------------------------------------------ #
    # Status helpers
    # ------------------------------------------------------------------ #
    def is_finished(self) -> bool:
        if self.controller is None:
            return True
        return bool(self.resigned_by) or self.controller.is_finished()

    def _outcome(self) -> tuple[str | None, str | None, str]:
        """Return (result, winner, termination_key) for the current game."""
        assert self.controller is not None
        if self.resigned_by:
            result = "0-1" if self.resigned_by == "white" else "1-0"
            return result, ("black" if result == "0-1" else "white"), "resign"
        summary = self.controller.get_summary()
        if not summary["finished"]:
            return None, None, "in_progress"
        result = summary["result"]
        winner = {"1-0": "white", "0-1": "black"}.get(result)
        if summary.get("error"):
            return result, winner, "engine_error"
        if summary.get("termination") == "ply_limit":
            return result, winner, "ply_limit"
        board = self.controller.board.get_chess_board()
        outcome = board.outcome(claim_draw=True)
        if outcome is not None:
            name = outcome.termination.name.lower()
            return result, winner, name
        return result, winner, "rules"

    def _check_square(self) -> str | None:
        assert self.controller is not None
        board = self.controller.board.get_chess_board()
        if not board.is_check():
            return None
        king = board.king(board.turn)
        return chess.square_name(king) if king is not None else None

    def _legal_moves(self) -> dict[str, list[str]]:
        assert self.controller is not None
        if self.is_finished():
            return {}
        board = self.controller.board
        position = board.get_chess_board()
        legal = {}
        for square in chess.SQUARES:
            piece = position.piece_at(square)
            if piece is None or piece.color != position.turn:
                continue
            name = chess.square_name(square)
            dests = board.moves_from(name)
            if dests:
                legal[name] = dests
        return legal

    def _captures(self) -> dict[str, list[str]]:
        """Black pieces taken by White, and vice versa, replayed from the start."""
        assert self.controller is not None
        captured = {"white": [], "black": []}
        replay = chess.Board(self.starting_fen)
        for record in self.controller.move_records:
            try:
                move = chess.Move.from_uci(record["uci"])
            except ValueError:
                continue
            if move not in replay.legal_moves:
                break
            victim = replay.piece_at(move.to_square)
            en_passant = (replay.ep_square is not None
                          and move.to_square == replay.ep_square
                          and replay.piece_at(move.from_square) is not None
                          and replay.piece_at(move.from_square).piece_type == chess.PAWN)
            if victim is not None:
                captured["white" if replay.turn == chess.WHITE else "black"].append(
                    victim.symbol().lower())
            elif en_passant:
                captured["white" if replay.turn == chess.WHITE else "black"].append("p")
            replay.push(move)
        return captured

    def _material(self) -> dict:
        assert self.controller is not None
        board = self.controller.board.get_chess_board()
        counts = {"white": 0, "black": 0}
        for piece_type, value in VALUE.items():
            counts["white"] += value * len(board.pieces(piece_type, chess.WHITE))
            counts["black"] += value * len(board.pieces(piece_type, chess.BLACK))
        return {"white": counts["white"], "black": counts["black"],
                "diff": counts["white"] - counts["black"]}

    def _evaluation(self) -> dict:
        assert self.controller is not None
        result, _winner, termination = self._outcome()
        if termination == "checkmate" and result:
            cp = 100000 if result == "1-0" else -100000
            return {"cp": cp, "label": "MATE", "mate": True}
        try:
            from .evaluate import evaluate_white
            cp = int(evaluate_white(self.controller.board.get_chess_board()))
        except Exception:
            cp = self._material()["diff"] * 100
        return {"cp": cp, "label": ("%+.2f" % (cp / 100.0)), "mate": False}

    def _analysis(self) -> dict:
        """Static breakdown used by the analysis panel / position DNA."""
        assert self.controller is not None
        try:
            from .evaluate import evaluate_breakdown, load_weights
            parts = evaluate_breakdown(self.controller.board.get_chess_board(),
                                       load_weights())
            white_view = parts if self.controller.turn else {
                key: -value for key, value in parts.items()}
            return {"material": int(white_view["material"]),
                    "pst": int(white_view["pst"]),
                    "mobility": int(white_view["mobility"]),
                    "total": int(white_view["total"])}
        except Exception:
            return {"material": 0, "pst": 0, "mobility": 0, "total": 0}

    @staticmethod
    def _pgn(history: list[dict], result: str | None, players: dict) -> str:
        def name(side):
            spec = players[side]
            if spec["kind"] == "human":
                return "Human"
            return "ChessMind-%s" % spec["level"]

        lines = [
            '[Event "ChessMind Exhibition"]',
            '[Site "ChessMind Web Lab"]',
            '[White "%s"]' % name("white"),
            '[Black "%s"]' % name("black"),
            '[Result "%s"]' % (result or "*"),
        ]
        moves = []
        for index, record in enumerate(history):
            if index % 2 == 0:
                moves.append("%d. %s" % (index // 2 + 1, record["san"]))
            else:
                moves.append(record["san"])
        body = " ".join(moves)
        if result:
            body += " " + result
        return "\n".join(lines) + "\n\n" + body + "\n"

    # ------------------------------------------------------------------ #
    # Snapshot
    # ------------------------------------------------------------------ #
    def state(self, *, thinking: bool = False) -> dict:
        assert self.controller is not None
        board_matrix, _turn = self.controller.get_board()
        result, winner, termination = self._outcome()
        finished = self.is_finished()
        history = [dict(record) for record in self.controller.move_records]
        last = history[-1] if history else None
        evaluation = self._evaluation()
        return {
            "ok": True,
            "game": {
                "id": self._game_id,
                "mode": self.mode,
                "fen": self.controller.get_fen(),
                "board": board_matrix,
                "turn": self.turn,
                "side_to_move": self.side_to_move(),
                "status": "finished" if finished else "playing",
                "result": result,
                "winner": winner,
                "termination": termination,
                "termination_label": TERMINATION_LABELS.get(termination, termination),
                "error": self.controller.error,
                "check": self._check_square() is not None,
                "check_square": self._check_square(),
                "legal": self._legal_moves(),
                "last_move": ({"uci": last["uci"], "san": last["san"],
                               "from": last["uci"][:2], "to": last["uci"][2:4],
                               "color": last["color"]} if last else None),
                "history": history,
                "ply": len(history),
                "captured": self._captures(),
                "material": self._material(),
                "eval": evaluation,
                "analysis": self._analysis(),
                "players": self.players,
                "human_side": self.human_side(),
                "thinking": thinking,
                "resigned_by": self.resigned_by,
                "pgn": self._pgn(history, result, self.players),
                "started_at": self.created_at,
                "engine_levels": {key: {"label": LEVEL_LABELS[key],
                                        "blurb": LEVEL_BLURBS[key]}
                                  for key in LEVEL_LABELS},
            },
        }
