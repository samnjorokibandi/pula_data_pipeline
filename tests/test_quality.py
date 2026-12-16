

from pathlib import Path

import pytest

from etl.quality import QualityCheckSpec, run_data_quality_checks


def test_dq_engine_generates_report_on_live_db(tmp_path: Path) -> None:
    """Verify all 10 DQ rules execute cleanly and render reports/dq_report.md."""
    report_file = tmp_path / "dq_report.md"
    results = run_data_quality_checks(report_path=report_file)

    assert len(results) == 10
    assert report_file.is_file()
    content = report_file.read_text(encoding="utf-8")
    assert "Top Three Data Quality Issues" in content
    assert "DQ-01" in content
    assert "DQ-10" in content


def test_blocking_dq_failure_raises_runtime_error(tmp_path: Path) -> None:
    """Confirm a BLOCK-severity check with failing rows halts the pipeline."""
    failing_block_check = (
        QualityCheckSpec(
            check_id="DQ-TEST-BLOCK",
            dimension="Valid Values",
            name="Simulated Blocking Failure",
            rule_description="Must return 0 rows",
            severity="BLOCK",
            disposition="EXCLUDE",
            rationale="Test blocking behavior",
            count_sql="SELECT 5;",
            sample_sql="SELECT 1 AS bad_id;",
        ),
    )

    report_file = tmp_path / "blocked_report.md"
    with pytest.raises(RuntimeError, match="blocking data quality failures"):
        run_data_quality_checks(checks=failing_block_check, report_path=report_file)

    # Report should still be written before raising so engineers can inspect the failure
    assert report_file.is_file()
