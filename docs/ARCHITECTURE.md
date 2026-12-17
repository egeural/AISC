# Local architecture

The React dashboard uses React Router for the overview route and TanStack Query for one cached pair of independent checks. Vite forwards the two check paths and /api/v1/ to FastAPI. This avoids broad cross-origin permissions. The browser contacts no database directly.

| Probe | Evidence | Failure |
|---|---|---|
| GET /health | FastAPI can answer and report its version | API unavailable |
| GET /ready | A synchronous SQLAlchemy connection can execute SELECT 1 | HTTP 503 on database errors |

A missing or malformed readiness response leaves the database state unknown. A successful check establishes query connectivity only. Migration correctness is tested separately. Synchronous FastAPI routes run blocking database operations in the thread pool. Pool checkout, connection and query timeouts bound ordinary failures. The browser abandons a slow probe after five seconds.

Compose persists PostgreSQL 17 data in pgdata. On first initialization init-db.sql creates a dedicated login with permission to create schema objects. Alembic revision 0001 establishes migration history. Revision 0002 adds employees with UUIDs, profile text, lifecycle status, a version counter and timezone-aware timestamps.

## Employee profiles

GET and POST /api/v1/employees list and create profiles. GET and PATCH /api/v1/employees/{id} read and update one. New records start active at version 1. Duplicate names are allowed. Identity is the UUID.

PATCH requires the version observed by the caller and either profile changes (including the offline limit) or a status. Inside one transaction the API locks the row, verifies the version and transition, and increments the version. Conflicts return 409. Active and disabled can transition to each other or archived. Archived records remain visible and immutable. There is no deletion endpoint.

The directory loads all profiles for this small personal workspace. The UI filters archived records locally. Before scaling, add pagination and load large instructions on demand. The version counter prevents stale updates but does not store prior configurations. Future execution attempts must retain independent snapshots.

## Projects and membership

Migration 0003 adds projects and project_employees. Each assignment is identified by its project and employee UUIDs together. Both reference existing records. Each pair has an assignment timestamp. Removing an assignment leaves the employee and other teams intact.

GET and POST /api/v1/projects list and create projects. GET and PUT /api/v1/projects/{id} read and replace one. Send name, objective and employee_ids (an empty list is valid). PUT also requires the last observed version. Responses include member names, roles, IDs and current status. New assignments require active employees. Existing disabled or archived members can be retained or removed. Re-enabling a retained member makes them available again.

The API locks the project during edits and selected employees in UUID order during assignment. A stale project version or invalid membership returns 409 and rolls back all changes. Duplicate IDs fail validation with 422. Membership alone grants no execution authority. Task assignments check current membership and active status together.

## Manual tasks

Migration 0004 adds tasks with independent foreign keys to projects and employees. The membership row may be removed without losing a task. The API calculates eligibility from current membership and employee status when reading tasks. New assignments, draft edits and submission lock the project first and then check the active employee under a row lock. This serializes assignment with team and status changes. Future execution must repeat these checks before starting work.

GET /api/v1/tasks lists tasks newest first and accepts an optional project_id. POST creates a draft by default or a pending task on explicit submission. Supply project_id, employee_id, title, description and acceptance_criteria (1–30 nonblank strings of at most 500 characters each). GET /api/v1/tasks/{id} reads one record. PUT replaces the editable fields on a draft within its original project. Edits and actions require the current version. Stale changes and invalid transitions return 409.

| From | Action | To |
|---|---|---|
| Draft | POST /api/v1/tasks/{id}/submit | Pending |
| Draft or pending | POST /api/v1/tasks/{id}/cancel | Cancelled |

Cancellation remains available if the assignee becomes ineligible. A pending task can have multiple simulated attempts. Cancelled records are terminal. Creation does not deduplicate repeated requests. Check the list after an ambiguous network failure before resubmitting.

## Simulation queue

Migration 0005 introduces executions and execution_events. A pending task remains pending after simulation because no deliverable was verified. Submission alone never enqueues work.

POST /api/v1/tasks/{id}/executions accepts the current task version and an optional runtime (fake-v1 by default, fixture-v1, codex-offline-v1, local-coder, local-plan or local-project) and returns HTTP 202. The API locks the task and uses the task ID and submitted version as the request identity. The original request snapshots the employee and assignment, increments the task version, and persists the queued attempt and first event in one transaction. Replaying that version with the same runtime retrieves the original attempt even after completion. A deliberate rerun uses the newer version and a fresh UUID. Unique indexes constrain active attempts per task and running attempts across this single-user installation.

