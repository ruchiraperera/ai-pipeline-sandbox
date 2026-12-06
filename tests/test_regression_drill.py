"""Regression drill: deliberately fails, to test the pipeline's regression alerts.

Merged only on purpose (with admin bypass) and reverted right after. Do not copy.
"""


def test_regression_drill_fails_on_purpose():
    assert 1 + 1 == 3, "regression drill: this failure is intentional"
