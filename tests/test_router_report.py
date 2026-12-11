import copy
import hashlib
import json
import pytest
from scripts import verify_router_report as checker


@pytest.fixture
def report():
    rows = json.loads((checker.ROOT / "eval/fixed_set.json").read_text(encoding="utf-8"))
    return {
        "complete": True, "error": None, "mode": "live", "split": "test", "model": "openai/gpt-oss-120b",
        "dataset_sha256": checker.digest(checker.ROOT / "eval/fixed_set.json"),
        "router_sha256": checker.digest(checker.ROOT / "orchestrator_core/core/router.py"),
        "prompt_sha256": hashlib.sha256(checker._build_system_prompt().encode()).hexdigest(),
        "results": [{"id": row["id"], "expected": row["expected_agent"], "predicted": row["expected_agent"]} for row in rows if row.get("split") == "test"],
    }


def test_report_scores_predictions_instead_of_trusting_claimed_metrics(report):
    assert checker.verify(report)["accuracy"] == 1
    for result in report["results"]:
        result.update(predicted="general_chat_agent", correct=True)
    report["metrics"] = {"accuracy": 1}
    with pytest.raises(ValueError, match="Accuracy"):
        checker.verify(report)


@pytest.mark.parametrize("field,value", [("router_sha256", "stale"), ("dataset_sha256", "stale"), ("prompt_sha256", "stale"), ("complete", False), ("error", "interrupted"), ("split", "dev"), ("mode", "offline")])
def test_stale_or_incomplete_report_is_rejected(report, field, value):
    report[field] = value
    with pytest.raises(ValueError):
        checker.verify(report)


def test_missing_or_duplicated_cases_are_rejected(report):
    incomplete = copy.deepcopy(report)
    incomplete["results"].pop()
    with pytest.raises(ValueError):
        checker.verify(incomplete)
    report["results"][1] = report["results"][0]
    with pytest.raises(ValueError):
        checker.verify(report)
