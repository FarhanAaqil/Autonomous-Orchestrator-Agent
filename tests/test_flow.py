import json
import pytest
from fastapi import HTTPException
from orchestrator_core.core.routines import advance, bind
from orchestrator_core.jobs.service import JobService
from orchestrator_core.routes.schedules import retry_step


def test_branch_is_durable_and_does_not_repeat(db):
    db.execute("INSERT INTO schedules(id,name,agent,goal,cron_expr,is_active) VALUES('flow','Test','email_agent','Read','0 8 * * *',1)")
    job=JobService.create_job('email_agent','Read',db,schedule_id='flow')
    bind(db,job.id,[dict(agent='research_agent',goal='Review',condition='contains',match='meeting',otherwise='Skip')])
    db.execute("UPDATE jobs SET status='succeeded',result_json=? WHERE id=?",(json.dumps({'summary':'Meeting today'}),job.id))
    db.execute("UPDATE schedules SET is_active=0 WHERE id='flow'")
    advance(db)
    assert db.execute("SELECT count(*) FROM jobs WHERE schedule_id='flow'").fetchone()[0]==1
    db.execute("UPDATE schedules SET is_active=1 WHERE id='flow'")
    advance(db)
    advance(db)
    rows=db.execute("SELECT id,goal FROM jobs WHERE schedule_id='flow' AND id<>?",(job.id,)).fetchall()
    assert len(rows)==1 and rows[0]['goal']=='Review'
    key=rows[0]['id']
    db.execute("UPDATE jobs SET status='failed' WHERE id=?",(key,))
    with pytest.raises(HTTPException):
        retry_step('flow',key,db,'other')
    retry_step('flow',key,db,None)
    with pytest.raises(HTTPException):
        retry_step('flow',key,db,None)
