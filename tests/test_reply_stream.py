from types import SimpleNamespace
from threading import Event
import pytest

from orchestrator_core.core import provider


def test_first_delta_before_completion_and_provider_usage(monkeypatch):
    received = Event()
    usage = object()

    def create(**options):
        assert options['stream']
        yield SimpleNamespace(choices=['first'])
        assert received.wait(2)
        yield SimpleNamespace(choices=[], x_groq=SimpleNamespace(usage=usage))

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    charges = []
    monkeypatch.setattr(provider, 'settle', lambda *args: charges.append(args))
    stream = provider.accounted_stream(client, {}, 'hold', 'db')
    assert next(stream).choices == ['first']
    assert not charges
    received.set()
    assert list(stream) == []
    assert charges == [('db', 'hold', usage)]


def test_interruption_keeps_reservation(monkeypatch):
    def create(**options):
        yield SimpleNamespace(choices=['part'])
        raise RuntimeError('interrupted')

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(provider, 'settle', lambda *args: pytest.fail('partial usage'))
    with pytest.raises(RuntimeError, match='interrupted'):
        list(provider.accounted_stream(client, {}, 'hold', 'db'))


def test_stalled_stream_has_one_deadline():
    unblock = Event()
    try:
        with pytest.raises(TimeoutError):
            list(provider.bounded_stream(lambda: unblock.wait(1), timeout=0.02))
    finally:
        unblock.set()


def test_reply_always_sorts_after_prompt():
    from orchestrator_core.routes.dispatch import reply_timestamp
    prompt = "2100-01-01T00:00:01.000002+00:00"
    assert reply_timestamp(prompt) > prompt
