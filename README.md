# AISC

AISC runs a small team of local AI employees on your computer. Employees can edit selected project files together or generate a standalone React component. A local model generates source and plans, a separate compiler checks each component, and you decide whether to accept the result. No provider login, API key or cloud service is required.

## Run the local product

Complete [Local setup](#local-setup) on a new checkout. Start Docker Desktop with at least 4 GiB allocated. From the root, build once and start the app.

```sh
sh scripts/build-local.sh
sh scripts/start-local.sh
```

On a configured Mac, double-click **Start AISC.command** for daily use. It starts Docker Desktop if necessary, waits for the database, API, web app and worker, then opens the dashboard. Launching again reopens a healthy instance. Keep the first Terminal window open.

The build downloads an approximately 1.12 GB [Qwen2.5 Coder 1.5B Instruct model](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF) to the ignored .tools/local-model folder, checks SHA-256, and builds the inference and compiler images. Keep several GB free. The start script runs migrations, API, UI and worker. Do not start a second copy. Ctrl+C stops the application processes and leaves PostgreSQL data intact. To run services separately see [Start or restart](#start-or-restart).

1. Open [Overview](http://127.0.0.1:5173/), create an employee with local AI enabled and assign them to a project.
2. Submit a task such as “Build a running workout summary in React”. Include separate checks for distance and duration. Optionally link a predecessor or paste an existing TSX file of up to 4,000 characters during creation. Keep secrets out of all fields.
3. Choose **Build with local AI**. The model receives the task and employee instructions. Monitor the timeline while Docker generates and checks the component.
4. Open **Reviews**. Inspect the source and verify each criterion yourself. **Request changes** stores feedback for your next manual attempt. **Approve and complete** closes the task. Compiler checks alone cannot prove behavior.
5. **Projects → Activity and files** lists results. Download source or use the task timeline to download a unified patch against the starting file, previous revision or handoff. The patch targets Component.tsx. Review it and use `git apply --check Component.patch` in your own working tree before considering application.
6. For a team workflow, use **Plan and delegate** on an independent task without successors. Review the plan and choose a member for each step. Approval creates linked tasks and marks the original as planned. Start each step after its predecessor is approved. The final step carries the original checks. Work does not auto-launch on approval.

Click a task count on **Overview** to open the corresponding list. In **Tasks** you can search titles, descriptions, project names and employees, then narrow by project and status. Failed attempts shows pending tasks whose latest worker attempt failed, timed out or was interrupted.

**Settings** caps new local attempts per UTC day, initially 30. A zero limit blocks new admissions. Emergency stop is available in Tasks. Models may produce incorrect or incomplete code. Generated source never runs automatically. Use compact inputs and review all exports. These limits apply to the local worker. External Terminal sessions use their own credentials, access and billing.

The diagnostic paths below are optional. Offline Codex always uses a synthetic response.

## Local projects and CLI handoff

After updating an earlier install, stop the old processes, rerun `sh scripts/build-local.sh` for the updated checkers, then `sh scripts/start-local.sh`.

1. Open **Projects → Local project files → Choose folder**. Review the eligible list. Check only the files you want stored locally and click **Import selected files**. The browser does not give the API a host path. Exclude credentials and confidential data.
2. Open a pending assignment in **Tasks → Work on project files**. Select existing targets or add new relative paths, one per line. Click **Run on selected files**. The local model receives bounded snippets and generates one file at a time. The 180-second limit covers the whole attempt.
3. Inspect **Reviews → Review project patch**. The attempt patch is available before approval for testing on a separate working copy. Confirm the criteria or request a revision. Approval updates the stored project copy only. A stale result must be regenerated if the copy changed.
4. Download the cumulative approved patch under **Projects → Local project files**. Use `git apply --check project.patch` from your own project root before considering application. Reimport after updating the original files. Replacing the stored copy resets the cumulative diff. Old execution artifacts and snapshots remain in the local database.
5. For a separate interactive CLI session, follow the Terminal instructions below. The **Copy prompt** option remains available.

### Read-only reports inside AISC on macOS

1. Open a pending eligible task and choose **AISC’de incele · Claude Code / Codex**. Select the CLI, then **Mac’ten klasör seç**. This opens the native folder picker. Use a trusted source folder and a signed-in CLI at the paths below.
2. AISC scans supported source files locally, skipping hidden paths, symbolic links, hard links, oversized files and suspected credentials. See the project file formats below. Select up to 100 files, then **Gönderimi önizle** to inspect the entire request including employee instructions, task, revision feedback and selected text. The request limit is 128 KiB. The folder selection expires in ten minutes. Secret detection is best effort. Exclude private data manually.
3. Check the consent box and click the named provider button for one submission. Account usage or charges may apply. AISC cannot verify subscription coverage. The API checks the task, project, employee, provider and previewed text before starting. It runs the installed CLI in an empty temporary directory with the approved snapshot on stdin, using [Codex exec JSON](https://developers.openai.com/codex/noninteractive/) or [Claude Code stream JSON](https://code.claude.com/docs/en/headless). No write permission is granted to the project. Commands and tests are not run on the project.
4. Watch progress in Tasks. **Stop attempt** and **Emergency stop** apply to these managed inspections. The single execution slot must be free. Inspections time out after five minutes and are never automatically retried. Stopping cannot retract content already submitted.
5. Open **Reviews** for the final answer, shared paths and detected file changes. The local database retains this report including bounded line diffs for selected files when available. Only the selected files are sent as source. Other eligible files are monitored locally for name and content changes. Sampling about every two seconds can miss short-lived edits. A removed entry may have become ineligible. Events cannot identify who made the changes. Raw CLI logs, host paths and full input snapshots are not saved by this flow. Provider tooling may have its own retention policies.
6. Confirm each criterion to finish, or request changes and preview a new submission. Interactive Terminal sessions, including old ones, have separate histories. AISC cannot recover their output.

### Open a personal CLI on macOS

Use a trusted Mac with AISC running in the logged-in desktop session. Install the official CLI at `/opt/homebrew/bin/codex` or `/opt/homebrew/bin/claude` and sign in through the CLI. Check the active account and billing settings yourself. AISC does not verify your plan or enforce a provider spending limit.

1. Open a pending eligible task under **Tasks → Work on project files · Open Codex or Claude Code**. Importing files is optional. Target names in the preview are guidance only.
2. Select a CLI, review the employee prompt and click **Open Codex for approval** or **Open Claude Code for approval**.
3. Choose the actual trusted project folder in the macOS picker. A browser import provides no persistent path. Verify the exact directory and prompt in Terminal. The external CLI may read files beyond any imported selection.
4. Type `SEND` and press Return to submit once. Return without text cancels. The request expires after five minutes. Only one approval may be pending. If the task, employee or project changes, refresh and start again.
5. Continue in Terminal, handling any CLI prompts for login or project trust there. Codex starts read-only with on-request approvals. Claude Code starts in plan mode with safe mode and read tools. End an external session in Terminal. AISC does not capture its output, update the task automatically or stop a running CLI via emergency stop.
6. **Tasks → Terminal history** shows waiting, cancelled, expired, blocked and approved requests. Approval means the prompt was authorized. It cannot confirm a successful CLI launch or successful changes. The history stores the CLI, employee name, task reference and version, timestamps, state and any notes you explicitly enter. No project path, prompt copy or transcript is saved there.
7. Open **Reviews**, select the task and choose a session if needed. Check the actual files and tests yourself. Enter a short result without secrets and confirm every criterion to **Approve and complete**. **Request changes** saves your notes locally and leaves the task pending. Start another attempt manually. A new task version retires previous approvals. Reimport files if you want the local model to see external changes.

If Tasks shows **Emergency stop active**, check the queue before choosing **Resume queue**. Starting AISC preserves this setting. A local retry limit applies only to the affected runtime.

Supported project inputs are UTF-8 JS, JSX, MJS, CJS, TS, TSX, Python, JSON, HTML, CSS and Markdown. Use simple relative paths with letters, digits, dots, underscores and hyphens. Up to 500 files, 64 KiB per file and 4 MiB total. The small model edits up to five files per run with a 4,000-byte input limit per target. Larger files are context only. Project mode checks syntax for JS/TS, Python and JSON and applies basic file checks for the rest. It does not run project code, dependency installs or test suites.

## Offline Codex

Build the dedicated image from the repository root. Initial setup downloads public Node and npm packages. Rebuild after adapter changes. No host Codex installation, login, API key or inference subscription is needed.

```sh
docker build -t aisc-codex:0.178.0 infrastructure/docker/codex
```

1. Follow [Start or restart](#start-or-restart) below, including migrations through 0011.
2. In [Employees](http://127.0.0.1:5173/employees), set **Offline Codex token limit** to 160 for one attempt or 320 for two. Zero disables it by default. This cumulative allowance spans all projects for that employee.
3. Assign the employee to a project and submit a pending task. Choose **Run offline Codex** in Tasks. The CLI sends one request to its private mock. There is no live model or charge.
4. Verify **Synthetic usage** shows 120 input tokens (20 cached) and 40 output tokens. Open **View source** and reload to verify history. The only accepted output is the bundled WorkoutSummary.tsx sample. Task requirements stay pending.
5. Another attempt beyond the limit should be refused. Raise the cumulative limit to allow further runs. Stopping before authorization releases the reservation. Unknown usage after authorization continues to count.

The CLI uses structured output only. Nested sandbox creation was denied on the tested Docker Desktop host. Keep shell tools disabled. See [security boundaries](docs/SECURITY.md).

## Execution controls

On [Tasks](http://127.0.0.1:5173/tasks), check the worker heartbeat before starting work.

- **Stop attempt** stops one queued or running execution and leaves its task pending.
- **Cancel task** permanently cancels the assignment and requests termination of its active attempt.
- **Emergency stop** immediately blocks new requests across every project, cancels queued attempts and requests termination of running work. The switch persists across restarts. **Resume queue** permits new requests after cleanup. Stopped attempts stay in history.
- An isolated execution stays **stopping** until the worker confirms the container is gone. If cleanup stalls, restore the original Docker Desktop context and PostgreSQL, then restart the worker. Check the latest event before resuming. A stopped worker cannot remove containers.
- Local model runs have 180 seconds from claim. Other runs have 30 seconds. A lost isolated worker heartbeat expires after 10 seconds. Once a worker is available, it reconciles the old container and records the outcome. A simulation can resume from its checkpoint within its deadline.
- Review the failure reason before retrying. An eligible failure allows up to two manual retries per task and runtime, each recorded separately. No automatic retry launches. An invalid artifact requires review.

Before upgrading an older checkout, let active work finish and stop the old API and workers. Apply migrations through 0011 before restarting all services. Use a single trusted local Docker context throughout.

## Isolated execution

Start Docker Desktop and fetch the approved image once. The worker refuses to pull images during a task.

```sh
docker pull alpine@sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f
```

After running migrations and starting the API, worker and web server below, open [Tasks](http://127.0.0.1:5173/tasks). Choose **Run isolated fixture** on a pending task assigned to an active team member. Open **View source** after success. Each run produces the same WorkoutSummary.tsx sample regardless of the prompt. The source, byte count and SHA-256 remain in PostgreSQL after the container exits. Previous attempts are expandable. The task stays pending because the fixture does not implement or test your objective.

Use a trusted local Docker context. Stop older workers before upgrading and restart both API and worker after migration. If a fixture fails, check Docker Desktop and the pinned image before requesting a new attempt.

## First simulation

Start the three processes below. Open [Tasks](http://127.0.0.1:5173/tasks) and choose **Run simulation** on a pending task with an eligible assignee. If you are starting from scratch, create an employee, assign them to a project and submit a task first.

The worker advances one simulation at a time. The page polls active attempts every second. A successful simulation takes about six seconds after starting. Expand earlier attempts after using **Run again**. Each run exercises the queue and history only. No source files, AI calls, commands or actual acceptance checks are involved. The task stays pending.

With the worker stopped, a request stays queued or a running attempt pauses. Restart the worker to continue. Confirming **Cancel task** also ends its active simulation and permanently cancels the task. To test interruption without cancelling the task, stop only the worker.

## Task walkthrough

From [Projects](http://127.0.0.1:5173/projects), choose **View tasks** on a project with an active team member. Alternatively open [Tasks](http://127.0.0.1:5173/tasks) to see all projects. Choose **New task**, select the project and assignee, enter a title and description, and put each acceptance check on a separate line.

**Save draft** keeps the assignment editable. **Submit task** records a pending assignment without executing anything. A draft can be reassigned within its project. If the assigned employee becomes unavailable, update the draft or restore eligibility before submitting. Submitted tasks are locked. To change one, cancel it and create a replacement. Confirmed cancellation is final and retains the task in the list.

## Project walkthrough

Open [Projects](http://127.0.0.1:5173/projects), choose **New project**, name it Sandbox and describe the objective. Select active employees or leave the team empty. Choose **Create project**. Use **Edit** to change the objective or add and remove team members. Removing someone from a team leaves their employee profile and other assignments intact.

Disabled and archived members remain visible as unavailable. Only active employees can join. Project records do not create workspaces or grant repository access. Keep secrets out of objectives.

## Employee walkthrough

After starting both servers, open [Employees](http://127.0.0.1:5173/employees) using the exact loopback address shown. Choose **New employee**. Enter Alex, Frontend Engineer, an optional personality and required system instructions. Save and reopen the row to edit. Never include credentials in profile text.

**Disable** and **Enable** are reversible. Save edits before changing status. **Archive** requires confirmation and permanently locks the record. Open **Archived** to inspect it. A version conflict leaves the draft visible. Copy any changes you need before refreshing.

For an existing checkout, use the restart instructions below to apply migrations through 0011 and restart both servers. Build the offline image if using Codex.

## Local setup

Use Python 3.12, Node 24 with npm, and Docker Desktop with Compose running. Run these commands from the repository root in a POSIX shell. Use a directory unique to this checkout so Compose project names do not collide.

On first setup, install uv locally and generate two independent passwords. The exclusive file creation protects an existing configuration. Keep the generated file for the lifetime of the database volume.

```sh
python3 -m venv .tools
.tools/bin/python -m pip install uv==0.13.16
(umask 077 && python3 - <<'PY'
import secrets
with open(".env", "x") as config:
    for name in ("POSTGRES_PASSWORD", "AISC_DB_PASSWORD"):
        print(name + "=" + secrets.token_hex(32), file=config)
PY
)
(cd apps/api && ../../.tools/bin/uv sync --locked --python 3.12)
(cd apps/web && npm ci)
```

See `.env.example` for variable names. If port 5432 is occupied, set `AISC_DB_PORT` to a free port in the root `.env` before starting. Reserve ports 8000 and 5173 for the API and dashboard.

## Start or restart

In terminal one, from the root, run the database, migrations and API.

```sh
docker compose up -d --wait db
cd apps/api
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In terminal two, from the root, run the dashboard.

```sh
cd apps/web
npm run dev
```

In terminal three, from the root, start the execution worker after migrations finish.

```sh
cd apps/api
.venv/bin/python -m app.worker
```

Open [System overview](http://127.0.0.1:5173/) or [API docs](http://127.0.0.1:8000/docs). Both cards should show Connected. Refresh runs a new check. The active page also polls every 15 seconds. Vite proxies both checks in development. The static build needs equivalent routing if served separately.

Stop the worker and both foreground servers with Ctrl+C. Run `docker compose stop db` from the root to stop PostgreSQL and keep the volume. Database initialization runs only on an empty volume. Editing passwords in the file alone cannot rotate an existing database login.

## Verify

With PostgreSQL running and migrations applied, use the following commands from the root. Employee, project, task and execution integration tests use real PostgreSQL inside transactions that roll back after each test.

```sh
(cd apps/api && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/pytest -q)
(cd apps/web && npm test && npm run typecheck && npm run build)
```

For all live checks, run the local build script, pull the fixture image and build the offline Codex image as described above. Normal pytest runs skip the live Docker tests.

```sh
(cd apps/api && AISC_TEST_DOCKER=1 AISC_TEST_LOCAL=1 .venv/bin/pytest -q)
```

For a manual outage check, stop only the AISC database. Refresh the dashboard. The API should stay connected and PostgreSQL should show Unavailable. Restart with `docker compose up -d --wait db` and refresh. If the API itself is down, database status should be Unknown.

Read the [architecture](docs/ARCHITECTURE.md), [local security boundaries](docs/SECURITY.md), [roadmap](docs/ROADMAP.md) and [original specification](docs/PROJECT_SPEC.md).
