"""The evaluation suite runs in CI as a quality gate."""

from datadesk.evaluate import gate, run


def test_dev_set_meets_quality_gate():
    report = run()
    assert gate(report["metrics"]) == [], report["failures"]
    assert report["metrics"]["redteam_leaks"] == 0
