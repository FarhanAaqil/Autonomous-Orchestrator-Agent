"""
orchestrator_core/routes/schedules.py

HTTP endpoints for managing recurring autonomous schedules (Phase 8).
Supports listing, creating, toggling, cron modifications, deletion, and immediate run triggers.
"""

from __future__ import annotations

import logging
import json
from orchestrator_core.core.routines import Step
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator

from orchestrator_core.storage.transactions import transaction
from orchestrator_core.core.plans import require_schedule_capacity
from orchestrator_core.core.ownership import request_owner
from orchestrator_core.dependencies import verify_bearer_token
from orchestrator_core.jobs.service import JobService
from orchestrator_core.storage.db import get_db_connection, log_audit

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/schedules", tags=["Schedules"])


class ScheduleRecord(BaseModel):
    steps: list[Step] = Field(default_factory=list)
    id: str
    name: str
    agent: str
    goal: str
    cron_expr: str
    timezone: str = 'UTC'
    is_active: bool
    last_run_at: Optional[str] = None
    next_run_at: Optional[str] = None
    created_at: str
    updated_at: str


class ScheduleCreate(BaseModel):
    steps: list[Step] = Field(default_factory=list,max_length=5)
    name: str = Field(min_length=1, max_length=100)
    agent: str = Field(min_length=1, max_length=50)
    goal: str = Field(min_length=1)
    cron_expr: str = Field(default="0 8 * * *", min_length=1)
    is_active: bool = True
    timezone: str = 'UTC'

    @model_validator(mode='after')
    def valid_cron(self):
        from orchestrator_core.core.scheduler import next_occurrence
        try:
            next_occurrence(self.cron_expr, self.timezone, datetime.now(timezone.utc))
        except Exception as exc:
            raise ValueError('Invalid cron expression or timezone') from exc
        return self


class ScheduleUpdate(BaseModel):
    name: Optional[str] = None
    agent: Optional[str] = None
    goal: Optional[str] = None
    cron_expr: Optional[str] = None
    is_active: Optional[bool] = None
    timezone: Optional[str] = None


def _row_to_schedule(row: sqlite3.Row) -> ScheduleRecord:
    d = dict(row)
    return ScheduleRecord(
        steps=json.loads(d.get('steps_json') or '[]'),
        id=d["id"],
        name=d["name"],
        agent=d["agent"],
        goal=d["goal"],
        cron_expr=d["cron_expr"],
        timezone=d.get('timezone', 'UTC'),
        is_active=bool(d["is_active"]),
        last_run_at=d["last_run_at"],
        next_run_at=d["next_run_at"],
        created_at=d["created_at"],
        updated_at=d["updated_at"],
    )


@router.get("", response_model=list[ScheduleRecord])
def list_schedules(
    db: sqlite3.Connection = Depends(get_db_connection),
    _token: Optional[str] = Depends(verify_bearer_token),
    owner: Optional[str] = Depends(request_owner),
):
    """List all configured autonomous schedules."""
    rows = db.execute("SELECT * FROM schedules WHERE COALESCE(user_id,'')=? ORDER BY created_at ASC", (owner or "",)).fetchall()
    return [_row_to_schedule(r) for r in rows]


