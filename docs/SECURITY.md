# Local security boundaries

This development instance has no user authentication. Use it on a trusted machine only. Keep all three listeners on 127.0.0.1. Do not forward ports, expose Docker or publish this setup. FastAPI restricts Host headers and has no permissive CORS middleware. Its two system routes are read-only.

The ignored root .env holds independent local passwords. Docker administrators can inspect container configuration. The API connects as aisc and never sends credentials or SQL errors to the browser. The app role can create schema objects for local migrations. Separate migration and runtime privileges before remote deployment.

Employee, project, task and execution writes require the exact http://127.0.0.1:5173 Origin and the X-AISC-CSRF token returned by a list GET. This single-process token rotates at API restart. Refresh the dashboard to renew it. Vite denies framing. These controls protect against cross-site browser requests. Local processes can read profiles and obtain the token. They are trusted under this local-only model. Swagger can inspect routes but cannot submit writes directly. Task, project and profile text is stored in plaintext. Do not include secrets.

The trusted worker has local database and Docker access. Docker daemon access is privileged. Only use this setup on a trusted development machine. The API does not launch containers. The fake-v1 path still processes inert simulation steps. The fixture-v1 path accepts no caller-controlled image, code, Docker arguments, mounts or paths. The launcher passes only a bundled template on stdin and runs a fixed script inside a digest-pinned image. It suppresses Docker client proxy settings. No task content, repository, database credentials, provider keys or Docker socket are supplied.

The fixture runs with UID and GID 65534, no networking beyond loopback, a read-only root, no added privileges and all capabilities dropped. The workspace uses a fresh 1 MiB noexec tmpfs. The container limit is 0.5 CPU, 64 MiB memory with no additional swap, and 32 processes. Docker auto-removes it on exit. Cancellation prevents publication of unfinished output. The worker checks the exact fixture name, execution label and worker UUID before targeting a Docker ID. Terminal orphan sweeps also require a matching database record. Docker errors keep cleanup unconfirmed. Emergency stop blocks admission in PostgreSQL. Container removal requires a functioning worker, the same trusted Docker daemon and database connectivity. Do not switch contexts or delete the database volume during recovery. Deadlines are enforced by the supervisor and cannot guarantee immediate shutdown while the supervisor is offline.

Attempts retain plaintext snapshots. Only artifact metadata and selected execution fields reach the history endpoint. Source is served as text with nosniff and a restrictive CSP. React renders it as text without compiling it. Docker diagnostics are excluded from user-facing events. Do not store secrets in profiles, tasks or templates.

Before introducing real agents, verify credential isolation, network policy, independent runtime limits and provider-side cancellation. Remote use requires authentication, authorization, HTTPS and an approved deployment design.

## Offline Codex boundary

The dedicated build context allowlists the bridge, schema and npm manifests. The base image is digest-pinned, npm checks locked package integrity, install scripts are disabled and the build checks CLI 0.178.0 without networking. The local image tag and Docker administrator must be trusted. Rebuild from reviewed sources if that trust changes.

The worker never mounts the host home, checkout, credentials or Docker socket. The same restrictions as the fixture apply with 1 CPU, 512 MiB memory, 96 processes and fresh noexec tmpfs mounts at /workspace (32 MiB) and /tmp (16 MiB). Docker networking is disabled. A private 127.0.0.1 listener receives one synthetic request inside the container. No ports are published. Only HOME, CODEX_HOME and PATH are passed to the CLI launcher. The home is disposable. User text travels on stdin. The worker drops stderr, caps the stream at 64 KiB and stores no raw tool output or reasoning.

The CLI runs ephemeral, read-only and noninteractive with web search and shell tools disabled. The fixed mock can only emit a message. The container has no real provider credentials, fallback service or live execution mode. A synthetic host canary and live process inspection test the current boundary. The bridge shares the CLI container and cannot protect a future provider credential. Keep any such credential outside this boundary.

The Linux sandbox diagnostic (`codex sandbox linux /bin/true`) failed to create a nested namespace on the tested Docker Desktop ARM64 host. No capabilities were added. This milestone verifies structured responses only. Command execution and live inference require separate design, isolation verification and founder approval.

## Local AI

The local path uses a pinned llama.cpp image and checksum-verified GGUF weights. Generation runs as UID 65534 with a 3 GiB memory limit, four CPUs, 32 processes, no network, a read-only root and a 1 MiB noexec temporary workspace. A fixed launcher reads stdin. The model has no shell, tools, credentials or host files. Compilation uses a separate container with one CPU and 512 MiB. Both stages use the existing ownership, cleanup and cancellation checks. Trust the local Docker administrator and rebuild the local images from reviewed inputs.

All local employee permissions initially allow explicit local runs. Disable this per profile as needed. Pasted source, snapshots, reviewer feedback and generated artifacts are stored in plaintext. Never submit credentials. Model output is untrusted even after type checking and approval. Source and patches are inert downloads. Inspect them before applying or running them. The product has no user login and must remain on loopback.

## Folder selection and CLI handoff

The browser enumerates the folder explicitly chosen by the user. Only checked eligible files are read for import. The server revalidates paths, sizes and common credential patterns. These filters cannot detect all secrets. Inspect every selection. The baseline, working copy, historical prompts, source excerpts and artifacts persist locally in plaintext. Patches may include removed lines from the imported source. Inspect them before sharing.

The Copy prompt button replaces clipboard contents without invoking a CLI or contacting a provider. Once you paste into a separate tool, its permissions, login, usage and network policy apply independently. Never paste subscription credentials into AISC.


The optional Terminal button opens a local macOS client outside Docker. It requires the existing loopback write protections. A private, randomly named directory holds a one-use Unix socket and a short-lived launcher. The launcher contains only installation paths and the socket name. The server reconstructs the prompt and compares it to the digest of the browser preview. The helper selects and pins the actual working directory. The API checks assignment, prompt, versions, queue state and expiry again after the user types SEND.

The personal CLI starts only after confirmation. The prompt is passed as a single argument without shell evaluation. It can appear in local process listings, Terminal scrollback and CLI history. The helper forwards a limited environment without API key variables. CLI account settings, saved credentials, project instructions and trust decisions may still affect access and charges. Only choose trusted folders. Planning and read-only settings are not filesystem isolation. The selected paths do not constrain the CLI. AISC cannot cancel the external session after dispatch. This design trusts processes running under your local macOS account.
