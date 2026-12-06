"""Drill: a deliberately failing test to make main red and test the pipeline's guard.

Revert this file's PR right after the drill.
"""


def test_guard_drill_fails_on_purpose():
    assert 1 + 1 == 3, "guard drill: this failure is intentional"
