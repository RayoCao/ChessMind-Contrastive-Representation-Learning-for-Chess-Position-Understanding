"""Self-supervised contrastive position encoder for ChessMind.

The module turns a ``chess.Board`` into a deterministic, normalized
hand-crafted feature vector (88 features), projects it through a small
linear network trained with InfoNCE, and exposes a few helpers used by
the web UI (``describe``, ``embed``, ``similarity``).

Everything here is pure Python + numpy + python-chess.  There is no
torch, no sklearn and no network access.  The projection matrix is
learned by ``tools/train_contrastive.py``; if the artifact is missing
the module degrades gracefully (``embed`` returns ``None``).  Set
``CHESSMIND_CONTRASTIVE_MODEL`` to override the default artifact path;
``clear_cache()`` forces the next load to hit disk again.

All features are written from White's point of view: a positive value
means the attribute favours White.  Values are clipped to [-1, 1].
"""

from __future__ import annotations

import json
import os
from typing import Any

import chess
import numpy as np

# ---------------------------------------------------------------------------
# Public constants
# ---------------------------------------------------------------------------

EMBED_DIM = 48
DEFAULT_TAU = 0.1

_GROUP_ORDER = (
    "material",
    "mobility",
    "king_safety",
    "pawn_structure",
    "activity",
    "center",
    "space",
    "tempo",
)

FEATURE_NAMES: tuple[str, ...] = (
    # --- material: White minus Black, normalized by the initial count -------
    "mat_pawn",
    "mat_knight",
    "mat_bishop",
    "mat_rook",
    "mat_queen",
    "mat_minor",
    "mat_major",
    "mat_total",
    # --- center: piece-square centralization and central control -----------
    "pst_pawn",
    "pst_knight",
    "pst_bishop",
    "pst_rook",
    "pst_queen",
    "center_control",
    "extended_center_control",
    "center_occupancy",
    "center_pawn_duel",
    "central_file_rooks",
    "knight_center_distance",
    "center_control_ratio",
    "center_pawn_attacks",
    "center_extended_occupancy",
    # --- mobility: pseudo-legal attacks per piece type, White minus Black --
    "mob_pawn",
    "mob_knight",
    "mob_bishop",
    "mob_rook",
    "mob_queen",
    "mob_king",
    "mob_minor",
    "mob_major",
    "mob_total",
    "mob_piece_avg",
    # --- king safety: White advantage in shelter / exposure ----------------
    "ks_pawn_shield",
    "ks_pawn_shield_2",
    "ks_castling_rights",
    "ks_castled",
    "ks_open_file",
    "ks_semi_open_file",
    "ks_zone_attackers",
    "ks_zone_attacks",
    "ks_defenders",
    "ks_queen_pressure",
    "ks_rook_pressure",
    "ks_king_center_distance",
    "ks_king_exposure",
    "ks_enemy_storm",
    "ks_king_escape",
    "ks_pawns_near_king",
    # --- pawn structure: White structural advantage ------------------------
    "ps_doubled",
    "ps_isolated",
    "ps_passed",
    "ps_backward",
    "ps_connected",
    "ps_islands",
    "ps_phalanx",
    "ps_advanced",
    "ps_passer_advance",
    "ps_passed_seventh",
    "ps_weak",
    "ps_blocked",
    "ps_lever",
    "ps_supported",
    # --- piece activity -----------------------------------------------------
    "act_bishop_pair",
    "act_rooks_open",
    "act_rooks_semi_open",
    "act_rooks_seventh",
    "act_knight_outposts",
    "act_developed_minors",
    "act_developed_queen",
    "act_connected_rooks",
    "act_active_pieces",
    "act_passive_pieces",
    "act_bishops_long_diagonal",
    "act_queen_open_file",
    "act_advanced_knights",
    "act_enemy_half",
    "act_battery",
    "act_attacked_minors",
    # --- space --------------------------------------------------------------
    "space_pawn",
    "space_piece",
    "space_kingside",
    "space_queenside",
    "space_center_presence",
    "space_open_center",
    "space_pawn_reach",
    "space_advanced_pawns",
    # --- tempo --------------------------------------------------------------
    "tempo_side_to_move",
    "tempo_in_check",
)

# Group of every feature, in the same order as FEATURE_NAMES.
FEATURE_GROUPS: tuple[str, ...] = (
    ("material",) * 8
    + ("center",) * 14
    + ("mobility",) * 10
    + ("king_safety",) * 16
    + ("pawn_structure",) * 14
    + ("activity",) * 16
    + ("space",) * 8
    + ("tempo",) * 2
)

assert len(FEATURE_NAMES) == len(FEATURE_GROUPS) == 88
assert set(FEATURE_GROUPS) == set(_GROUP_ORDER)

# Index of each feature, handy for the trainer and for tests.
FEATURE_INDEX: dict[str, int] = {name: i for i, name in enumerate(FEATURE_NAMES)}

# ---------------------------------------------------------------------------
# Bitboard / lookup constants (built once at import time)
# ---------------------------------------------------------------------------

_PIECE_TYPES = (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.KING)

_MATERIAL_VALUE = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}

_MOBILITY_MAX = {
    chess.PAWN: 2,
    chess.KNIGHT: 8,
    chess.BISHOP: 13,
    chess.ROOK: 14,
    chess.QUEEN: 27,
    chess.KING: 8,
}


def _bitmask(squares: list[int]) -> int:
    out = 0
    for square in squares:
        out |= 1 << square
    return out


_CENTER_MASK = int(chess.BB_CENTER)  # d4, e4, d5, e5
_EXT_CENTER_MASK = _bitmask([
    chess.square(file_index, rank)
    for file_index in range(2, 6)
    for rank in range(2, 6)
])
_D4_E4_MASK = _bitmask([chess.D4, chess.E4])
_D5_E5_MASK = _bitmask([chess.D5, chess.E5])
_RANKS_5_8 = _bitmask([chess.square(f, r) for f in range(8) for r in range(4, 8)])
_RANKS_1_4 = _bitmask([chess.square(f, r) for f in range(8) for r in range(0, 4)])
_FILES_FH = _bitmask([chess.square(f, r) for f in range(5, 8) for r in range(8)])
_FILES_AC = _bitmask([chess.square(f, r) for f in range(0, 3) for r in range(8)])
_CENTER_FILES = (2, 3, 4, 5)  # c, d, e, f
_LONG_DIAGONALS = _bitmask(
    [chess.square(i, i) for i in range(8)]
    + [chess.square(i, 7 - i) for i in range(8)]
)

