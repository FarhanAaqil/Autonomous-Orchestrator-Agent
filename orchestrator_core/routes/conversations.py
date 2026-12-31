"""
orchestrator_core/routes/conversations.py

Multi-chat conversation management and message persistence endpoints.
"""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import sqlite3
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from orchestrator_core.storage.db import get_db_connection
from orchestrator_core.core.ownership import request_owner

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/conversations", tags=["Conversations"])


class ConversationCreate(BaseModel):
    title: Optional[str] = Field(default=None, description="Optional title for the conversation thread")


class ConversationResponse(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str
    message_count: int = 0
    project: str = ""
    pinned: bool = False
    archived: bool = False


class ConversationEdit(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=120)
    project: Optional[str] = Field(None, max_length=80)
    pinned: Optional[bool] = None
    archived: Optional[bool] = None


class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    agent: Optional[str] = None
    created_at: str


@router.get("", response_model=list[ConversationResponse])
def list_conversations(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    archived: bool = False,
    search: str = Query(default="", max_length=120),
    db: sqlite3.Connection = Depends(get_db_connection),
    owner: Optional[str] = Depends(request_owner),
):
    """Filter by owner and title before applying pagination."""
    query = """
        SELECT c.id, c.title, c.created_at, c.updated_at, c.project, c.pinned, c.archived,
               (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) as message_count
        FROM conversations c
        WHERE COALESCE(c.user_id,'') = ?
          AND c.archived = ? AND LOWER(c.title) LIKE LOWER(?) ESCAPE '!'
        ORDER BY c.pinned DESC, c.updated_at DESC, c.id DESC
        LIMIT ? OFFSET ?
    """
    term = search.strip().replace('!', '!!').replace('%', '!%').replace('_', '!_')
    rows = db.execute(query, (owner or '', int(archived), '%' + term + '%', limit, offset)).fetchall()
    return [
        ConversationResponse(
            id=row["id"],
            title=row["title"], project=row["project"], pinned=bool(row["pinned"]), archived=bool(row["archived"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            message_count=row["message_count"],
        )
        for row in rows
    ]


@router.post("", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
def create_conversation(
    body: Optional[ConversationCreate] = None,
    db: sqlite3.Connection = Depends(get_db_connection),
    owner: Optional[str] = Depends(request_owner),
):
    """Create a new conversation session."""
    cid = str(uuid.uuid4())
    title = (body.title.strip() if body and body.title else "New Chat") or "New Chat"
    now = datetime.now(timezone.utc).isoformat()

    with db:
        db.execute(
            "INSERT INTO conversations (id, title, created_at, updated_at, user_id) VALUES (?, ?, ?, ?, ?)",
            (cid, title, now, now, owner),
        )

    return ConversationResponse(
        id=cid,
        title=title,
        created_at=now,
        updated_at=now,
        message_count=0,
    )


@router.get("/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    conversation_id: str,
    db: sqlite3.Connection = Depends(get_db_connection),
    owner: Optional[str] = Depends(request_owner),
):
    """Get conversation metadata by ID."""
    row = db.execute(
        """
        SELECT c.id, c.title, c.created_at, c.updated_at, c.project, c.pinned, c.archived,
               (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) as message_count
        FROM conversations c
        WHERE c.id = ? AND COALESCE(c.user_id,'') = ?
        """,
        (conversation_id, owner or ''),
    ).fetchone()

    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Conversation '{conversation_id}' not found")

    return ConversationResponse(
        id=row["id"],
        title=row["title"], project=row["project"], pinned=bool(row["pinned"]), archived=bool(row["archived"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        message_count=row["message_count"],
    )


@router.get("/{conversation_id}/messages", response_model=list[MessageResponse])
def get_conversation_messages(
    conversation_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: sqlite3.Connection = Depends(get_db_connection),
    owner: Optional[str] = Depends(request_owner),
):
    """Retrieve message history for a conversation thread in chronological order."""
    # Verify conversation exists
    c = db.execute("SELECT id FROM conversations WHERE id = ? AND COALESCE(user_id,'') = ?", (conversation_id, owner or '')).fetchone()
    if not c:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Conversation '{conversation_id}' not found")

    rows = db.execute(
        """
        SELECT id, conversation_id, role, content, agent, created_at
        FROM messages
        WHERE conversation_id = ? AND COALESCE(user_id,'') = ?
        ORDER BY created_at DESC, id DESC
        LIMIT ? OFFSET ?
        """,
        (conversation_id, owner or '', limit, offset),
    ).fetchall()
    rows.reverse()

    return [
        MessageResponse(
            id=r["id"],
            conversation_id=r["conversation_id"],
            role=r["role"],
            content=r["content"],
            agent=r["agent"],
            created_at=r["created_at"],
        )
        for r in rows
    ]


@router.patch("/{conversation_id}", response_model=ConversationResponse)
def edit_conversation(
    conversation_id: str,
    change: ConversationEdit,
    db: sqlite3.Connection = Depends(get_db_connection),
    owner: Optional[str] = Depends(request_owner),
):
    title = None if change.title is None else change.title.strip()
    if title == "":
        raise HTTPException(422, "A conversation title cannot be blank.")
    with db:
        db.execute(
            """UPDATE conversations SET title=COALESCE(?,title), project=COALESCE(?,project), pinned=COALESCE(?,pinned),
               archived=COALESCE(?,archived) WHERE id=? AND COALESCE(user_id,'')=?""",
            (title, change.project.strip() if change.project is not None else None, None if change.pinned is None else int(change.pinned),
             None if change.archived is None else int(change.archived), conversation_id, owner or ''),
        )
    return get_conversation(conversation_id, db, owner)


@router.delete("/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    db: sqlite3.Connection = Depends(get_db_connection),
    owner: Optional[str] = Depends(request_owner),
):
    """Delete a conversation thread and all its messages."""
    row = db.execute("SELECT id FROM conversations WHERE id = ? AND COALESCE(user_id,'') = ?", (conversation_id, owner or '')).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Conversation '{conversation_id}' not found")

    with db:
        pending = db.execute(
            """SELECT 1 FROM approvals WHERE session_id=? AND COALESCE(user_id,'')=?
               AND status IN ('pending','approved','executing','submitted','outcome_unknown') LIMIT 1""",
            (conversation_id, owner or ''),
        ).fetchone()
        if pending:
            raise HTTPException(409, "Resolve outstanding actions in Approvals before deleting this conversation.")
        db.execute("UPDATE jobs SET session_id = NULL WHERE session_id = ?", (conversation_id,))
        db.execute("UPDATE memory_items SET source_session_id = NULL WHERE source_session_id = ?", (conversation_id,))
        db.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
        db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))

    return {"deleted": True, "id": conversation_id}


@router.post("/{conversation_id}/branch/{message_id}", response_model=ConversationResponse)
def branch_conversation(conversation_id: str, message_id: str,
                        db: sqlite3.Connection = Depends(get_db_connection),
                        owner: Optional[str] = Depends(request_owner)):
    """Copy bounded earlier dialogue only. Jobs, grants and approvals stay with the original."""
    source = get_conversation(conversation_id, db, owner)
    message = db.execute(
        """SELECT created_at FROM messages WHERE id=? AND conversation_id=? AND role='user'
           AND COALESCE(user_id,'')=?""", (message_id, conversation_id, owner or '')).fetchone()
    if not message:
        raise HTTPException(404, 'Message not found')
    rows = db.execute(
        """SELECT role, content, agent, created_at FROM messages
           WHERE conversation_id=? AND COALESCE(user_id,'')=?
           AND (created_at<? OR (created_at=? AND id<?))
           ORDER BY created_at DESC,id DESC LIMIT 100""",
        (conversation_id, owner or '', message['created_at'], message['created_at'], message_id)).fetchall()
    cid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with db:
        db.execute("INSERT INTO conversations (id,title,created_at,updated_at,user_id,project) VALUES (?,?,?,?,?,?)",
                   (cid, 'Branch of ' + source.title[:100], now, now, owner, source.project))
        for row in reversed(rows):
            db.execute("INSERT INTO messages (id,conversation_id,role,content,agent,created_at,user_id) VALUES (?,?,?,?,?,?,?)",
                       (str(uuid.uuid4()), cid, row['role'], row['content'], row['agent'], row['created_at'], owner))
    return get_conversation(cid, db, owner)
