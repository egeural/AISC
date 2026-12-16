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

PATCH requires the version observed by the caller and either changed text fields or a status. Inside one transaction the API locks the row, verifies the version and transition, and increments the version. Conflicts return 409. Active and disabled can transition to each other or archived. Archived records remain visible and immutable. There is no deletion endpoint.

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

Cancellation remains available if the assignee becomes ineligible. Pending tasks have no execution attempts. Cancelled records are terminal. Creation does not deduplicate repeated requests. Check the list after an ambiguous network failure before resubmitting.

## Proposed evolution

Keep the API and future worker in one Python package. Use transactions to claim queued work, retain individual attempts and stream persisted events. Start with deterministic fake execution. Isolate workspaces before adding a real provider. Reevaluate distributed queues and workflow frameworks when concurrent work warrants them.
