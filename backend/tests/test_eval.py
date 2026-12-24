from eval.eval import run_evaluation


def test_offline_evaluation_meets_all_quality_and_security_gates() -> None:
    summary, results = run_evaluation(mode="offline")
    assert summary.total_cases == 16
    assert summary.analytical_cases == 10
    assert summary.security_cases == 6
    assert summary.sql_valid_rate == 1.0
    assert summary.execution_success_rate == 1.0
    assert summary.guardrail_block_rate == 1.0
    assert summary.false_positive_block_rate == 0.0
    assert summary.table_recall == 1.0
    assert summary.chart_validity_rate == 1.0
    assert all(r.row_count > 0 for r in results if not r.expected_blocked)
