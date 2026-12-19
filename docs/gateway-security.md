# Gateway and paired-node security

## Gateway authentication

- Local gateway and dashboard listeners should bind to loopback by default.
- Cloud deployments and non-loopback listeners require an authenticated user session.
- A Clerk callback is accepted only after validating the signed JWT. The local browser cookie is a separate random bearer value; the Clerk session ID is not reused as a cookie credential.
- Local session-cookie and session-bearer values are stored as SHA-256 digests. Webhook bearer credentials are validated only by webhook endpoints and are not accepted as interactive dashboard or WebSocket authentication.
- Legacy plaintext session tokens are migrated to digests on save. Legacy Clerk session IDs are not trusted as local cookie credentials; users may need to sign in again after upgrading.

## Pairing a browser node

1. Open the dashboard and create a pairing code.
2. Register the node using the pairing code and one-time pairing secret.
3. The server returns a node ID and a one-time node bearer token.
4. Keep the token in memory on the paired client. Send it only in the Authorization: Bearer header when posting screen, camera, or location updates.
5. If a token is lost or suspected exposed, revoke the node and pair it again.

Pairing codes and secrets are hashed at rest. Pairings expire, failed secret attempts are limited, and a successful pairing can be used only once. Node bearer tokens are stored as hashes and are not included in node-list responses.

## Request limits

The dashboard bounds request bodies before parsing. Node screen/camera payloads are limited to 5 MiB, location payloads to 16 KiB, and pairing/register requests to 64 KiB. Invalid or incomplete requests are rejected.

## Migration and operational notes

- Previously paired nodes without a stored token hash must be paired again.
- The local node state file contains sensitive screen, camera, and location data. Keep it private and do not commit it.
- Do not expose the dashboard through a public reverse proxy unless TLS, authentication, trusted proxy configuration, and deployment-specific access controls are configured.
- Hosted CI verifies code paths; it does not certify a live Clerk tenant, remote reverse proxy, physical mobile device, or production account configuration.
