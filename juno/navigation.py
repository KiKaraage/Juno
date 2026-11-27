"""Pure list-movement rule shared by keyboard navigation."""


def move_index(current: int, step: int, count: int) -> int:
    """Clamp a one-row move inside a bounded list; -1 means no selection."""
    if count <= 0:
        return -1
    if current < 0:
        return 0 if step > 0 else count - 1
    return max(0, min(count - 1, current + step))
