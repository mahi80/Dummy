"""Reading one uploaded document, the same way at upload time and when the case is checked.

- A PDF with text: labelled lines first; with a language model, it fills the fields the
  labels missed, from the text with personal data masked, and keeps only values found
  in the text.
- A photo, a scan or an image-only PDF: with a language model and `AGRISIM_VISION` on,
  the model reads the picture. A picture cannot be masked, so this is recorded on the
  case each time. Only values shaped like their field are kept, and every one is
  compared with what the applicant typed.
- Otherwise the document is marked for a person to check by eye.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agrisim.documents import kinds
from agrisim.documents.ingest import pdf_pages
from agrisim.journey.paperwork import sniff_upload


@dataclass
class Reading:
    result: dict
    image_sent: bool = False  # the picture itself went to the model
    media_type: str | None = None


async def read_upload(memo: Any, kind: str, data: bytes, application: dict, *,
                      tolerance: float = 5, vision: bool = True) -> Reading:  # fmt: skip
    sniffed = sniff_upload(data)
    media_type = sniffed[1] if sniffed else None
    spec = kinds.KINDS[kind]
    text = None
    if media_type == "application/pdf":
        try:
            text = "\n".join(pdf_pages(data))
        except Exception:
            text = None
    has_model = bool(getattr(memo, "has_model", False))
    if text and text.strip():
        extracted = None
        if has_model:
            extracted = await memo.read_document(spec.label, spec.fields, text,
                                                 known=application)  # fmt: skip
        return Reading(kinds.check(kind, text, application, tolerance, extracted),
                       media_type=media_type)  # fmt: skip
    if has_model and vision and media_type:
        seen = await memo.read_image(spec.label, spec.fields, data, media_type)
        if seen is not None:
            result = kinds.check(kind, None, application, tolerance, from_image=seen)
            return Reading(result, image_sent=True, media_type=media_type)
    return Reading(kinds.check(kind, None, application, tolerance), media_type=media_type)


def differences(result: dict) -> list[dict]:
    """Comparisons that failed and concern an answer the applicant can correct."""
    return [
        {"answer": c["answer"], "label": c["label"], "typed": c["expected"],
         "document": c["found"], "as_read": c.get("as_read"), "document_kind": result["kind"],
         "document_label": result["label"]}
        for c in result.get("checks", [])
        if c["result"] == "failed" and c.get("answer")
    ]  # fmt: skip
