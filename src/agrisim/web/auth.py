"""Sign-in for the two sides of the app: applicants and underwriters.

Everyone signs in as one of two roles. An applicant sees only the chat and their
own applications. An underwriter sees the desk, every case, the rules and the
systems, and may approve or reject (if `AGRISIM_UNDERWRITERS` is set, only the
emails on it may sign in as underwriters).

Two ways in:

- Google (OpenID Connect). Any Google account with a verified email may sign in,
  unless `AGRISIM_ALLOWED_DOMAINS` narrows it. The signed-in email is the identity
  written to the audit log when that person approves or rejects a case.
- Demo sign-in, used when no Google client is configured, so a local run works
  with no setup. It asks for a name and trusts it: never expose it to the internet.

The session lives in a signed cookie. Every state-changing request must carry the
session's CSRF token, in a header (HTMX) or a form field.
"""

from __future__ import annotations

import re
import secrets
from typing import Any
from urllib.parse import quote

from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from agrisim.config import Settings

SESSION_USER = "user"
SESSION_CSRF = "csrf"
SESSION_NEXT = "next"
SESSION_ROLE = "role_wanted"
APPLICANT, UNDERWRITER = "applicant", "underwriter"
ROLES = (APPLICANT, UNDERWRITER)


class NotSignedIn(Exception):
    """The request needs a signed-in user."""


class WrongRole(Exception):
    """The page belongs to the other side of the app."""


class BadRequestToken(Exception):
    """A state-changing request arrived without the session's CSRF token."""


def current_user(request: Request) -> dict | None:
    return request.session.get(SESSION_USER)


def require_user(request: Request) -> dict:
    user = current_user(request)
    if user is None:
        raise NotSignedIn
    return user


def role_of(user: dict) -> str:
    return user.get("role") or UNDERWRITER


def require_underwriter(request: Request) -> dict:
    user = require_user(request)
    if role_of(user) != UNDERWRITER:
        raise WrongRole
    return user


def require_applicant(request: Request) -> dict:
    user = require_user(request)
    if role_of(user) != APPLICANT:
        raise WrongRole
    return user


def csrf_token(request: Request) -> str:
    token = request.session.get(SESSION_CSRF)
    if not token:
        token = request.session[SESSION_CSRF] = secrets.token_urlsafe(32)
    return token


async def check_csrf(request: Request) -> None:
    expected = request.session.get(SESSION_CSRF)
    sent = request.headers.get("X-CSRF-Token")
    if sent is None:
        sent = (await request.form()).get("csrf_token")
    if not expected or not isinstance(sent, str) or not secrets.compare_digest(sent, expected):
        raise BadRequestToken


def can_review(settings: Settings, user: dict) -> bool:
    """Whether this person may approve or reject cases."""
    if role_of(user) != UNDERWRITER:
        return False
    return not settings.underwriters or user["id"].lower() in settings.underwriters


def safe_next(target: str | None) -> str:
    """Only ever redirect to a path on this site."""
    if target and target.startswith("/") and not target.startswith(("//", "/\\")):
        return target
    return "/"


def _sign_in(request: Request, user: dict[str, Any]) -> str:
    """Start a fresh session for `user`. Returns where to send them."""
    target = safe_next(request.session.get(SESSION_NEXT))
    if target == "/" and user.get("role") == APPLICANT:
        target = "/apply"
    request.session.clear()
    request.session[SESSION_USER] = user
    request.session[SESSION_CSRF] = secrets.token_urlsafe(32)
    return target


def google_ready(settings: Settings) -> bool:
    return bool(
        settings.auth_mode == "google"
        and settings.google_client_id
        and settings.google_client_secret
    )


