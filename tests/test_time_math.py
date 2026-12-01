from datetime import time

from timedesk.rules.time_math import interval_overlap, round_check_in, round_check_out


def test_rounding_examples():
    assert round_check_in(time(8, 52)) == time(8, 55)
    assert round_check_out(time(19, 16)) == time(19, 15)


def test_rounding_exact_boundary_is_unchanged():
    assert round_check_in(time(9, 0)) == time(9, 0)
    assert round_check_out(time(16, 0)) == time(16, 0)


def test_lunch_overlap_only_subtracts_intersection():
    assert interval_overlap(9 * 60, 11 * 60, 12 * 60, 13 * 60 + 15) == 0
    assert interval_overlap(11 * 60, 12 * 60 + 30, 12 * 60, 13 * 60 + 15) == 30
    assert interval_overlap(13 * 60, 15 * 60, 12 * 60, 13 * 60 + 15) == 15