_KING_ZONE = [int(chess.BB_KING_ATTACKS[sq]) | (1 << sq) for sq in range(64)]
_CENTER_SCORE = [
    1.0 - max(abs(chess.square_file(sq) - 3.5), abs(chess.square_rank(sq) - 3.5)) / 3.5
    for sq in range(64)
]
_CENTER_DISTANCE = [
    max(abs(chess.square_file(sq) - 3.5), abs(chess.square_rank(sq) - 3.5))
    for sq in range(64)
]
_PAWN_PST_WHITE = [
    0.6 * _CENTER_SCORE[sq] + 0.4 * (chess.square_rank(sq) / 7.0)
    for sq in range(64)
]
_PAWN_PST_BLACK = [
    0.6 * _CENTER_SCORE[sq] + 0.4 * ((7 - chess.square_rank(sq)) / 7.0)
    for sq in range(64)
]

_CASTLED_SQUARES = {
    chess.WHITE: (chess.G1, chess.C1),
    chess.BLACK: (chess.G8, chess.C8),
}


def _clip(value: float) -> float:
    """Clip a feature to the documented [-1, 1] range."""
    if value > 1.0:
        return 1.0
    if value < -1.0:
        return -1.0
    return float(value)


# ---------------------------------------------------------------------------
# Raw feature extraction
# ---------------------------------------------------------------------------


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _king_pressure(pieces: list[int], king_square: int) -> float:
    """Closeness of enemy sliders to a king, in [0, 1] (closer = higher)."""
    if not pieces:
        return 0.0
    king_file = chess.square_file(king_square)
    king_rank = chess.square_rank(king_square)
    distance = min(
        max(abs(chess.square_file(sq) - king_file), abs(chess.square_rank(sq) - king_rank))
        for sq in pieces
    )
    return max(0.0, (7.0 - distance) / 7.0)


def _pawn_profile(
    pawns: list[int],
    enemy_pawns: list[int],
    color: bool,
    occupied: int,
) -> dict[str, float]:
    """Cheap pawn-structure statistics for one side.

    ``pawns`` and ``enemy_pawns`` are square lists, not bitboards, because
    the loops below need coordinates.  ``occupied`` is the full board
    occupancy and is only used for the blocked-pawn count.  No move
    generation is performed.
    """
    direction = 1 if color == chess.WHITE else -1
    enemy_bitboard = _bitmask(enemy_pawns)
    own_attack = 0
    enemy_attack = 0
    for sq in pawns:
        own_attack |= int(chess.BB_PAWN_ATTACKS[color][sq])
    for sq in enemy_pawns:
        enemy_attack |= int(chess.BB_PAWN_ATTACKS[not color][sq])

    own_by_file: list[list[int]] = [[] for _ in range(8)]
    enemy_by_file: list[list[int]] = [[] for _ in range(8)]
    for sq in pawns:
        own_by_file[chess.square_file(sq)].append(chess.square_rank(sq))
    for sq in enemy_pawns:
        enemy_by_file[chess.square_file(sq)].append(chess.square_rank(sq))

    doubled = 0
    isolated = 0
    for file_index in range(8):
        count = len(own_by_file[file_index])
        if count > 1:
            doubled += count - 1
        if count:
            left = len(own_by_file[file_index - 1]) if file_index > 0 else 0
            right = len(own_by_file[file_index + 1]) if file_index < 7 else 0
            if not left and not right:
                isolated += 1

    islands = 0
    previous = False
    for file_index in range(8):
        current = bool(own_by_file[file_index])
        if current and not previous:
            islands += 1
        previous = current

    passed = 0
    passed_advance = 0
    passed_seventh = 0
    backward = 0
    connected = 0
    phalanx = 0
    blocked = 0
    lever = 0
    supported = 0
    weak = 0
    advanced = 0

    for sq in pawns:
        file_index = chess.square_file(sq)
        rank = chess.square_rank(sq)

        # Passed pawn: no enemy pawn ahead on this or an adjacent file.
        is_passed = True
        for nearby_file in (file_index - 1, file_index, file_index + 1):
            if 0 <= nearby_file <= 7:
                for enemy_rank in enemy_by_file[nearby_file]:
                    if (color == chess.WHITE and enemy_rank > rank) or (
                        color == chess.BLACK and enemy_rank < rank
                    ):
                        is_passed = False
                        break
            if not is_passed:
                break
        if is_passed:
            passed += 1
            passed_advance += rank if color == chess.WHITE else (7 - rank)
            if (color == chess.WHITE and rank == 6) or (color == chess.BLACK and rank == 1):
                passed_seventh += 1

        # Support / targets on adjacent files.
        connected_here = False
        phalanx_here = False
        has_rear_support = False
        for nearby_file in (file_index - 1, file_index + 1):
            if not 0 <= nearby_file <= 7:
                continue
            for other_rank in own_by_file[nearby_file]:
                if abs(other_rank - rank) <= 1:
                    connected_here = True
                if other_rank == rank:
                    phalanx_here = True
                if (color == chess.WHITE and other_rank <= rank) or (
                    color == chess.BLACK and other_rank >= rank
                ):
                    has_rear_support = True
        connected += 1 if connected_here else 0
        phalanx += 1 if phalanx_here else 0

        # Backward: no friendly pawn at or behind on adjacent files and the
        # square directly in front is controlled by an enemy pawn.
        front_rank = rank + direction
        if 0 <= front_rank <= 7:
            front_square = chess.square(file_index, front_rank)
            if not has_rear_support and (enemy_attack >> front_square) & 1:
                backward += 1

        supported += 1 if (own_attack >> sq) & 1 else 0
        # A weakness: attacked by an enemy pawn and not defended by a pawn.
        weak += 1 if ((enemy_attack >> sq) & 1) and not ((own_attack >> sq) & 1) else 0
        if 0 <= front_rank <= 7:
            front_square = chess.square(file_index, front_rank)
            if (occupied >> front_square) & 1:
                blocked += 1
        if int(chess.BB_PAWN_ATTACKS[color][sq]) & enemy_bitboard:
            lever += 1
        if (color == chess.WHITE and rank >= 4) or (color == chess.BLACK and rank <= 3):
            advanced += 1

    return {
        "count": float(len(pawns)),
        "doubled": float(doubled),
        "isolated": float(isolated),
        "passed": float(passed),
        "backward": float(backward),
        "connected": float(connected),
        "islands": float(islands),
        "phalanx": float(phalanx),
        "advanced": float(advanced),
        "passed_advance": float(passed_advance),
        "passed_seventh": float(passed_seventh),
        "weak": float(weak),
        "blocked": float(blocked),
        "lever": float(lever),
        "supported": float(supported),
    }