GET /api/v1/tasks/{id}/executions returns attempts newest first with their ordered events. GET /api/v1/executions/{id} retrieves one attempt. The dashboard polls active histories once per second. It fetches a full history per submitted task, suitable for small local datasets. Consider pagination and SSE if histories grow.

The separate Python worker wakes every half second. It takes a transaction-scoped PostgreSQL advisory lock to serialize the single execution slot. A running simulation takes precedence over the oldest queued request. The worker locks the task and attempt in that order, checks current membership and status, and commits one deterministic step with its event. It sleeps outside transactions. The initial queue event and four fixed fake-v1 events define the checkpoint sequence. Preserve that sequence for in-flight attempts if the fake runtime changes.

Eligibility loss fails the attempt. Task cancellation requests an execution stop in the same transaction. Running fixtures leave the task cancelling until cleanup is confirmed. No automatic retries are scheduled. A stopped worker can resume from the last committed event because the fake steps have no external side effects. Real coding processes will require separate supervision, deadlines and reconciliation before retrying work.

## Isolated fixture

Migration 0006 adds artifacts. A fixture-v1 claim transitions the attempt to running and commits before Docker starts. Migration 0007 supersedes the original fixed claim window with heartbeat supervision and a separate deadline. The worker locks the task and attempt again before publishing. It discards late results if the task was cancelled, the claim expired and was closed, or eligibility was lost.

An offline Alpine container substitutes the component name into a trusted template, writes WorkoutSummary.tsx to a private tmpfs, and returns the file bytes through stdout. The worker requires an exact match against the expected template expansion. It saves the verified source, byte count, SHA-256 digest, events and success status in one transaction. This limited fixture permits one UTF-8 artifact up to 8192 bytes per execution. Storing it inline simplifies atomic publication. Move large or general-purpose artifacts outside PostgreSQL before expanding the scope.

History includes artifact metadata. GET /api/v1/artifacts/{artifact_id}/content rechecks the digest before returning plain text. The viewer loads source on demand. No client-supplied path reaches the filesystem.

## Execution reliability

Migration 0007 adds a persistent execution_control row and per-attempt ownership, heartbeat, deadline, failure code and retry count. Locking the control row serializes new admissions, worker claims and emergency stop. GET /api/v1/execution-control reports the stop switch, cleanup count and whether a worker has checked in within ten seconds. POST to its /stop or /resume action changes the switch. POST /api/v1/executions/{id}/cancel affects only one attempt. All mutations require the local write protections.

The scheduler uses PostgreSQL time. Queue wait does not count against the 30-second execution deadline. Idle workers refresh the shared heartbeat about every two seconds. A fixture worker checks eligibility, ownership, the deadline and cancellation before creating the container, before starting it and at half-second intervals while attached. A ten-second missing heartbeat invalidates its claim. Simulations can continue at a committed step until their deadline. Fixtures never automatically replay after a crash.

A queued attempt can be cancelled immediately. A running fixture enters stopping when cancellation, timeout, lost ownership or eligibility loss requires termination. The worker confirms removal before recording cancelled, timed_out, interrupted or failed. Unconfirmed cleanup keeps the slot reserved and retries inspection after three seconds. A periodic sweep on startup and about every 30 seconds catches late containers associated with terminal attempts. No Docker call runs in a database transaction. A late response cannot publish an artifact after claim loss.

Failures distinguish worker_lost, deadline, docker_error, runtime_error, invalid_output and ineligible. Retry requests use the normal start endpoint with the latest task version. Each eligible retry increments the consecutive failure retry count for that runtime, stores its predecessor ID in the snapshot and creates a fresh execution. Eligibility is always checked again. Success or cancellation ends the chain. No automatic retries are scheduled. Output validation failures block reruns of that runtime on the task.

## Offline Codex adapter

The closed runtime catalog distinguishes checkpointed simulation, isolated fixture and isolated synthetic inference. The API accepts only a version and registered runtime. The worker owns all Docker operations. Existing control, claim, lease, cleanup, retry and artifact rules apply to both isolated runtimes.

Revision 0008 adds employees.offline_token_limit and offline_usage keyed by execution. With the control and employee locks held, admission checks the cumulative sum of non-released reservations across tasks. A successful request reserves 160 synthetic tokens in the same transaction as the execution snapshot. A replay uses the original row. The snapshot preserves the original profile while the current limit can revoke outstanding work.

