from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import webbrowser
from dataclasses import dataclass
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, urlencode, urlparse

import jwt


CLI_SIGNIN_ORIGIN = "https://imos-ai.vercel.app"
CLI_SIGNIN_PATH = "/auth/cli"


def _cli_signin_origin() -> str:
    return os.getenv("IMOS_FRONTEND_URL", "").strip().rstrip("/") or CLI_SIGNIN_ORIGIN


def _auth_domain_from_key(publishable_key: str) -> str:
    parts = (publishable_key or "").split("_")
    if len(parts) < 3:
        raise ValueError("invalid auth key format")
    encoded = parts[2]
    padding = "=" * (-len(encoded) % 4)
    return base64.b64decode((encoded + padding).encode("utf-8")).decode("utf-8")[:-1]


# Keep old name as alias so existing callers don't break
clerk_domain_from_publishable_key = _auth_domain_from_key


@dataclass
class AuthState:
    signed_in: bool = False
    local_session_id: str = ""
    local_session_hash: str = ""
    user_id: str = ""
    email: str = ""
    token: str = ""
    token_hash: str = ""
    updated_at: float = 0.0


class ClerkAuthManager:
    def __init__(self, workspace_root: Path, publishable_key: str = "", enabled: bool = False, webhook_bearer_token: str = "", secret_key: str = ""):
        self.workspace_root = workspace_root
        self.auth_dir = workspace_root / "auth"
        self.auth_dir.mkdir(parents=True, exist_ok=True)
        self.publishable_key = (publishable_key or os.getenv("NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY", "")).strip()
        self.secret_key = (secret_key or os.getenv("CLERK_SECRET_KEY", "")).strip()
        self.enabled = bool(enabled)
        self.webhook_bearer_token = webhook_bearer_token.strip()
        self.state_path = self.auth_dir / "imos_session.json"
        # Migrate old session file name if it exists
        _old = self.auth_dir / "clerk_session.json"
        if _old.exists() and not self.state_path.exists():
            _old.rename(self.state_path)

    def requires_auth(self, deployment_mode: str) -> bool:
        return self.enabled or str(deployment_mode).lower() == "cloud"

    def is_configured(self) -> bool:
        return bool(self.publishable_key)

    def load_state(self) -> AuthState:
        if self.state_path.is_symlink() or not self.state_path.exists():
            return AuthState()
        try:
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
            legacy_token = str(payload.get("token", ""))
            token_hash = str(payload.get("token_hash", ""))
            if not token_hash and legacy_token:
                # Migrate legacy plaintext session tokens in memory; the next
                # save writes only the one-way digest.
                token_hash = hashlib.sha256(legacy_token.encode("utf-8")).hexdigest()
            local_session_hash = str(payload.get("local_session_hash", ""))
            # Do not reuse legacy Clerk session IDs as cookies: they are
            # identifiers, not high-entropy bearer credentials.
            return AuthState(
                signed_in=bool(payload.get("signed_in", False)),
                local_session_id="",
                local_session_hash=local_session_hash,
                user_id=str(payload.get("user_id", "")),
                email=str(payload.get("email", "")),
                token="",
                token_hash=token_hash,
                updated_at=float(payload.get("updated_at", 0.0)),
            )
        except Exception:
            return AuthState()

    def save_state(self, state: AuthState):
        token_hash = state.token_hash or (
            hashlib.sha256(state.token.encode("utf-8")).hexdigest() if state.token else ""
        )
        local_session_hash = state.local_session_hash or (
            hashlib.sha256(state.local_session_id.encode("utf-8")).hexdigest()
            if state.local_session_id else ""
        )
        payload = {
            "signed_in": state.signed_in,
            "local_session_hash": local_session_hash,
            "user_id": state.user_id,
            "email": state.email,
            "token_hash": token_hash,
            "updated_at": state.updated_at or time.time(),
        }
        if self.state_path.is_symlink():
            raise ValueError("auth state file must not be a symlink")
        temporary = self.state_path.with_name(self.state_path.name + "." + secrets.token_hex(8) + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        # Session state contains bearer credential digests; restrict local access.
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        temporary.replace(self.state_path)
        try:
            os.chmod(self.state_path, 0o600)
        except OSError:
            # Windows ACLs are managed by the user profile; chmod is best effort.
            pass

    def clear_state(self):
        self.save_state(AuthState())

    def is_signed_in(self) -> bool:
        state = self.load_state()
        return bool(state.signed_in and (state.local_session_hash or state.token_hash))

    def current_user(self) -> Dict[str, Any]:
        state = self.load_state()
        return {
            "signed_in": state.signed_in,
            "user_id": state.user_id,
            "email": state.email,
            "updated_at": state.updated_at,
        }

    def verify_clerk_token(self, token: str) -> Dict[str, Any]:
        if not token:
            raise ValueError("missing session token")
        domain = _auth_domain_from_key(self.publishable_key)
        jwks_url = f"https://{domain}/.well-known/jwks.json"
        key = jwt.PyJWKClient(jwks_url).get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            issuer=f"https://{domain}",
            options={"verify_aud": False},
        )

    def complete_login(self, token: str, email: str = "") -> AuthState:
        # A browser callback is not proof of identity. Never create a local
        # session unless the Clerk-signed JWT has been verified successfully.
        claims = self.verify_clerk_token(token)
        user_id = str(claims.get("sub") or "")
        if not user_id:
            raise ValueError("verified session token is missing the subject claim")
        # A Clerk sid is an identifier, not a local bearer credential.
        # Generate a separate high-entropy cookie token and persist only its hash.
        local_session_id = secrets.token_urlsafe(32)
        local_session_hash = hashlib.sha256(local_session_id.encode("utf-8")).hexdigest()
        # Never trust an email copied from browser request JSON; only a claim
        # inside the verified Clerk JWT may populate the local identity.
        email = str(claims.get("email") or "")

        state = AuthState(
            signed_in=True,
            local_session_id=local_session_id,
            local_session_hash=local_session_hash,
            user_id=user_id,
            email=email,
            token=token,
            updated_at=time.time(),
        )
        self.save_state(state)
        return state

    def validate_cookie(self, cookie_header: str) -> bool:
        if not cookie_header:
            return False
        cookie = SimpleCookie()
        try:
            cookie.load(cookie_header)
        except Exception:
            return False
        session = cookie.get("imos_session") or cookie.get("connect_session")
        if not session:
            return False
        state = self.load_state()
        supplied_hash = hashlib.sha256(session.value.encode("utf-8")).hexdigest()
        return bool(
            state.signed_in
            and state.local_session_hash
            and hmac.compare_digest(supplied_hash, state.local_session_hash)
        )

    @staticmethod
    def _bearer_value(auth_header: str) -> str:
        value = str(auth_header or "").strip()
        if value.lower().startswith("bearer "):
            return value.split(" ", 1)[1].strip()
        return value

    def validate_session_bearer(self, auth_header: str) -> bool:
        value = self._bearer_value(auth_header)
        if not value:
            return False
        state = self.load_state()
        supplied_hash = hashlib.sha256(value.encode("utf-8")).hexdigest()
        return bool(state.token_hash and hmac.compare_digest(supplied_hash, state.token_hash))

    def validate_bearer(self, auth_header: str) -> bool:
        value = self._bearer_value(auth_header)
        if not value:
            return False
        if self.validate_session_bearer(value):
            return True
        return bool(self.webhook_bearer_token and hmac.compare_digest(value, self.webhook_bearer_token))

    def request_authenticated(self, headers: Dict[str, Any]) -> bool:
        # Webhook credentials are intentionally not accepted for interactive
        # gateway sessions or WebSocket control access.
        return self.validate_cookie(headers.get("Cookie", "")) or self.validate_session_bearer(headers.get("Authorization", ""))

    def render_signin_html(self, post_path: str, next_path: str = "/") -> str:
        if not self.publishable_key:
            return "<html><body><h1>Authentication not configured</h1></body></html>"
        domain = _auth_domain_from_key(self.publishable_key)
        return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>IMOS — Sign In</title>
  <link rel="preconnect" href="https://fonts.googleapis.com"/>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet"/>
  <style>
    *,*::before,*::after{{box-sizing:border-box;margin:0;padding:0}}
    body{{
      min-height:100vh;display:grid;place-items:center;
      background:#000;color:#fff;
      font-family:'Inter',sans-serif;
    }}
    .wrap{{width:min(420px,92vw);padding:40px 32px;border-radius:16px;
           background:#0a0a0a;border:1px solid #222;}}
    .logo{{font-size:22px;font-weight:700;color:#ff6b00;letter-spacing:1px;margin-bottom:6px}}
    .sub{{font-size:13px;color:#666;margin-bottom:28px}}
    #app .cl-rootBox{{--cl-font-family:'Inter',sans-serif}}
    .loading{{color:#555;font-size:13px;text-align:center;padding:20px 0}}
    .err{{color:#ef4444;font-size:13px;margin-top:12px;padding:10px;
          background:rgba(239,68,68,.08);border-radius:8px;border:1px solid rgba(239,68,68,.2)}}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="logo">IMOS</div>
    <div class="sub">Unifies models, IDEs, terminals, browsers, apps, and local execution — sign in to continue</div>
    <div id="app"><div class="loading">Loading sign-in...</div></div>
  </div>
  <script type="module">
    const PK = {json.dumps(self.publishable_key)};
    const DOMAIN = atob(PK.split("_")[2]).slice(0,-1);
    // Load auth UI bundle from the auth domain
    await new Promise((res,rej)=>{{
      const s=document.createElement("script");
      s.src=`https://${{DOMAIN}}/npm/@clerk/ui@1/dist/ui.browser.js`;
      s.async=true; s.crossOrigin="anonymous";
      s.onload=res;
      s.onerror=()=>rej(new Error("Could not load sign-in UI"));
      document.head.appendChild(s);
    }});
    // Dynamically import auth SDK
    const {{Clerk}}=await import("https://cdn.jsdelivr.net/npm/@clerk/clerk-js@latest/dist/clerk.browser.js");
    const auth=new Clerk(PK);
    await auth.load({{ui:{{ClerkUI:window.__internal_ClerkUICtor}}}});
    async function finish(){{
      const token=await auth.session.getToken();
      const res=await fetch({json.dumps(post_path)},{{
        method:"POST",
        headers:{{"Content-Type":"application/json"}},
        body:JSON.stringify({{
          token,
          email:auth.user?.primaryEmailAddress?.emailAddress||"",
          next_path:{json.dumps(next_path)},
        }}),
      }});
      const data=await res.json();
      if(!res.ok||!data.ok){{
        document.getElementById("app").innerHTML=`<div class="err">Sign-in error: ${{data.error||"unknown"}}</div>`;
        return;
      }}
      window.location.href=data.next_path||"/";
    }}
    if(auth.isSignedIn){{
      await finish();
    }}else{{
      document.getElementById("app").innerHTML='<div id="sign-in"></div>';
      auth.mountSignIn(document.getElementById("sign-in"));
      auth.addListener(async(evt)=>{{if(evt.user)await finish();}});
    }}
  </script>
</body>
</html>"""

    def build_cli_signin_url(self, callback_url: str) -> str:
        query = urlencode({"callback": callback_url, "origin": "cli"})
        return f"{_cli_signin_origin()}{CLI_SIGNIN_PATH}?{query}"

    def start_cli_login(self, timeout_seconds: int = 300) -> Tuple[bool, str]:
        if not self.is_configured():
            return False, "Authentication is not configured."
        completed = threading.Event()
        outcome: Dict[str, Any] = {"ok": False, "message": "login did not complete"}
        manager = self

        class Handler(BaseHTTPRequestHandler):
            def _cors_headers(self):
                origin = self.headers.get("Origin", "")
                if origin == _cli_signin_origin():
                    self.send_header("Access-Control-Allow-Origin", origin)
                    self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
                self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")

            def _send_html(self, html: str, status: int = 200):
                raw = html.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                try:
                    self.wfile.write(raw)
                except (ConnectionAbortedError, BrokenPipeError, OSError):
                    pass

            def _send_json(self, payload: Dict[str, Any], status: int = 200, set_cookie: str = ""):
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self._cors_headers()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                if set_cookie:
                    self.send_header("Set-Cookie", set_cookie)
                self.end_headers()
                try:
                    self.wfile.write(raw)
                except (ConnectionAbortedError, BrokenPipeError, OSError):
                    pass

            def log_message(self, format: str, *args):
                return

            def handle_error(self, request, client_address):
                pass  # suppress Windows socket noise

            def do_OPTIONS(self):
                self.send_response(204)
                self._cors_headers()
                self.end_headers()

            def do_GET(self):
                if self.path == "/" or self.path.startswith("/?"):
                    self._send_html(manager.render_signin_html("/callback", "/done"))
                    return
                if self.path.startswith("/done"):
                    self._send_html("""<!doctype html><html><head>
<meta charset="utf-8"/><title>IMOS — Signed In</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;
background:#000;color:#fff;font-family:Inter,sans-serif;}
.box{text-align:center;padding:40px;border:1px solid #222;border-radius:16px;background:#0a0a0a;}
.logo{font-size:22px;font-weight:700;color:#ff6b00;margin-bottom:12px}
p{color:#888;font-size:14px}</style></head>
<body><div class="box"><div class="logo">IMOS</div>
<h2 style="margin-bottom:8px">Signed in successfully</h2>
<p>You can close this tab and return to your terminal.</p>
</div></body></html>""")
                    return
                self._send_html("<html><body>Not found</body></html>", status=404)

            def do_POST(self):
                if self.path != "/callback":
                    self._send_json({"ok": False, "error": "not found"}, status=404)
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                    state = manager.complete_login(
                        str(payload.get("token", "")),
                        str(payload.get("email", "")),
                    )
                    # Send response FIRST, then signal completion
                    self._send_json(
                        {"ok": True, "next_path": "/done"},
                        set_cookie=f"imos_session={state.local_session_id}; Path=/; HttpOnly; SameSite=Lax",
                    )
                    try:
                        self.wfile.flush()
                    except Exception:
                        pass
                    outcome["ok"] = True
                    outcome["message"] = f"Signed in as {state.email or state.user_id}"
                    threading.Timer(0.5, completed.set).start()
                except Exception as exc:
                    outcome["ok"] = False
                    outcome["message"] = str(exc)
                    try:
                        self._send_json({"ok": False, "error": str(exc)}, status=500)
                    except Exception:
                        pass
                    threading.Timer(0.3, completed.set).start()

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = int(server.server_address[1])
        thread = threading.Thread(target=server.serve_forever, name="imos-auth-server", daemon=True)
        thread.start()
        try:
            webbrowser.open(manager.build_cli_signin_url(f"http://127.0.0.1:{port}/callback"))
            completed.wait(timeout_seconds)
            time.sleep(0.8)
        finally:
            server.shutdown()
            server.server_close()
        return bool(outcome.get("ok")), str(outcome.get("message", "login failed"))