def _king_profile(
    board: chess.Board,
    color: bool,
    king_square: int | None,
    color_pieces: dict[int, dict[int, list[int]]],
    attacks: dict[int, int],
    own_attack_union: int,
    enemy_attack_union: int,
    own_pawns: list[int],
    enemy_pawns: list[int],
    own_pawn_files: int,
    enemy_pawn_files: int,
) -> dict[str, float]:
    """King-shelter statistics for one side (higher is safer for this side)."""
    empty = {
        "shield": 0.0,
        "shield2": 0.0,
        "rights": 0.0,
        "castled": 0.0,
        "open_files": 0.0,
        "semi_open_files": 0.0,
        "attackers": 0.0,
        "zone_attacks": 0.0,
        "defenders": 0.0,
        "queen_pressure": 0.0,
        "rook_pressure": 0.0,
        "center_distance": 0.0,
        "exposure": 0.0,
        "enemy_storm": 0.0,
        "escape": 0.0,
        "pawns_near_king": 0.0,
    }
    if king_square is None:
        return empty

    enemy = not color
    direction = 1 if color == chess.WHITE else -1
    king_file = chess.square_file(king_square)
    king_rank = chess.square_rank(king_square)
    own_pawn_bb = _bitmask(own_pawns)
    zone = _KING_ZONE[king_square]

    shield = 0
    shield2 = 0
    pawns_near = 0
    king_files = [f for f in (king_file - 1, king_file, king_file + 1) if 0 <= f <= 7]
    for file_index in king_files:
        first_rank = king_rank + direction
        second_rank = king_rank + 2 * direction
        if 0 <= first_rank <= 7 and (own_pawn_bb >> chess.square(file_index, first_rank)) & 1:
            shield += 1
        if 0 <= second_rank <= 7 and (own_pawn_bb >> chess.square(file_index, second_rank)) & 1:
            shield2 += 1

    for sq in own_pawns:
        file_index = chess.square_file(sq)
        rank = chess.square_rank(sq)
        if max(abs(file_index - king_file), abs(rank - king_rank)) <= 2:
            pawns_near += 1

    open_files = sum(
        1 for f in king_files if not ((own_pawn_files >> f) & 1 or (enemy_pawn_files >> f) & 1)
    )
    semi_open_files = sum(
        1 for f in king_files if not ((own_pawn_files >> f) & 1) and ((enemy_pawn_files >> f) & 1)
    )

    attackers = 0
    defenders = 0
    for piece_type in _PIECE_TYPES:
        if piece_type != chess.KING:
            for sq in color_pieces[enemy][piece_type]:
                if attacks[sq] & zone:
                    attackers += 1
        if piece_type != chess.KING:
            for sq in color_pieces[color][piece_type]:
                if attacks[sq] & zone:
                    defenders += 1

    queen_pressure = _king_pressure(color_pieces[enemy][chess.QUEEN], king_square)
    rook_pressure = _king_pressure(color_pieces[enemy][chess.ROOK], king_square)

    enemy_storm = 0
    for sq in enemy_pawns:
        file_index = chess.square_file(sq)
        rank = chess.square_rank(sq)
        if abs(file_index - king_file) <= 2:
            if color == chess.WHITE and king_rank + 2 <= rank <= king_rank + 4:
                enemy_storm += 1
            elif color == chess.BLACK and king_rank - 4 <= rank <= king_rank - 2:
                enemy_storm += 1

    own_occupancy = 0
    for piece_type in _PIECE_TYPES:
        for sq in color_pieces[color][piece_type]:
            own_occupancy |= 1 << sq

    escape = 0
    adjacent = int(chess.BB_KING_ATTACKS[king_square])
    for sq in chess.SquareSet(adjacent):
        if not ((own_occupancy >> sq) & 1) and not ((enemy_attack_union >> sq) & 1):
            escape += 1

    return {
        "shield": float(shield),
        "shield2": float(shield2),
        "rights": float(
            int(board.has_kingside_castling_rights(color))
            + int(board.has_queenside_castling_rights(color))
        ),
        "castled": 1.0 if king_square in _CASTLED_SQUARES[color] else 0.0,
        "open_files": float(open_files),
        "semi_open_files": float(semi_open_files),
        "attackers": float(attackers),
        "zone_attacks": float((enemy_attack_union & zone).bit_count()),
        "defenders": float(defenders),
        "queen_pressure": queen_pressure,
        "rook_pressure": rook_pressure,
        "center_distance": _CENTER_DISTANCE[king_square],
        "exposure": float((zone & enemy_attack_union & ~own_attack_union).bit_count()),
        "enemy_storm": float(enemy_storm),
        "escape": float(escape),
        "pawns_near_king": float(pawns_near),
    }


