# Local architecture

The React dashboard uses React Router for the overview route and TanStack Query for one cached pair of independent checks. Vite forwards only the two check paths to FastAPI. This avoids broad cross-origin permissions. The browser contacts no database directly.

| Probe | Evidence | Failure |
|---|---|---|
| GET /health | FastAPI can answer and report its version | API unavailable |
| GET /ready | A synchronous SQLAlchemy connection can execute SELECT 1 | HTTP 503 on database errors |

A missing or malformed readiness response leaves the database state unknown. A successful check establishes query connectivity only. Migration correctness is tested separately. Synchronous FastAPI routes run blocking database operations in the thread pool. Pool checkout, connection and query timeouts bound ordinary failures. The browser abandons a slow probe after five seconds.

Compose persists PostgreSQL 17 data in pgdata. On first initialization init-db.sql creates a dedicated login with permission to create schema objects. Alembic revision 0001 establishes migration history. There are no application tables yet.

## Proposed evolution

Keep the API and future worker in one Python package. Use transactions to claim queued work, retain individual attempts and stream persisted events. Start with deterministic fake execution. Isolate workspaces before adding a real provider. Reevaluate distributed queues and workflow frameworks when concurrent work warrants them.
