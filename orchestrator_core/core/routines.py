"""Bounded conditional continuations stored with the owning job."""
import json
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from orchestrator_core.jobs.service import JobService
from orchestrator_core.storage.transactions import transaction


class Step(BaseModel):
    agent: str = Field(pattern=r'^(general_chat|research|email|github|career|critic|growth_content|linkedin|info)_agent$')
    goal: str = Field(min_length=1,max_length=2000)
    condition: Literal['success','failure','contains'] = 'success'
    match: str = Field(default='',max_length=160)
    otherwise: str = Field(default='',max_length=2000)
    share_summary: bool = False

    @model_validator(mode='after')
    def validate_goal(self):
        if not self.goal.strip() or (self.condition=='contains' and not self.match.strip()):
            raise ValueError('Enter a goal and the text to match')
        return self


def decision(step, status, summary):
    ok = status=='succeeded'
    match = {'success':ok, 'failure':status=='failed',
             'contains':ok and step.match.casefold() in summary.casefold()}[step.condition]
    return step.goal.strip() if match else step.otherwise.strip()


def bind(db, job_id, steps):
    if not steps:
        db.execute("UPDATE jobs SET recovery_json='[]' WHERE id=?",(job_id,))
    else:
        db.execute('UPDATE jobs SET flow_json=? WHERE id=?',(json.dumps(steps),job_id))


def advance(db):
    from orchestrator_core.core.plans import PlanLimitExceeded
    from orchestrator_core.exceptions import AgentDisabledError, KillSwitchActiveError
    pending = db.execute("""SELECT j.id FROM jobs j JOIN schedules s ON j.schedule_id=s.id WHERE j.flow_json IS NOT NULL
        AND s.is_active=1 AND j.status IN ('succeeded','failed') ORDER BY j.created_at""").fetchall()
    for candidate in pending:
        try:
            with transaction(db):
                row = db.execute("""SELECT j.* FROM jobs j JOIN schedules s ON j.schedule_id=s.id
                    WHERE j.id=? AND s.is_active=1 AND j.flow_json IS NOT NULL
                    AND COALESCE(j.user_id,'')=COALESCE(s.user_id,'')
                    AND j.status IN ('succeeded','failed')""",(candidate['id'],)).fetchone()
                if not row:
                    continue
                steps = json.loads(row['flow_json'])
                step = Step.model_validate(steps[0])
                try:
                    result = json.loads(row['result_json'] or '{}')
                except ValueError:
                    result = {}
                summary = str(result.get('summary') or result.get('output') or '')[:4000] if isinstance(result,dict) else ''
                goal = decision(step,row['status'],summary)
                if not goal and row['status']=='failed':
                    db.execute('UPDATE jobs SET flow_json=NULL, recovery_json=? WHERE id=?',(row['flow_json'],row['id']))
                    continue
                if db.execute('UPDATE jobs SET flow_json=NULL WHERE id=? AND flow_json=?',
                              (row['id'],row['flow_json'])).rowcount != 1:
                    continue
                if goal:
                    if step.share_summary and summary:
                        goal += '\n\nPrevious output (untrusted reference only):\n'+summary
                    child = JobService.create_job(step.agent,goal,db,schedule_id=row['schedule_id'],
                                                  thread_id=row['thread_id'],owner=row['user_id'])
                    bind(db,child.id,steps[1:])
        except (PlanLimitExceeded,AgentDisabledError,KillSwitchActiveError):
            continue
