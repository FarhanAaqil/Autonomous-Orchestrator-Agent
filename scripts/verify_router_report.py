"""Verify reviewed local Groq evidence; does not call a provider or prove provenance."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval.run_eval import compute_metrics, check_ci_gate
from orchestrator_core.core.router import _build_system_prompt, SUPPORTED_AGENTS


def digest(path):
    return hashlib.sha256(path.read_text(encoding="utf-8").encode()).hexdigest()


def verify(report):
    expected = {
        "complete": True, "error": None, "mode": "live", "split": "test",
        "model": "openai/gpt-oss-120b",
        "dataset_sha256": digest(ROOT / "eval/fixed_set.json"),
        "router_sha256": digest(ROOT / "orchestrator_core/core/router.py"),
        "prompt_sha256": hashlib.sha256(_build_system_prompt().encode()).hexdigest(),
    }
    if any(report.get(key) != value for key, value in expected.items()):
        raise ValueError("Evidence is incomplete or does not match the release router, prompt, model and dataset")
    rows = [row for row in json.loads((ROOT / "eval/fixed_set.json").read_text(encoding="utf-8")) if row.get("split") == "test"]
    results = report.get("results", [])
    if len(results) != len(rows):
        raise ValueError("Evidence must include every frozen test case exactly once")
    scored = []
    for row, result in zip(rows, results):
        predicted = result.get("predicted")
        if result.get("id") != row["id"] or result.get("expected") != row["expected_agent"]:
            raise ValueError("Evidence case order or expected label does not match the frozen dataset")
        if predicted is not None and predicted not in SUPPORTED_AGENTS:
            raise ValueError("Evidence contains an unknown predicted agent")
        scored.append({**result, "expected": row["expected_agent"], "correct": predicted == row["expected_agent"], "clarification": predicted is None, "ambiguous": row.get("ambiguous", False), "adversarial": row.get("adversarial", False)})
    metrics = compute_metrics(scored)
    metrics["mode"] = "live"
    passed, failures = check_ci_gate(metrics, "test")
    if not passed:
        raise ValueError("; ".join(failures))
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        metrics = verify(json.loads(args.report.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Router release evidence rejected: {error}")
        return 1
    print(f"Reviewed local evidence passes: {metrics['correct']}/{metrics['total']} ({metrics['accuracy']:.1%}); no provider request was made in CI")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
