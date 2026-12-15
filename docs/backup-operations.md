# Scheduled backups and recovery

The opt-in Linux systemd units in `deploy/systemd` run an encrypted PostgreSQL backup every night at 02:15 UTC, with up to five minutes of jitter and catch-up after downtime. They are deployment templates; they have not been installed on a production server.

Prepare a dedicated `toji-backup` OS account, a readable checkout and Python environment at `/opt/toji`, and PostgreSQL client tools matching the database major version (currently 16). Create `/var/lib/toji-backups` owned by that account with mode 0700. The backup account must be able to read all tenant data through a dedicated database backup/migration role, never the restricted application role. Do not grant those credentials to the API process.

Create `/etc/toji/backup.env` readable only by root. Set `BACKUP_DIRECTORY=/var/lib/toji-backups`, `BACKUP_RETENTION_DAYS=30`, `MIGRATION_DATABASE_URL`, and `BACKUP_ENCRYPTION_KEY`. Supply real secrets privately. Store the encryption key separately from archives and preserve older keys until their archives expire. The service uses umask 0077.

Copy the two unit files to `/etc/systemd/system`, run `systemctl daemon-reload`, then run `systemctl start toji-backup.service`. Verify the encrypted archive and `last-success.json`, restore it into a new empty disposable database with the documented restore command, and only then enable `systemctl enable --now toji-backup.timer`.

Retention pruning occurs only after a successful new backup and only touches matching scheduler-created archive names in the configured directory. It does not follow symlinks. Manual archives remain untouched. Failed backups preserve the previous success marker. Copy encrypted archives off-host using the operator's approved storage configuration; a backup on the same disk is not disaster recovery.

Monitor `systemctl is-failed toji-backup.service` and alert if `last-success.json.completed_at` is over 26 hours old. Logs contain completion measurements or exception classes, not URLs, passwords, or provider errors. External uptime monitoring should check the public `/ready` endpoint from outside the VM and alert on repeated failures. Configure the real monitoring destination before launch; none is silently provisioned by this repository.

Restore requires a new empty database. Restored sessions and account recovery tokens are revoked, and memory vectors are marked for rebuilding. Keep the restored instance private until pending account deletions have been reapplied, credentials checked, and readiness/tenant isolation verified. Account deletion does not rewrite existing encrypted archives; the documented retention policy applies. Measure recovery duration and data loss against the chosen recovery objectives on the actual deployment.


## Windows local-PC setup

For local Compose installations, `python scripts/run_local_backup.py` reads only backup configuration from the private `.env` and process environment, then runs PostgreSQL tools inside `toji_postgres`. Set a separate Fernet `BACKUP_ENCRYPTION_KEY` privately; the wrapper refuses to back up without it. Never commit that key. Archive storage defaults to `%LOCALAPPDATA%\Toji\Backups`, or use `BACKUP_DIRECTORY` for an explicitly chosen destination. Keep an encrypted copy on a separate device and preserve its key separately.

After a successful manual backup and disposable restore rehearsal, run `powershell -File scripts/schedule_local_backup.ps1`. The installer verifies a real backup before registering the task, refuses to replace an existing task, and runs daily at 02:15 local time with the current user's limited privileges. It needs a signed-in Windows session and running Docker. Short backup runs are allowed on battery power so laptop power state does not silently leave them queued. It does not store a Windows password or elevate privileges. Missed runs are eligible to start when the session becomes available; this is not an always-on server guarantee. Use `-At HH:mm` to choose a time when this PC is normally running. Inspect task history and the archive's `last-success.json`; alert or investigate if it is older than 26 hours. The schedule has not been activated by source changes.
