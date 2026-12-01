from datetime import time


def time_to_minutes(value: time) -> int:
    return value.hour * 60 + value.minute


def minutes_to_time(value: int) -> time:
    if not 0 <= value < 24 * 60:
        raise ValueError("Minute value must be within one day")
    return time(value // 60, value % 60)


def round_check_in(value: time, step: int = 5) -> time:
    minute = time_to_minutes(value)
    rounded = ((minute + step - 1) // step) * step
    return minutes_to_time(rounded)


def round_check_out(value: time, step: int = 5) -> time:
    minute = time_to_minutes(value)
    return minutes_to_time((minute // step) * step)


def interval_overlap(start: int, end: int, other_start: int, other_end: int) -> int:
    return max(0, min(end, other_end) - max(start, other_start))

