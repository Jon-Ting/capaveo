"""Palette colour cycling for new tags."""

from app.services.tag_palette import PALETTE, next_color


def test_cycles_through_distinct_colors() -> None:
    first_cycle = [next_color(i) for i in range(len(PALETTE))]
    assert len(set(first_cycle)) == len(PALETTE)


def test_wraps_around_after_palette_exhausted() -> None:
    assert next_color(len(PALETTE)) == next_color(0)


def test_no_color_is_the_old_grey_default() -> None:
    assert "#888888" not in PALETTE
