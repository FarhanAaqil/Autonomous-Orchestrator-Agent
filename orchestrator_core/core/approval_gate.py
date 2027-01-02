"""
orchestrator_core/core/approval_gate.py

The single most critical module in the service.

APPROVAL SAFETY CONTRACT:
  - Agents call request_approval(action_type, payload) to queue an action for review.
  - A human (or authorized caller) calls approve/reject via the HTTP routes.
  - execute_approved(approval_id) executes the stored payload — it takes NO payload
    argument. This means a compromised or buggy caller cannot substitute a different
    payload than what was approved. The executor always loads from the immutable DB row.
  - The state machine is enforced by compare-and-set SQL transactions:
      pending → approved → executing → executed
      pending → rejected
      pending | approved → expired (checked by execute_approved)
  - Two concurrent execute_approved() calls on the same id will race on the
    UPDATE ... WHERE status = 'approved' — exactly one wins, the other raises
    ApprovalClaimConflictError.
  - _dispatch_action is the ONLY function in this codebase allowed to import
    email/publishing SDKs. Enforced by CI grep/AST (see Day 7).

# SDK_EXECUTOR: this module is the sole executor of email/publish SDKs.
# Do NOT import smtplib, hashnode, devto, or similar SDKs anywhere else.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import sqlite3
import uuid
import inspect
from functools import wraps
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from orchestrator_core.config import get_settings
from orchestrator_core.core.action_catalog import normalize_action, require_adapter
from orchestrator_core.core.ownership import execution_owner
from orchestrator_core.core.policy import execution_origin, require_execution
from orchestrator_core.exceptions import (
    ApprovalAlreadyExecutedError,
    ApprovalClaimConflictError,
    ApprovalExpiredError,
    ApprovalHashMismatchError,
    ApprovalNotFoundError,
    ApprovalNotGrantedError,
    ApprovalSignatureInvalidError,
    ApprovalSupersededError,
    ApprovalTamperedError,
    IdempotencyConflictError,
    SecurityPolicyViolationError,
)
from orchestrator_core.storage.db import log_audit

logger = logging.getLogger(__name__)

# Default expiry window for pending approvals
_DEFAULT_EXPIRY_HOURS = 24

# Denylisted targets for SEC-08 policy enforcement
DENYLISTED_TARGETS = {
    "blocked@example.com",
    "malicious.com",
    "attacker@evil.com",
    "spam@spam.com",
}


# ── Canonicalization & Hash Helpers (SEC-02) ──────────────────────────────────

def compute_payload_hash(
    action_type: str,
    payload: dict[str, Any] | str,
    target: Optional[str] = None,
    execution_mode: Optional[str] = None,
) -> str:
    """
    Compute deterministic SHA-256 hash across action_type, target, and canonical payload JSON.
    SEC-02: Any change to payload, target, or action_type alters this hash.
    """
    if isinstance(payload, str):
        payload_dict = json.loads(payload)
    else:
        payload_dict = payload
    canonical_json = json.dumps(payload_dict, separators=(",", ":"), sort_keys=True)
    target_str = target or ""
    canonical_input = f"{action_type}:{target_str}:{canonical_json}:{execution_mode or ''}"
    return hashlib.sha256(canonical_input.encode("utf-8")).hexdigest()


def extract_target(action_type: str, payload: dict[str, Any]) -> Optional[str]:
    """Auto-extract recipient/channel/repository target from payload."""
    if "target" in payload and payload["target"]:
        return str(payload["target"])
    if action_type == "send_email":
        return payload.get("to_email") or payload.get("to") or payload.get("recipient")
    if action_type in ("github_create_issue", "github_comment"):
        return payload.get("repo") or payload.get("repository")
    if action_type in ("publish_hashnode", "publish_devto", "linkedin_post"):
        return payload.get("platform") or action_type
    return None


# ── HMAC Signing & Verification (SEC-03) ──────────────────────────────────────

def generate_approval_signature(
    approval_id: str,
    approved_hash: str,
    decided_at: str,
    secret: Optional[str] = None,
    context: str = "",
) -> str:
    """
    HMAC-SHA256 signature over (approval_id, approved_hash, decided_at).
    SEC-03: Signed with EXECUTOR_HMAC_SECRET. DB tampering by agents/tools cannot forge this.
    """
    if secret is None:
        secret = get_settings().executor_hmac_secret
    message = f"{approval_id}:{approved_hash}:{decided_at}:{context}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_approval_signature(
    approval_id: str,
    approved_hash: str,
    decided_at: str,
    signature: Optional[str],
    secret: Optional[str] = None,
    context: str = "",
) -> bool:
    """Verify HMAC signature against expected secret."""
    if not signature:
        return False
    expected = generate_approval_signature(approval_id, approved_hash, decided_at, secret, context)
    return hmac.compare_digest(expected, signature)


# ── Recipient Policy Evaluation (SEC-08) ──────────────────────────────────────

def evaluate_target_policy(
    action_type: str,
    target: Optional[str],
    db: sqlite3.Connection,
    owner: Optional[str] = None,
) -> dict[str, Any]:
    """
    SEC-08: Evaluate recipient/target policy.
    - Check against target denylist.
    - Tag 'first-time recipient' as high risk if target hasn't been executed before.
    """
    if not target:
        return {"risk": "low", "first_time": False, "allowed": True}

    target_lower = target.strip().lower()
    for denied in DENYLISTED_TARGETS:
        if denied in target_lower:
            return {
                "risk": "critical",
                "first_time": True,
                "allowed": False,
                "reason": f"Target '{target}' is on the security denylist (SEC-08).",
            }

    # Check prior successful executions
    prior = db.execute(
        "SELECT 1 FROM approvals WHERE target = ? AND status = 'confirmed' AND COALESCE(user_id,'')=? LIMIT 1",
        (target, owner or ""),
    ).fetchone()

    is_first_time = prior is None
    risk = "high" if is_first_time else "low"
    return {
        "risk": risk,
        "first_time": is_first_time,
        "allowed": True,
        "reason": "First-time recipient requires heightened scrutiny." if is_first_time else "Target verified by prior executions.",
    }


# ── Request ────────────────────────────────────────────────────────────────────

def atomic_decision(fn):
    """Serialize decision reads and writes; audit inserts join this transaction."""
    @wraps(fn)
    def wrapped(*args, **kwargs):
        db = inspect.signature(fn).bind(*args, **kwargs).arguments["db"]
        if db.in_transaction:
            raise RuntimeError("Approval decisions require a clean transaction boundary.")
        db.execute("BEGIN IMMEDIATE")
        try:
            from orchestrator_core.jobs.leases import current_lease, require_lease
            if current_lease.get():
                require_lease(db)
            result = fn(*args, **kwargs)
            db.commit()
            return result
        except BaseException:
            db.rollback()
            raise
    return wrapped


def account_execution_mode(db, owner):
    if owner is None:
        return get_settings().action_execution_mode
    row = db.execute('SELECT execution_mode,email_verified_at FROM users WHERE id=? AND active=1', (owner,)).fetchone()
    if not row or (row['execution_mode'] == 'live' and not row['email_verified_at']):
        raise SecurityPolicyViolationError('An active verified account is required for live execution.')
    return row['execution_mode']


@atomic_decision
def request_approval(
    action_type: str,
    payload: dict[str, Any],
    db: sqlite3.Connection,
    expiry_hours: int = _DEFAULT_EXPIRY_HOURS,
    target: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    source_agent: Optional[str] = None,
    session_id: Optional[str] = None,
) -> str:
    """
    Queue an action for human review.

    Inserts a 'pending' row into the approvals table and returns the approval_id.
    Stores canonical payload and bound payload_hash.
    """
    action_type, payload, target = normalize_action(action_type, payload, target)
    owner = execution_owner.get()
    if idempotency_key is not None and owner is not None:
        idempotency_key = hashlib.sha256(f'{owner}:{idempotency_key}'.encode()).hexdigest()
    origin_agent, origin_session = execution_origin.get()
    source_agent = source_agent or origin_agent
    session_id = session_id or origin_session
    require_execution(db, source_agent, action_type)

    # SEC-04 Idempotent request resolution
    if idempotency_key is not None:
        existing = db.execute(
            "SELECT * FROM approvals WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        if existing:
            if (existing["status"] not in ("pending", "approved")
                    or existing["payload_hash"] != compute_payload_hash(action_type, payload, target, account_execution_mode(db, owner))
                    or existing["source_agent"] != source_agent or existing["session_id"] != session_id):
                raise IdempotencyConflictError(idempotency_key)
            return existing["id"]

    # SEC-08 Policy check
    policy = evaluate_target_policy(action_type, target, db, owner=owner)
    if not policy["allowed"]:
        raise SecurityPolicyViolationError(policy["reason"])

    approval_id = str(uuid.uuid4())
    payload_json = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    payload_hash = compute_payload_hash(action_type, payload, target, account_execution_mode(db, owner))
    idempotency_key = idempotency_key or f"idem_{approval_id}"
    created_at = datetime.now(timezone.utc)
    expires_at = created_at + timedelta(hours=expiry_hours)

    db.execute(
        """
        INSERT INTO approvals (
            id, action_type, payload_json, target, payload_hash,
            status, idempotency_key, created_at, expires_at, source_agent, session_id, execution_mode, user_id
        )
        VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            approval_id,
            action_type,
            payload_json,
            target,
            payload_hash,
            idempotency_key,
            created_at.isoformat(),
            expires_at.isoformat(),
            source_agent,
            session_id,
            account_execution_mode(db, owner),
            owner,
        ),
    )

    log_audit(
        db,
        actor="agent",
        event="approval_requested",
        entity="approval",
        entity_id=approval_id,
        detail={
            "action_type": action_type,
            "target": target,
            "payload_hash": payload_hash,
            "idempotency_key": idempotency_key,
            "risk": policy["risk"],
        },
    )

    from orchestrator_core.jobs.leases import current_lease
    from orchestrator_core.jobs.dependencies import attach
    lease = current_lease.get()
    if lease:
        attach(db, lease[0], 'approval', approval_id)

    logger.info(
        "Approval queued — id=%s action_type=%s target=%s expires_at=%s hash=%s",
        approval_id, action_type, target, expires_at.isoformat(), payload_hash,
    )
    return approval_id


