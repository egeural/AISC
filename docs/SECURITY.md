# Local security boundaries

This development instance has no user authentication. Use it on a trusted machine only. Keep all three listeners on 127.0.0.1. Do not forward ports, expose Docker or publish this setup. FastAPI restricts Host headers and has no permissive CORS middleware. Its two system routes are read-only.

The ignored root .env holds independent local passwords. Docker administrators can inspect container configuration. The API connects as aisc and never sends credentials or SQL errors to the browser. The app role can create schema objects for local migrations. Separate migration and runtime privileges before remote deployment.

Before adding mutations, require request authorization and origin checks. Before coding execution, isolate untrusted files and commands from credentials, host mounts and the Docker socket. Require independently enforced resource limits and cancellation. Remote use requires authentication, authorization, HTTPS and an approved deployment design.
