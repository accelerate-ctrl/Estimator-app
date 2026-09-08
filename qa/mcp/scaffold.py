"""Scaffolding for the live-client QA: what the SDK's OAuth client needs from
its host, and nothing about the protocol itself.

  MemoryStorage      the TokenStorage the SDK persists registration and tokens to
  BrowserLeg         completes the browser half as a signed-in person would —
                     GET /oauth/authorize with a session, POST the consent form,
                     capture the code the redirect carries — and hands the SDK
                     the AuthorizationCodeResult its callback_handler expects
  Report             accumulates named steps with evidence, renders markdown
"""
import base64
import hashlib
import hmac
import json
import re
import time
from urllib.parse import parse_qs, urlparse

import httpx
from mcp.client.auth import TokenStorage
from mcp.shared.auth import AuthorizationCodeResult, OAuthClientInformationFull, OAuthToken

import os

# The server under test, the secret it signs with (needed only to mint the
# session the browser leg presents), and the person it acts as.
BASE = os.environ.get("ESTIMATOR_QA_BASE", "http://127.0.0.1:8765")
SECRET = os.environ.get("ESTIMATOR_SESSION_SECRET", "qa-live-secret-0908")
PERSON = os.environ.get("ESTIMATOR_QA_PERSON", "qa@zennify.com")


def session_cookie(email: str = PERSON, ttl: int = 3600) -> str:
    """A session exactly as app/session.py issues one: base64url(json).hmac."""
    b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
    payload = b64(json.dumps({"email": email, "exp": int(time.time()) + ttl},
                             separators=(",", ":"), sort_keys=True).encode())
    return f"{payload}.{b64(hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).digest())}"


class MemoryStorage(TokenStorage):
    def __init__(self):
        self.tokens: OAuthToken | None = None
        self.client: OAuthClientInformationFull | None = None
        self.token_sets = 0

    async def get_tokens(self): return self.tokens
    async def set_tokens(self, tokens): self.tokens = tokens; self.token_sets += 1
    async def get_client_info(self): return self.client
    async def set_client_info(self, info): self.client = info


class BrowserLeg:
    """The SDK hands us the authorisation URL; we return with the code."""
    def __init__(self, report):
        self.report = report
        self.result: AuthorizationCodeResult | None = None
        self.authorize_url: str | None = None
        self.authorize_url_count = 0

    async def redirect_handler(self, url: str) -> None:
        self.authorize_url = url
        self.authorize_url_count += 1
        q = parse_qs(urlparse(url).query)
        self.report.step("SDK built the authorisation URL",
                         {"path": urlparse(url).path,
                          "response_type": q.get("response_type"), "code_challenge_method": q.get("code_challenge_method"),
                          "has_state": "state" in q, "has_code_challenge": "code_challenge" in q,
                          "resource": q.get("resource"), "redirect_uri": q.get("redirect_uri")})
        async with httpx.AsyncClient(base_url=BASE, cookies={"estimator_session": session_cookie()}) as c:
            page = await c.get(url)
            assert page.status_code == 200, page.text[:300]
            grant = re.search(r'name="grant" value="([^"]+)"', page.text).group(1)
            done = await c.post("/oauth/consent", data={"grant": grant, "decision": "allow"}, follow_redirects=False)
            assert done.status_code == 302, done.text[:300]
            back = parse_qs(urlparse(done.headers["location"]).query)
        self.result = AuthorizationCodeResult(code=back["code"][0], state=back.get("state", [None])[0])
        self.report.step("Consent granted as a signed-in person; code captured from the redirect",
                         {"redirected_to": urlparse(done.headers["location"]).netloc + urlparse(done.headers["location"]).path,
                          "state_returned": self.result.state is not None})

    async def callback_handler(self) -> AuthorizationCodeResult:
        assert self.result is not None, "redirect_handler must run first"
        return self.result


class Report:
    def __init__(self):
        self.steps: list[tuple[str, dict]] = []

    def step(self, name: str, evidence: dict | None = None):
        self.steps.append((name, evidence or {}))
        print(f"  ok  {name}")
        for k, v in (evidence or {}).items():
            print(f"        {k}: {v}")

    def markdown(self) -> str:
        out = []
        for i, (name, ev) in enumerate(self.steps, 1):
            out.append(f"{i}. **{name}**")
            for k, v in ev.items():
                out.append(f"   - `{k}`: {json.dumps(v, default=str) if not isinstance(v, str) else v}")
        return "\n".join(out)
