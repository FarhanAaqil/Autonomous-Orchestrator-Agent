from datetime import datetime
from orchestrator_core.routes.schedules import ScheduleCreate, preview_schedule


def test_weekday_preview_does_not_create_a_schedule(db):
    before = db.execute('SELECT count(*) FROM schedules').fetchone()[0]
    draft = ScheduleCreate(name='Briefing', goal='Check inbox', agent='email_agent',
                           timezone='UTC', cron_expr='30 8 * * mon-fri', is_active=False)
    when = datetime.fromisoformat(preview_schedule(draft,'fixture')['next'])
    assert when.weekday() < 5 and (when.hour,when.minute) == (8,30)
    assert db.execute('SELECT count(*) FROM schedules').fetchone()[0] == before
