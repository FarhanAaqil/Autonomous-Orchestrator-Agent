from unittest.mock import Mock

from orchestrator_core.core import review_sources
from orchestrator_core.core.approval_gate import _dispatch_personal


def test_new_mail_cannot_be_labelled_under_previous_approval(monkeypatch):
    payload = dict(thread='abc',messages=['ee'],account='a@example.org',operation='apply',label='STARRED')
    post = Mock(return_value=Mock(status_code=204))
    monkeypatch.setattr('requests.post',post)
    snapshot = Mock(return_value={**payload,'messages':['ee','ab']})
    monkeypatch.setattr(review_sources,'mail_snapshot',snapshot)
    assert _dispatch_personal('gmail_label',payload,'id','live','mock')['outcome']=='failed'
    post.assert_not_called()
    snapshot.return_value=payload
    assert _dispatch_personal('gmail_label',payload,'id','live','mock')['outcome']=='submitted'
    assert post.call_args.kwargs['json']=={'ids':['ee'],'addLabelIds':['STARRED']}


def test_issue_change_requires_review_again(monkeypatch):
    patch=Mock()
    monkeypatch.setattr('requests.patch',patch)
    monkeypatch.setattr(review_sources,'issue_snapshot',Mock(return_value={'updated_at':'later'}))
    payload=dict(repo='one/two',issue_number=1,body='a',title='b',updated_at='first')
    assert _dispatch_personal('github_edit_issue',payload,'id','live','mock')['outcome']=='failed'
    patch.assert_not_called()



def test_signed_log_redirect_does_not_receive_token(monkeypatch):
    from unittest.mock import MagicMock
    first, second = MagicMock(), MagicMock()
    first.__enter__.return_value = first
    second.__enter__.return_value = second
    first.status_code = 302
    first.headers={'Location':'https://sample.blob.core.windows.net/job'}
    second.status_code = 200
    second.iter_content.return_value = [b'token=private\nerror here']
    get=Mock(side_effect=[first,second])
    monkeypatch.setattr('requests.get',get)
    result=review_sources.job_log('fixture','owner/repo',7)
    assert 'private' not in result['text'] and 'error here' in result['text']
    assert 'headers' not in get.call_args.kwargs and not get.call_args.kwargs['allow_redirects']
