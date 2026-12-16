# Working on AISC

- Check README.md and docs/ROADMAP.md for implemented scope. The original specification records long-term intent. Work on the approved milestone only.
- Explain architectural decisions and acceptance criteria before significant changes. Obtain founder approval for new milestones, paid usage, infrastructure, destructive actions and changes to security boundaries.
- Keep development loopback-only. Never commit credentials, log secrets, or expose secrets to the frontend. Preserve unrelated changes and existing database volumes.
- Use Alembic for schema changes. Keep API handlers short. Future agent commands belong in isolated execution environments. Separate persistent employee configuration from individual execution attempts.
- Run the relevant README checks and verify real user journeys. Report results, limitations, changed files, run instructions and the next proposed step. Keep docs synchronized. Never claim unrun checks passed.
