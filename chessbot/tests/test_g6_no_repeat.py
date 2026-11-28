"""G6 sampling checks: no duplicated opening/colour pairs counted as new trials."""

import json

import pytest

from tools.g6_benchmark import (
    OPENINGS_HELDOUT,
    check_distinct_pairs,
    load_openings_file,
    opening_for,
)


def test_sixteen_games_cover_all_eight_heldout_openings_once_per_colour():
    check_distinct_pairs(16, OPENINGS_HELDOUT)
    pairs = [(opening_for(i, OPENINGS_HELDOUT), i % 2 == 0) for i in range(16)]
    assert len(set(pairs)) == 16
    assert all(pairs[i][0] == pairs[i + 1][0] for i in range(0, 16, 2))
    assert all(pairs[i][1] != pairs[i + 1][1] for i in range(0, 16, 2))


def test_thirty_two_games_with_eight_openings_are_rejected():
    with pytest.raises(ValueError, match="would reuse an opening/color pair"):
        check_distinct_pairs(32, OPENINGS_HELDOUT)


def test_odd_number_of_games_is_rejected():
    with pytest.raises(ValueError, match="must be even"):
        check_distinct_pairs(3, OPENINGS_HELDOUT)


def test_external_json_opening_file_validates_unique_fens(tmp_path):
    path = tmp_path / "openings.json"
    path.write_text(json.dumps({"opening_fens": OPENINGS_HELDOUT[:2]}), encoding="utf-8")
    openings = load_openings_file(str(path))
    assert len(openings) == 2
    check_distinct_pairs(4, openings)
    with pytest.raises(ValueError, match="would reuse"):
        check_distinct_pairs(6, openings)


def test_duplicate_external_fens_are_rejected(tmp_path):
    path = tmp_path / "duplicates.json"
    path.write_text(json.dumps([OPENINGS_HELDOUT[0], OPENINGS_HELDOUT[0]]), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate FEN"):
        load_openings_file(str(path))
