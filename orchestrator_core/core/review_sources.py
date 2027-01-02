"""Read provider revisions without forwarding credentials across redirects."""
import re

import requests

from orchestrator_core.core.connections import ConnectionUnavailable
from orchestrator_core.core.oauth import json_response


def fetch(url, token):
    try:
        return json_response(requests.get(url, headers={'Authorization':'Bearer '+token},
                                          timeout=15, allow_redirects=False))
    except requests.RequestException:
        raise ConnectionUnavailable('Cannot read source. Check permissions.') from None


def mail_snapshot(token, thread):
    if not re.fullmatch('[a-fA-F0-9]{1,64}', thread):
        raise ConnectionUnavailable('Invalid thread')
    base = 'https://gmail.googleapis.com/gmail/v1/users/me/'
    profile = fetch(base+'profile',token)
    data = fetch(base+'threads/'+thread+'?format=minimal&fields=id,messages(id)',token)
    ids = sorted(m['id'] for m in data.get('messages',[]))
    if not profile.get('emailAddress') or data.get('id') != thread or not 1 <= len(ids) <= 100:
        raise ConnectionUnavailable('Cannot verify the thread or more than 100 messages')
    return {'account':profile['emailAddress'],'messages':ids,'thread':thread}


def issue_snapshot(token,repo,number):
    if not re.fullmatch(r'[a-zA-Z0-9_-]+/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*',repo) or number < 1:
        raise ConnectionUnavailable('Enter owner/repository and a positive issue number')
    row = fetch(f'https://api.github.com/repos/{repo}/issues/{number}', token)
    if 'pull_request' in row or row.get('number') != number or not row.get('updated_at'):
        raise ConnectionUnavailable('Select an existing GitHub issue')
    return dict(title=row['title'],body=row.get('body') or '',updated_at=row['updated_at'],repo=repo,issue_number=number)



def job_log(token, repo, job):
    """Accept only GitHub's signed log storage redirect. Never pass the API token on."""
    from urllib.parse import urlsplit
    if not re.fullmatch(r'[a-zA-Z0-9_-]+/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*',repo) or job < 1:
        raise ConnectionUnavailable('Enter owner/repository and a positive workflow job ID')
    try:
        url = f'https://api.github.com/repos/{repo}/actions/jobs/{job}/logs'
        with requests.get(url, headers={'Authorization':'Bearer '+token}, stream=True,
                          timeout=12, allow_redirects=False) as first:
            link = first.headers.get('Location','')
            target = urlsplit(link)
            if (first.status_code != 302 or target.scheme != 'https' or
                    not re.fullmatch(r'[a-z0-9-]+\.(?:blob\.core\.windows\.net|actions\.githubusercontent\.com)',target.netloc)):
                raise ConnectionUnavailable('GitHub log unavailable. Check job ID, retention and permissions.')
        with requests.get(link, stream=True, timeout=12, allow_redirects=False) as response:
            if response.status_code != 200:
                raise ConnectionUnavailable('Log unavailable or expired')
            buf = bytearray()
            for chunk in response.iter_content(8192):
                buf.extend(chunk)
                if len(buf) > 131072:
                    break
            text = buf[:131072].decode('utf-8', errors='replace')
            text = re.sub(r'(?im)^.*(?:password|secret|authorization:|token[ =:]|api[_-]?key|gh[pousr]_|github_pat_).*$', '[sensitive line hidden]', text)
            return {'text':text,'truncated':len(buf)>131072}
    except (requests.RequestException,ValueError):
        raise ConnectionUnavailable('Failed to retrieve job log') from None
