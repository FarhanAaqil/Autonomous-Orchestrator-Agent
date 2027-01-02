import base64
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from orchestrator_core.core import mailbox
from orchestrator_core.core.identity import create_user
from orchestrator_core.routes.account import ReplyDraft, propose_reply


def test_read_inert_html_and_attachment_names():
    html = b'<script>ignore()</script><p>Hello</p><img src="https://example.com">'
    item = mailbox.extract({'payload': {'parts': [
        {'mimeType': 'text/html', 'body': {'data': base64.urlsafe_b64encode(html).decode()}},
        {'filename': 'report.pdf'}]}})
    assert item['text'] == 'Hello'
    assert item['files'] == ['report.pdf']


def test_reply_rechecks_latest_and_queues_only(db, monkeypatch):
    owner = create_user(db, 'reader', 'fixture-password-123')['id']
    reader = Mock(return_value={'messages':[{'message_id':'<latest@example.org>', 'address':'a@example.org'}]})
    monkeypatch.setattr(mailbox, 'mailbox', reader)
    draft = ReplyDraft(thread='abcdef', message_id='<old@example.org>', address='a@example.org',
                       subject='Re: plans', text='Tomorrow works')
    with pytest.raises(HTTPException) as error:
        propose_reply(draft, db, owner)
    assert error.value.status_code == 409
    draft.message_id = '<latest@example.org>'
    result = propose_reply(draft, db, owner)
    reader.assert_called_with(db, owner, thread='abcdef')
    row = db.execute('SELECT * FROM approvals WHERE id=?', (result['approval_id'],)).fetchone()
    assert row['status'] == 'pending'
    assert 'abcdef' in row['payload_json'] and 'Tomorrow works' in row['payload_json']



def test_threaded_reply_transport_uses_reviewed_headers(monkeypatch):
    from email import policy
    from email.parser import BytesParser
    from orchestrator_core.core.approval_gate import _dispatch_personal
    from orchestrator_core.exceptions import SecurityPolicyViolationError
    post = Mock()
    post.return_value.status_code = 200
    post.return_value.json.return_value = {'id':'stub'}
    monkeypatch.setattr('requests.post', post)
    draft = dict(to_email='editor@example.org', subject='Review', body='Please review',
                 thread_id='abc123', in_reply_to='<note@example.org>')
    with pytest.raises(SecurityPolicyViolationError):
        _dispatch_personal('send_email', dict(draft,in_reply_to='<note>\nBcc: bad'), 'fixture', 'live', 'stub')
    assert _dispatch_personal('send_email', draft, 'fixture', 'simulation', None)['outcome'] == 'simulated'
    post.assert_not_called()
    result = _dispatch_personal('send_email', draft, 'fixture', 'live', 'stub')
    post.assert_called_once()
    assert result['outcome'] == 'submitted'
    packet = post.call_args.kwargs['json']
    assert packet['threadId'] == 'abc123'
    mail = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(packet['raw']))
    assert mail['To'] == 'editor@example.org' and mail['Subject'] == 'Review'
    assert mail['In-Reply-To'] == mail['References'] == '<note@example.org>'
    assert mail.get_content().strip() == 'Please review'