def _compute_features(board: chess.Board) -> np.ndarray:
    """Compute the raw 88-feature vector.  Never mutates ``board``."""
    piece_map = board.piece_map()
    color_pieces: dict[int, dict[int, list[int]]] = {
        chess.WHITE: {pt: [] for pt in _PIECE_TYPES},
        chess.BLACK: {pt: [] for pt in _PIECE_TYPES},
    }
    attacks: dict[int, int] = {}
    occupancy = {chess.WHITE: 0, chess.BLACK: 0}
    for square, piece in piece_map.items():
        color_pieces[piece.color][piece.piece_type].append(square)
        attacks[square] = int(board.attacks(square))
        occupancy[piece.color] |= 1 << square

    white_pawns = color_pieces[chess.WHITE][chess.PAWN]
    black_pawns = color_pieces[chess.BLACK][chess.PAWN]
    white_pawn_bb = _bitmask(white_pawns)
    black_pawn_bb = _bitmask(black_pawns)
    white_pawn_files = 0
    black_pawn_files = 0
    for sq in white_pawns:
        white_pawn_files |= 1 << chess.square_file(sq)
    for sq in black_pawns:
        black_pawn_files |= 1 << chess.square_file(sq)

    white_pawn_attacks = 0
    black_pawn_attacks = 0
    for sq in white_pawns:
        white_pawn_attacks |= int(chess.BB_PAWN_ATTACKS[chess.WHITE][sq])
    for sq in black_pawns:
        black_pawn_attacks |= int(chess.BB_PAWN_ATTACKS[chess.BLACK][sq])

    attack_union = {chess.WHITE: 0, chess.BLACK: 0}
    for color in (chess.WHITE, chess.BLACK):
        union = 0
        for piece_type in _PIECE_TYPES:
            for sq in color_pieces[color][piece_type]:
                union |= attacks[sq]
        attack_union[color] = union

    # ------------------------------------------------------------------
    # Material
    # ------------------------------------------------------------------
    counts = {
        color: {
            piece_type: len(color_pieces[color][piece_type])
            for piece_type in _PIECE_TYPES
        }
        for color in (chess.WHITE, chess.BLACK)
    }
    white_material = sum(
        _MATERIAL_VALUE[piece_type] * counts[chess.WHITE][piece_type]
        for piece_type in _PIECE_TYPES
    )
    black_material = sum(
        _MATERIAL_VALUE[piece_type] * counts[chess.BLACK][piece_type]
        for piece_type in _PIECE_TYPES
    )
    white_minor = counts[chess.WHITE][chess.KNIGHT] + counts[chess.WHITE][chess.BISHOP]
    black_minor = counts[chess.BLACK][chess.KNIGHT] + counts[chess.BLACK][chess.BISHOP]
    white_major = counts[chess.WHITE][chess.ROOK] + counts[chess.WHITE][chess.QUEEN]
    black_major = counts[chess.BLACK][chess.ROOK] + counts[chess.BLACK][chess.QUEEN]

    material_features = [
        _clip((counts[chess.WHITE][chess.PAWN] - counts[chess.BLACK][chess.PAWN]) / 8.0),
        _clip((counts[chess.WHITE][chess.KNIGHT] - counts[chess.BLACK][chess.KNIGHT]) / 2.0),
        _clip((counts[chess.WHITE][chess.BISHOP] - counts[chess.BLACK][chess.BISHOP]) / 2.0),
        _clip((counts[chess.WHITE][chess.ROOK] - counts[chess.BLACK][chess.ROOK]) / 2.0),
        _clip(float(counts[chess.WHITE][chess.QUEEN] - counts[chess.BLACK][chess.QUEEN])),
        _clip((white_minor - black_minor) / 4.0),
        _clip((white_major - black_major) / 3.0),
        _clip((white_material - black_material) / 39.0),
    ]

    # ------------------------------------------------------------------
    # Piece-square / centralization
    # ------------------------------------------------------------------
    def average_center(squares: list[int]) -> float:
        return _mean([_CENTER_SCORE[sq] for sq in squares])

    def average_center_distance(squares: list[int]) -> float:
        return _mean([_CENTER_DISTANCE[sq] for sq in squares])

    pawn_pst_white = _mean([_PAWN_PST_WHITE[sq] for sq in white_pawns])
    pawn_pst_black = _mean([_PAWN_PST_BLACK[sq] for sq in black_pawns])

    # Pseudo-legal attacks are a cheap, deterministic stand-in for mobility.
    mobility = {chess.WHITE: {}, chess.BLACK: {}}
    for color in (chess.WHITE, chess.BLACK):
        not_own = ~occupancy[color] & chess.BB_ALL
        for piece_type in _PIECE_TYPES:
            total = 0
            for sq in color_pieces[color][piece_type]:
                total += (attacks[sq] & not_own).bit_count()
            mobility[color][piece_type] = total

    white_center_control = (attack_union[chess.WHITE] & _CENTER_MASK).bit_count()
    black_center_control = (attack_union[chess.BLACK] & _CENTER_MASK).bit_count()

    center_features = [
        _clip(pawn_pst_white - pawn_pst_black),
        _clip(
            average_center(color_pieces[chess.WHITE][chess.KNIGHT])
            - average_center(color_pieces[chess.BLACK][chess.KNIGHT])
        ),
        _clip(
            average_center(color_pieces[chess.WHITE][chess.BISHOP])
            - average_center(color_pieces[chess.BLACK][chess.BISHOP])
        ),
        _clip(
            average_center(color_pieces[chess.WHITE][chess.ROOK])
            - average_center(color_pieces[chess.BLACK][chess.ROOK])
        ),
        _clip(
            average_center(color_pieces[chess.WHITE][chess.QUEEN])
            - average_center(color_pieces[chess.BLACK][chess.QUEEN])
        ),
        _clip((white_center_control - black_center_control) / 4.0),
        _clip(
            (
                (attack_union[chess.WHITE] & _EXT_CENTER_MASK).bit_count()
                - (attack_union[chess.BLACK] & _EXT_CENTER_MASK).bit_count()
            )
            / 16.0
        ),
        _clip(
            (
                (occupancy[chess.WHITE] & _CENTER_MASK).bit_count()
                - (occupancy[chess.BLACK] & _CENTER_MASK).bit_count()
            )
            / 4.0
        ),
        _clip(
            (
                (white_pawn_bb & _D4_E4_MASK).bit_count()
                - (black_pawn_bb & _D5_E5_MASK).bit_count()
            )
            / 2.0
        ),
        _clip(
            (
                sum(
                    1
                    for sq in color_pieces[chess.WHITE][chess.ROOK]
                    if chess.square_file(sq) in (3, 4)
                )
                - sum(
                    1
                    for sq in color_pieces[chess.BLACK][chess.ROOK]
                    if chess.square_file(sq) in (3, 4)
                )
            )
            / 2.0
        ),
        _clip(
            (
                average_center_distance(color_pieces[chess.BLACK][chess.KNIGHT])
                - average_center_distance(color_pieces[chess.WHITE][chess.KNIGHT])
            )
            / 3.5
        ),
        _clip(
            (white_center_control - black_center_control)
            / (white_center_control + black_center_control + 1)
        ),
        _clip(
            (
                (white_pawn_attacks & _CENTER_MASK).bit_count()
                - (black_pawn_attacks & _CENTER_MASK).bit_count()
            )
            / 4.0
        ),
        _clip(
            (
                (occupancy[chess.WHITE] & _EXT_CENTER_MASK).bit_count()
                - (occupancy[chess.BLACK] & _EXT_CENTER_MASK).bit_count()
            )
            / 16.0
        ),
    ]

    # ------------------------------------------------------------------
    # Mobility per piece type
    # ------------------------------------------------------------------
    def mobility_difference(piece_type: int) -> float:
        total_pieces = counts[chess.WHITE][piece_type] + counts[chess.BLACK][piece_type]
        denominator = max(1, total_pieces) * _MOBILITY_MAX[piece_type]
        return _clip(
            (mobility[chess.WHITE][piece_type] - mobility[chess.BLACK][piece_type]) / denominator
        )

    minor_mobility_w = mobility[chess.WHITE][chess.KNIGHT] + mobility[chess.WHITE][chess.BISHOP]
    minor_mobility_b = mobility[chess.BLACK][chess.KNIGHT] + mobility[chess.BLACK][chess.BISHOP]
    major_mobility_w = mobility[chess.WHITE][chess.ROOK] + mobility[chess.WHITE][chess.QUEEN]
    major_mobility_b = mobility[chess.BLACK][chess.ROOK] + mobility[chess.BLACK][chess.QUEEN]
    total_mobility_w = sum(mobility[chess.WHITE][pt] for pt in _PIECE_TYPES)
    total_mobility_b = sum(mobility[chess.BLACK][pt] for pt in _PIECE_TYPES)
    total_pieces = sum(counts[chess.WHITE][pt] + counts[chess.BLACK][pt] for pt in _PIECE_TYPES)
    white_nonpawn = white_minor + white_major
    black_nonpawn = black_minor + black_major

    mobility_features = [
        mobility_difference(chess.PAWN),
        mobility_difference(chess.KNIGHT),
        mobility_difference(chess.BISHOP),
        mobility_difference(chess.ROOK),
        mobility_difference(chess.QUEEN),
        mobility_difference(chess.KING),
        _clip((minor_mobility_w - minor_mobility_b) / (max(1, white_minor + black_minor) * 8.0)),
        _clip((major_mobility_w - major_mobility_b) / (max(1, white_major + black_major) * 14.0)),
        _clip((total_mobility_w - total_mobility_b) / (max(1, total_pieces) * 8.0)),
        _clip(
            (
                (minor_mobility_w + major_mobility_w) / max(1, white_nonpawn)
                - (minor_mobility_b + major_mobility_b) / max(1, black_nonpawn)
            )
            / 14.0
        ),
    ]

    # ------------------------------------------------------------------
    # King safety
    # ------------------------------------------------------------------
    white_king = board.king(chess.WHITE)
    black_king = board.king(chess.BLACK)
    white_king_profile = _king_profile(
        board, chess.WHITE, white_king, color_pieces, attacks,
        attack_union[chess.WHITE], attack_union[chess.BLACK],
        white_pawns, black_pawns, white_pawn_files, black_pawn_files,
    )
    black_king_profile = _king_profile(
        board, chess.BLACK, black_king, color_pieces, attacks,
        attack_union[chess.BLACK], attack_union[chess.WHITE],
        black_pawns, white_pawns, black_pawn_files, white_pawn_files,
    )

    # ``wp`` is from White's point of view and ``bp`` from Black's.  Each
    # expression below is written as "White safety minus Black safety".
    wp, bp = white_king_profile, black_king_profile
    king_features = [
        _clip((wp["shield"] - bp["shield"]) / 3.0),
        _clip((wp["shield2"] - bp["shield2"]) / 3.0),
        _clip((wp["rights"] - bp["rights"]) / 2.0),
        _clip(wp["castled"] - bp["castled"]),
        _clip((bp["open_files"] - wp["open_files"]) / 3.0),
        _clip((bp["semi_open_files"] - wp["semi_open_files"]) / 3.0),
        _clip((bp["attackers"] - wp["attackers"]) / 8.0),
        _clip((bp["zone_attacks"] - wp["zone_attacks"]) / 9.0),
        _clip((wp["defenders"] - bp["defenders"]) / 8.0),
        _clip(bp["queen_pressure"] - wp["queen_pressure"]),
        _clip(bp["rook_pressure"] - wp["rook_pressure"]),
        _clip((wp["center_distance"] - bp["center_distance"]) / 3.5),
        _clip((bp["exposure"] - wp["exposure"]) / 9.0),
        _clip((bp["enemy_storm"] - wp["enemy_storm"]) / 4.0),
        _clip((wp["escape"] - bp["escape"]) / 8.0),
        _clip((wp["pawns_near_king"] - bp["pawns_near_king"]) / 6.0),
    ]

    # ------------------------------------------------------------------
    # Pawn structure
    # ------------------------------------------------------------------
    white_pawn_profile = _pawn_profile(
        white_pawns, black_pawns, chess.WHITE, occupancy[chess.WHITE] | occupancy[chess.BLACK]
    )
    black_pawn_profile = _pawn_profile(
        black_pawns, white_pawns, chess.BLACK, occupancy[chess.WHITE] | occupancy[chess.BLACK]
    )
    wpp, bpp = white_pawn_profile, black_pawn_profile
    pawn_features = [
        _clip((bpp["doubled"] - wpp["doubled"]) / 4.0),
        _clip((bpp["isolated"] - wpp["isolated"]) / 4.0),
        _clip((wpp["passed"] - bpp["passed"]) / 4.0),
        _clip((bpp["backward"] - wpp["backward"]) / 4.0),
        _clip((wpp["connected"] - bpp["connected"]) / 8.0),
        _clip((bpp["islands"] - wpp["islands"]) / 4.0),
        _clip((wpp["phalanx"] - bpp["phalanx"]) / 4.0),
        _clip((wpp["advanced"] - bpp["advanced"]) / 8.0),
        _clip((wpp["passed_advance"] - bpp["passed_advance"]) / 24.0),
        _clip((wpp["passed_seventh"] - bpp["passed_seventh"]) / 2.0),
        _clip((bpp["weak"] - wpp["weak"]) / 8.0),
        _clip((bpp["blocked"] - wpp["blocked"]) / 4.0),
        _clip((wpp["lever"] - bpp["lever"]) / 4.0),
        _clip((wpp["supported"] - bpp["supported"]) / 8.0),
    ]

    # ------------------------------------------------------------------
    # Piece activity
    # ------------------------------------------------------------------
    home_rank = {chess.WHITE: 0, chess.BLACK: 7}
    enemy_half_mask = {chess.WHITE: _RANKS_5_8, chess.BLACK: _RANKS_1_4}

    def rooks_on_files(color: bool, predicate) -> int:
        return sum(
            1
            for sq in color_pieces[color][chess.ROOK]
            if predicate(chess.square_file(sq))
        )

    def file_has_own_pawn(color: bool, file_index: int) -> bool:
        files = white_pawn_files if color == chess.WHITE else black_pawn_files
        return bool((files >> file_index) & 1)

    def file_has_enemy_pawn(color: bool, file_index: int) -> bool:
        files = black_pawn_files if color == chess.WHITE else white_pawn_files
        return bool((files >> file_index) & 1)

    def file_has_any_pawn(file_index: int) -> bool:
        return bool(((white_pawn_files | black_pawn_files) >> file_index) & 1)

    white_open_rooks = rooks_on_files(
        chess.WHITE, lambda f: not file_has_any_pawn(f)
    )
    black_open_rooks = rooks_on_files(
        chess.BLACK, lambda f: not file_has_any_pawn(f)
    )
    white_semi_rooks = rooks_on_files(
        chess.WHITE,
        lambda f: not file_has_own_pawn(chess.WHITE, f) and file_has_enemy_pawn(chess.WHITE, f),
    )
    black_semi_rooks = rooks_on_files(
        chess.BLACK,
        lambda f: not file_has_own_pawn(chess.BLACK, f) and file_has_enemy_pawn(chess.BLACK, f),
    )
    white_seventh_rooks = sum(
        1 for sq in color_pieces[chess.WHITE][chess.ROOK] if chess.square_rank(sq) == 6
    )
    black_seventh_rooks = sum(
        1 for sq in color_pieces[chess.BLACK][chess.ROOK] if chess.square_rank(sq) == 1
    )

    def knight_outposts(color: bool) -> int:
        own_pawn_attacks = white_pawn_attacks if color == chess.WHITE else black_pawn_attacks
        enemy_pawn_attacks = black_pawn_attacks if color == chess.WHITE else white_pawn_attacks
        count = 0
        for sq in color_pieces[color][chess.KNIGHT]:
            bit = 1 << sq
            if (own_pawn_attacks & bit) and not (enemy_pawn_attacks & bit):
                count += 1
        return count

    def developed_minors(color: bool) -> int:
        return sum(
            1
            for piece_type in (chess.KNIGHT, chess.BISHOP)
            for sq in color_pieces[color][piece_type]
            if chess.square_rank(sq) != home_rank[color]
        )

    def developed_queen(color: bool) -> int:
        return sum(
            1
            for sq in color_pieces[color][chess.QUEEN]
            if chess.square_rank(sq) != home_rank[color]
        )

    def connected_rooks(color: bool) -> int:
        rooks = color_pieces[color][chess.ROOK]
        all_occupancy = occupancy[chess.WHITE] | occupancy[chess.BLACK]
        for i, first in enumerate(rooks):
            for second in rooks[i + 1:]:
                same_file = chess.square_file(first) == chess.square_file(second)
                same_rank = chess.square_rank(first) == chess.square_rank(second)
                if (same_file or same_rank) and not (
                    int(chess.SquareSet.between(first, second)) & all_occupancy
                ):
                    return 1
        return 0

    def active_pieces(color: bool) -> int:
        count = 0
        not_own = ~occupancy[color] & chess.BB_ALL
        for piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
            for sq in color_pieces[color][piece_type]:
                if (attacks[sq] & not_own).bit_count() >= 4:
                    count += 1
        return count

    def passive_pieces(color: bool) -> int:
        count = 0
        not_own = ~occupancy[color] & chess.BB_ALL
        for piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
            for sq in color_pieces[color][piece_type]:
                if (attacks[sq] & not_own).bit_count() <= 1:
                    count += 1
        return count

    def bishops_on_long_diagonals(color: bool) -> int:
        return sum(
            1 for sq in color_pieces[color][chess.BISHOP] if (_LONG_DIAGONALS >> sq) & 1
        )

    def queen_open_file(color: bool) -> int:
        return sum(
            1
            for sq in color_pieces[color][chess.QUEEN]
            if not file_has_own_pawn(color, chess.square_file(sq))
        )

    def advanced_knights(color: bool) -> int:
        if color == chess.WHITE:
            return sum(1 for sq in color_pieces[color][chess.KNIGHT] if chess.square_rank(sq) >= 4)
        return sum(1 for sq in color_pieces[color][chess.KNIGHT] if chess.square_rank(sq) <= 3)

    def pieces_on_enemy_half(color: bool) -> int:
        mask = enemy_half_mask[color]
        count = 0
        for piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
            for sq in color_pieces[color][piece_type]:
                if (mask >> sq) & 1:
                    count += 1
        return count

    def battery(color: bool) -> int:
        queens = color_pieces[color][chess.QUEEN]
        if not queens:
            return 0
        queen = queens[0]
        for piece_type in (chess.ROOK, chess.BISHOP):
            for sq in color_pieces[color][piece_type]:
                if queen == sq:
                    continue
                file_delta = abs(chess.square_file(queen) - chess.square_file(sq))
                rank_delta = abs(chess.square_rank(queen) - chess.square_rank(sq))
                if piece_type == chess.ROOK:
                    aligned = file_delta == 0 or rank_delta == 0
                else:
                    aligned = file_delta == rank_delta and file_delta > 0
                if not aligned:
                    continue
                between = int(chess.SquareSet.between(queen, sq))
                if not (between & (occupancy[chess.WHITE] | occupancy[chess.BLACK])):
                    return 1
        return 0

    # Enemy minor pieces attacked by each side (positive favours White).
    black_minor_bits = _bitmask(
        color_pieces[chess.BLACK][chess.KNIGHT] + color_pieces[chess.BLACK][chess.BISHOP]
    )
    white_minor_bits = _bitmask(
        color_pieces[chess.WHITE][chess.KNIGHT] + color_pieces[chess.WHITE][chess.BISHOP]
    )
    black_minors_attacked_by_white = (attack_union[chess.WHITE] & black_minor_bits).bit_count()
    white_minors_attacked_by_black = (attack_union[chess.BLACK] & white_minor_bits).bit_count()

    activity_features = [
        _clip(float(counts[chess.WHITE][chess.BISHOP] >= 2) - float(counts[chess.BLACK][chess.BISHOP] >= 2)),
        _clip((white_open_rooks - black_open_rooks) / 2.0),
        _clip((white_semi_rooks - black_semi_rooks) / 2.0),
        _clip((white_seventh_rooks - black_seventh_rooks) / 2.0),
        _clip((knight_outposts(chess.WHITE) - knight_outposts(chess.BLACK)) / 2.0),
        _clip((developed_minors(chess.WHITE) - developed_minors(chess.BLACK)) / 4.0),
        _clip(developed_queen(chess.WHITE) - developed_queen(chess.BLACK)),
        _clip(connected_rooks(chess.WHITE) - connected_rooks(chess.BLACK)),
        _clip((active_pieces(chess.WHITE) - active_pieces(chess.BLACK)) / 8.0),
        _clip((passive_pieces(chess.BLACK) - passive_pieces(chess.WHITE)) / 8.0),
        _clip((bishops_on_long_diagonals(chess.WHITE) - bishops_on_long_diagonals(chess.BLACK)) / 2.0),
        _clip(queen_open_file(chess.WHITE) - queen_open_file(chess.BLACK)),
        _clip((advanced_knights(chess.WHITE) - advanced_knights(chess.BLACK)) / 2.0),
        _clip((pieces_on_enemy_half(chess.WHITE) - pieces_on_enemy_half(chess.BLACK)) / 8.0),
        _clip(float(battery(chess.WHITE) - battery(chess.BLACK))),
        _clip((black_minors_attacked_by_white - white_minors_attacked_by_black) / 4.0),
    ]

    # ------------------------------------------------------------------
    # Space
    # ------------------------------------------------------------------
    white_pawn_space = (white_pawn_attacks & _RANKS_5_8).bit_count()
    black_pawn_space = (black_pawn_attacks & _RANKS_1_4).bit_count()
    white_king_side = (white_pawn_attacks & _RANKS_5_8 & _FILES_FH).bit_count()
    black_king_side = (black_pawn_attacks & _RANKS_1_4 & _FILES_FH).bit_count()
    white_queen_side = (white_pawn_attacks & _RANKS_5_8 & _FILES_AC).bit_count()
    black_queen_side = (black_pawn_attacks & _RANKS_1_4 & _FILES_AC).bit_count()
    open_center_files = sum(
        1 for file_index in _CENTER_FILES if not file_has_any_pawn(file_index)
    )
    white_pawn_reach = _mean([chess.square_rank(sq) / 7.0 for sq in white_pawns])
    black_pawn_reach = _mean([(7 - chess.square_rank(sq)) / 7.0 for sq in black_pawns])

    white_nonpawn_squares = [
        sq
        for piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
        for sq in color_pieces[chess.WHITE][piece_type]
    ]
    black_nonpawn_squares = [
        sq
        for piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
        for sq in color_pieces[chess.BLACK][piece_type]
    ]
    white_piece_reach = _mean([chess.square_rank(sq) / 7.0 for sq in white_nonpawn_squares])
    black_piece_reach = _mean(
        [(7 - chess.square_rank(sq)) / 7.0 for sq in black_nonpawn_squares]
    )
    white_center_fraction = (
        (occupancy[chess.WHITE] & _EXT_CENTER_MASK).bit_count()
        / max(1, len(white_nonpawn_squares) + len(white_pawns))
    )
    black_center_fraction = (
        (occupancy[chess.BLACK] & _EXT_CENTER_MASK).bit_count()
        / max(1, len(black_nonpawn_squares) + len(black_pawns))
    )
    # Weighted advancement of pawns that have reached the opponent's half.
    white_advanced_rank = sum(
        chess.square_rank(sq) for sq in white_pawns if chess.square_rank(sq) >= 5
    )
    black_advanced_rank = sum(
        (7 - chess.square_rank(sq)) for sq in black_pawns if chess.square_rank(sq) <= 2
    )

    space_features = [
        _clip((white_pawn_space - black_pawn_space) / 16.0),
        _clip((white_piece_reach - black_piece_reach)),
        _clip((white_king_side - black_king_side) / 12.0),
        _clip((white_queen_side - black_queen_side) / 12.0),
        _clip(white_center_fraction - black_center_fraction),
        _clip(open_center_files / 4.0),
        _clip(white_pawn_reach - black_pawn_reach),
        _clip((white_advanced_rank - black_advanced_rank) / 56.0),
    ]

    # ------------------------------------------------------------------
    # Tempo
    # ------------------------------------------------------------------
    tempo_features = [
        1.0 if board.turn == chess.WHITE else -1.0,
        0.0 if not board.is_check() else (-1.0 if board.turn == chess.WHITE else 1.0),
    ]

    values = (
        material_features
        + center_features
        + mobility_features
        + king_features
        + pawn_features
        + activity_features
        + space_features
        + tempo_features
    )
    return np.asarray(values, dtype=np.float32)


