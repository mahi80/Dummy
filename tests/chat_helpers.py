"""Answer the applicant's chat by question, not by position.

Documents are asked for as soon as the loan and PAN are known, and the questions a
document answers (district, acres, a tractor's price, ...) are then filled in from it
and not asked. So tests answer whatever the chat actually asks next.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from agrisim.intake.flow import DONE


def live(client, case_url: str, headers: dict | None = None) -> dict:
    case_id = case_url.rstrip("/").rsplit("/", 1)[-1]
    return client.get(f"/api/apply/{case_id}/live", headers=headers or {}).json()


def answer(
    client,
    case_url: str,
    answers: dict[str, str],
    *,
    headers: dict | None = None,
    documents: Iterable[str] = (),
    faulty: Iterable[str] = (),
    before_done: Callable[[], None] | None = None,
    stop_at: str = "consent",
) -> dict:
    """Answer each question from `answers` (by key) until `stop_at`.

    At the documents step, upload the dummy copy of each kind in `documents` (the
    copy with a mistake for those in `faulty`), then continue.
    """
    case_id = case_url.rstrip("/").rsplit("/", 1)[-1]
    api = f"/api/apply/{case_id}"
    headers = headers or {"X-CSRF-Token": client.get("/api/session").json()["csrf"]}
    faulty = set(faulty)
    page = live(client, case_url, headers)
    for _ in range(60):
        question = page.get("question")
        if question is None or question["key"] == stop_at:
            return page
        key = question["key"]
        if key == "documents":
            for kind in documents:
                query = "?faulty=1" if kind in faulty else ""
                pdf = client.get(f"{api}/dummy/{kind}.pdf{query}", headers=headers).content
                client.post(f"{api}/upload/{kind}", files={"file": (f"{kind}.pdf", pdf)},
                            headers=headers)  # fmt: skip
            if before_done:
                before_done()
            page = client.post(f"{api}/say", data={"text": DONE}, headers=headers).json()
            if page.get("problem"):
                return page  # a document must be settled first; the caller decides
            continue
        assert key in answers, f"the chat asked for {key!r}, which the test did not give"
        page = client.post(f"{api}/say", data={"text": answers[key]}, headers=headers).json()
        assert not page.get("problem"), (key, page.get("problem"))
    raise AssertionError("the chat did not reach the end")
