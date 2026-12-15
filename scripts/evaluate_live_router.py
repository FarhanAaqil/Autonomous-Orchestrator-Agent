"""Explicit opt-in Groq evaluation, with isolated accounting and no heuristic fallback."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))



def predict_with_retries(classifier, command):
    """Retry only transient transport failures, never a returned prediction."""
    from groq import APIConnectionError
    for attempt in range(1, 4):
        try:
            return classifier(command, use_cache=False, allow_fallback=False), attempt
        except Exception as error:
            status = getattr(error, 'status_code', None)
            transient = isinstance(error, (TimeoutError, ConnectionError, APIConnectionError)) or status in (429, 500, 502, 503, 504)
            if not transient or attempt == 3:
                raise
            print(json.dumps({'transient_retry': attempt, 'error_class': type(error).__name__, 'status': status}), flush=True)
            time.sleep(30)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--split', choices=('dev', 'test'), required=True)
    parser.add_argument('--delay', type=float, default=7.0)
    parser.add_argument('--report-file', type=Path, help='Copy the sanitized report to this path for CI artifacts')
    parser.add_argument('--resume', type=Path, help='Resume a matching partial report without repeating completed requests')
    args = parser.parse_args()
    if args.resume and args.split == 'test':
        parser.error('Frozen release evaluation must run all predictions fresh; resume is development-only')
    import dotenv
    values = dotenv.dotenv_values(ROOT / '.env')
    key = os.environ.get('GROQ_API_KEY') or values.get('GROQ_API_KEY')
    if not key:
        print('No configured Groq key; no requests sent')
        return 2
    model = os.environ.get('ROUTER_MODEL') or values.get('ROUTER_MODEL') or 'openai/gpt-oss-120b'
    state = args.resume.resolve().parent if args.resume else Path(tempfile.mkdtemp(prefix='toji-live-eval-'))
    os.environ.update(GROQ_API_KEY=key, ROUTER_MODEL=model, DATABASE_URL='', MIGRATION_DATABASE_URL='', DATABASE_PATH=str(state/'eval.db'), ENVIRONMENT='development', ALLOW_INSECURE_LOCAL='true', EXECUTOR_HMAC_SECRET='isolated-router-evaluation-only-32-characters')
    dotenv.load_dotenv = lambda *unused, **kwargs: False
    from orchestrator_core.storage.db import get_db, run_migrations
    from orchestrator_core.core.router import classify
    from orchestrator_core.models import RouterResult
    with get_db() as db:
        run_migrations(db)
    evaluator = runpy.run_path(str(ROOT/'eval/run_eval.py'))
    raw = (ROOT/'eval/fixed_set.json').read_text(encoding='utf-8').encode()
    rows = [r for r in json.loads(raw) if r.get('split') == args.split]
    identity = {'model': model, 'split': args.split, 'mode': 'live', 'dataset_sha256': hashlib.sha256(raw).hexdigest(), 'prompt_sha256': hashlib.sha256(evaluator['_build_system_prompt']().encode()).hexdigest(), 'router_sha256': hashlib.sha256((ROOT/'orchestrator_core/core/router.py').read_text(encoding='utf-8').encode()).hexdigest()}
    results = []
    started = datetime.now(timezone.utc).isoformat()
    if args.resume:
        previous = json.loads(args.resume.read_text(encoding='utf-8'))
        if any(previous.get(k) != v for k, v in identity.items()):
            raise ValueError('Resume report does not match the model, router, prompt, dataset and split')
        results = previous['results']
        if [r['id'] for r in results] != [r['id'] for r in rows[:len(results)]]:
            raise ValueError('Resume report is not a complete ordered prefix')
        started = previous['started_at']
    destination = state / 'report.json'
    def checkpoint(error=None):
        report = {'started_at': started, **identity, 'complete': len(results) == len(rows), 'results': results, 'error': error}
        if report['complete']:
            report['metrics'] = evaluator['compute_metrics'](results)
            report['metrics']['mode'] = 'live'
        pending = destination.with_suffix('.tmp')
        pending.write_text(json.dumps(report, indent=2), encoding='utf-8')
        pending.replace(destination)
        if args.report_file:
            args.report_file.parent.mkdir(parents=True, exist_ok=True)
            args.report_file.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({'report': str(destination), 'resuming_at': len(results), 'total': len(rows)}), flush=True)
    for index in range(len(results), len(rows)):
        row = rows[index]
        if index:
            time.sleep(max(0, args.delay))
        try:
            prediction, attempts = predict_with_retries(classify, row['command'])
        except Exception as exc:
            # Do not turn transport/configuration failure into a fabricated score.
            error = {'error_class': type(exc).__name__, 'status': getattr(exc, 'status_code', None)}
            headers = getattr(getattr(exc, 'response', None), 'headers', {})
            error['rate_limits'] = {name: headers[name] for name in ('retry-after', 'x-ratelimit-limit-requests', 'x-ratelimit-limit-tokens', 'x-ratelimit-remaining-requests', 'x-ratelimit-remaining-tokens', 'x-ratelimit-reset-requests', 'x-ratelimit-reset-tokens') if name in headers}
            checkpoint(error)
            print(json.dumps({'completed': index, 'total': len(rows), **error, 'release_gate': 'not evaluated'}), flush=True)
            return 2
        predicted = prediction.agent if isinstance(prediction, RouterResult) else None
        results.append({'attempts': attempts, 'id': row['id'], 'expected': row['expected_agent'], 'predicted': predicted, 'correct': predicted == row['expected_agent'], 'clarification': predicted is None, 'confidence': getattr(prediction, 'confidence', 0), 'ambiguous': row.get('ambiguous', False), 'adversarial': row.get('adversarial', False), 'mode': 'live', 'split': args.split})
        checkpoint()
        if (index+1) % 10 == 0:
            print(json.dumps({'completed': index+1, 'total': len(rows)}), flush=True)
    metrics = evaluator['compute_metrics'](results)
    metrics['mode'] = 'live'
    checkpoint()
    print(json.dumps({'report': str(destination), 'accuracy': metrics['accuracy'], 'correct': metrics['correct'], 'total': metrics['total'], 'per_agent': metrics['per_agent']}), flush=True)
    if args.split == 'test':
        passed, failures = evaluator['check_ci_gate'](metrics, 'test')
        print(json.dumps({'gate_passed': passed, 'failures': failures}), flush=True)
        return 0 if passed else 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
