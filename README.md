<p align="center"><img src="docs/logo.png" width="88" alt="Toji logo" /></p>

# Toji · Autonomous Orchestrator Agent

Toji is a local workspace for conversations, research, writing and recurring tasks. Ask for a draft in Chat, follow longer work in Jobs, and review the exact content and destination before an external action runs.

[Watch the introduction](docs/media/toji-intro.mp4) · [Release checks](docs/local-release-checks.md) · [Backup and recovery](docs/backup-operations.md)

> **Local PC release** — Public registration is disabled by default. External actions start in simulation. Model requests can still send prompts to the configured provider and use credits.

## Open an existing workspace

Start Docker Desktop and open [localhost:8080](http://localhost:8080). If the project is stopped, run this from the repository root.

```powershell
docker compose up -d
docker compose ps
```

Sign in with your existing account. To check the database, worker, scheduler and browser sandbox, open [the readiness endpoint](http://localhost:8080/ready). Each of the four checks should return `true`.

## Set up a new workspace

Install Docker Desktop with Compose and Python 3.11 or newer. Start Docker Desktop, open PowerShell in the repository root and run the following commands. Docker builds the React interface, so a separate Node installation is optional for this setup.

```powershell
python scripts/setup_local_postgres.py
docker compose up -d --build
docker compose ps
```

Once the API is healthy, create the first administrator **once**.

```powershell
docker exec -it toji_orchestrator_core python -m orchestrator_core.bootstrap --username admin
```

Choose a private password of at least 14 characters. The terminal hides your typing. Enter it twice, then sign in at [localhost:8080](http://localhost:8080) with `admin` and the password you chose. There is no default password.

For model-backed tasks, configure `GROQ_API_KEY` privately in the local `.env` file and run `docker compose up -d` to apply it. Keep secrets out of Git. Back up existing data before upgrading or migrating an installation.

## What can I do from the desktop?

Press **Ctrl+K** to jump to a page. On Windows, use the tray menu to show or hide Toji and check the backend. Launch at sign-in is optional. Enabling Ctrl+Shift+Space in the tray lasts until you quit.

| Goal | Where to start |
|---|---|
| Continue a conversation | **Chat** supports Markdown tables, response downloads, branches, temporary sessions and selected PDF text. Check the excerpt before sending it to a model. |
| Inspect a change | Ask GitHub to review a specific `owner/repository` and PR number. Check citations against the original diff. Only returned patches and workflow metadata are visible. |
| Reply to mail | Search **Inbox**, open a thread, check the last sender and edit your reply. Queue it, then review the action in **Approvals**. Sending requires a separate grant. |
| Plan work | **Projects** stores up to 250 cards per account. Filter by project, move tasks across the board, or switch to due dates. Save a card before leaving the editor. |
| Review the day | **Overview** opens saved cards and requests upcoming primary-calendar events or recent Drive links on demand. Drive access is metadata only. |
| Set a routine | In **Schedules**, choose **Design a routine**, review the instructions and time zone, preview timing and save paused. Enable it only when ready. |

**Limits in this build** — The inbox displays the latest 30 messages per thread, bounded text previews and attachment names. Navigating away discards unqueued replies. Mail labels and attachments stay in Gmail. Project cards and chat context are separate. Copying saved text opens an editable prompt. Routine templates run one scheduled agent. The preview checks timing only. Verify access and usage limits before enabling a schedule. Desktop links are restricted to approved destinations.

## Try a first task

Open **Chat → New conversation**, enter “Plan three 30-minute study sessions for this week,” and select **Send**. Return to Chat to reopen the saved conversation.

| I want to… | Where to go | What happens |
| --- | --- | --- |
| Run a longer task | **Jobs** | Choose **Create a job**, enter the goal and select **Queue job**. Open the job to track progress or answer a question. |
| Run several steps | **Pipelines** | Edit **Your brief**, then select **Queue workflow**. |
| Repeat a task | **Schedules** | Create a paused schedule, check its goal and timing, then activate it. |
| Remember a preference | **Memory** | Save it for review and confirm the reviewed memory. |
| Check a proposed action | **Approvals** | Read the content, destination and mode before approving or rejecting it. |
| Manage my account | **Settings** | Check usage, manage connections, export personal data or request account deletion. |

### What happens after approval?

**Approve reviewed content** records consent for the exact proposal. **Execute approved action** runs it in the displayed mode. If anything is wrong, choose **Reject proposal** and request a new draft.

- **Simulated** means nothing was sent or published.
- **Submitted** means the provider accepted the request. Delivery may still be pending.
- **Unknown** means the outcome is uncertain. Check the destination before retrying to avoid duplicates.

GitHub issues and comments, DEV articles, Hashnode posts and eligible Gmail sends require a personal connection and approval. Hashnode publishing needs a publication ID in the brief. LinkedIn drafts are posted manually.

## Accounts and recovery

PostgreSQL enforces account ownership with row-level security. Background jobs retain the owner's identity. Administrator, operator and viewer roles control available actions. Cookie sessions and CSRF checks protect browser requests.

Personal connections require a private Fernet keyring in `CONNECTION_KEYS` and its matching `CONNECTION_ACTIVE_KEY`. Keep those keys separate from the backup key. GitHub and Gmail require OAuth configuration, and Gmail access is limited to the configured beta accounts. Email verification and recovery require SMTP.

To reset an existing administrator password locally, run the command below. A successful reset revokes previous sessions.

```powershell
docker exec -it toji_orchestrator_core python -m orchestrator_core.reset_password --username admin
```

The [backup instructions](docs/backup-operations.md) cover encrypted archives, optional nightly scheduling and recovery into an empty database. On Windows, the scheduled task needs Docker and a signed-in session. Preserve the encryption keys separately from the archives. Account deletion does not rewrite older backups.

## Development and verification

The API uses FastAPI, PostgreSQL and ChromaDB. The compiled React workspace includes an optional 3D agent view and reduced-motion support. Workers, scheduling and browser isolation run as separate services.

[PR #32 passed CI](https://github.com/FarhanAaqil/Autonomous-Orchestrator-Agent/actions/runs/49075344021). The frozen live router evaluation scored **97/106 (91.51%)**, with every class at or above **0.80 F1**. CI checks source and dataset hashes and recomputes the score from [recorded predictions](eval/release-report.json). The provider key stays local. See [how evaluation works](docs/router-release-evidence.md) for the limits of this check.

For contributors, install the Python dependencies and frontend tooling first. Use disposable databases for PostgreSQL isolation and restore checks. The browser fixture uses separate accounts and simulated data on port 8081.

```powershell
python -m pip install -r requirements.txt pytest pytest-asyncio
npm --prefix frontend ci --ignore-scripts --no-audit --no-fund
npm --prefix frontend run build
python scripts/test_local.py tests
python scripts/export_frontend_contract.py --check
python scripts/check_frontend_budget.py
```

## Deployment scope

This release targets a local PC. Public hosting still requires domain and TLS configuration, production credentials, monitoring, off-host recovery checks, and independent security and policy review. The optional Caddy profile alone does not complete those steps.

[Runtime notes](docs/phase2-runtime.md) · [Approval security](docs/phase1-security.md) · [License](LICENSE)
