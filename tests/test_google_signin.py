"""Google sign-in, exercised against a stand-in OpenID Connect provider.

The stand-in runs on this machine and behaves like Google's endpoints: discovery
document, authorisation redirect, token exchange and signing keys. The console's
own code path is the real one. What this cannot show is that Google itself
accepts a given client ID and redirect address.
"""

from __future__ import annotations

import re
import secrets
import socket
import threading
import time
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import uvicorn
from joserfc import jwt
from joserfc.jwk import RSAKey
from starlette.applications import Starlette
from starlette.responses import JSONResponse, RedirectResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from agrisim.web import create_web_app

CLIENT_ID, CLIENT_SECRET = "test-client.apps.example", "test-secret"


class StandInGoogle:
    def __init__(self) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.issuer = f"http://127.0.0.1:{self.port}"
        self.key = RSAKey.generate_key(2048, parameters={"kid": "stand-in-key"})
        self.person = {
            "sub": "108000000000000000001",
            "email": "priya.nair@example.com",
            "email_verified": True,
            "name": "Priya Nair",
        }
        self.codes: dict[str, dict] = {}
        self.app = Starlette(
            routes=[
                Route("/.well-known/openid-configuration", self.discovery),
                Route("/authorize", self.authorize),
                Route("/token", self.token, methods=["POST"]),
                Route("/jwks", self.jwks),
            ]
        )

    async def discovery(self, request):
        return JSONResponse(
            {
                "issuer": self.issuer,
                "authorization_endpoint": f"{self.issuer}/authorize",
                "token_endpoint": f"{self.issuer}/token",
                "jwks_uri": f"{self.issuer}/jwks",
                "response_types_supported": ["code"],
                "subject_types_supported": ["public"],
                "id_token_signing_alg_values_supported": ["RS256"],
            }
        )

    async def authorize(self, request):
        query = request.query_params
        assert query["client_id"] == CLIENT_ID and query["response_type"] == "code"
        assert set(query["scope"].split()) == {"openid", "email", "profile"}
        code = secrets.token_urlsafe(12)
        self.codes[code] = {"nonce": query["nonce"], "redirect_uri": query["redirect_uri"]}
        return RedirectResponse(f"{query['redirect_uri']}?code={code}&state={query['state']}")

    async def token(self, request):
        form = await request.form()
        grant = self.codes.pop(str(form["code"]), None)
        if grant is None or form["redirect_uri"] != grant["redirect_uri"]:
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        now = int(time.time())
        claims = self.person | {
            "iss": self.issuer, "aud": CLIENT_ID, "iat": now, "exp": now + 600,
            "nonce": grant["nonce"],
        }  # fmt: skip
        id_token = jwt.encode({"alg": "RS256", "kid": "stand-in-key"}, claims, self.key)
        return JSONResponse(
            {"access_token": "stand-in", "token_type": "Bearer", "expires_in": 600,
             "id_token": id_token}
        )  # fmt: skip

    async def jwks(self, request):
        return JSONResponse({"keys": [self.key.as_dict(private=False)]})


