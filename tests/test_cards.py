import json
import pytest
from fastapi import HTTPException
from orchestrator_core.core.identity import create_user
from orchestrator_core.routes.account import Card, create_card, edit_card, list_cards, delete_card


def test_saved_draft_is_private_and_versioned(db):
    a,b = [create_user(db, name, 'fixture-password-123')['id'] for name in ('alice','bob')]
    draft = Card(project='Work', title='Offer', body='Original', kind='Draft')
    key = create_card(draft, db, a)['id']
    assert json.loads(list_cards(db,b).body) == []
    draft.revision = 1
    draft.body = 'Next'
    with pytest.raises(HTTPException):
        edit_card(key,draft,db,b)
    edit_card(key,draft,db,a)
    with pytest.raises(HTTPException):
        edit_card(key,draft,db,a)
    with pytest.raises(HTTPException):
        delete_card(key,2,db,b)
    assert json.loads(list_cards(db,a).body)[0]['body'] == 'Next'
    delete_card(key,2,db,a)
    assert json.loads(list_cards(db,a).body) == []
