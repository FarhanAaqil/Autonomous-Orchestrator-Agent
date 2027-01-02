from importlib import import_module
from orchestrator_core.agents import github_agent, research_agent


def test_diff_uses_real_patch_and_correct_line(monkeypatch):
    def get(path):
        if path.endswith('/pulls/23'):
            return {'number': 23, 'head': {'sha': 'a'*40}}
        assert path == '/repos/acme/app/pulls/23/files?per_page=30'
        return [{'filename':'src/app.py','patch':'@@ -10,2 +20,2 @@\n code\n-old\n+new'}]
    monkeypatch.setattr(github_agent, '_api_get', get)
    output = github_agent.handle('Review https://github.com/acme/app/pull/23').output
    assert 'src/app.py#L21' in output and 'new' in output
    assert 'Which owner' in github_agent.handle('review my latest PR').output


def test_failed_search_never_produces_papers(monkeypatch):
    monkeypatch.setattr(import_module('orchestrator_core.tools.read.arxiv_search'), 'arxiv_search', lambda *a, **k: [])
    assert 'No verified sources' in research_agent.handle('find papers on typography').output


def test_source_report_links_only_returned_results(monkeypatch):
    monkeypatch.setattr(import_module('orchestrator_core.tools.read.ddg_search'), 'ddg_search', lambda *a, **k: [
        {'title':'Original', 'url':'https://example.org/article','snippet':'some data'}])
    output = research_agent.handle('web search typography').output
    assert '[Original](https://example.org/article)' in output