# ---------------------------------------------------------------------------
# Model loading and projection
# ---------------------------------------------------------------------------

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_MODEL_PATH = os.path.join(_ROOT_DIR, "models", "contrastive.npz")
MODEL_PATH_ENV = "CHESSMIND_CONTRASTIVE_MODEL"

_MODEL_CACHE: dict[str, dict[str, Any]] = {}


def _resolve_model_path(path: str | None = None) -> str:
    if path is None:
        path = os.environ.get(MODEL_PATH_ENV) or DEFAULT_MODEL_PATH
    return os.path.abspath(os.path.expanduser(path))


def clear_cache() -> None:
    """Forget memoized models (used by tests and after retraining)."""
    _MODEL_CACHE.clear()


def load_model(path: str | None = None) -> dict[str, Any] | None:
    """Load ``models/contrastive.npz`` once and memoize it.

    Returns ``None`` when the artifact is absent or unreadable; callers are
    expected to degrade gracefully rather than crash the UI.
    """
    resolved = _resolve_model_path(path)
    cached = _MODEL_CACHE.get(resolved)
    if cached is not None:
        return cached
    if not os.path.isfile(resolved):
        return None
    try:
        with np.load(resolved, allow_pickle=False) as data:
            feature_names = tuple(str(name) for name in data["feature_names"].tolist())
            dim_in = int(data["dim_in"])
            dim_out = int(data["dim_out"])
            if dim_in != len(FEATURE_NAMES) or feature_names != FEATURE_NAMES:
                return None
            meta: dict[str, Any] = {}
            if "meta_json" in data:
                try:
                    meta = json.loads(str(data["meta_json"]))
                except (TypeError, ValueError, json.JSONDecodeError):
                    meta = {}
            model = {
                "W": np.asarray(data["W"], dtype=np.float32),
                "mu": np.asarray(data["mu"], dtype=np.float32),
                "sigma": np.asarray(data["sigma"], dtype=np.float32),
                "value_w": np.asarray(data["value_w"], dtype=np.float32),
                "value_b": float(data["value_b"]),
                "dim_in": dim_in,
                "dim_out": dim_out,
                "seed": int(data["seed"]) if "seed" in data else 0,
                "feature_names": feature_names,
                "meta": meta,
                "path": resolved,
            }
            if model["W"].shape != (dim_in, dim_out):
                return None
            if model["mu"].shape != (dim_in,) or model["sigma"].shape != (dim_in,):
                return None
    except Exception:
        # A corrupted or partially written artifact must not take down the UI.
        return None
    _MODEL_CACHE[resolved] = model
    return model