def build_router(settings: Settings, templates: Jinja2Templates) -> APIRouter:
    router = APIRouter()
    mode = settings.auth_mode
    google = None
    if mode == "google" and settings.google_client_id and settings.google_client_secret:
        oauth = OAuth()
        google = oauth.register(
            name="google",
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret,
            server_metadata_url=settings.oidc_metadata_url,
            client_kwargs={"scope": "openid email profile"},
        )

    def login_page(request: Request, error: str | None = None, status: int = 200) -> Response:
        if request.url.path.startswith("/api/"):
            return JSONResponse({"error": error or "sign_in"}, status_code=status)
        wanted = request.session.get(SESSION_ROLE)
        return templates.TemplateResponse(
            request,
            "login.html",
            {
                "mode": mode,
                "google_ready": google is not None,
                "error": error,
                "csrf": csrf_token(request),
                "domains": settings.allowed_domains,
                "wanted": wanted if wanted in ROLES else None,
                "staff_listed": bool(settings.underwriters),
            },
            status_code=status,
        )

    def bounce(request: Request, error: str) -> Response:
        """Back to the sign-in page with the reason, which both front ends show.

        The Google steps are reached through the app's own origin, so the app's sign-in
        page (not the console's plain one) says what went wrong.
        """
        role = request.session.get(SESSION_ROLE) or APPLICANT
        return RedirectResponse(f"/login?role={role}&error={quote(error)}", status_code=303)

    def callback_url(request: Request) -> str:
        # Behind a hosting proxy the app sees plain HTTP, so prefer the declared public URL.
        if settings.public_url:
            return settings.public_url.rstrip("/") + "/auth/callback"
        return str(request.url_for("auth_callback"))

    @router.get("/login")
    async def login(request: Request, next: str | None = None, role: str | None = None,
                    error: str | None = None):  # fmt: skip
        if current_user(request):
            return RedirectResponse(safe_next(next), status_code=303)
        if next:
            request.session[SESSION_NEXT] = safe_next(next)
            if next.startswith("/apply"):
                request.session[SESSION_ROLE] = APPLICANT
        if role in ROLES:
            request.session[SESSION_ROLE] = role
        return login_page(request, error[:300] if error else None)

    @router.get("/privacy")
    async def privacy(request: Request):
        """Public: what the console keeps about the people who sign in."""
        return templates.TemplateResponse(
            request,
            "privacy.html",
            {
                "contact": settings.contact_email,
                "google": mode == "google",
                "user": current_user(request),
                "csrf": csrf_token(request) if current_user(request) else None,
            },
        )

    @router.get("/auth/google")
    async def auth_google(request: Request, role: str = APPLICANT):
        request.session[SESSION_ROLE] = role if role in ROLES else APPLICANT
        if google is None:
            return bounce(request, "Google sign-in is not set up on this server.")
        try:
            return await google.authorize_redirect(
                request, callback_url(request), prompt="select_account"
            )
        except Exception:
            return bounce(request, "Google could not be reached. Try again in a moment.")

    @router.get("/auth/callback", name="auth_callback")
    async def auth_callback(request: Request):
        if google is None:
            return bounce(request, "Google sign-in is not set up on this server.")
        try:
            token = await google.authorize_access_token(request)
        except OAuthError as exc:
            return bounce(request, f"Google sign-in did not complete: {exc.error}.")
        except Exception:
            return bounce(request, "Google could not be reached. Try again in a moment.")
        info = token.get("userinfo") or {}
        email = str(info.get("email") or "").lower()
        if not email or info.get("email_verified") is not True:
            return bounce(request, "That Google account has no verified email address.")
        domain = email.rsplit("@", 1)[-1]
        if settings.allowed_domains and domain not in settings.allowed_domains:
            return bounce(request, f"Accounts from {domain} cannot sign in here.")
        role = request.session.get(SESSION_ROLE) or APPLICANT
        if role == UNDERWRITER and settings.underwriters and email not in settings.underwriters:
            return bounce(request, f"{email} is not on this bank's underwriter list. Sign in as an "
                          "applicant, or ask an administrator to add you.")  # fmt: skip
        target = _sign_in(
            request,
            {
                "id": email,
                "email": email,
                "name": str(info.get("name") or email),
                "provider": "google",
                "role": role,
            },
        )
        return RedirectResponse(target, status_code=303)

    @router.post("/auth/demo")
    async def auth_demo(request: Request):
        if mode != "demo":
            return login_page(request, "Demo sign-in is switched off on this server.", 403)
        await check_csrf(request)
        form = await request.form()
        name = re.sub(r"\s+", " ", str(form.get("name") or "")).strip()[:60]
        if not re.fullmatch(r"[\w .'-]{2,60}", name):
            return login_page(request, "Enter a name of 2 to 60 letters.", 422)
        role = str(form.get("role") or UNDERWRITER)
        role = role if role in ROLES else UNDERWRITER
        slug = re.sub(r"[^a-z0-9]+", ".", name.lower()).strip(".")
        # The same name on the two sides is two different people in the audit trail.
        ident = f"{slug}@demo.local" if role == UNDERWRITER else f"{slug}@applicant.demo.local"
        target = _sign_in(
            request,
            {"id": ident, "email": None, "name": name, "provider": "demo", "role": role},
        )
        return RedirectResponse(target, status_code=303)

    @router.post("/logout")
    async def logout(request: Request):
        await check_csrf(request)
        request.session.clear()
        return RedirectResponse("/login", status_code=303)

    # The same two actions for the Next.js front end, which answers in JSON.
    router.add_api_route("/api/auth/demo", auth_demo, methods=["POST"])
    router.add_api_route("/api/logout", logout, methods=["POST"])
    return router


def login_redirect(request: Request) -> Response:
    """Send a signed-out visitor to the sign-in page, in the way their request can follow."""
    target = request.url.path
    if request.url.query:
        target += "?" + request.url.query
    if request.method != "GET" or request.headers.get("HX-Request"):
        target = "/"
    url = "/login" + (f"?next={quote(target, safe='/')}" if target != "/" else "")
    if request.headers.get("HX-Request"):
        # HTMX follows this header with a full page load; a 303 would be swapped in place.
        return Response(status_code=200, headers={"HX-Redirect": url})
    return RedirectResponse(url, status_code=303)
