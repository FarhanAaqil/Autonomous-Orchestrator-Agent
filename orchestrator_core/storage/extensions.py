"""Ordered schema extensions shared by PostgreSQL and development SQLite."""

IDENTITY_SQL = """
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('administrator','operator','viewer')),
 active INTEGER NOT NULL DEFAULT 1, version INTEGER NOT NULL DEFAULT 1,
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
 user_version INTEGER NOT NULL, expires_at TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS login_limits (
 key TEXT PRIMARY KEY, attempts INTEGER NOT NULL, reset_at TEXT NOT NULL
);
"""


def migrate_extensions(conn):
    from orchestrator_core.storage.transactions import transaction
    with transaction(conn):
        conn.execute('CREATE TABLE IF NOT EXISTS application_migrations (version INTEGER PRIMARY KEY)')
        if getattr(conn, 'dialect', None) == 'postgresql':
            conn.execute('SELECT pg_advisory_xact_lock(74201902)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=2').fetchone():
            for statement in IDENTITY_SQL.split(';'):
                if statement.strip():
                    conn.execute(statement)
            conn.execute('INSERT INTO application_migrations VALUES (2)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=3').fetchone():
            conn.execute('ALTER TABLE jobs ADD COLUMN lease_generation INTEGER NOT NULL DEFAULT 0')
            conn.execute('ALTER TABLE jobs ADD COLUMN lease_expires_at TEXT')
            conn.execute('INSERT INTO application_migrations VALUES (3)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=4').fetchone():
            conn.execute("CREATE TABLE job_dependencies (id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id), kind TEXT NOT NULL CHECK(kind IN ('approval','child')), target_id TEXT NOT NULL, resolved INTEGER NOT NULL DEFAULT 0, outcome_json TEXT, UNIQUE(job_id,kind,target_id))")
            conn.execute('INSERT INTO application_migrations VALUES (4)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=5').fetchone():
            conn.execute("CREATE TABLE provider_usage (id TEXT PRIMARY KEY, job_id TEXT, used_at TEXT NOT NULL, reserved_tokens INTEGER NOT NULL, reserved_cost REAL NOT NULL, tokens_in INTEGER, tokens_out INTEGER, cost_usd REAL, state TEXT NOT NULL)")
            conn.execute('INSERT INTO application_migrations VALUES (5)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=6').fetchone():
            conn.execute("ALTER TABLE schedules ADD COLUMN timezone TEXT NOT NULL DEFAULT 'UTC'")
            conn.execute('CREATE TABLE schedule_occurrences (schedule_id TEXT NOT NULL, due_at TEXT NOT NULL, job_id TEXT NOT NULL REFERENCES jobs(id), PRIMARY KEY(schedule_id,due_at))')
            conn.execute('INSERT INTO application_migrations VALUES (6)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=7').fetchone():
            conn.execute('CREATE TABLE service_heartbeats (role TEXT PRIMARY KEY, beat_at TEXT NOT NULL)')
            conn.execute("UPDATE schedules SET is_active=0 WHERE id IN ('daily_briefing','stale_approval_cleanup')")
            conn.execute('INSERT INTO application_migrations VALUES (7)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=8').fetchone():
            from orchestrator_core.storage.event_schema import install
            install(conn)
            conn.execute('INSERT INTO application_migrations VALUES (8)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=9').fetchone():
            conn.execute('ALTER TABLE memory_items ADD COLUMN vector_synced_at TEXT')
            conn.execute('INSERT INTO application_migrations VALUES (9)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=10').fetchone():
            conn.execute("ALTER TABLE jobs ADD COLUMN work_kind TEXT NOT NULL DEFAULT 'agent'")
            conn.execute("ALTER TABLE jobs ADD COLUMN work_payload_json TEXT NOT NULL DEFAULT '{}'")
            conn.execute('INSERT INTO application_migrations VALUES (10)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=11').fetchone():
            conn.execute('ALTER TABLE users ADD COLUMN email TEXT')
            conn.execute('ALTER TABLE users ADD COLUMN email_verified_at TEXT')
            conn.execute("UPDATE users SET email=lower(username),email_verified_at=created_at")
            conn.execute('CREATE UNIQUE INDEX idx_users_email ON users(email)')
            conn.execute("CREATE TABLE account_tokens (token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), purpose TEXT NOT NULL CHECK(purpose IN ('verify','reset')), expires_at TEXT NOT NULL, created_at TEXT NOT NULL)")
            conn.execute('CREATE INDEX idx_account_tokens_user ON account_tokens(user_id)')
            conn.execute('INSERT INTO application_migrations VALUES (11)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=12').fetchone():
            conn.execute("ALTER TABLE users ADD COLUMN plan TEXT NOT NULL DEFAULT 'free'")
            conn.execute('ALTER TABLE users ADD COLUMN paid_until TEXT')
            conn.execute("ALTER TABLE users ADD COLUMN execution_mode TEXT NOT NULL DEFAULT 'simulation'")
            conn.execute("CREATE TABLE connections (user_id TEXT NOT NULL REFERENCES users(id), provider TEXT NOT NULL, credentials TEXT NOT NULL, key_id TEXT NOT NULL, scopes TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL, last_used_at TEXT, PRIMARY KEY(user_id,provider))")
            conn.execute('CREATE INDEX idx_connections_user ON connections(user_id)')
            conn.execute('INSERT INTO application_migrations VALUES (12)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=13').fetchone():
            from orchestrator_core.core.ownership import OWNED_TABLES
            for table in OWNED_TABLES:
                conn.execute(f'ALTER TABLE {table} ADD COLUMN user_id TEXT REFERENCES users(id)')
                conn.execute(f'CREATE INDEX idx_{table}_owner ON {table}(user_id)')
            owner = conn.execute("SELECT id FROM users WHERE role='administrator' ORDER BY created_at,id LIMIT 1").fetchone()
            if owner:
                from orchestrator_core.core.ownership import adopt_legacy_rows
                adopt_legacy_rows(conn, owner['id'])
            conn.execute('INSERT INTO application_migrations VALUES (13)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=14').fetchone():
            from orchestrator_core.storage.event_schema import install
            install(conn, owned=True)
            conn.execute('INSERT INTO application_migrations VALUES (14)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=15').fetchone():
            conn.execute('ALTER TABLE provider_usage ADD COLUMN personal_key INTEGER NOT NULL DEFAULT 0')
            conn.execute('INSERT INTO application_migrations VALUES (15)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=16').fetchone():
            conn.execute('CREATE TABLE oauth_states (state_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), provider TEXT NOT NULL, session_hash TEXT NOT NULL, verifier TEXT NOT NULL, key_id TEXT NOT NULL, expires_at TEXT NOT NULL)')
            conn.execute('CREATE INDEX idx_oauth_states_owner ON oauth_states(user_id)')
            conn.execute('INSERT INTO application_migrations VALUES (16)')

        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=17').fetchone():
            if getattr(conn, 'dialect', None) == 'postgresql':
                from orchestrator_core.storage.tenant_schema import install
                install(conn)
            conn.execute('INSERT INTO application_migrations VALUES (17)')

        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=18').fetchone():
            conn.execute('CREATE INDEX IF NOT EXISTS idx_audit_account_runs ON audit_log(actor,event,created_at)')
            if getattr(conn, 'dialect', None) == 'postgresql':
                from orchestrator_core.storage.tenant_schema import install_usage_summary
                install_usage_summary(conn)
            conn.execute('INSERT INTO application_migrations VALUES (18)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=19').fetchone():
            conn.execute('ALTER TABLE conversations ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0')
            conn.execute('ALTER TABLE conversations ADD COLUMN archived INTEGER NOT NULL DEFAULT 0')
            conn.execute('INSERT INTO application_migrations VALUES (19)')
        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=20').fetchone():
            conn.execute("ALTER TABLE conversations ADD COLUMN project TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE memory_items ADD COLUMN project TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE memory_items ADD COLUMN expires_at TEXT")
            conn.execute('INSERT INTO application_migrations VALUES (20)')

        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=21').fetchone():
            conn.execute('''CREATE TABLE workspace_cards (
                id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                project TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
                stage TEXT NOT NULL, due TEXT, favorite INTEGER NOT NULL, revision INTEGER NOT NULL,
                modified TEXT NOT NULL)''')
            conn.execute('CREATE INDEX cards_by_owner ON workspace_cards(user_id,modified)')
            if getattr(conn, 'dialect', None) == 'postgresql':
                conn.execute('ALTER TABLE workspace_cards ENABLE ROW LEVEL SECURITY')
                conn.execute("CREATE POLICY account_owner ON workspace_cards USING (user_id=NULLIF(current_setting('app.user_id',true),'')) WITH CHECK (user_id=NULLIF(current_setting('app.user_id',true),''))")
            conn.execute('INSERT INTO application_migrations VALUES (21)')

        if not conn.execute('SELECT 1 FROM application_migrations WHERE version=22').fetchone():
            conn.execute("ALTER TABLE schedules ADD COLUMN steps_json TEXT NOT NULL DEFAULT '[]'")
            conn.execute('ALTER TABLE jobs ADD COLUMN flow_json TEXT')
            conn.execute('ALTER TABLE jobs ADD COLUMN recovery_json TEXT')
            conn.execute('CREATE INDEX pending_nodes ON jobs(schedule_id,status) WHERE flow_json IS NOT NULL')
            conn.execute('INSERT INTO application_migrations VALUES (22)')
