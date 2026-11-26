"""G6 experimental protocol regressions; run from chessbot/ with pytest."""

import chess
from tools import g6_benchmark as g6


def test_openings_are_paired_with_reversed_colors():
    for count in (8, 10):
        for j in range(count):
            assert g6.pairing(2*j, count) == (j, True)
            assert g6.pairing(2*j+1, count) == (j, False)


def test_results_are_counted_for_correct_side():
    assert g6.result_points('1-0', True) == 1
    assert g6.result_points('0-1', True) == 0
    assert g6.result_points('1/2-1/2', True) == 0.5
    assert g6.result_points('0-1', False) == 1


class FirstLegal:
    def __init__(self, nodes, ms):
        self.nodes, self.ms = nodes, ms

    def choose(self, board, time_limit=None):
        return dict(move=next(iter(board.legal_moves)).uci(), score=0,
                    depth=1, nodes=self.nodes, ms=self.ms)


def test_ply_limit_and_statistics_are_not_swapped():
    summary, board = g6.play(FirstLegal(11, 100), FirstLegal(29, 200),
                             chess.STARTING_FEN, 0.01, max_plies=2)
    assert summary['result'] == '1/2-1/2'
    assert summary['termination'] == 'ply_limit'
    assert summary['white_nodes'] == 11
    assert summary['black_nodes'] == 29
    assert summary['white_ms'] == 100
    assert summary['black_ms'] == 200
    assert len(board.move_stack) == 2


class IllegalEngine:
    def choose(self, board, time_limit=None):
        return dict(move='a1a1', score=0, depth=1, nodes=1, ms=1)


def test_engine_error_is_forfeit_not_draw():
    summary, board = g6.play(IllegalEngine(), FirstLegal(1, 1),
                             chess.STARTING_FEN, 0.01)
    assert summary['result'] == '0-1'
    assert summary['termination'] == 'engine_error'
    assert len(board.move_stack) == 0
