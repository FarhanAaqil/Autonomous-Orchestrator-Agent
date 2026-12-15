"""Encrypted backup of the local Compose database; safe for Task Scheduler."""
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    from dotenv import dotenv_values
    from orchestrator_core.storage.scheduled_backup import run
    values = {**dotenv_values(ROOT / '.env'), **os.environ}
    url = values.get('MIGRATION_DATABASE_URL')
    key = values.get('BACKUP_ENCRYPTION_KEY')
    if not url or not key:
        print('Configure MIGRATION_DATABASE_URL and BACKUP_ENCRYPTION_KEY privately before scheduling backups')
        return 2
    directory = values.get('BACKUP_DIRECTORY')
    if not directory:
        local = values.get('LOCALAPPDATA')
        if not local:
            print('Configure BACKUP_DIRECTORY before scheduling backups')
            return 2
        directory = str(Path(local) / 'Toji' / 'Backups')
    os.environ['PG_TOOLS_CONTAINER'] = values.get('PG_TOOLS_CONTAINER') or 'toji_postgres'
    try:
        result = run(directory, url, key, int(values.get('BACKUP_RETENTION_DAYS', '30')))
    except Exception as exc:
        print(json.dumps({'event': 'backup_failed', 'error_class': type(exc).__name__}))
        return 1
    print(json.dumps({'event': 'backup_completed', **result}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
