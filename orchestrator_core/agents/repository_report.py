"""Summarize verified GitHub responses without sending code to another service."""
from base64 import b64decode
import re
from urllib.parse import quote


def clean(value):
    return re.sub(r'[\r\n`|<>\[\]]', ' ', str(value))[:180]


def repository_report(get, repo, command):
    if not repo or not re.fullmatch(r'[\w-]+/[\w.-]+', repo) or '..' in repo:
        return 'Provide the owner/repository and PR number or a GitHub link.'
    base = '/repos/' + repo
    url = 'https://github.com/' + repo
    lower = command.casefold()
    number = re.search(r'(?:pull/|pull request\s*#?|\bpr\s*#?|#)(\d+)', lower)
    if 'workflow' in lower or 'build' in lower or re.search(r'\bci\b', lower):
        data = get(base+'/actions/runs?per_page=5')
        runs = (data or {}).get('workflow_runs', [])
        lines = [f'### [{repo} workflows]({url}/actions)']
        for r in runs[:5]:
            run = str(int(r['id']))
            lines.append(f"- [{clean(r['name'])}]({url}/actions/runs/{run}) · {r.get('conclusion') or r['status']}")
            if r.get('conclusion') == 'failure':
                jobs = get(base+'/actions/runs/'+run+'/jobs?per_page=10')
                for job in (jobs or {}).get('jobs', []):
                    for step in job.get('steps', []):
                        if step.get('conclusion') == 'failure':
                            lines.append(f"  - Failed step · {clean(job['name'])} / {clean(step['name'])}")
        return '\n'.join(lines) if runs else 'No workflow runs available.'
    if 'issue' in lower and not re.search(r'\b(pr|pull)\b', lower):
        rows = get(base+'/issues?state=open&per_page=15')
        return '\n'.join(f"- [#{int(r['number'])}]({url}/issues/{int(r['number'])}) {clean(r['title'])}" for r in rows or [] if 'pull_request' not in r) or 'No issues in the first page.'
    if number or re.search(r'\b(pr|pull request)s?\b', lower):
        if number:
            pr = get(base+'/pulls/'+number[1])
        else:
            recent = get(base+'/pulls?state=open&sort=updated&per_page=1')
            pr = recent[0] if recent else None
        if not pr or not pr.get('number'):
            return 'No matching pull request was available. Check the number and repository access.'
        n = int(pr['number'])
        link = url+'/pull/'+str(n)
        files = get(base+f'/pulls/{n}/files?per_page=30')
        if not isinstance(files, list):
            return 'GitHub did not return a diff. No files were reviewed.'
        report = [f'### [{repo} · PR #{n}]({link})', 'GitHub diff summary · first 30 files, up to two excerpts per file.',
                  '', '| File | Added | Removed |', '|---|---:|---:|']
        excerpts = []
        for item in files[:30]:
            name = item['filename']
            path = clean(name)
            report.append(f"| `{path}` | {item.get('additions',0)} | {item.get('deletions',0)} |")
            line = None
            shown = 0
            for change in (item.get('patch') or '').splitlines():
                hunk = re.match(r'@@ -[\d,]+ \+(\d+)', change)
                if hunk:
                    line = int(hunk[1])
                elif line is not None and change.startswith(('+', ' ')):
                    if change.startswith('+') and change[1:].strip() and shown < 2:
                        sha = pr.get('head', {}).get('sha', '')
                        source = url+'/blob/'+sha+'/'+quote(name)+'#L'+str(line) if re.fullmatch('[0-9a-f]{40}', sha) else link+'/files'
                        excerpts.append(f'- [{path} L{line}]({source}) `{clean(change[1:])}`')
                        shown += 1
                    line += 1
        if not excerpts:
            excerpts.append('No text patches available. Inspect binary or omitted changes in GitHub.')
        return '\n'.join(report+['', '### Review excerpts', *excerpts, '', f'[Inspect the full diff]({link}/files)'])
    if 'commit' in lower:
        rows = get(base+'/commits?per_page=10')
        return '\n'.join(f"- [{r['sha'][:7]}]({url}/commit/{r['sha']}) {clean(r['commit']['message'])}" for r in rows or []) or 'No commits available.'
    file = re.search(r'\b(?:read|show|open) file\s+([\w./-]+)', command, re.I)
    if file:
        path = file[1].strip('/')
        if not path or '..' in path:
            return 'Use a repository-relative file path.'
        entry = get(base+'/contents/'+quote(path))
        if not isinstance(entry, dict) or entry.get('encoding') != 'base64' or entry.get('size', 0) > 100000:
            return 'Choose a text file smaller than 100 KB.'
        text = b64decode(entry['content']).decode('utf-8', errors='replace')[:6000].replace('```', '` ` `')
        return f'### {path} · first 6,000 characters\n\n```text\n{text}\n```'
    rows = get(base+'/contents')
    if not isinstance(rows, list):
        return 'Repository contents unavailable. Check the name and access.'
    return f'### [{repo}]({url})\n\n'+'\n'.join(f"- {r['type']} · `{clean(r['name'])}`" for r in rows[:50])