def _project(feature_vector: np.ndarray, model: dict[str, Any]) -> np.ndarray:
    """Standardize, project and L2-normalize a raw feature vector."""
    mu = model["mu"]
    sigma = model["sigma"]
    standardized = (np.asarray(feature_vector, dtype=np.float32) - mu) / sigma
    projected = standardized @ model["W"]
    norm = float(np.linalg.norm(projected))
    if norm < 1e-12:
        return np.zeros(model["dim_out"], dtype=np.float32)
    return (projected / norm).astype(np.float32)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _coerce_board(board: Any) -> chess.Board:
    """Accept a ``chess.Board``, a FEN string or the project's wrapper."""
    if isinstance(board, chess.Board):
        return board
    if isinstance(board, str):
        return chess.Board(board)
    getter = getattr(board, "get_chess_board", None)
    if callable(getter):
        candidate = getter()
        if isinstance(candidate, chess.Board):
            return candidate
    fen = getattr(board, "fen", None)
    if callable(fen):
        return chess.Board(fen())
    raise TypeError("expected a chess.Board or an object exposing get_chess_board()")


def encode(board: Any) -> np.ndarray:
    """Return the deterministic 88-d float32 feature vector for ``board``.

    The board is never mutated.  Invalid input yields a zero vector rather
    than an exception so that a live UI can always fall back to defaults.
    """
    try:
        safe_board = _coerce_board(board)
        values = _compute_features(safe_board)
        return np.clip(values, -1.0, 1.0).astype(np.float32)
    except Exception:
        return np.zeros(len(FEATURE_NAMES), dtype=np.float32)


