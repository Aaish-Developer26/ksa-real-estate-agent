"""Unit tests for the evaluation infrastructure.

No actual Ragas API calls are made — the evaluate() function is
mocked in every test that exercises judge logic.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from evals.judges.faithfulness import FaithfulnessJudge
from evals.judges.relevance import AnswerRelevanceJudge
from evals.runner import load_dataset, run_evaluation_suite, save_report

_SAMPLE_RECORDS = [
    {
        "id": "r1",
        "question": "Normalize this listing",
        "contexts": ["raw listing data"],
        "answer": "cleaned output",
        "ground_truth": "expected output",
    }
]


def test_load_dataset_returns_records() -> None:
    records = load_dataset("cleaning_eval_dataset.json")
    assert len(records) > 0
    required = ["question", "contexts", "answer", "ground_truth"]
    for record in records:
        missing = [key for key in required if key not in record]
        assert not missing, f"record {record.get('id')} missing {missing}"


def test_load_dataset_file_not_found() -> None:
    with pytest.raises(FileNotFoundError):
        load_dataset("nonexistent.json")


def test_faithfulness_judge_handles_ragas_failure() -> None:
    judge = FaithfulnessJudge()
    with patch(
        "evals.judges.faithfulness.evaluate", side_effect=Exception("API error")
    ):
        result = judge.evaluate_dataset(_SAMPLE_RECORDS, "test")
    assert result["passed"] is False
    assert result["error"] is not None
    assert result["score"] == 0.0


def test_relevance_judge_handles_ragas_failure() -> None:
    judge = AnswerRelevanceJudge()
    with patch(
        "evals.judges.relevance.evaluate", side_effect=Exception("API error")
    ):
        result = judge.evaluate_dataset(_SAMPLE_RECORDS, "test")
    assert result["passed"] is False
    assert result["error"] is not None
    assert result["score"] == 0.0


def _passing_result(label: str) -> dict:
    return {
        "dataset_name": label,
        "metric": "faithfulness",
        "score": 0.9,
        "passed": True,
        "threshold": 0.75,
        "record_count": 1,
        "record_level_scores": [0.9],
        "error": None,
    }


def test_run_evaluation_suite_structure() -> None:
    mock_faithfulness_judge = MagicMock()
    mock_faithfulness_judge.evaluate_dataset.side_effect = (
        lambda records, label: _passing_result(label)
    )
    mock_relevance_judge = MagicMock()
    mock_relevance_judge.evaluate_dataset.side_effect = (
        lambda records, label: _passing_result(label)
    )

    with (
        patch("evals.runner.FaithfulnessJudge", return_value=mock_faithfulness_judge),
        patch("evals.runner.AnswerRelevanceJudge", return_value=mock_relevance_judge),
        patch("evals.runner.load_dataset", return_value=_SAMPLE_RECORDS),
    ):
        result = run_evaluation_suite()

    for key in ("run_id", "timestamp", "overall_status", "results", "failed_metrics", "details"):
        assert key in result
    assert result["overall_status"] == "PASS"


def test_run_evaluation_suite_fails_on_low_score() -> None:
    mock_faithfulness_judge = MagicMock()

    def _mixed_result(records: list, label: str) -> dict:
        if label == "cleaning_faithfulness":
            return {
                "dataset_name": label,
                "metric": "faithfulness",
                "score": 0.5,
                "passed": False,
                "threshold": 0.75,
                "record_count": 1,
                "record_level_scores": [0.5],
                "error": None,
            }
        return _passing_result(label)

    mock_faithfulness_judge.evaluate_dataset.side_effect = _mixed_result
    mock_relevance_judge = MagicMock()
    mock_relevance_judge.evaluate_dataset.side_effect = (
        lambda records, label: _passing_result(label)
    )

    with (
        patch("evals.runner.FaithfulnessJudge", return_value=mock_faithfulness_judge),
        patch("evals.runner.AnswerRelevanceJudge", return_value=mock_relevance_judge),
        patch("evals.runner.load_dataset", return_value=_SAMPLE_RECORDS),
    ):
        result = run_evaluation_suite()

    assert result["overall_status"] == "FAIL"
    assert len(result["failed_metrics"]) > 0


def test_save_report_creates_file() -> None:
    report = {"run_id": "abc-123", "overall_status": "PASS"}
    path = save_report(report)
    try:
        assert path.exists()
        assert path.suffix == ".json"
        assert json.loads(path.read_text()) == report
    finally:
        path.unlink(missing_ok=True)
