"""
orchestrator_core/agents/github_agent.py

GitHub Agent — Repository analyzer, README generator, and portfolio sync manager.

READ / WRITE SPLIT CONTRACT:
  - Free (un-gated): read repos, user profile, commits, issues, PR descriptions, commit messages, repo analysis.
  - Gated (approval required): creating issues, commenting, pushing code. Returns action_type for approval queue.
"""

from __future__ import annotations

import logging
import re
import os
from typing import Any, Optional

from orchestrator_core.core.provider import Groq
import requests

from orchestrator_core.config import get_settings
from orchestrator_core.models import AgentResult

logger = logging.getLogger(__name__)

AGENT_NAME = "github_agent"
TOOL_ALLOWLIST: frozenset[str] = frozenset({"github_read", "propose_action"})

GITHUB_USERNAME = "FarhanAaqil"

_SYSTEM_PROMPT = "You are the user's repository and technical documentation assistant. Use the repositories and facts supplied in the request or personal provider results. Never invent an owner, project status, credentials or achievements. Produce precise Markdown suitable for review."


def _call_llm(prompt: str) -> str:
    """Make an LLM completion call via Groq with fallback."""
    settings = get_settings()
    try:
        client = Groq(api_key=settings.groq_api_key)
        response = client.chat.completions.create(
            model=settings.router_model,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            temperature=0.6,
            max_tokens=2500,
        )
        return response.choices[0].message.content
    except Exception as exc:
        logger.warning("Model generation failed: %s", type(exc).__name__)
        raise


def _api_get(endpoint: str) -> Any:
    """Call GitHub REST API with authorization headers if present."""
    from orchestrator_core.core.ownership import execution_owner
    if execution_owner.get():
        from orchestrator_core.core.personal_providers import github_read
        return github_read(endpoint)
    token = os.getenv("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github.v3+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        resp = requests.get(
            f"https://api.github.com{endpoint}",
            headers=headers,
            timeout=10,
        )
        if resp.status_code == 200:
            return resp.json()
        logger.warning("[github_agent] GitHub API %s returned status %d", endpoint, resp.status_code)
        return None
    except Exception as exc:
        logger.warning("[github_agent] GitHub API request error: %s", type(exc).__name__)
        return None


def _get_user_repos() -> list[dict]:
    """Fetch user repositories."""
    from orchestrator_core.core.ownership import execution_owner
    endpoint = '/user/repos?per_page=10&sort=updated' if execution_owner.get() else f'/users/{GITHUB_USERNAME}/repos?per_page=10&sort=updated'
    data = _api_get(endpoint)
    if isinstance(data, list):
        return data
    return []


def handle(command: str, metadata: Optional[dict[str, Any]] = None) -> AgentResult:
    """
    Entry point for the GitHub Agent.
    Implements the Read/Write split:
      - Reads: listing repos, summaries, commit messages, READMEs, PR reviews (free)
      - Writes: creating issues, commenting, pushing (gated behind approval)
    """
    logger.info("[github_agent] Processing request")
    lower = command.lower().strip()
    meta = dict(metadata or {})

    repo_match = re.search(r"github\.com/([\w-]+/[\w.-]+)", command, re.I)
    repo_match = repo_match or re.search(r"(?<![\w./])([\w-]+/[\w.-]+)(?![\w./])", command)
    repo = repo_match.group(1) if repo_match else meta.get("repo")
    write_intent = any(k in lower for k in ("create issue", "open issue", "file issue", "new issue",
                                          "post comment", "add comment", "comment on issue", "comment on pr"))
    if write_intent and not repo:
        return AgentResult(agent=AGENT_NAME, output="Specify the exact owner/repository before creating a proposal.", metadata=meta)

    # 1. Gated Write Check: creating issues or commenting
    if any(k in lower for k in ("create issue", "open issue", "file issue", "new issue")):
        action_type = "github_create_issue"
        # Generate issue title and body via LLM
        issue_prompt = f"Extract or draft a GitHub issue title and body from this command: {command}. Format as:\nTitle: <title>\n\n<body>"
        issue_text = _call_llm(issue_prompt)
        payload = {"repo": repo, "title": issue_text.splitlines()[0].removeprefix("Title:").strip(), "body": issue_text}
        meta["approval_payload"] = payload
        meta["action_type"] = action_type
        return AgentResult(
            agent="github_agent",
            output=(
                f"🔒 **GitHub Issue Creation Requires Approval**\n\n"
                f"{issue_text}\n\n"
                f"---\n*Action queued for review in the Approval Gate.*"
            ),
            action_type=action_type,
            metadata=meta,
        )

    if any(k in lower for k in ("post comment", "add comment", "comment on issue", "comment on pr")):
        action_type = "github_comment"
        number = re.search(r"(?:issues/|pull/|issue\s*#?|pr\s*#?|#)(\d+)", lower)
        if not number:
            return AgentResult(agent=AGENT_NAME, output="Specify the issue or pull request number before creating a proposal.", metadata=meta)
        comment_text = _call_llm(f"Draft a technical PR/Issue comment for: {command}")
        payload = {"repo": repo, "issue_number": int(number.group(1)), "body": comment_text}
        meta["approval_payload"] = payload
        meta["action_type"] = action_type
        return AgentResult(
            agent="github_agent",
            output=(
                f"🔒 **GitHub Comment Requires Approval**\n\n"
                f"{comment_text}\n\n"
                f"---\n*Action queued for review in the Approval Gate.*"
            ),
            action_type=action_type,
            metadata=meta,
        )

    if repo and not any(word in lower for word in ('draft', 'write a', 'generate a')):
        from orchestrator_core.agents.repository_report import repository_report
        from orchestrator_core.core.connections import ConnectionUnavailable
        try:
            report = repository_report(_api_get, repo, command)
        except (ConnectionUnavailable, ValueError, KeyError, TypeError):
            report = "GitHub could not provide these records. Check repository access in Settings."
        return AgentResult(agent=AGENT_NAME, output=report, metadata=meta)
    if not repo and re.search(r"\b(pr|pull request|commits?|workflow|diff)\b", lower) and 'draft' not in lower:
        return AgentResult(agent=AGENT_NAME, output="Which owner/repository should I inspect? Paste a GitHub link.", metadata=meta)

    # 2. Free Reads: Live repository list / profile inspection
    if any(k in lower for k in ("list repos", "show repos", "my repos", "github profile", "github stats")):
        from orchestrator_core.core.connections import ConnectionUnavailable
        try:
            repos = _get_user_repos()
        except ConnectionUnavailable:
            return AgentResult(agent=AGENT_NAME, output="Reconnect GitHub in Settings to read your repositories.", metadata=meta)
        if not repos:
            return AgentResult(agent=AGENT_NAME, output="No repositories returned. Check GitHub permissions.", metadata=meta)
        if repos:
            lines = ["### GitHub repositories\n"]
            for r in repos[:8]:
                star_str = f"⭐ {r.get('stargazers_count', 0)}" if r.get("stargazers_count") else ""
                desc = r.get("description") or "No description provided."
                lines.append(f"- **[{r.get('name')}]({r.get('html_url')})** {star_str}\n  {desc}")
            return AgentResult(
                agent="github_agent",
                output="\n".join(lines),
                action_type=None,
                metadata=meta,
            )

    # 3. Free Reads: Commit message generation, README authoring, PR description, code critique
    llm_output = _call_llm(command)
    return AgentResult(
        agent="github_agent",
        output=llm_output,
        action_type=None,
        metadata=meta,
    )
