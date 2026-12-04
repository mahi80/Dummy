"""The console: sign-in, starting applications, the underwriter's decision and the audit trail."""

from __future__ import annotations

import json
import re
import time
from dataclasses import replace

import pytest
from starlette.testclient import TestClient

from agrisim.web import create_web_app
from agrisim.web import view as web_view


def csrf_of(html: str) -> str:
    found = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert found, "the page carries no CSRF token"
    return found.group(1)


def sign_in(client: TestClient, name: str = "Asha Rao") -> str:
    """Use the demo sign-in. Returns the session's CSRF token."""
    token = csrf_of(client.get("/login").text)
    response = client.post("/auth/demo", data={"name": name, "csrf_token": token})
    assert response.status_code == 303
    return csrf_of(client.get("/").text)


def wait_until_resting(client: TestClient, case_url: str, timeout: float = 15.0) -> str:
    """Poll the live fragment, as the page does, until it stops asking to be polled."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        html = client.get(case_url + "/live").text
        if 'hx-trigger="every 1s"' not in html:
            return html
        time.sleep(0.05)
    raise AssertionError("the case never came to rest")


def start(client: TestClient, csrf: str, persona: str) -> str:
    response = client.post("/cases", data={"persona": persona, "csrf_token": csrf})
    assert response.status_code == 303
    return response.headers["location"]


@pytest.fixture
def client(settings):
    with TestClient(create_web_app(settings), follow_redirects=False) as test_client:
        yield test_client


def test_the_health_check_needs_no_sign_in(client):
    assert client.get("/healthz").json() == {"status": "ok"}


def test_the_privacy_page_is_public_and_says_what_is_kept(settings):
    with TestClient(create_web_app(settings), follow_redirects=False) as client:
        page = client.get("/privacy")
        assert page.status_code == 200 and "What is kept about you" in page.text
        assert "demo sign-in" in page.text and "mailto:" not in page.text
        assert 'href="/privacy"' in client.get("/login").text
    named = replace(settings, auth="google", contact_email="desk@example.com")
    with TestClient(create_web_app(named), follow_redirects=False) as client:
        page = client.get("/privacy").text
        assert "receives your name and email address from Google" in page
        assert 'href="mailto:desk@example.com"' in page


@pytest.mark.parametrize(
    "path", ["/", "/queue", "/rules", "/policy", "/systems", "/partials/board"]
)
def test_every_page_sends_a_signed_out_visitor_to_sign_in(client, path):
    response = client.get(path)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/login")


def test_a_signed_out_htmx_request_is_told_to_load_the_sign_in_page(client):
    response = client.get("/partials/board", headers={"HX-Request": "true"})
    assert response.headers["hx-redirect"] == "/login"


def test_sign_in_returns_to_the_page_first_asked_for_and_only_on_this_site(client):
    assert client.get("/login?next=/rules").status_code == 200
    token = csrf_of(client.get("/login").text)
    response = client.post("/auth/demo", data={"name": "Asha Rao", "csrf_token": token})
    assert response.headers["location"] == "/rules"
    client.post("/logout", data={"csrf_token": csrf_of(client.get("/").text)})
    client.get("/login?next=//evil.example/steal")
    token = csrf_of(client.get("/login").text)
    response = client.post("/auth/demo", data={"name": "Asha Rao", "csrf_token": token})
    assert response.headers["location"] == "/"


def test_state_changing_requests_need_the_csrf_token(client):
    csrf = sign_in(client)
    assert client.post("/cases", data={"persona": "green"}).status_code == 403
    assert (
        client.post("/cases", data={"persona": "green", "csrf_token": "wrong"}).status_code == 403
    )
    assert client.post("/cases/batch").status_code == 403
    assert client.post("/logout").status_code == 403
    assert client.post("/cases", data={"persona": "green", "csrf_token": csrf}).status_code == 303


def test_pages_carry_security_headers_and_are_not_cached(client):
    sign_in(client)
    response = client.get("/")
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"
    assert "<script>" not in response.text and "style=" not in response.text


def test_a_clean_application_goes_straight_through_on_the_page(client):
    csrf = sign_in(client)
    case_url = start(client, csrf, "green")
    html = wait_until_resting(client, case_url)
    assert "Paid out, straight through" in html and "₹1,00,000" in html
    assert "Chain verified" in html and "Your decision" not in html
    assert "The rules, with no person involved" in html
    board = client.get("/partials/board").text
    assert "1 of 1 decided application went straight through." in board


def test_an_underwriter_sees_the_file_and_approves_it(client):
    csrf = sign_in(client, "Asha Rao")
    case_url = start(client, csrf, "amber-land-name")
    html = wait_until_resting(client, case_url)
    for expected in ("Your decision", "Credit memo", "Land is recorded in a different name",
                     "CP-4.2", "Kailash Verma", "Audit trail", "Hide tool calls"):  # fmt: skip
        assert expected in html, expected
    assert "Dinesh Verma" in client.get("/queue").text

    headers = {"X-CSRF-Token": csrf}
    refused = client.post(
        case_url + "/review", data={"action": "reject", "note": ""}, headers=headers
    )
    assert "Say why you are rejecting" in refused.text and "Your decision" in refused.text
    too_much = client.post(
        case_url + "/review", data={"action": "approve", "amount": "9000000"}, headers=headers
    )
    assert "cannot exceed" in too_much.text

    approved = client.post(
        case_url + "/review",
        data={"action": "approve", "amount": "120000", "note": "Mutation entry seen"},
        headers=headers,
    )
    assert approved.status_code == 200
    html = wait_until_resting(client, case_url)
    assert "Paid out after review" in html and "Approved by asha.rao@demo.local" in html
    assert "Dinesh Verma" not in client.get("/queue").text

    export = json.loads(client.get(case_url + "/audit.json").text)
    assert export["verification"]["ok"] is True
    review = next(r for r in export["records"] if r["kind"] == "review.submitted")
    assert review["actor"] == "asha.rao@demo.local"
    assert review["detail"]["note"] == "Mutation entry seen"


def test_a_rejection_is_recorded_with_its_reason(client):
    csrf = sign_in(client)
    case_url = start(client, csrf, "amber-kyc-due")
    wait_until_resting(client, case_url)
    client.post(
        case_url + "/review",
        data={"action": "reject", "note": "KYC papers are out of date"},
        headers={"X-CSRF-Token": csrf},
    )
    html = wait_until_resting(client, case_url)
    assert "Declined" in html and "KYC papers are out of date" in html


def test_only_named_underwriters_can_decide_when_a_list_is_set(settings):
    restricted = replace(settings, underwriters=("head.credit@demo.local",))
    with TestClient(create_web_app(restricted), follow_redirects=False) as client:
        csrf = sign_in(client, "Asha Rao")
        case_url = start(client, csrf, "amber-thin-file")
        html = wait_until_resting(client, case_url)
        assert "signed in as a viewer" in html and 'name="action"' not in html
        attempt = client.post(
            case_url + "/review", data={"action": "approve"}, headers={"X-CSRF-Token": csrf}
        )
        assert "Only underwriters can decide" in attempt.text
        assert "Needs you" in wait_until_resting(client, case_url)

        client.post("/logout", data={"csrf_token": csrf})
        csrf = sign_in(client, "Head Credit")
        client.post(
            case_url + "/review", data={"action": "approve"}, headers={"X-CSRF-Token": csrf}
        )
        assert "Paid out after review" in wait_until_resting(client, case_url)


def test_a_typed_application_is_validated_and_then_runs(client):
    csrf = sign_in(client)
    typed = {
        "customer_id": "CUST-0001",
        "crop": "wheat",
        "acres": "4",
        "requested_amount": "50000",
        "consent": "1",
        "accepts_offer": "1",
        "csrf_token": csrf,
    }
    bad = client.post("/cases", data=typed | {"acres": "0"})
    assert bad.status_code == 422 and "Acres must be between" in bad.text
    good = client.post("/cases", data=typed)
    assert "Paid out, straight through" in wait_until_resting(client, good.headers["location"])
    without_consent = {key: value for key, value in typed.items() if key != "consent"}
    no_consent = client.post("/cases", data=without_consent)
    assert "Stopped: consent missing" in wait_until_resting(client, no_consent.headers["location"])


def test_the_form_suggests_an_ask_for_the_chosen_customer(client):
    sign_in(client)
    html = client.get("/partials/application?customer_id=CUST-0002").text
    assert 'value="350000"' in html and 'value="onion" selected' in html
    assert 'value=""' in client.get("/partials/application?customer_id=nonsense").text


def test_all_nine_can_be_sent_at_once(client):
    csrf = sign_in(client)
    assert client.post("/cases/batch", data={"csrf_token": csrf}).status_code == 303
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        board = client.get("/partials/board").text
        counts = [int(n) for n in re.findall(r'count">(\d+)<', board)]
        if counts[0] == 0 and sum(counts) == 9:
            break
        time.sleep(0.1)
    assert counts == [0, 5, 2, 2], "in flight, needs you, paid out, stopped"
    assert "2 of 9 decided applications went straight through. 5 are waiting" in board


def test_documents_download_as_pdf_and_unknown_ones_are_not_found(client):
    csrf = sign_in(client)
    case_url = start(client, csrf, "green")
    html = wait_until_resting(client, case_url)
    links = re.findall(r'href="(/documents/[^"]+)"', html)
    assert len(links) == 2
    for link in links:
        response = client.get(link)
        assert response.headers["content-type"] == "application/pdf"
        assert response.content.startswith(b"%PDF")
    assert client.get("/documents/policy-crop-loan").status_code == 200
    assert client.get("/documents/nope").status_code == 404
    assert client.get("/documents/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/cases/CASE-00000000").status_code == 404
    assert client.get("/cases/not-a-case").status_code == 404


def test_rules_policy_and_systems_pages_show_what_is_configured(client):
    sign_in(client)
    rules = client.get("/rules").text
    assert "crop-loan:1" in rules and "ABOVE_COLLATERAL_FREE_CAP" in rules
    assert "No MongoDB is configured" in rules
    policy = client.get("/policy?q=when does a loan need security").text
    assert "CP-5.2" in policy and "in-memory index" in policy
    assert "CP-2.3" in client.get("/policy/search?q=periodic KYC update overdue").text
    systems = client.get("/systems").text
    for expected in ("disburse_loan", "cbs.disbursal.create.v1", "Demo sign-in", "One process"):
        assert expected in systems, expected


def test_a_fault_set_on_the_systems_page_sends_the_next_case_to_a_person(client):
    csrf = sign_in(client)
    headers = {"X-CSRF-Token": csrf}
    panel = client.post(
        "/systems/faults",
        data={
            "service": "bureau.report.get.v1",
            "latency_ms": "0",
            "fail_pct": "100",
            "fail_next": "0",
        },
        headers=headers,
    ).text
    assert "bureau.report.get.v1" in panel and "100%" in panel
    html = wait_until_resting(client, start(client, csrf, "green"))
    assert "Needs you" in html and "A data source was unavailable" in html
    assert "did not answer" in html

    cleared = client.post("/systems/faults", data={"clear": "1"}, headers=headers).text
    assert "Nothing is broken at the moment" in cleared
    bad = client.post("/systems/faults", data={"latency_ms": "99999"}, headers=headers).text
    assert "Use a delay of 0 to 5000 ms" in bad


def test_a_case_left_running_by_a_crash_is_offered_for_retry(settings):
    app = create_web_app(settings)
    with TestClient(app, follow_redirects=False) as client:
        csrf = sign_in(client)
        store = app.state.platform.store
        runner = app.state.platform.runner

        async def strand() -> str:
            applications = await app.state.platform.sim.persona_applications()
            case_id = await runner.open_case(applications["green"])  # opened, never run
            from agrisim.web.app import _recover_interrupted

            await _recover_interrupted(app.state.platform)  # what start-up does
            return case_id

        case_id = client.portal.call(strand)
        assert client.portal.call(store.get_case, case_id)["status"] == "failed"
        html = client.get(f"/cases/{case_id}").text
        assert "Pick up where it stopped" in html
        client.post(f"/cases/{case_id}/retry", headers={"X-CSRF-Token": csrf})
        assert "Paid out, straight through" in wait_until_resting(client, f"/cases/{case_id}")


# --- the pure view helpers -----------------------------------------------------------


def case(status: str, lane: str | None = None) -> dict:
    return {"status": status, "lane": lane, "case_id": "CASE-1"}


def states(stations: list[dict]) -> dict[str, str]:
    return {station["key"]: station["state"] for station in stations}


def test_stations_from_status_alone():
    paid = states(web_view.quick_stations(case("disbursed", "green")))
    assert paid["review"] == "unused" and set(paid.values()) == {"done", "unused"}
    waiting = states(web_view.quick_stations(case("needs_review", "amber")))
    assert (waiting["decision"], waiting["review"], waiting["offer"]) == (
        "done",
        "waiting",
        "ahead",
    )
    declined = states(web_view.quick_stations(case("declined", "decline")))
    assert (declined["data"], declined["decision"], declined["offer"]) == (
        "done",
        "stopped",
        "ahead",
    )
    rejected = states(web_view.quick_stations(case("declined", "amber")))
    assert rejected["review"] == "stopped" and rejected["paid"] == "ahead"


def test_stations_follow_the_audit_trail_while_a_case_moves():
    def record(kind: str, **detail) -> dict:
        return {"kind": kind, "detail": detail}

    trail = [record("case.opened"), record("consent.granted")]
    moving = states(web_view.stations(case("running"), trail))
    assert (moving["consent"], moving["kyc"], moving["data"]) == ("done", "current", "ahead")

    trail += [record("journey.step", step="kyc"), record("journey.step", step="data")]
    stations = web_view.stations(case("running"), trail)
    assert states(stations)["data"] == "current"
    assert next(s for s in stations if s["key"] == "data")["note"] == "1 of 3 sources read"


def test_times_are_shown_in_indian_standard_time():
    assert web_view.when("2026-12-04T11:31:46.000+00:00") == "4 Dec 2026, 17:01"
    assert web_view.clock("2026-12-04T11:31:46.000+00:00") == "17:01:46"
    assert web_view.day("2027-06-30") == "30 Jun 2027"


def test_the_headline_counts_only_decided_cases():
    cases = [case("disbursed", "green"), case("needs_review", "amber"), case("running")]
    assert web_view.headline(cases) == (
        "1 of 2 decided applications went straight through. 1 is waiting for an underwriter."
    )
    assert web_view.headline([case("running")]) == "No application has been decided yet."