# ── State transitions ──────────────────────────────────────────────────────────

def _consent_context(row) -> str:
    fields = [row["source_agent"], row["session_id"], row["expires_at"], row["execution_mode"]]
    if row["user_id"] is not None:
        fields.append(row["user_id"])
    return json.dumps(fields, separators=(",", ":"))


@atomic_decision
def approve(
    approval_id: str,
    db: sqlite3.Connection,
    expected_hash: Optional[str] = None,
    session_id: Optional[str] = None,
) -> None:
    """
    Transition a pending approval to 'approved' state.
    SEC-02: Verifies current DB payload hash matches stored hash.
    TOCTOU: If expected_hash is provided, verifies displayed hash matches DB hash.
    SEC-03: Computes and persists HMAC signature with server secret.
    """
    row = db.execute(
        "SELECT * FROM approvals WHERE id = ?",
        (approval_id,),
    ).fetchone()

    if row is None:
        raise ApprovalNotFoundError(approval_id)
    if row["status"] == "superseded":
        raise ApprovalSupersededError(approval_id)
    if row["status"] != "pending":
        raise ApprovalNotGrantedError(approval_id, row["status"])

    # TOCTOU check against displayed expected_hash
    stored_hash = row["payload_hash"]
    if not expected_hash or expected_hash != stored_hash:
        raise ApprovalHashMismatchError(approval_id, expected_hash, stored_hash)

    if session_id != row["session_id"]:
        raise SecurityPolicyViolationError("Review belongs to a different conversation.")
    if not row["expires_at"] or datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
        raise ApprovalExpiredError(approval_id)

    # SEC-02 Integrity check: recalculate hash from raw DB content
    recomputed_hash = compute_payload_hash(row["action_type"], row["payload_json"], row["target"], row["execution_mode"])
    if recomputed_hash != stored_hash:
        log_audit(
            db,
            actor="owner",
            event="tampering_detected_at_approve",
            entity="approval",
            entity_id=approval_id,
            detail={"recomputed": recomputed_hash, "stored": stored_hash},
        )
        raise ApprovalTamperedError(approval_id)

    # SEC-03: Sign approval with HMAC
    require_adapter(row["action_type"], personal=row["user_id"] is not None)
    if row['action_type'] == 'publish_hashnode' and row['execution_mode'] == 'live' and not json.loads(row['payload_json']).get('publication_id'):
        raise SecurityPolicyViolationError('Choose a Hashnode publication in a revised proposal before approving.')
    decided_at = datetime.now(timezone.utc).isoformat()
    approved_hash = stored_hash
    signature = generate_approval_signature(approval_id, approved_hash, decided_at, context=_consent_context(row))

    db.execute(
        """
        UPDATE approvals
        SET status = 'approved', version = version + 1,
            decided_at = ?,
            approved_hash = ?,
            approval_signature = ?
        WHERE id = ? AND status = 'pending'
        """,
        (decided_at, approved_hash, signature, approval_id),
    )

    log_audit(
        db,
        actor="owner",
        event="approval_granted",
        entity="approval",
        entity_id=approval_id,
        detail={"approved_hash": approved_hash, "decided_at": decided_at},
    )
    logger.info("Approval approved — id=%s hash=%s", approval_id, approved_hash)


