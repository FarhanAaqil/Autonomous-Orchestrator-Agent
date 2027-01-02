"""
orchestrator_core/agents/research_agent.py

Research agent v2 — clean port of v1 ResearchAgent.

Exposes handle(command) -> AgentResult.

Security fix: read_full_paper PDF fetch is guarded with:
  - HTTPS only
  - arxiv.org allowlist
  - 10 MB size limit
  - no redirects
  - 15 s timeout
"""

from __future__ import annotations

import logging
from typing import Any, Optional
from urllib.parse import urlparse

import requests
from orchestrator_core.core.provider import Groq

from orchestrator_core.config import get_settings
from orchestrator_core.exceptions import SSRFViolationError
from orchestrator_core.models import AgentResult

logger = logging.getLogger(__name__)

AGENT_NAME = "research_agent"
TOOL_ALLOWLIST: frozenset[str] = frozenset({"google_search", "fetch_page", "arxiv_search", "ddg_search"})

# ── SSRF guard configuration ───────────────────────────────────────────────────
_PDF_ALLOWED_HOSTS = {"arxiv.org", "ar5iv.labs.arxiv.org"}
_PDF_MAX_BYTES = 10 * 1024 * 1024   # 10 MB
_PDF_TIMEOUT_S = 15

_SYSTEM_PROMPT = """You are the user's research assistant.
Help analyze papers, develop research drafts and identify suitable venues.
Use only author names, affiliations and research claims supplied by the user.
Do not invent citations, credentials or results. Identify uncertainty and missing evidence.
Write in a clear academic style and distinguish sources from your own inference."""


def _ssrf_safe_pdf_fetch(pdf_url: str) -> str:
    """
    Fetch a PDF from an allowlisted host only.
    Raises SSRFViolationError on any policy violation.
    """
    parsed = urlparse(pdf_url)

    if parsed.scheme != "https":
        raise SSRFViolationError(f"Only HTTPS PDF URLs are allowed. Got scheme: {parsed.scheme!r}")

    # Normalise: strip 'www.' prefix for comparison
    host = parsed.netloc.lower().removeprefix("www.")
    if host not in _PDF_ALLOWED_HOSTS:
        raise SSRFViolationError(
            f"PDF host {parsed.netloc!r} is not on the allowlist. "
            f"Allowed: {sorted(_PDF_ALLOWED_HOSTS)}"
        )

    response = requests.get(
        pdf_url,
        timeout=_PDF_TIMEOUT_S,
        allow_redirects=False,
        stream=True,
    )
    response.raise_for_status()

    # Read up to the size limit
    chunks = []
    total = 0
    for chunk in response.iter_content(chunk_size=65536):
        total += len(chunk)
        if total > _PDF_MAX_BYTES:
            raise SSRFViolationError(
                f"PDF at {pdf_url!r} exceeds the {_PDF_MAX_BYTES // (1024*1024)} MB size limit."
            )
        chunks.append(chunk)

    from io import BytesIO
    from pypdf import PdfReader
    reader = PdfReader(BytesIO(b"".join(chunks)))
    text = ""
    for index in range(min(len(reader.pages), 15)):
        excerpt = reader.pages[index].extract_text() or ""
        if excerpt.strip():
            text += f"\n[Page {index+1}] {excerpt[:8000]}"
        if len(text) >= 8000:
            break
    if not text.strip():
        raise ValueError("No searchable text in the paper")
    return text[:8000]


def _call_llm(prompt: str) -> str:
    settings = get_settings()
    try:
        client = Groq(api_key=settings.groq_api_key)
        response = client.chat.completions.create(
            model=settings.router_model,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            temperature=0.7,
            max_tokens=2500,
        )
        return response.choices[0].message.content
    except Exception as exc:
        logger.warning("Research model unavailable (%s)", type(exc).__name__)
        return "The research model is unavailable. No synthesis was generated."


def sources(query, academic=False):
    from orchestrator_core.tools.read.arxiv_search import arxiv_search
    from orchestrator_core.tools.read.ddg_search import ddg_search
    from orchestrator_core.core.provider import bounded_call
    from orchestrator_core.agents.repository_report import clean
    from urllib.parse import urlsplit
    try:
        rows = bounded_call(lambda: (arxiv_search if academic else ddg_search)(query[:350], max_results=5), timeout=18)
    except Exception:
        rows = []
    lines = []
    for row in rows[:5]:
        link = (row.get('url') or '').replace(')', '%29').replace('(', '%28')
        if not link.startswith(('https://','http://')) or any(ch.isspace() for ch in link):
            continue
        if not urlsplit(link).hostname:
            continue
        excerpt = clean(row.get('abstract') or row.get('snippet') or '')
        lines.append(f"- [{clean(row.get('title') or 'Source')}]({link}) {clean(row.get('published',''))} — {excerpt}")
    if not lines:
        return "No verified sources were returned. Try a different search or provide a paper URL."
    return "### Retrieved sources\n\n" + "\n".join(lines)


def handle(command: str, metadata: Optional[dict[str, Any]] = None) -> AgentResult:
    """
    Entry point for the research agent.

    Detects read_full_paper intent and applies the SSRF guard before fetching.
    All other commands go straight to the LLM.
    """
    logger.info("[research_agent] Processing request")

    lower = command.lower()
    output: str

    # Detect PDF fetch intent and apply SSRF guard
    if any(kw in lower for kw in ("read paper", "summarize paper", "fetch paper", "arxiv.org")):
        # Extract URL from command (look for https://...)
        import re
        url_match = re.search(r"https?://\S+", command)
        if url_match:
            pdf_url = url_match.group(0).rstrip(".,;)")
            try:
                raw_text = _ssrf_safe_pdf_fetch(pdf_url)
                prompt = f"""Summarize this research paper and extract key findings:

{raw_text[:8000]}

Provide:
1. Core Methodology
2. Key Results (with numbers if available)
3. Main Contributions
4. Limitations"""
                output = _call_llm(prompt) + f"\n\n[Source paper]({pdf_url})"
            except SSRFViolationError:
                raise
            except Exception as e:
                output = f"Failed to fetch the paper: {e}"
        else:
            output = _call_llm(command)
    elif any(phrase in lower for phrase in ("search papers", "search arxiv", "find papers", "academic search")):
        output = sources(command, academic=True)
    elif lower.startswith(("search the web", "web search", "find sources", "research ")):
        output = sources(command)
    else:
        output = _call_llm(command)

    return AgentResult(
        agent="research_agent",
        output=output,
        metadata=metadata or {},
    )