@pytest.fixture(scope="module")
def google():
    provider = StandInGoogle()
    config = uvicorn.Config(provider.app, host="127.0.0.1", port=provider.port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    assert server.started, "the stand-in provider did not start"
    yield provider
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def google_settings(settings, google):
    google.person = google.person | {"email": "priya.nair@example.com", "email_verified": True}
    return replace(
        settings,
        auth="google",
        google_client_id=CLIENT_ID,
        google_client_secret=CLIENT_SECRET,
        oidc_metadata_url=f"{google.issuer}/.well-known/openid-configuration",
        public_url="http://testserver",
    )


def google_round_trip(client: TestClient, role: str = "underwriter"):
    """Leave for the provider, come back with a code, and return the callback response."""
    leaving = client.get(f"/auth/google?role={role}")
    assert leaving.status_code == 302
    at_provider = httpx.get(leaving.headers["location"], follow_redirects=False)
    back = urlsplit(at_provider.headers["location"])
    assert (back.netloc, back.path) == ("testserver", "/auth/callback")
    return client.get(f"{back.path}?{back.query}")


def _refused(client, response, reason: str) -> bool:
    """Turned back to the sign-in page, which shows the reason; nobody is signed in."""
    where = response.headers.get("location", "")
    assert response.status_code == 303 and where.startswith("/login?"), (response.status_code,
                                                                          where)  # fmt: skip
    return reason in client.get(where).text


def test_the_sign_in_page_offers_google_and_no_demo_sign_in(google_settings):
    with TestClient(create_web_app(google_settings), follow_redirects=False) as client:
        page = client.get("/login").text
        assert "Continue with Google" in page and "Any Google account" in page
        assert 'href="/auth/google?role=applicant"' in page
        assert 'href="/auth/google?role=underwriter"' in page
        assert "Demo sign-in" not in page
        token = re.search(r'X-CSRF-Token": "([^"]+)"', page).group(1)
        refused = client.post("/auth/demo", data={"name": "Mallory", "csrf_token": token})
        assert refused.status_code == 403
        assert client.get("/").status_code == 303


def test_the_request_to_google_asks_for_identity_only(google_settings, google):
    with TestClient(create_web_app(google_settings), follow_redirects=False) as client:
        location = urlsplit(client.get("/auth/google").headers["location"])
        query = parse_qs(location.query)
        assert f"{location.scheme}://{location.netloc}" == google.issuer
        assert query["redirect_uri"] == ["http://testserver/auth/callback"]
        assert query["scope"] == ["openid email profile"]
        assert query["state"] and query["nonce"], "state and nonce guard the round trip"


def test_any_google_account_with_a_verified_email_can_sign_in_and_decide(google_settings):
    with TestClient(create_web_app(google_settings), follow_redirects=False) as client:
        client.get("/login?next=/queue")
        arrived = google_round_trip(client)
        assert (arrived.status_code, arrived.headers["location"]) == (303, "/queue")
        desk = client.get("/").text
        assert "Priya Nair" in desk and "demo sign-in" not in desk

        csrf = re.search(r'X-CSRF-Token": "([^"]+)"', desk).group(1)
        case_url = client.post(
            "/cases", data={"persona": "amber-thin-file", "csrf_token": csrf}
        ).headers["location"]
        for _ in range(200):
            if 'hx-trigger="every 1s"' not in client.get(case_url + "/live").text:
                break
            time.sleep(0.05)
        client.post(
            case_url + "/review", data={"action": "approve"}, headers={"X-CSRF-Token": csrf}
        )
        for _ in range(200):
            live = client.get(case_url + "/live").text
            if 'hx-trigger="every 1s"' not in live:
                break
            time.sleep(0.05)
        assert "Approved by priya.nair@example.com" in live


def test_an_unverified_email_is_turned_away(google_settings, google):
    google.person = google.person | {"email_verified": False}
    with TestClient(create_web_app(google_settings), follow_redirects=False) as client:
        response = google_round_trip(client)
        assert _refused(client, response, "no verified email")
        assert client.get("/").status_code == 303


def test_sign_in_can_be_narrowed_to_named_domains(google_settings):
    narrowed = replace(google_settings, allowed_domains=("bank.example",))
    with TestClient(create_web_app(narrowed), follow_redirects=False) as client:
        assert "from bank.example" in client.get("/login").text
        response = google_round_trip(client)
        assert _refused(client, response, "Accounts from example.com cannot sign in here")


def test_a_forged_callback_is_rejected(google_settings):
    with TestClient(create_web_app(google_settings), follow_redirects=False) as client:
        client.get("/auth/google")
        forged = client.get("/auth/callback?code=stolen&state=not-the-state-we-sent")
        assert _refused(client, forged, "did not complete")
        assert client.get("/").status_code == 303


def test_google_mode_without_a_client_says_so_and_offers_no_way_in(settings):
    unconfigured = replace(settings, auth="google")
    with TestClient(create_web_app(unconfigured), follow_redirects=False) as client:
        page = client.get("/login").text
        assert "Google sign-in is not set up yet" in page and "GOOGLE_CLIENT_ID" in page
        assert _refused(client, client.get("/auth/google"), "not set up on this server")


def test_a_google_applicant_lands_on_their_applications_and_cannot_open_the_desk(google_settings):
    with TestClient(create_web_app(google_settings), follow_redirects=False) as client:
        arrived = google_round_trip(client, role="applicant")
        assert (arrived.status_code, arrived.headers["location"]) == (303, "/apply")
        assert "My applications" in client.get("/apply").text
        for page in ("/", "/queue", "/rules", "/systems"):
            assert client.get(page).headers["location"] == "/apply", page


def test_an_underwriter_list_keeps_other_google_accounts_off_the_desk(google_settings):
    listed = replace(google_settings, underwriters=("someone.else@example.com",))
    with TestClient(create_web_app(listed), follow_redirects=False) as client:
        refused = google_round_trip(client, role="underwriter")
        assert _refused(client, refused, "underwriter list")