def embed(board: Any, model: dict[str, Any] | None = None) -> np.ndarray | None:
    """Return the L2-normalized 48-d embedding, or ``None`` without a model."""
    if model is None:
        model = load_model()
    if model is None:
        return None
    try:
        return _project(encode(board), model)
    except Exception:
        return None


def _cluster_sort_key(cluster: dict[str, Any]) -> int:
    return int(cluster.get("id", 0))


def _assign_cluster(embedding: np.ndarray, model: dict[str, Any]) -> tuple[int, str, float]:
    """Return (cluster id, label, confidence) for a normalized embedding."""
    meta = model.get("meta") or {}
    clusters = meta.get("clusters") or []
    if not clusters:
        return -1, "unassigned", 0.0
    centroids: list[np.ndarray] = []
    valid: list[dict[str, Any]] = []
    for cluster in clusters:
        vector = cluster.get("embedding_centroid")
        if not vector:
            continue
        centroid = np.asarray(vector, dtype=np.float32)
        norm = float(np.linalg.norm(centroid))
        if norm < 1e-12:
            continue
        centroids.append(centroid / norm)
        valid.append(cluster)
    if not centroids:
        return -1, "unassigned", 0.0
    similarities = np.asarray(centroids, dtype=np.float32) @ embedding
    temperature = float(meta.get("cluster_temperature", 0.1)) or 0.1
    logits = similarities / temperature
    logits -= float(np.max(logits))
    probabilities = np.exp(logits)
    probabilities /= float(np.sum(probabilities))
    index = int(np.argmax(probabilities))
    cluster = valid[index]
    return (
        int(cluster.get("id", index)),
        str(cluster.get("label", "unassigned")),
        float(probabilities[index]),
    )