The worker sends the profile text and task as JSON over stdin. A container-local mock accepts a single streaming Responses POST for a fixed model alias. Before releasing the sample, the worker rechecks ownership, deadline, lease, assignment, emergency switch, limit and reservation. It commits the reserved → authorized transition before sending any answer. The mock holds no access token. Termination before authorization releases the reservation. After authorization it becomes unknown unless the CLI has reported the expected 120 input and 40 output tokens. The 20 cached inputs are included in the 120. Unknown consumption remains counted. Recorded usage survives late cancellation or failed publication.

Only the expected single-turn JSONL sequence is accepted. The parser discards model metadata warnings and rejects malformed, unsupported, truncated or oversized streams. Events and usage are reconstructed from fixed messages and checked counts. Before publication, the worker checks an exact one-field response and compares UTF-8 bytes to the approved component with an 8192-byte ceiling. Web tests type-check the allowlisted source independently. This proves transport and sample integrity only. No generated source runs and task acceptance remains manual.

## Local product

Migrations 0009 and 0010 add per-employee local permission, daily limits, optional starting source, a single predecessor, review records and planned/completed task states. Dependencies point to existing tasks in the same project and cannot be edited into cycles. A cancelled predecessor blocks its descendants. Cancel and recreate those assignments to change the dependency.

The control row serializes admission against the daily limit. Count every local attempt created since midnight UTC, including failed and cancelled runs. This is a compute quota. No paid provider is configured. Each local claim gets 180 seconds including validation. Idle queue time is excluded.

The local model accepts one bounded prompt via stdin, with 4,096 context tokens and at most 768 generated tokens. Prompt fields are clipped to 600 instruction characters, 200 personality, 350 project, 4,000 prior work, 1,200 description, 1,200 combined criteria and 600 feedback. Full task text remains available for human review. Long or token-dense tasks may exceed the model context. Failures permit at most two manual retries with simplified instructions.

For local-coder, the worker confirms removal of the inference container before starting a separate TypeScript checker under the same execution identity. The checker runs strict no-emit compilation, verifies JSX and exports, and rejects external imports and compiler suppression directives. Only validated source up to 8,192 bytes reaches artifact storage. For local-plan, the worker validates two to five short steps and saves JSON. Neither path executes generated code.

POST /api/v1/executions/{id}/review locks the task and attempt and verifies version, status and artifact digest. Acceptance requires all criterion indexes. A plan also requires one eligible team member per step. Delegation is transactional. A revision stores founder feedback and the next run receives the earlier output. A successful attempt awaiting review prevents a competing run. GET /api/v1/workspace reports counts and latest task activity. PUT updates the daily cap using an expected previous value. GET /api/v1/projects/{id}/activity lists attempts and file links. GET /api/v1/executions/{id}/patch exports a single-file diff without accessing a checkout.

## Selected project files

Revision 0011 adds project_files with a baseline, working copy and increasing revision. GET /api/v1/projects/{id}/files exposes a manifest. PUT imports selected text using optimistic concurrency. The worker never resolves a project path on the host. Local planning uses a bounded file list. A local-project request includes the expected revision and one to five target paths. The attempt freezes those inputs, the names of imported files, and excerpts from up to four related files. Each generation uses a fresh container and can see snippets of earlier outputs.

The checker parses virtual JS and TS files and JSON. A separate Python container parses Python ASTs and rejects duplicate top-level definitions. No project configuration, custom scripts or imports run. Changes.json stores proposed file contents. The review endpoint locks the project copy and rejects stale results or paths outside the selected set. The execution patch compares against that attempt's inputs. GET /api/v1/projects/{id}/files/patch compares all accepted changes against the last import. Both use sorted paths. Reviews never modify the original directory.


## Interactive macOS handoff

POST /api/v1/tasks/{id}/terminal accepts a task version, provider enum, relative target hints and browser prompt digest. It accepts no shell command, project directory, executable path or free-form prompt. HTTP 202 means Terminal was requested. It does not mean approval, provider submission or completion. No database connection stays open while waiting for input. One in-memory request per single-process API can await approval. Restarting the API invalidates it.

The Terminal helper uses a native folder picker for each request. It displays the exact server-built prompt, CLI and canonical path and requires explicit confirmation. The server validates current state before granting the handoff. The helper replaces itself with the interactive CLI. This is separate from the durable worker queue, local run caps, synthetic Codex mock and artifact review pipeline.
