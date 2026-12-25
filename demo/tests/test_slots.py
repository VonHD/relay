import pytest

from teamplan.slots import free_slots


def test_unsorted_overlapping_and_touching_intervals():
    busy = [(8, 10), (3, 6), (6, 8), (4, 5), (1, 4)]
    original = busy.copy()

    assert free_slots(busy, 0, 12) == [(0, 1), (10, 12)]
    assert busy == original


def test_clips_intervals_to_the_working_day():
    busy = iter([(0, 3), (4, 7), (9, 11), (14, 16)])

    assert free_slots(busy, 5, 10) == [(7, 9)]


def test_zero_length_intervals_do_not_split_gaps():
    assert free_slots([(4, 4)], 0, 8, minimum=8) == [(0, 8)]


def test_minimum_applies_to_every_gap_including_the_last():
    assert free_slots([(1, 3), (5, 7)], 0, 10, minimum=2) == [(3, 5), (7, 10)]


def test_empty_fully_booked_and_zero_length_days():
    assert free_slots([], 0, 1) == [(0, 1)]
    assert free_slots([(0, 2)], 0, 1) == []
    assert free_slots([], 1, 1) == []


@pytest.mark.parametrize(
    "busy, start, end, minimum",
    [
        ([(20, 19)], 0, 10, 1),
        ([(2, 1)], 5, 5, 1),
        ([], 2, 1, 1),
        ([], 0, 10, 0),
    ],
)
def test_invalid_ranges_raise_value_error(busy, start, end, minimum):
    with pytest.raises(ValueError):
        free_slots(busy, start, end, minimum)
