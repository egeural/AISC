# Local security boundaries

This development instance has no user authentication. Use it on a trusted machine only. Keep all three listeners on 127.0.0.1. Do not forward ports, expose Docker or publish this setup. FastAPI restricts Host headers and has no permissive CORS middleware. Its two system routes are read-only.

The ignored root .env holds independent local passwords. Docker administrators can inspect container configuration. The API connects as aisc and never sends credentials or SQL errors to the browser. The app role can create schema objects for local migrations. Separate migration and runtime privileges before remote deployment.

Employee, project, task and execution writes require the exact http://127.0.0.1:5173 Origin and the X-AISC-CSRF token returned by a list GET. This single-process token rotates at API restart. Refresh the dashboard to renew it. Vite denies framing. These controls protect against cross-site browser requests. Local processes can read profiles and obtain the token. They are trusted under this local-only model. Swagger can inspect routes but cannot submit writes directly. Task, project and profile text is stored in plaintext. Do not include secrets.

The trusted worker has local database and Docker access. Docker daemon access is privileged. Only use this setup on a trusted development machine. The API does not launch containers. The fake-v1 path still processes inert simulation steps. The fixture-v1 path accepts no caller-controlled image, code, Docker arguments, mounts or paths. The launcher passes only a bundled template on stdin and runs a fixed script inside a digest-pinned image. It suppresses Docker client proxy settings. No task content, repository, database credentials, provider keys or Docker socket are supplied.

The fixture runs with UID and GID 65534, no networking beyond loopback, a read-only root, no added privileges and all capabilities dropped. The workspace uses a fresh 1 MiB noexec tmpfs. The container limit is 0.5 CPU, 64 MiB memory with no additional swap, and 32 processes. Docker auto-removes it on exit. Cancellation prevents publication of unfinished output. A short running command may still finish after cancellation. Container cleanup under daemon failure or process interruption needs further work before arbitrary code is allowed.

Attempts retain plaintext snapshots. Only artifact metadata and selected execution fields reach the history endpoint. Source is served as text with nosniff and a restrictive CSP. React renders it as text without compiling it. Docker diagnostics are excluded from user-facing events. Do not store secrets in profiles, tasks or templates.

Real agent work requires stronger process supervision, cancellation confirmation and orphan reconciliation. Remote use requires authentication, authorization, HTTPS and an approved deployment design.
