# Native IMOS integrations

The primary agent runtime can load selected connectors created through the connection catalog. Currently bridged connectors are Gmail (IMAP/SMTP) and GitHub.

## Configure Gmail

Run:

```powershell
imos connect --add gmail
```

Provide the Gmail address and an app password, and ensure IMAP access is enabled for the account. IMOS does not ask for your normal Google account password. This connector is IMAP/SMTP based; it is not an OAuth-backed Gmail API integration and does not provide full Google Workspace administration.

Available agent actions:
- Search inbox messages with IMAP search criteria.
- Read an individual message and its plain-text body.
- Draft and send a reply to the original sender while preserving `In-Reply-To` and `References` headers.
- Send a standalone notification email.

Reading is available after connection. Sending a new email or replying to an existing message requires a separate approval at execution time.

## Configure GitHub

Run:

```powershell
imos connect --add github
```

Use a fine-grained personal access token restricted to the repositories and permissions the workflow needs. Avoid broad account-wide access.

Available agent actions include repository listing/inspection, file reads, branch and commit history, issue/PR inspection, and selected write operations. Repository writes, branch/PR merges, issue changes, releases, workflow dispatches, and webhook creation require separate approval. Repository deletion is intentionally not exposed as a native agent tool.

## Credential storage

Connection secrets are stored in the operating-system keyring when an available keyring backend accepts the write. If the keyring is unavailable, IMOS falls back to the local project `.env` file and restricts its POSIX permissions to the owner where supported. On Windows, protect the project directory with your Windows account permissions and do not share the `.env` file.

The public connection-list API masks secret values. Secret values are loaded into adapter memory only when the runtime starts. Restart the IMOS runtime after adding or changing a connection.

## Verify

```powershell
imos adapters list
imos tools
```

Confirm that the connector appears as connected before asking the agent to use it. A successful configuration save does not guarantee that the provider accepted the credential or that every action is available. Provider errors must be treated as failures, not successes.


## Runtime availability boundary

The native GitHub and Gmail tools described above are currently loaded by the CLI `IMOSSessionRuntime` / `AgentLoop` path (for example, `imos shell` and `imos run`). The Flask dashboard started by `imos start` still uses the separate legacy `IMOSRuntime` and has not yet been unified with this adapter registry. Do not assume that every native connector action is available from dashboard chat yet; dashboard/runtime convergence remains an open delivery item.
