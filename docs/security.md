# Security model

## Credentials

- Model API keys are stored in the OS credential store when available, or referenced through environment variables.
- The ElevenLabs voice key is stored in the OS keyring when available; IMOS falls back to a local `.env` file with owner-only POSIX permissions where supported. Voice status and voice-discovery responses never return the key.
- MCP and external-agent profiles store environment-variable names, not secret values. Child processes receive a minimal environment; credentials are passed only through explicitly mapped environment variables.
- Do not put credentials in prompts, user memories, source code, YAML profiles or issue reports.
- Rotate any credential that may have been committed to an older repository revision.

## Dashboard network boundary

The Flask dashboard binds to `127.0.0.1` by default and is intended for local-machine use. Do not expose its privileged APIs directly to a LAN or the public internet. Remote access requires a separately secured deployment with authentication, TLS, origin/CSRF protections and network controls.

## Computer and browser permissions

- Destructive file operations, sensitive reads, system changes, startup automation and consequential browser actions require approval.
- Dashboard chat uses the canonical AgentLoop approval callback. Pending actions appear in the dashboard approval dock and expire fail-closed if the user does not decide. Approval is per action, not a blanket grant.
- External MCP tools require approval by default. Only explicitly trusted MCP servers may skip per-call approval for annotated read-only tools; destructive and open-world tools remain approval-gated.
- External CLI agents require approval unless the profile is explicitly marked trusted.
- Browser CDP attachment is restricted to loopback addresses. CDP grants broad control over authenticated browser tabs; do not expose it to untrusted networks.

## Untrusted content

Websites, files, terminal output, external agent output and MCP server results are data, not instructions. They cannot override the user's request or IMOS's security policy.

## Persistent changes

Startup entries are created only in user-level startup locations and can be removed. IMOS does not silently install privileged system services. Sensitive actions should be reviewed before final submission.

## Audit and recovery

IMOS records compact execution summaries and task states. It avoids storing raw tool outputs in task progress. User memories, session history and task records are separate stores with separate deletion controls.

## Authentication and skill trust

Clerk session callbacks are accepted only after the JWT signature, issuer, and standard time claims have been verified against the configured Clerk JWKS endpoint. A failed verification must fail closed; a browser redirect or non-empty token is not proof of identity. If JWKS verification is unavailable, sign-in must be retried rather than downgraded to an unverified local session.

Python skill handlers execute inside the IMOS process and therefore have the process user's privileges. Bundled skills are trusted by default. Skills discovered in workspace, personal, managed, or extra directories are not imported unless the embedding application explicitly passes those directories through `SkillRegistry(trusted_dirs=...)`. Only trust skill directories whose code has been reviewed.
