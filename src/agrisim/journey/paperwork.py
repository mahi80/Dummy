"""The PDFs a case produces, and the documents an applicant can be asked for.

Every generated PDF can be rebuilt from the case's saved state, so a file that
has gone missing from disk is recreated rather than lost. A file the applicant
sent cannot be rebuilt: only they have the original.
"""

from __future__ import annotations

from typing import Any

from agrisim.documents.ingest import pdf_pages
from agrisim.documents.pdf import kfs_pdf, memo_pdf, sanction_letter_pdf
from agrisim.stores.base import Store
from agrisim.stores.files import FileStore

STRAIGHT_THROUGH = "system (straight-through)"
UPLOAD = "applicant_upload"

# kind -> (title, file name)
GENERATED = {
    "credit_memo": ("Credit memo", "credit-memo.pdf"),
    "kfs": ("Key Fact Statement", "key-fact-statement.pdf"),
    "sanction_letter": ("Sanction letter", "sanction-letter.pdf"),
}

# What an applicant may send, by the first bytes of the file.
UPLOAD_TYPES = {
    b"%PDF-": ("pdf", "application/pdf"),
    b"\x89PNG\r\n\x1a\n": ("png", "image/png"),
    b"\xff\xd8\xff": ("jpg", "image/jpeg"),
}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


class CannotRebuild(Exception):
    """The case does not hold what this document is made from."""


def build(kind: str, case_id: str, state: dict[str, Any]) -> bytes:
    """Make one of the generated PDFs from a case's state."""
    try:
        if kind == "credit_memo":
            return memo_pdf(case_id, state["memo"])
        customer = state["facts"]["customer"]
        offer = state.get("offer") or state["decision"]["offer"]
        if kind == "kfs":
            return kfs_pdf(case_id, customer, offer)
        if kind == "sanction_letter":
            approver = (state.get("review") or {}).get("officer") or STRAIGHT_THROUGH
            return sanction_letter_pdf(case_id, customer, state["loan"], offer, approver)
    except (KeyError, TypeError) as exc:
        raise CannotRebuild(f"the case has no {exc} to build the {kind} from") from exc
    raise CannotRebuild(f"{kind} is not a document the system produces")


async def store_pdf(
    store: Store, files: FileStore, case_id: str, kind: str, data: bytes, *, actor: str = "journey"
) -> dict:
    """Write a generated PDF to disk and record its path and checksum."""
    title, filename = GENERATED[kind]
    saved = files.save(f"cases/{case_id}/{filename}", data)
    doc = await store.add_document(
        {
            "doc_id": f"{case_id}-{kind}",
            "case_id": case_id,
            "kind": kind,
            "title": title,
            "pages": len(pdf_pages(data)),
            **saved,
        }
    )
    await store.audit(
        case_id,
        "document.stored",
        f"{title} stored as a PDF",
        actor=actor,
        detail={"doc_id": doc["doc_id"], "path": doc["path"], "sha256": doc["sha256"]},
    )
    return doc


async def restore(store: Store, files: FileStore, doc: dict, state: dict, *, actor: str) -> dict:
    """Recreate a generated PDF whose file is gone. Returns the new record."""
    kind, case_id = doc["kind"], doc["case_id"]
    if kind not in GENERATED:
        raise CannotRebuild("only the applicant has the original of a file they sent")
    data = build(kind, case_id, state)
    saved = files.save(doc["path"], data)
    renewed = await store.add_document(doc | saved | {"pages": len(pdf_pages(data))})
    await store.audit(
        case_id,
        "document.restored",
        f"{doc['title']} recreated from the case, because its file was missing",
        actor=actor,
        detail={
            "doc_id": doc["doc_id"],
            "previous_sha256": doc["sha256"],
            "sha256": renewed["sha256"],
        },
    )
    return renewed


def _page_count(data: bytes, extension: str) -> int:
    """Pages in an applicant's file. A PDF that cannot be read still counts as one."""
    if extension != "pdf":
        return 1
    try:
        return max(len(pdf_pages(data)), 1)
    except Exception:  # damaged or unusual PDFs are for the underwriter to judge
        return 1


def expected_record(case_id: str, kind: str) -> dict:
    """The record for a generated PDF that could not be written, so it can be recreated."""
    title, filename = GENERATED[kind]
    return {
        "doc_id": f"{case_id}-{kind}",
        "case_id": case_id,
        "kind": kind,
        "title": title,
        "pages": 0,
        "path": f"cases/{case_id}/{filename}",
        "sha256": "",
        "bytes": 0,
    }


def sniff_upload(data: bytes) -> tuple[str, str] | None:
    """(extension, media type) for a file an applicant may send, judged by its content."""
    for magic, kind in UPLOAD_TYPES.items():
        if data.startswith(magic):
            return kind
    return None


async def store_upload(
    store: Store, files: FileStore, case_id: str, request: dict, data: bytes, *, actor: str
) -> dict:
    """Keep a file the applicant sent in answer to a document request."""
    sniffed = sniff_upload(data)
    if sniffed is None:
        raise ValueError("Send a PDF, a PNG or a JPEG.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("The file is larger than 5 MB.")
    extension, _ = sniffed
    key = request["key"]
    # The name on disk is ours, never the name the file arrived with.
    saved = files.save(f"cases/{case_id}/uploads/{key}.{extension}", data)
    doc = await store.add_document(
        {
            "doc_id": f"{case_id}-upload-{key}".replace("_", "-"),
            "case_id": case_id,
            "kind": UPLOAD,
            "title": f"{request['label']} (sent by the applicant)",
            "pages": _page_count(data, extension),
            **saved,
        }
    )
    await store.audit(
        case_id,
        "document.received",
        f"{request['label']} received from the applicant. Not verified.",
        actor=actor,
        detail={"doc_id": doc["doc_id"], "path": doc["path"], "sha256": doc["sha256"]},
    )
    return doc


def document_requests(decision: dict, rule_set: dict, already: dict | None = None) -> list[dict]:
    """What to ask the applicant for, given why the case could not go straight through.

    The rule set says which document answers which reason, and which document
    stands in for a source that did not answer. Nothing is asked for twice.
    """
    catalogue = rule_set.get("documents") or {}
    for_gap = rule_set.get("gap_documents") or {}
    rules = {rule["id"]: rule for rule in rule_set.get("referrals", [])}
    gaps = decision["features"].get("data_gaps") or []
    wanted: dict[str, dict] = {}
    for reason in decision["reasons"]:
        keys = [rules.get(reason["code"], {}).get("ask_for")]
        if reason["code"] == "DATA_GAP":
            keys += [for_gap.get(gap) for gap in gaps]
        for key in keys:
            if key and key in catalogue and key not in (already or {}):
                wanted.setdefault(
                    key,
                    {
                        "key": key,
                        **catalogue[key],
                        "because": reason["text"],
                        "rule": reason["code"],
                    },
                )
    return list(wanted.values())