@router.post("", response_model=ScheduleRecord, status_code=status.HTTP_201_CREATED)
def create_schedule(
    body: ScheduleCreate,
    db: sqlite3.Connection = Depends(get_db_connection),
    _token: Optional[str] = Depends(verify_bearer_token),
    owner: Optional[str] = Depends(request_owner),
):
    """Create a new recurring schedule."""
    schedule_id = f"sched_{uuid.uuid4().hex[:10]}"
    now = datetime.now(timezone.utc).isoformat()

    from orchestrator_core.core.scheduler import next_occurrence
    following = next_occurrence(body.cron_expr, body.timezone, datetime.now(timezone.utc))

    with transaction(db):
        if body.is_active:
            require_schedule_capacity(db, owner)
        db.execute(
            """
            INSERT INTO schedules (id, name, agent, goal, cron_expr, is_active, created_at, updated_at, timezone, next_run_at, user_id, steps_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                schedule_id,
                body.name,
                body.agent,
                body.goal,
                body.cron_expr,
                1 if body.is_active else 0,
                now,
                now,
                body.timezone,
                following,
                owner,
                json.dumps([step.model_dump() for step in body.steps]),
            ),
        )

    log_audit(
        db,
        actor=owner or "local-development",
        event="schedule_created",
        entity="schedule",
        entity_id=schedule_id,
        detail={"name": body.name, "agent": body.agent, "cron_expr": body.cron_expr},
    )

    row = db.execute("SELECT * FROM schedules WHERE id = ? AND COALESCE(user_id,'')=?", (schedule_id, owner or "")).fetchone()
    return _row_to_schedule(row)


@router.get("/{schedule_id}", response_model=ScheduleRecord)
def get_schedule(
    schedule_id: str,
    db: sqlite3.Connection = Depends(get_db_connection),
    _token: Optional[str] = Depends(verify_bearer_token),
    owner: Optional[str] = Depends(request_owner),
):
    """Retrieve schedule details by ID."""
    row = db.execute("SELECT * FROM schedules WHERE id = ? AND COALESCE(user_id,'')=?", (schedule_id, owner or "")).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Schedule '{schedule_id}' not found")
    return _row_to_schedule(row)


@router.patch("/{schedule_id}", response_model=ScheduleRecord)
def update_schedule(
    schedule_id: str,
    body: ScheduleUpdate,
    db: sqlite3.Connection = Depends(get_db_connection),
    _token: Optional[str] = Depends(verify_bearer_token),
    owner: Optional[str] = Depends(request_owner),
):
    """Update schedule properties or active state."""
    row = db.execute("SELECT * FROM schedules WHERE id = ? AND COALESCE(user_id,'')=?", (schedule_id, owner or "")).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Schedule '{schedule_id}' not found")

    updates = []
    params = []
    now = datetime.now(timezone.utc).isoformat()
    from orchestrator_core.core.scheduler import next_occurrence
    try:
        following = next_occurrence(body.cron_expr or row['cron_expr'], body.timezone or row['timezone'], datetime.now(timezone.utc))
    except Exception as exc:
        raise HTTPException(422, 'Invalid cron expression or timezone') from exc
    if body.cron_expr is not None or body.timezone is not None or body.is_active is not None:
        updates.extend(['next_run_at = ?', 'timezone = ?'])
        params.extend([following, body.timezone or row['timezone']])

    if body.name is not None:
        updates.append("name = ?")
        params.append(body.name)
    if body.agent is not None:
        updates.append("agent = ?")
        params.append(body.agent)
    if body.goal is not None:
        updates.append("goal = ?")
        params.append(body.goal)
    if body.cron_expr is not None:
        updates.append("cron_expr = ?")
        params.append(body.cron_expr)
    if body.is_active is not None:
        updates.append("is_active = ?")
        params.append(1 if body.is_active else 0)

    if not updates:
        return _row_to_schedule(row)

    updates.append("updated_at = ?")
    params.append(now)
    params.extend([schedule_id, owner or ""])

    with transaction(db):
        if body.is_active is True or (body.is_active is None and row["is_active"]):
            require_schedule_capacity(db, owner, excluding=schedule_id)
        db.execute(f"UPDATE schedules SET {', '.join(updates)} WHERE id = ? AND COALESCE(user_id,'')=?", params)

    updated_row = db.execute("SELECT * FROM schedules WHERE id = ? AND COALESCE(user_id,'')=?", (schedule_id, owner or "")).fetchone()
    return _row_to_schedule(updated_row)


@router.delete("/{schedule_id}")
def delete_schedule(
    schedule_id: str,
    db: sqlite3.Connection = Depends(get_db_connection),
    _token: Optional[str] = Depends(verify_bearer_token),
    owner: Optional[str] = Depends(request_owner),
):
    """Delete a schedule."""
    with db:
        cur = db.execute("DELETE FROM schedules WHERE id = ? AND COALESCE(user_id,'')=?", (schedule_id, owner or ""))
        if cur.rowcount == 0:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Schedule '{schedule_id}' not found")

    log_audit(
        db,
        actor=owner or "local-development",
        event="schedule_deleted",
        entity="schedule",
        entity_id=schedule_id,
    )
    return {"deleted": True, "id": schedule_id}


@router.post("/{schedule_id}/run")
@router.post("/{schedule_id}/run-now")
def run_schedule_now(
    schedule_id: str,
    db: sqlite3.Connection = Depends(get_db_connection),
    _token: Optional[str] = Depends(verify_bearer_token),
    owner: Optional[str] = Depends(request_owner),
):
    """Trigger immediate execution of a schedule by enqueueing an autonomous job."""
    row = db.execute("SELECT * FROM schedules WHERE id = ? AND COALESCE(user_id,'')=?", (schedule_id, owner or "")).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Schedule '{schedule_id}' not found")

    schedule = _row_to_schedule(row)
    if schedule.steps:
        raise HTTPException(409, 'Enable the routine to run its complete sequence on schedule')
    now = datetime.now(timezone.utc).isoformat()

    job = JobService.create_job(
        agent=schedule.agent,
        goal=f"[Scheduled: {schedule.name}] {schedule.goal}",
        db=db,
        schedule_id=schedule.id,
        owner=owner,
    )

    with db:
        db.execute("UPDATE schedules SET last_run_at = ?, updated_at = ? WHERE id = ? AND COALESCE(user_id,'')=?", (now, now, schedule_id, owner or ""))

    log_audit(
        db,
        actor=owner or "local-development",
        event="schedule_triggered_manually",
        entity="schedule",
        entity_id=schedule_id,
        detail={"job_id": job.id},
    )

    return {
        "status": "triggered",
        "schedule_id": schedule_id,
        "job_id": job.id,
        "agent": schedule.agent,
        "goal": job.goal,
    }



@router.post('/preview')
def preview_schedule(body: ScheduleCreate, owner=Depends(request_owner)):
    from orchestrator_core.core.scheduler import next_occurrence
    return {'next':next_occurrence(body.cron_expr, body.timezone, datetime.now(timezone.utc))}



@router.get('/{schedule_id}/history')
def history(schedule_id: str, db=Depends(get_db_connection), owner=Depends(request_owner)):
    rows = db.execute("""SELECT id,thread_id,agent,status,created_at,result_json,
        flow_json IS NOT NULL AS waiting,recovery_json IS NOT NULL AS recoverable
        FROM jobs WHERE schedule_id=? AND COALESCE(user_id,'')=? ORDER BY created_at DESC LIMIT 50""",
                      (schedule_id, owner or '')).fetchall()
    return [{**dict(row),'result_json':(row['result_json'] or '')[:4000]} for row in rows]


@router.post('/{schedule_id}/recover/{job_id}')
def retry_step(schedule_id: str, job_id: str, db=Depends(get_db_connection), owner=Depends(request_owner)):
    from orchestrator_core.core.routines import bind
    with transaction(db):
        row = db.execute("""SELECT j.* FROM jobs j JOIN schedules s ON s.id=j.schedule_id
            WHERE j.id=? AND j.schedule_id=? AND COALESCE(j.user_id,'')=? AND COALESCE(s.user_id,'')=?
            AND j.status='failed' AND s.is_active=1 AND (j.recovery_json IS NOT NULL)""",
                         (job_id,schedule_id,owner or '',owner or '')).fetchone()
        if not row or db.execute("""UPDATE jobs SET recovery_json=NULL,flow_json=NULL WHERE id=?
            AND (recovery_json IS NOT NULL)""",(job_id,)).rowcount != 1:
            raise HTTPException(409,'Enable the routine and select a failed step that has not been retried')
        job = JobService.create_job(row['agent'],row['goal'],db,thread_id=row['thread_id'],schedule_id=schedule_id,owner=owner)
        bind(db,job.id,json.loads(row['recovery_json'] or '[]'))
        return {'job_id':job.id}