@atomic_decision
def reject(approval_id: str, db: sqlite3.Connection, reason: Optional[str] = None) -> None:
    """Transition a pending approval to 'rejected' state."""
    row = db.execute(
        "SELECT id, status FROM approvals WHERE id = ?", (approval_id,)
    ).fetchone()

    if row is None:
        raise ApprovalNotFoundError(approval_id)
    if row["status"] == "superseded":
        raise ApprovalSupersededError(approval_id)
    if row["status"] != "pending":
        raise ApprovalNotGrantedError(approval_id, row["status"])

    decided_at = datetime.now(timezone.utc).isoformat()
    db.execute(
        "UPDATE approvals SET status = 'rejected', version = version + 1, decided_at = ? WHERE id = ? AND status = 'pending'",
        (decided_at, approval_id),
    )

    log_audit(
        db,
        actor="owner",
        event="approval_rejected",
        entity="approval",
        entity_id=approval_id,
        detail={"reason": reason, "decided_at": decided_at},
    )
    logger.info("Approval rejected — id=%s reason=%s", approval_id, reason)


# ── Edit and Supersede (SEC-06) ────────────────────────────────────────────────

@atomic_decision
def edit_and_supersede(
    approval_id: str,
    new_payload: dict[str, Any],
    db: sqlite3.Connection,
    new_target: Optional[str] = None,
    expiry_hours: int = _DEFAULT_EXPIRY_HOURS,
) -> str:
    """
    SEC-06: Edit-and-reapprove flow.
    Transitions previous approval to 'superseded' and creates a new pending proposal
    with supersedes_id set. The previous approval can never be executed.
    """
    row = db.execute(
        "SELECT * FROM approvals WHERE id = ?",
        (approval_id,),
    ).fetchone()

    if row is None:
        raise ApprovalNotFoundError(approval_id)
    if row["status"] not in ("pending", "approved"):
        raise ApprovalNotGrantedError(
            approval_id,
            f"Cannot edit approval in status '{row['status']}'",
        )

    action_type = row["action_type"]
    action_type, new_payload, target = normalize_action(action_type, new_payload, new_target)

    # SEC-08 Policy check
    policy = evaluate_target_policy(action_type, target, db, owner=row["user_id"])
    if not policy["allowed"]:
        raise SecurityPolicyViolationError(policy["reason"])

    new_id = str(uuid.uuid4())
    new_payload_json = json.dumps(new_payload, separators=(",", ":"), sort_keys=True)
    new_payload_hash = compute_payload_hash(action_type, new_payload, target, account_execution_mode(db, row["user_id"]))
    new_idempotency_key = f"idem_{new_id}"
    created_at = datetime.now(timezone.utc)
    expires_at = created_at + timedelta(hours=expiry_hours)

    # 1. Supersede old approval
    db.execute(
        "UPDATE approvals SET status = 'superseded', version = version + 1 WHERE id = ? AND status IN ('pending', 'approved')",
        (approval_id,),
    )
    # 2. Insert new pending approval
    db.execute(
        """
        INSERT INTO approvals (
            id, action_type, payload_json, target, payload_hash,
            status, idempotency_key, supersedes_id, created_at, expires_at, source_agent, session_id, execution_mode, user_id
        )
        VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            new_id,
            action_type,
            new_payload_json,
            target,
            new_payload_hash,
            new_idempotency_key,
            approval_id,
            created_at.isoformat(),
            expires_at.isoformat(),
            row["source_agent"],
            row["session_id"],
            account_execution_mode(db, row["user_id"]),
            row["user_id"],
        ),
    )

    log_audit(
        db,
        actor="owner",
        event="approval_superseded",
        entity="approval",
        entity_id=approval_id,
        detail={"superseded_by": new_id},
    )
    log_audit(
        db,
        actor="owner",
        event="approval_requested",
        entity="approval",
        entity_id=new_id,
        detail={
            "supersedes": approval_id,
            "action_type": action_type,
            "target": target,
            "payload_hash": new_payload_hash,
            "idempotency_key": new_idempotency_key,
        },
    )

    logger.info("Approval %s superseded by new proposal %s", approval_id, new_id)
    return new_id


# ── Execute ────────────────────────────────────────────────────────────────────

def _transition(db, row, status, event, **fields):
    fields.update(status=status, version=row["version"] + 1)
    assignments = ", ".join(f"{key}=?" for key in fields)
    with db:
        changed = db.execute(
            f"UPDATE approvals SET {assignments} WHERE id=? AND status=? AND version=?",
            (*fields.values(), row["id"], row["status"], row["version"]),
        )
        if changed.rowcount != 1:
            raise ApprovalClaimConflictError(row["id"])
        log_audit(db, actor="executor", event=event, entity_id=row["id"], detail={"status": status})


def execute_approved(approval_id: str, db: sqlite3.Connection) -> dict:
    """
    Execute the stored action for an approved record.

    SEC-01: takes NO payload argument. The payload is always loaded from the
    immutable DB row to prevent substitution attacks.

    SEC-02: verify canonical hash matches stored payload_hash and approved_hash.
    SEC-03: verify HMAC signature matches secret + approved_hash + decided_at.
    SEC-04: idempotency check prevents duplicate execution.
    SEC-05: only status='approved' can be executed (not expired, rejected, superseded).
    SEC-07: every execution attempt and outcome logged to audit_log.
    """
    row = db.execute(
        """
        SELECT id, action_type, payload_json, target, payload_hash, status,
               idempotency_key, approval_signature, approved_hash, decided_at, expires_at, source_agent, session_id, version, execution_mode, user_id
        FROM approvals
        WHERE id = ?
        """,
        (approval_id,),
    ).fetchone()

    if row is None:
        raise ApprovalNotFoundError(approval_id)

    status = row["status"]
    require_execution(db, row["source_agent"] or "orchestrator", row["action_type"])

    if status in ("executed", "simulated", "submitted", "confirmed", "failed", "outcome_unknown"):
        raise ApprovalAlreadyExecutedError(approval_id)

    if status == "superseded":
        raise ApprovalSupersededError(approval_id)

    if status != "approved":
        raise ApprovalNotGrantedError(approval_id, status)

    # SEC-04 Idempotency Key check: verify no other row with same idempotency key was executed
    idempotency_key = row["idempotency_key"]
    if idempotency_key:
        executed_dup = db.execute(
            "SELECT id FROM approvals WHERE idempotency_key = ? AND status = 'executed' AND id != ?",
            (idempotency_key, approval_id),
        ).fetchone()
        if executed_dup:
            log_audit(
                db,
                actor="executor",
                event="idempotency_conflict_blocked",
                entity="approval",
                entity_id=approval_id,
                detail={"idempotency_key": idempotency_key, "already_executed_id": executed_dup["id"]},
            )
            raise IdempotencyConflictError(idempotency_key)

    # Check expiry (use UTC for comparison)
    if row["expires_at"]:
        expires_at = datetime.fromisoformat(row["expires_at"])
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) > expires_at:
            _transition(db, row, "expired", "approval_expired_rejected")
            raise ApprovalExpiredError(approval_id)

    # SEC-02: Cryptographic payload hash integrity check
    recomputed_hash = compute_payload_hash(row["action_type"], row["payload_json"], row["target"], row["execution_mode"])
    stored_hash = row["payload_hash"]
    approved_hash = row["approved_hash"]

    if recomputed_hash != stored_hash or (approved_hash and approved_hash != stored_hash):
        log_audit(
            db,
            actor="executor",
            event="payload_tampering_detected",
            entity="approval",
            entity_id=approval_id,
            detail={"recomputed": recomputed_hash, "stored": stored_hash, "approved": approved_hash},
        )
        raise ApprovalTamperedError(approval_id)

    # SEC-03: HMAC Signature verification (DB tamper-resistance)
    decided_at = row["decided_at"] or ""
    signature = row["approval_signature"]
    if not verify_approval_signature(approval_id, approved_hash or stored_hash, decided_at, signature, context=_consent_context(row)):
        log_audit(
            db,
            actor="executor",
            event="hmac_signature_invalid",
            entity="approval",
            entity_id=approval_id,
            detail={"decided_at": decided_at},
        )
        raise ApprovalSignatureInvalidError(approval_id)

    if row["execution_mode"] != account_execution_mode(db, row["user_id"]):
        raise SecurityPolicyViolationError("Execution mode changed; edit and review a new proposal.")
    # Resolve personal credentials before claiming; missing grants have no side effect.
    personal_token = None
    personal_provider = None
    if row['user_id'] is not None and row['execution_mode'] == 'live':
        personal_provider = {'gmail_label':'gmail_modify', 'github_edit_issue':'github', 'send_email': 'gmail_send', 'github_create_issue': 'github', 'github_comment': 'github', 'publish_devto': 'devto', 'publish_hashnode': 'hashnode'}.get(row['action_type'])
        if not personal_provider:
            raise SecurityPolicyViolationError('This personal publishing adapter is not available.')
        if row['action_type'] == 'publish_hashnode' and not json.loads(row['payload_json']).get('publication_id'):
            raise SecurityPolicyViolationError('Edit the proposal to include a Hashnode publication_id, then review it again.')
        from orchestrator_core.core.personal_providers import access_token
        from orchestrator_core.core.oauth import SCOPES
        scopes = SCOPES[personal_provider] if personal_provider.startswith('gmail_') else []
        personal_token = access_token(db, row['user_id'], personal_provider, scopes)
    attempt_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc).isoformat()
    db.execute("BEGIN IMMEDIATE")
    with db:
        require_execution(db, row["source_agent"] or "orchestrator", row["action_type"])
        if row['execution_mode'] != account_execution_mode(db, row['user_id']):
            raise SecurityPolicyViolationError('Execution mode changed; review a new proposal.')
        if row['user_id'] is not None and row['execution_mode'] == 'live':
            if not db.execute("SELECT 1 FROM connections WHERE user_id=? AND provider=? AND status='connected'", (row['user_id'], personal_provider)).fetchone():
                raise SecurityPolicyViolationError('Reconnect the personal provider before executing.')
            from orchestrator_core.core.plans import require_capacity
            used = db.execute("SELECT COUNT(*) FROM execution_attempts e JOIN approvals a ON a.id=e.approval_id WHERE e.user_id=? AND a.action_type='send_email' AND a.execution_mode='live' AND substr(e.started_at,1,10)=?", (row['user_id'], started_at[:10])).fetchone()[0]
            if row['action_type'] == 'send_email':
                require_capacity(db, row['user_id'], 'emails_per_day', used)
        target_policy = evaluate_target_policy(row["action_type"], row["target"], db, owner=row["user_id"])
        if not target_policy["allowed"]:
            raise SecurityPolicyViolationError(target_policy["reason"])
        if datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
            raise ApprovalExpiredError(approval_id)
        changed = db.execute(
            "UPDATE approvals SET status='executing', version=version+1 WHERE id=? AND status='approved' AND version=?",
            (approval_id, row["version"]),
        )
        if changed.rowcount != 1:
            raise ApprovalClaimConflictError(approval_id)
        db.execute(
            "INSERT INTO execution_attempts (id,approval_id,provider_key,outcome,started_at,user_id) VALUES (?,?,?,'outcome_unknown',?,?)",
            (attempt_id, approval_id, row["idempotency_key"], started_at, row["user_id"]),
        )
        log_audit(db, actor="executor", event="execution_attempted", entity_id=approval_id,
                  detail={"attempt_id": attempt_id, "provider_key": row["idempotency_key"]})

    try:
        if row['user_id'] is not None:
            result = _dispatch_personal(row['action_type'], json.loads(row['payload_json']), approval_id, row['execution_mode'], personal_token)
        else:
            result = _dispatch_action(row["action_type"], json.loads(row["payload_json"]), approval_id)
        if not isinstance(result, dict) or result.get("outcome") not in ("simulated", "submitted", "confirmed", "failed", "outcome_unknown"):
            raise RuntimeError("Adapter returned no valid execution outcome")
    except Exception as exc:
        # Once dispatch has begun, an unclassified failure cannot prove no effect.
        result = {"outcome": "outcome_unknown", "error_class": type(exc).__name__}
    finished_at = datetime.now(timezone.utc).isoformat()
    with db:
        changed = db.execute(
            "UPDATE approvals SET status=?, executed_at=?, version=version+1 WHERE id=? AND status='executing' AND version=?",
            (result["outcome"], finished_at, approval_id, row["version"] + 1),
        )
        if changed.rowcount != 1:
            raise ApprovalClaimConflictError(approval_id)
        db.execute(
            "UPDATE execution_attempts SET outcome=?, finished_at=?, receipt_json=?, error_class=? WHERE id=?",
            (result["outcome"], finished_at, json.dumps(result.get("receipt", {})), result.get("error_class"), attempt_id),
        )
        log_audit(db, actor="executor", event="execution_outcome", entity_id=approval_id, detail=result)
    return {"approval_id": approval_id, "attempt_id": attempt_id, "status": result["outcome"], **result}


@atomic_decision
def reconcile_execution(approval_id, outcome, evidence, db):
    """Owner records independently verified evidence; never resends an action."""
    if outcome not in ("confirmed", "failed") or len(evidence.strip()) < 10:
        raise SecurityPolicyViolationError("Reconciliation requires confirmed/failed and specific provider evidence.")
    row = db.execute("SELECT * FROM execution_attempts WHERE approval_id=?", (approval_id,)).fetchone()
    if row is None or row["outcome"] not in ("submitted", "outcome_unknown"):
        raise SecurityPolicyViolationError("Only submitted or uncertain attempts can be reconciled.")
    if row["finished_at"] is None:
        age = datetime.now(timezone.utc) - datetime.fromisoformat(row["started_at"])
        if age.total_seconds() < 300:
            raise SecurityPolicyViolationError("The execution may still be active; wait at least five minutes.")
    now = datetime.now(timezone.utc).isoformat()
    changed = db.execute(
        "UPDATE approvals SET status=?, version=version+1 WHERE id=? AND status IN ('executing','submitted','outcome_unknown')",
        (outcome, approval_id),
    )
    if changed.rowcount != 1:
        raise ApprovalClaimConflictError(approval_id)
    db.execute("UPDATE execution_attempts SET outcome=?, finished_at=?, receipt_json=? WHERE approval_id=?",
               (outcome, now, json.dumps({"owner_evidence": evidence}), approval_id))
    log_audit(db, actor="owner", event="execution_reconciled", entity_id=approval_id,
              detail={"outcome": outcome, "evidence": evidence})
    return {"approval_id": approval_id, "status": outcome}



def _dispatch_action(action_type: str, payload: dict[str, Any], approval_id: str) -> dict:
    """SDK_EXECUTOR: report SMTP acceptance, never infer inbox delivery."""
    require_adapter(action_type)
    action_type, payload, _ = normalize_action(action_type, payload)
    settings = get_settings()
    if settings.action_execution_mode == "disabled":
        return {"outcome": "failed", "error_class": "ExecutionDisabled"}
    if settings.action_execution_mode == "simulation":
        return {"outcome": "simulated", "receipt": {"mode": "simulation", "external_effect": False}}
    if not (settings.enable_real_email and settings.email_address and settings.email_app_password):
        return {"outcome": "failed", "error_class": "MissingCredentials"}
    import smtplib
    from email.mime.text import MIMEText

    msg = MIMEText(payload["body"], "plain", "utf-8")
    msg["Subject"] = payload["subject"]
    msg["From"] = settings.email_address
    msg["To"] = payload["to_email"]
    # Stable correlation identifier. SMTP does NOT promise deduplication for it.
    msg["Message-ID"] = f"<{approval_id}@orchestrator.local>"
    server = None
    try:
        server = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20)
        server.login(settings.email_address, settings.email_app_password)
    except Exception as exc:
        if server is not None:
            server.close()
        return {"outcome": "failed", "error_class": type(exc).__name__}
    try:
        refused = server.send_message(msg)
        if refused:
            return {"outcome": "failed", "error_class": "RecipientRefused"}
        return {"outcome": "submitted", "receipt": {"message_id": msg["Message-ID"], "provider": "smtp.gmail.com"}}
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as exc:
        return {"outcome": "failed", "error_class": type(exc).__name__}
    except Exception as exc:
        return {"outcome": "outcome_unknown", "error_class": type(exc).__name__}
    finally:
        # A failure to close cannot change the provider acceptance already observed.
        try:
            server.close()
        except Exception:
            logger.warning("SMTP connection cleanup failed")


def _dispatch_personal(action_type, payload, approval_id, mode, token):
    """SDK_EXECUTOR: personal writes never fall back to operator credentials."""
    require_adapter(action_type, personal=True)
    action_type, payload, _ = normalize_action(action_type, payload)
    if mode == 'simulation':
        return {'outcome': 'simulated', 'receipt': {'mode': 'simulation', 'external_effect': False}}
    if mode != 'live' or not token:
        return {'outcome': 'failed', 'error_class': 'PersonalConnectionRequired'}
    if action_type in ('gmail_label','github_edit_issue'):
        return _reviewed_change(action_type, payload, token)
    if action_type != 'send_email':
        return _publish_personal(action_type, payload, token)
    import base64
    import requests
    from email.message import EmailMessage
    message = EmailMessage()
    message['To'] = payload['to_email']
    message['Subject'] = payload['subject']
    message['Message-ID'] = '<' + approval_id + '@orchestrator.local>'
    if payload.get('in_reply_to'):
        message['In-Reply-To'] = payload['in_reply_to']
        message['References'] = payload['in_reply_to']
    message.set_content(payload['body'])
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
    try:
        response = requests.post('https://gmail.googleapis.com/gmail/v1/users/me/messages/send', headers={'Authorization': 'Bearer ' + token}, json={'raw': raw, **({'threadId':payload['thread_id']} if payload.get('thread_id') else {})}, timeout=20, allow_redirects=False)
        if response.status_code in (400, 401, 403, 404, 429):
            return {'outcome': 'failed', 'error_class': 'ProviderRejected'}
        if response.status_code == 200:
            identifier = response.json().get('id')
            if identifier:
                return {'outcome': 'submitted', 'receipt': {'provider': 'gmail', 'message_id': identifier}}
        return {'outcome': 'outcome_unknown', 'error_class': 'UnconfirmedProviderResponse'}
    except (requests.RequestException, ValueError):
        return {'outcome': 'outcome_unknown', 'error_class': 'UnconfirmedProviderResponse'}


def _publish_personal(action_type, payload, token):
    """SDK_EXECUTOR: one request, no retries after an uncertain external effect."""
    import requests
    headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}
    if action_type in ('github_create_issue', 'github_comment'):
        provider = 'github'
        url = 'https://api.github.com/repos/' + payload['repo'] + '/issues'
        body = {'body': payload['body']}
        if action_type == 'github_create_issue':
            body['title'] = payload['title']
        else:
            url += '/' + str(payload['issue_number']) + '/comments'
        headers['Accept'] = 'application/vnd.github+json'
        expected = 201
    elif action_type == 'publish_devto':
        provider = 'devto'
        url = 'https://dev.to/api/articles'
        headers = {'api-key': token, 'Accept': 'application/vnd.forem.api-v1+json'}
        body = {'article': {'title': payload['title'], 'body_markdown': payload['content'], 'published': True}}
        expected = 201
    elif action_type == 'publish_hashnode':
        if not payload.get('publication_id'):
            return {'outcome': 'failed', 'error_class': 'PublicationRequired'}
        provider = 'hashnode'
        url = 'https://gql-beta.hashnode.com'
        headers['x-hashnode-client'] = 'toji-orchestrator'
        body = {'query': 'mutation ($input: PublishPostInput!) { publishPost(input: $input) { post { id } } }', 'variables': {'input': {'publicationId': payload['publication_id'], 'title': payload['title'], 'contentMarkdown': payload['content']}}}
        expected = 200
    else:
        return {'outcome': 'failed', 'error_class': 'UnsupportedPersonalAction'}
    try:
        response = requests.post(url, headers=headers, json=body, timeout=20, allow_redirects=False)
        if response.status_code in (400, 401, 403, 404, 422, 429):
            return {'outcome': 'failed', 'error_class': 'ProviderRejected'}
        if response.status_code == expected:
            data = response.json()
            if provider == 'hashnode':
                data = (data.get('data') or {}).get('publishPost') or {}
                data = data.get('post') or {}
            identifier = data.get('id')
            if isinstance(identifier, (str, int)) and not isinstance(identifier, bool) and identifier:
                return {'outcome': 'submitted', 'receipt': {'provider': provider, 'id': str(identifier)}}
        return {'outcome': 'outcome_unknown', 'error_class': 'UnconfirmedProviderResponse'}
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        return {'outcome': 'outcome_unknown', 'error_class': 'UnconfirmedProviderResponse'}



def _reviewed_change(action, payload, token):
    """Bind changes to the reviewed mailbox snapshot or issue revision."""
    import requests
    from orchestrator_core.core.connections import ConnectionUnavailable
    from orchestrator_core.core.oauth import json_response
    from orchestrator_core.core.review_sources import mail_snapshot, issue_snapshot
    options = dict(headers={'Authorization':'Bearer '+token}, timeout=15, allow_redirects=False)
    try:
        if action == 'gmail_label':
            current = mail_snapshot(token, payload['thread'])
            if any(current[key] != payload[key] for key in ('account','messages')):
                return {'outcome':'failed','error_class':'MailboxChanged'}
        else:
            current = issue_snapshot(token, payload['repo'], payload['issue_number'])
            if current['updated_at'] != payload['updated_at']:
                return {'outcome':'failed','error_class':'IssueChanged'}
    except (ConnectionUnavailable, requests.RequestException, KeyError, ValueError):
        return {'outcome':'failed','error_class':'SourceUnavailable'}
    try:
        if action == 'gmail_label':
            field = 'addLabelIds' if payload['operation']=='apply' else 'removeLabelIds'
            response = requests.post('https://gmail.googleapis.com/gmail/v1/users/me/messages/batchModify',
                                     json={'ids':payload['messages'],field:[payload['label']]}, **options)
            if response.status_code == 204:
                return {'outcome':'submitted','receipt':{'provider':'gmail','id':payload['thread']}}
        else:
            url = f"https://api.github.com/repos/{payload['repo']}/issues/{payload['issue_number']}"
            response = requests.patch(url, json={'title':payload['title'],'body':payload['body']}, **options)
            if response.status_code == 200 and json_response(response).get('number') == payload['issue_number']:
                return {'outcome':'submitted','receipt':{'provider':'github','id':str(payload['issue_number'])}}
        if response.status_code in (400,401,403,404,409,422,429):
            return {'outcome':'failed','error_class':'ProviderRejected'}
    except (ConnectionUnavailable, requests.RequestException, ValueError):
        pass
    return {'outcome':'outcome_unknown','error_class':'UnconfirmedProviderResponse'}
