"""Distinct default colours for new tags, cycled by the user's tag count."""

# A readable, reasonably distinct qualitative palette. New tags cycle through it so
# they don't all land on the old grey default (#888888).
PALETTE: tuple[str, ...] = (
    "#4e79a7",  # blue
    "#f28e2b",  # orange
    "#59a14f",  # green
    "#e15759",  # red
    "#b07aa1",  # purple
    "#76b7b2",  # teal
    "#edc948",  # yellow
    "#ff9da7",  # pink
    "#9c755f",  # brown
    "#bab0ac",  # grey
)


def next_color(existing_count: int) -> str:
    """Pick the next palette colour, cycling by how many tags the user already has."""
    return PALETTE[existing_count % len(PALETTE)]
