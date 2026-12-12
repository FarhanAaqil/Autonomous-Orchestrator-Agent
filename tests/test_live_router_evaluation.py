import json
import pytest
from scripts import evaluate_live_router as evaluator


def test_frozen_gate_rejects_resume_before_loading_credentials(monkeypatch):
    monkeypatch.setattr('sys.argv', ['evaluate_live_router', '--split', 'test', '--resume', 'untrusted.json'])
    def forbidden(*args, **kwargs):
        raise AssertionError('Credentials must not load for an invalid invocation')
    monkeypatch.setattr('dotenv.dotenv_values', forbidden)
    with pytest.raises(SystemExit) as error:
        evaluator.main()
    assert error.value.code == 2


def test_live_gate_scores_fresh_predictions_and_keeps_key_out_of_report(monkeypatch, tmp_path):
    import dotenv
    from orchestrator_core.models import RouterResult
    key = 'private-evaluation-fixture-key'
    monkeypatch.setenv('GROQ_API_KEY', key)
    monkeypatch.setattr(dotenv, 'dotenv_values', lambda path: {})
    monkeypatch.setattr(dotenv, 'load_dotenv', dotenv.load_dotenv)
    monkeypatch.setattr(evaluator.time, 'sleep', lambda duration: None)
    calls = []
    def classify(command, **kwargs):
        calls.append((command, kwargs))
        return RouterResult(agent='general_chat_agent', confidence=0.9, reasoning='Fixed fixture prediction')
    monkeypatch.setattr('orchestrator_core.core.router.classify', classify)
    report = tmp_path / 'report.json'
    monkeypatch.setattr('sys.argv', ['evaluate_live_router', '--split', 'test', '--delay', '0', '--report-file', str(report)])
    # Restore all environment changes made by this CLI after the test.
    for name in ('ROUTER_MODEL','DATABASE_URL','MIGRATION_DATABASE_URL','DATABASE_PATH','ENVIRONMENT','ALLOW_INSECURE_LOCAL','EXECUTOR_HMAC_SECRET'):
        monkeypatch.setenv(name, evaluator.os.environ.get(name, ''))
    assert evaluator.main() == 1
    data = json.loads(report.read_text())
    assert data['complete'] and data['metrics']['mode'] == 'live'
    assert len(calls) == data['metrics']['total'] == 106
    assert all(kwargs == {'use_cache': False, 'allow_fallback': False} for _, kwargs in calls)
    assert data['metrics']['accuracy'] < 0.9
    assert key not in report.read_text()



def test_transport_retry_is_bounded_and_keeps_first_returned_prediction(monkeypatch):
    sleeps = []
    monkeypatch.setattr(evaluator.time, 'sleep', sleeps.append)
    calls = []
    returned_prediction = object()
    def classify(command, **kwargs):
        calls.append((command, kwargs))
        if len(calls) < 3:
            raise TimeoutError('private transport detail')
        return returned_prediction
    prediction, attempts = evaluator.predict_with_retries(classify, 'synthetic fixture')
    assert prediction is returned_prediction and attempts == 3
    assert sleeps == [30, 30]
    assert all(options == {'use_cache': False, 'allow_fallback': False} for _, options in calls)


def test_transport_retry_exhaustion_aborts_without_a_prediction(monkeypatch):
    monkeypatch.setattr(evaluator.time, 'sleep', lambda seconds: None)
    calls = []
    def classify(*args, **kwargs):
        calls.append(1)
        raise TimeoutError('private detail')
    with pytest.raises(TimeoutError):
        evaluator.predict_with_retries(classify, 'fixture')
    assert len(calls) == 3


def test_invalid_response_is_not_retried(monkeypatch):
    calls = []
    def classify(*args, **kwargs):
        calls.append(1)
        raise ValueError('Invalid model response')
    with pytest.raises(ValueError):
        evaluator.predict_with_retries(classify, 'fixture')
    assert len(calls) == 1