def _phase(board: chess.Board) -> str:
    """Coarse game phase from move number and remaining non-pawn material."""
    units = 0
    for color in (chess.WHITE, chess.BLACK):
        units += len(board.pieces(chess.KNIGHT, color))
        units += len(board.pieces(chess.BISHOP, color))
        units += 2 * len(board.pieces(chess.ROOK, color))
        units += 4 * len(board.pieces(chess.QUEEN, color))
    # 20 units at the start, 0 after all non-pawn material is gone.
    if board.fullmove_number <= 10 and units >= 14:
        return "opening"
    if units <= 8:
        return "endgame"
    return "middlegame"


def describe(board: Any) -> dict[str, Any]:
    """Build the JSON-friendly description consumed by the web UI."""
    safe_board = _coerce_board(board)
    feature_vector = encode(safe_board)

    group_values = {name: 0.0 for name in _GROUP_ORDER}
    group_counts = {name: 0 for name in _GROUP_ORDER}
    for name, group, value in zip(FEATURE_NAMES, FEATURE_GROUPS, feature_vector):
        group_values[group] += float(value)
        group_counts[group] += 1
    features = {
        group: _clip(group_values[group] / max(1, group_counts[group]))
        for group in _GROUP_ORDER
    }

    order = sorted(range(len(FEATURE_NAMES)), key=lambda i: (-abs(float(feature_vector[i])), i))
    top = [
        {"name": FEATURE_NAMES[i], "value": float(feature_vector[i])}
        for i in order[:6]
    ]

    result: dict[str, Any] = {
        "features": features,
        "top": top,
        "embedding": [],
        "cluster": -1,
        "cluster_label": "untrained",
        "cluster_confidence": 0.0,
        "phase": _phase(safe_board),
    }

    model = load_model()
    if model is None:
        return result
    embedding = _project(feature_vector, model)
    try:
        cluster_id, cluster_label, confidence = _assign_cluster(embedding, model)
    except (KeyError, TypeError, ValueError, AttributeError):
        cluster_id, cluster_label, confidence = -1, "unassigned", 0.0
    result["embedding"] = [float(value) for value in embedding]
    result["cluster"] = cluster_id
    result["cluster_label"] = cluster_label
    result["cluster_confidence"] = confidence
    return result


def similarity(board_a: Any, board_b: Any, model: dict[str, Any] | None = None) -> float:
    """Cosine similarity of two embeddings in [-1, 1] (0 without a model)."""
    if model is None:
        model = load_model()
    if model is None:
        return 0.0
    embedding_a = embed(board_a, model)
    embedding_b = embed(board_b, model)
    if embedding_a is None or embedding_b is None:
        return 0.0
    norm_a = float(np.linalg.norm(embedding_a))
    norm_b = float(np.linalg.norm(embedding_b))
    if norm_a < 1e-12 or norm_b < 1e-12:
        return 0.0
    value = float(np.dot(embedding_a, embedding_b) / (norm_a * norm_b))
    return float(max(-1.0, min(1.0, value)))
