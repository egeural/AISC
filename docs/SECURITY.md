# Local security boundaries

This development instance has no user authentication. Use it on a trusted machine only. Keep all three listeners on 127.0.0.1. Do not forward ports, expose Docker or publish this setup. FastAPI restricts Host headers and has no permissive CORS middleware. Its two system routes are read-only.

The ignored root .env holds independent local passwords. Docker administrators can inspect container configuration. The API connects as aisc and never sends credentials or SQL errors to the browser. The app role can create schema objects for local migrations. Separate migration and runtime privileges before remote deployment.

Employee, project, task and simulation writes require the exact http://127.0.0.1:5173 Origin and the X-AISC-CSRF token returned by a list GET. This single-process token rotates at API restart. Refresh the dashboard to renew it. Vite denies framing. These controls protect against cross-site browser requests. Local processes can read profiles and obtain the token. They are trusted under this local-only model. Swagger can inspect routes but cannot submit writes directly. Task, project and profile text is stored in plaintext. Do not include secrets.

The simulation worker is trusted local Python code with database access. It handles only fixed fake-v1 steps and never evaluates user text, invokes commands or contacts an AI provider. Attempts store plaintext profile and task snapshots. The history API exposes only selected metadata and fixed event descriptions. The worker logs IDs and event kinds. Never put credentials in instructions, criteria or descriptions.

Before coding execution, isolate untrusted files and commands from credentials, host mounts and the Docker socket. Require independently enforced resource limits and cancellation. Remote use requires authentication, authorization, HTTPS and an approved deployment design.
