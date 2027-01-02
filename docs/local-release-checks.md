# Local PC release checks

## Desktop 1.0.4

The workspace changes build on the [conversation tools](https://github.com/FarhanAaqil/Autonomous-Orchestrator-Agent/pull/35), [source and inbox readers](https://github.com/FarhanAaqil/Autonomous-Orchestrator-Agent/pull/36), [project board](https://github.com/FarhanAaqil/Autonomous-Orchestrator-Agent/pull/37), [schedule editor](https://github.com/FarhanAaqil/Autonomous-Orchestrator-Agent/pull/38) and [desktop controls](https://github.com/FarhanAaqil/Autonomous-Orchestrator-Agent/pull/39).

- Browser checks cover draft recovery after reload, inactive weekday creation and Ctrl+K navigation. A simulated Gmail thread checks that embedded markup remains text and that only the expected reply reaches the proposal endpoint. No live message was sent.
- Account tests check cross-account reads, edits and deletion, including a stale revision. The scheduler preview test compares the schedule count before and after preview.
- The Windows package is unsigned. Keep the prior desktop folder when testing a local build. Check the shortcut target and launch with `--smoke-test` while no other Toji instance is running. This exercises startup and page loading only.
- The database advances through migrations 20 and 21. Back up before upgrading. The previous version enforces an exact schema check. To roll back, stop work, preserve a new backup, restore the pre-upgrade archive into an empty isolated database with the matching previous build, verify counts and permissions, then switch the backend and shortcut together. Reconcile new records first.
- This local release has no verified live delivery test, autonomous multi-branch workflow editor, signed update channel or public hosting certification.

## Earlier baseline

Verified on 2026-12-13 for the local-PC scope. Public hosting is deferred and public registration remains disabled.

- The complete local regression suite passed 468 tests without skips, including PostgreSQL tenant isolation and encrypted restore. Subsequent router/evaluation changes passed 28 focused checks; the Docker address-allocation correction passed two new checks alongside 59 existing network/browser checks.
- Frontend lint, six frontend unit tests, 13 compiled browser workflows, API contract checks, compressed bundle limits and three desktop endpoint tests passed. CI runs the entire final suite independently.
- The final router development run scored 101/103 (98.06%), with minimum class F1 0.9231. The fresh frozen live release run scored 97/106 (91.51%), with every class F1 at least 0.80. The previous complete run failed two class thresholds and was not accepted. No thresholds or frozen labels were changed.
- `eval/release-report.json` contains the actual final predictions and source/prompt/dataset hashes. CI recomputes its score without a provider key, under the operator-approved provenance tradeoff described in `router-release-evidence.md`. This is recorded local evidence, not an independent provider call from CI.
- The working database was backed up and migrated from schema 10 to 18 after successful disposable rehearsal. Checked record counts were preserved and restricted runtime-role validation passed. Admin credentials were preserved.
- The encrypted Windows backup task runs at 02:15 local time with limited privileges, including on battery. A real scheduled archive restored successfully into a disposable database with restored sessions revoked. Docker and a signed-in Windows session are required. Encryption keys stay in ignored local configuration.
- Container health and all readiness dependencies passed. A Docker restart exposed a fixed/dynamic address collision; the corrected dynamic pool excludes the sandbox addresses, and readiness passed after recreation and subsequent Docker restart.

These checks establish the tested local release scope. They are not an independent security certification or evidence of public production deployment. Public SMTP/OAuth/domain/payment/monitoring configuration, off-host recovery and independent launch review remain separate deployment work.
