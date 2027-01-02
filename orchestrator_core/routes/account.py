"""Personal account metadata, usage, and manually administered plan expiry."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, SecretStr
from orchestrator_core.core.ownership import request_owner
from orchestrator_core.core.plans import account_plan, usage_summary, grant_plan
from orchestrator_core.core.connections import list_connections, disconnect
from orchestrator_core.storage.db import get_db_connection

router = APIRouter(prefix='/account', tags=['Account'])


def personal_owner(owner=Depends(request_owner)):
    if owner is None:
        raise HTTPException(401, 'Sign in with a personal account')
    return owner


@router.get('')
def account_summary(db=Depends(get_db_connection), owner=Depends(personal_owner)):
    row = db.execute('SELECT username,email,email_verified_at,execution_mode FROM users WHERE id=? AND active=1', (owner,)).fetchone()
    if not row:
        raise HTTPException(401, 'Account unavailable')
    return {**dict(row), **account_plan(db, owner), 'usage': usage_summary(db, owner)}


@router.get('/connections')
def connections(db=Depends(get_db_connection), owner=Depends(personal_owner)):
    return list_connections(db, owner)


@router.delete('/connections/{provider}')
def disconnect_provider(provider: str, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    disconnect(db, owner, provider)
    return {'disconnected': True}


class PlanGrant(BaseModel):
    plan: str
    paid_until: str | None = None


@router.put('/users/{user_id}/plan')
def change_plan(user_id: str, body: PlanGrant, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    try:
        grant_plan(db, owner, user_id, body.plan, body.paid_until)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return account_plan(db, user_id)


@router.get('/connections/readiness')
def connection_readiness(desktop: bool = False, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    from orchestrator_core.core.oauth import SCOPES, configuration, require_email_beta, DESKTOP_CALLBACK
    from orchestrator_core.core.connections import keyring, ConnectionUnavailable
    result = {}
    for provider, scopes in SCOPES.items():
        item = {'scopes': scopes, 'callback': DESKTOP_CALLBACK if desktop else None, 'reason': None}
        try:
            keyring()
            item['callback'] = configuration(provider, desktop=desktop)['redirect_uri']
            if provider.startswith('gmail_'):
                require_email_beta(db, owner)
        except ConnectionUnavailable as exc:
            item['reason'] = str(exc)
        result[provider] = item
    return result


class BrowserReturn(BaseModel):
    state: SecretStr
    code: SecretStr


@router.post('/connections/{provider}/finish')
def desktop_return(provider: str, body: BrowserReturn, request: Request,
                   db=Depends(get_db_connection), owner=Depends(personal_owner)):
    from orchestrator_core.core.oauth import complete
    from orchestrator_core.core.connections import ConnectionUnavailable
    session = request.cookies.get('orchestrator_session')
    state, code = body.state.get_secret_value(), body.code.get_secret_value()
    if not session or not state or not code or len(state) != 43 or len(code) > 4096:
        raise HTTPException(400, 'Invalid browser response')
    try:
        complete(db, owner, provider, session, state, code, desktop=True)
    except ConnectionUnavailable as exc:
        raise HTTPException(400, str(exc)) from None
    return {'connected': True}


@router.post('/connections/{provider}/start')
def start_connection(provider: str, request: Request, desktop: bool = False, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    from orchestrator_core.core.oauth import begin
    from orchestrator_core.core.connections import ConnectionUnavailable
    try:
        return {'url': begin(db, owner, provider, request.cookies.get('orchestrator_session'), desktop=desktop)}
    except ConnectionUnavailable as exc:
        raise HTTPException(400, str(exc)) from None


@router.get('/connections/{provider}/callback')
def finish_connection(provider: str, request: Request, state: str = '', code: str = '', db=Depends(get_db_connection), owner=Depends(personal_owner)):
    from orchestrator_core.core.oauth import complete
    from orchestrator_core.core.connections import ConnectionUnavailable
    try:
        complete(db, owner, provider, request.cookies.get('orchestrator_session'), state, code)
    except ConnectionUnavailable as exc:
        raise HTTPException(400, str(exc)) from None
    return RedirectResponse('/#connection=complete', status_code=303, headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'})


class PersonalToken(BaseModel):
    token: SecretStr


@router.put('/connections/{provider}')
def save_personal_token(provider: str, body: PersonalToken, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    from orchestrator_core.core.connections import validate_personal_token, store_connection, require_connection_capacity, ConnectionUnavailable
    try:
        require_connection_capacity(db, owner, provider)
        secret = validate_personal_token(provider, body.token.get_secret_value())
        store_connection(db, owner, provider, secret, [])
    except ConnectionUnavailable as exc:
        raise HTTPException(400, str(exc)) from None
    return {'connected': True, 'provider': provider}


class ExecutionPreference(BaseModel):
    mode: str


@router.put('/execution-mode')
def execution_preference(body: ExecutionPreference, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    if body.mode not in ('simulation', 'live'):
        raise HTTPException(400, 'Choose simulation or live')
    from orchestrator_core.storage.transactions import transaction
    from orchestrator_core.storage.db import log_audit
    with transaction(db):
        user = db.execute('SELECT email_verified_at FROM users WHERE id=? AND active=1', (owner,)).fetchone()
        if not user or (body.mode == 'live' and not user['email_verified_at']):
            raise HTTPException(403, 'Verify your email before enabling live actions')
        db.execute('UPDATE users SET execution_mode=? WHERE id=?', (body.mode, owner))
        # Pending consent is never repurposed after a preference change.
        db.execute("UPDATE approvals SET status='superseded',version=version+1 WHERE user_id=? AND status IN ('pending','approved') AND execution_mode<>?", (owner, body.mode))
        log_audit(db, owner, 'execution_preference_changed', 'user', owner, {'mode': body.mode})
    return {'mode': body.mode}


@router.get('/users/{user_id}/summary')
def administrator_summary(user_id: str, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    if not db.execute("SELECT 1 FROM users WHERE id=? AND active=1 AND role='administrator'", (owner,)).fetchone():
        raise HTTPException(403, 'Administrator required')
    try:
        return {**account_plan(db, user_id), 'usage': usage_summary(db, user_id)}
    except ValueError:
        raise HTTPException(404, 'Active account not found') from None


@router.get('/export')
def export_account(db=Depends(get_db_connection), owner=Depends(personal_owner)):
    from fastapi.responses import JSONResponse
    from orchestrator_core.core.ownership import OWNED_TABLES
    from orchestrator_core.core.identity import now
    from orchestrator_core.storage.transactions import transaction
    with transaction(db):
        profile = db.execute('SELECT id,username,email,role,created_at,email_verified_at,plan,paid_until,execution_mode FROM users WHERE id=?', (owner,)).fetchone()
        data = {'exported_at': now().isoformat(), 'profile': dict(profile), 'connections': list_connections(db, owner), 'records': {}}
        for table in OWNED_TABLES + ('workspace_cards',):
            rows = db.execute(f'SELECT * FROM {table} WHERE user_id=? LIMIT 50001', (owner,)).fetchall()
            if len(rows) > 50000:
                raise HTTPException(413, 'This account requires an administrator-assisted export; no partial export was produced')
            data['records'][table] = [dict(row) for row in rows]
    return JSONResponse(data, headers={'Content-Disposition': 'attachment; filename="toji-account.json"', 'Cache-Control': 'no-store'})


class AccountDeletion(BaseModel):
    password: SecretStr
    confirmation: str


@router.post('/delete')
def delete_account(body: AccountDeletion, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    from fastapi.responses import JSONResponse
    from orchestrator_core.core.account_data import remove_account, AccountRemovalError
    if body.confirmation != 'DELETE MY ACCOUNT':
        raise HTTPException(400, 'Type DELETE MY ACCOUNT to confirm')
    try:
        remove_account(db, owner, body.password.get_secret_value())
    except AccountRemovalError as exc:
        raise HTTPException(409, str(exc)) from None
    response = JSONResponse({'deleted': True}, headers={'Cache-Control': 'no-store'})
    response.delete_cookie('orchestrator_session', path='/')
    return response


@router.post('/connections/{provider}/check')
def verify_connection(provider: str, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    from orchestrator_core.core.personal_providers import check_provider
    from orchestrator_core.core.connections import ConnectionUnavailable
    try:
        return check_provider(db, owner, provider)
    except ConnectionUnavailable as exc:
        raise HTTPException(400, str(exc)) from None


class MailQuery(BaseModel):
    query: str = 'in:inbox'
    thread: str | None = None
    page: str | None = None


@router.post('/mail/read')
def read_account_mail(body: MailQuery, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    from orchestrator_core.core.mailbox import mailbox
    from orchestrator_core.core.connections import ConnectionUnavailable
    from fastapi.responses import JSONResponse
    try:
        result = mailbox(db, owner, body.query, body.thread, body.page)
    except ConnectionUnavailable as exc:
        raise HTTPException(400, str(exc)) from None
    return JSONResponse(result, headers={'Cache-Control':'no-store'})


class ReplyDraft(BaseModel):
    thread: str
    message_id: str
    address: str
    subject: str
    text: str


@router.post('/mail/propose')
def propose_reply(body: ReplyDraft, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    from orchestrator_core.core.mailbox import mailbox
    from orchestrator_core.core.connections import ConnectionUnavailable
    from orchestrator_core.core.approval_gate import request_approval
    from orchestrator_core.core.policy import execution_scope, require_execution
    require_execution(db, 'email_agent', 'send_email')
    try:
        latest = mailbox(db, owner, thread=body.thread)['messages'][-1]
    except ConnectionUnavailable as exc:
        raise HTTPException(400, str(exc)) from None
    if not body.message_id or body.message_id != latest['message_id'] or latest['address'] != body.address:
        raise HTTPException(409, 'The thread changed. Reopen it and verify the recipient.')
    payload = {'to_email':body.address, 'subject':body.subject, 'body':body.text,
               'thread_id':body.thread, 'in_reply_to':body.message_id}
    with execution_scope('email_agent', owner=owner):
        return {'approval_id':request_approval('send_email', payload, db)}


@router.get('/agenda/{provider}')
def account_agenda(provider: str, days: int = 1, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    from fastapi.responses import JSONResponse
    from orchestrator_core.core.agenda import agenda
    from orchestrator_core.core.connections import ConnectionUnavailable
    if days not in (1, 7):
        raise HTTPException(400, 'Choose a day or a week')
    try:
        return JSONResponse(agenda(db, owner, provider, days), headers={'Cache-Control': 'no-store'})
    except ConnectionUnavailable as exc:
        raise HTTPException(400, str(exc)) from None



from datetime import date
from typing import Literal
from uuid import uuid4
from pydantic import Field, ConfigDict
from orchestrator_core.storage.transactions import transaction
from orchestrator_core.core.identity import now


class Card(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    project: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default='', max_length=30000)
    kind: Literal['Task','Note','Draft','Application','Reminder','Repository','Output','Instructions']
    stage: Literal['To do','Doing','Done'] = 'To do'
    due: date | None = None
    favorite: bool = False
    revision: int = Field(default=0, ge=0)


@router.get('/cards')
def list_cards(db=Depends(get_db_connection), owner=Depends(personal_owner)):
    from fastapi.responses import JSONResponse
    rows = db.execute('SELECT id,project,title,body,kind,stage,due,favorite,revision,modified FROM workspace_cards WHERE user_id=? ORDER BY favorite DESC,modified DESC', (owner,))
    return JSONResponse([dict(row) for row in rows.fetchall()], headers={'Cache-Control':'no-store'})


@router.post('/cards')
def create_card(body: Card, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    with transaction(db):
        if db.execute('SELECT COUNT(*) FROM workspace_cards WHERE user_id=?', (owner,)).fetchone()[0] >= 250:
            raise HTTPException(409, 'Remove an old card before saving another (250 maximum).')
        key = uuid4().hex
        db.execute('INSERT INTO workspace_cards VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                   (key,owner,body.project,body.kind,body.title,body.body,body.stage,
                    body.due.isoformat() if body.due else None,int(body.favorite),1,now().isoformat()))
        return {'id':key}


@router.put('/cards/{key}')
def edit_card(key: str, body: Card, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    with transaction(db):
        result = db.execute('UPDATE workspace_cards SET project=?,kind=?,title=?,body=?,stage=?,due=?,favorite=?,modified=?,revision=revision+1 WHERE id=? AND user_id=? AND revision=?',
                            (body.project,body.kind,body.title,body.body,body.stage,body.due.isoformat() if body.due else None,
                             int(body.favorite),now().isoformat(),key,owner,body.revision))
        if result.rowcount != 1:
            raise HTTPException(409, 'Card changed or unavailable. Refresh and retry.')
    return {'id':key}


@router.delete('/cards/{key}')
def delete_card(key: str, revision: int, db=Depends(get_db_connection), owner=Depends(personal_owner)):
    with transaction(db):
        if db.execute('DELETE FROM workspace_cards WHERE id=? AND user_id=? AND revision=?', (key,owner,revision)).rowcount != 1:
            raise HTTPException(409, 'Card changed or unavailable. Refresh and retry.')
    return {'deleted':True}



class ThreadLabel(BaseModel):
    thread: str
    label: Literal['STARRED','IMPORTANT','INBOX','UNREAD']
    operation: Literal['apply','remove']


@router.post('/mail/label')
def propose_label(body: ThreadLabel,db=Depends(get_db_connection),owner=Depends(personal_owner)):
    from orchestrator_core.core.review_sources import mail_snapshot
    from orchestrator_core.core.connections import ConnectionUnavailable
    from orchestrator_core.core.personal_providers import access_token
    from orchestrator_core.core.oauth import SCOPES
    from orchestrator_core.core.policy import execution_scope
    from orchestrator_core.core.approval_gate import request_approval
    try:
        def snapshot(provider):
            return mail_snapshot(access_token(db, owner, provider, SCOPES[provider]),body.thread)
        payload = snapshot('gmail_read')
        if snapshot('gmail_modify') != payload:
            raise HTTPException(409,'Connect the same Gmail account and refresh this thread')
    except ConnectionUnavailable as exc:
        raise HTTPException(400,str(exc)) from None
    with execution_scope('email_agent',owner=owner):
        return {'approval_id':request_approval('gmail_label',{**payload,**body.model_dump()},db)}


class IssueLookup(BaseModel):
    repo: str
    issue_number: int = Field(gt=0)


@router.post('/github/issue')
def lookup_issue(body: IssueLookup,db=Depends(get_db_connection),owner=Depends(personal_owner)):
    from orchestrator_core.core.review_sources import issue_snapshot
    from orchestrator_core.core.connections import ConnectionUnavailable
    from orchestrator_core.core.personal_providers import access_token
    try:
        return issue_snapshot(access_token(db,owner,'github'),body.repo,body.issue_number)
    except ConnectionUnavailable as exc:
        raise HTTPException(400,str(exc)) from None


class ReviewedIssue(IssueLookup):
    title: str = Field(min_length=1,max_length=256)
    body: str = Field(max_length=60000)
    updated_at: str


@router.post('/github/propose')
def propose_issue(body: ReviewedIssue,db=Depends(get_db_connection),owner=Depends(personal_owner)):
    from orchestrator_core.core.policy import execution_scope
    from orchestrator_core.core.approval_gate import request_approval
    current = lookup_issue(body,db,owner)
    if current['updated_at'] != body.updated_at:
        raise HTTPException(409,'The issue changed. Reload before editing.')
    with execution_scope('github_agent',owner=owner):
        return {'approval_id':request_approval('github_edit_issue',body.model_dump(),db)}



class LogLookup(BaseModel):
    repo: str
    job: int = Field(gt=0)


@router.post('/github/log')
def inspect_log(body: LogLookup,db=Depends(get_db_connection),owner=Depends(personal_owner)):
    from orchestrator_core.core.review_sources import job_log
    from orchestrator_core.core.connections import ConnectionUnavailable
    from orchestrator_core.core.personal_providers import access_token
    from fastapi.responses import JSONResponse
    try:
        return JSONResponse(job_log(access_token(db,owner,'github'),body.repo,body.job),headers={'Cache-Control':'no-store'})
    except ConnectionUnavailable as exc:
        raise HTTPException(400,str(exc)) from None
