"""Read a bounded Gmail thread as inert text. Only an approval can send a reply."""
import base64
from email.utils import parseaddr
from html.parser import HTMLParser
import re

import requests

from orchestrator_core.core.connections import ConnectionUnavailable
from orchestrator_core.core.oauth import json_response, SCOPES
from orchestrator_core.core.personal_providers import access_token

BASE = 'https://gmail.googleapis.com/gmail/v1/users/me/threads'


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('style', 'script'):
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in ('style', 'script'):
            self.hidden = max(0, self.hidden-1)

    def handle_data(self, data):
        if not self.hidden:
            self.lines.append(data.strip())


def extract(message):
    payload = message.get('payload', {})
    fields = {h['name'].lower(): h['value'] for h in payload.get('headers', [])}
    pending, plain, html, files = [payload], [], [], []
    for _ in range(100):
        if not pending:
            break
        part = pending.pop()
        if part.get('filename'):
            files.append(str(part['filename'])[:200])
            continue
        pending.extend(reversed(part.get('parts', [])[:100]))
        kind = part.get('mimeType')
        raw = part.get('body', {}).get('data', '')
        if kind not in ('text/plain', 'text/html') or not raw:
            continue
        try:
            text = base64.urlsafe_b64decode(raw[:65536] + '===').decode('utf-8', errors='replace')
        except ValueError:
            continue
        if kind == 'text/plain':
            plain.append(text)
        else:
            parser = PlainText()
            parser.feed(text)
            html.extend(parser.lines)
    return {'sender': fields.get('from', 'Unknown'), 'address': parseaddr(fields.get('from', ''))[1],
            'subject': fields.get('subject', '(no subject)'), 'date': fields.get('date', ''),
            'text': ('\n'.join(plain or html) or message.get('snippet', ''))[:12000], 'files': files,
            'message_id': fields.get('message-id', '')}


def mailbox(db, owner, query='in:inbox', thread=None, page=None):
    if thread and not re.fullmatch('[0-9a-fA-F]{1,64}', thread):
        raise ConnectionUnavailable('Invalid Gmail thread')
    token = access_token(db, owner, 'gmail_read', SCOPES['gmail_read'])
    params = {'format': 'full'} if thread else {'q': query[:300], 'maxResults': 15, 'pageToken': page}
    try:
        data = json_response(requests.get(BASE+('/'+thread if thread else ''), params=params,
                                         headers={'Authorization':'Bearer '+token}, timeout=15, allow_redirects=False))
    except requests.RequestException:
        raise ConnectionUnavailable('Gmail unavailable. Check your connection and retry.') from None
    if thread:
        rows = data.get('messages', [])
        if not rows:
            raise ConnectionUnavailable('No messages available for this thread')
        return {'messages': [extract(m) for m in rows[-30:]], 'total': len(rows)}
    return {'items': [{'id': r['id'], 'snippet': r.get('snippet','')[:280]} for r in data.get('threads', [])[:15]],
            'next': data.get('nextPageToken')}
