# Gateway and node security

## Gateway WebSocket access

The gateway accepts unauthenticated WebSocket connections only from loopback clients when running in local mode. Remote clients must present an IMOS session bearer token or the authenticated session cookie. Cloud mode requires authentication even for loopback clients.

Webhook bearer credentials are not accepted as interactive gateway credentials. Keep webhook secrets separate from user session credentials.

## Local authentication state

A successful Clerk login creates a separate random local cookie token. Only its SHA-256 digest is persisted; the raw cookie token is returned to the local callback and set as an HttpOnly cookie. The Clerk session JWT is also stored as a digest. A Clerk `sid` is an identifier and is never used as a local bearer cookie.

Callback email fields are ignored unless the email is present in the verified Clerk JWT claims.

## Node pairing

- Pairing codes expire after five minutes by default.
- Pairing secrets are high-entropy and stored only as SHA-256 digests.
- Pairing credentials are single-use; repeated wrong-secret attempts invalidate the pending pair.
- Registration returns a random node bearer token once; only its digest is stored.
- Screen, camera, and location updates require the node bearer token.
- Node payloads and notification history are bounded.
- Revoking a node removes its token hash, immediately invalidating the credential.

The browser node client keeps the node token in page memory only and sends it exclusively in the `Authorization: Bearer` header. The dashboard's screen, camera, and location routes validate that token against the paired node before accepting updates. Those routes are independently authenticated by the node token, so a paired client does not need to reuse the dashboard user's session cookie. Pair creation and node registration remain protected by dashboard authentication when authentication is enabled. Request bodies are size-bounded before parsing.
