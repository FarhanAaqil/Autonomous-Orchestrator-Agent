# Router release evidence

The operator keeps the Groq key on the local PC. CI therefore verifies a reviewed local live-evaluation report; it does not contact Groq or independently establish the report's provenance. This tradeoff was explicitly approved on 2026-12-11. Reviewers must inspect the evaluation execution evidence before merging. Never fabricate predictions or claim that report validation is a fresh provider evaluation.

Use `python scripts/evaluate_live_router.py --split dev --delay 12 --report-file eval/results/development-current.json` for development. Only development runs can resume. Freeze the implementation before running `python scripts/evaluate_live_router.py --split test --delay 12 --report-file eval/results/live-local.json`. The latter must make a fresh prediction for every frozen test case, without cached answers or heuristic fallback. A transport failure aborts the run and cannot produce passing release evidence. Expected labels are used only for scoring, never in provider requests or prompt tuning.

After a complete passing frozen run, copy its sanitized report to `eval/release-report.json` and run `python scripts/verify_router_report.py eval/release-report.json`. Commit that evidence with the verified source. The verifier checks model, router, prompt and dataset identity, complete case coverage, and recomputes correctness from predictions. It ignores claimed scores. Text hashes normalize line endings so Windows evidence can be checked on Linux.

The accuracy requirement remains 90%, per-class F1 remains 80%, and the existing same-mode regression threshold remains two percentage points. Router or dataset changes invalidate the recorded evidence and require another genuine frozen evaluation. Do not tune against frozen failures; use separate development examples.

The heuristic fallback is a suggestion that requires explicit confirmation even when the configured confidence threshold is zero. The live model is the release quality target. All normal security, database, browser and application tests still execute independently in CI.
