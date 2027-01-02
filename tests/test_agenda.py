from unittest.mock import Mock
import pytest
from orchestrator_core.core import agenda


def test_agenda_scope_and_sources(monkeypatch):
    token = Mock(return_value='fixture')
    monkeypatch.setattr(agenda, 'access_token', token)
    response = Mock(status_code=200)
    response.json.return_value={'items':[{'summary':'Plan', 'start':{'date':'2026-10-25'}, 'htmlLink':'javascript:x'},
                                         {'status':'cancelled'}]}
    monkeypatch.setattr(agenda.requests, 'get', Mock(return_value=response))
    result = agenda.agenda(None, 'owner', 'calendar', 7)
    token.assert_called_once_with(None, 'owner', 'calendar', agenda.SCOPES['calendar'])
    assert result['items'] == [{'title':'Plan','when':'2026-10-25','url':''}]
    with pytest.raises(agenda.ConnectionUnavailable):
        agenda.agenda(None, 'owner', 'other')
