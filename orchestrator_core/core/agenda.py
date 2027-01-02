"""Time-bounded previews from the current user's read-only grants."""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import requests

from orchestrator_core.core.connections import ConnectionUnavailable
from orchestrator_core.core.oauth import SCOPES, json_response
from orchestrator_core.core.personal_providers import access_token


def agenda(db, owner, provider, days=1):
    now = datetime.now(timezone.utc)
    if provider == 'calendar':
        url = 'https://www.googleapis.com/calendar/v3/calendars/primary/events'
        params = dict(singleEvents='true', orderBy='startTime', maxResults=25, timeMin=now.isoformat(),
                      timeMax=(now+timedelta(days=days)).isoformat(),
                      fields='items(summary,start,htmlLink,status),nextPageToken')
    elif provider == 'drive':
        url = 'https://www.googleapis.com/drive/v3/files'
        params = dict(q='trashed=false', orderBy='modifiedTime desc', pageSize=15,
                      fields='files(name,modifiedTime,webViewLink),nextPageToken')
    else:
        raise ConnectionUnavailable('Unsupported source')
    token = access_token(db, owner, provider, SCOPES[provider])
    try:
        data = json_response(requests.get(url, params=params, headers={'Authorization':'Bearer '+token},
                                          timeout=12, allow_redirects=False))
    except requests.RequestException:
        raise ConnectionUnavailable('Source unavailable. Please retry.') from None
    items = []
    for row in data.get('items' if provider == 'calendar' else 'files', []):
        if row.get('status') == 'cancelled':
            continue
        link = row.get('htmlLink') or row.get('webViewLink') or ''
        if urlsplit(link).scheme != 'https' or urlsplit(link).netloc not in {
                'calendar.google.com', 'www.google.com', 'drive.google.com', 'docs.google.com'}:
            link = ''
        start = row.get('start', {})
        items.append(dict(title=row.get('summary') or row.get('name') or 'Untitled',
                          when=start.get('dateTime') or start.get('date') or row.get('modifiedTime'), url=link))
    return {'items':items, 'more':bool(data.get('nextPageToken'))}
