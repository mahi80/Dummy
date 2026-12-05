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
    tried: bool = False  # the file could have been read: a PDF, or a picture with a model

    @property
    def problems(self) -> list[str]:
        """What the applicant must put right that is not one of their answers."""
        return problems(self.result, tried=self.tried)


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
                       media_type=media_type, tried=True)  # fmt: skip
    if has_model and vision and media_type:
        seen = await memo.read_image(spec.label, spec.fields, data, media_type)
        if seen is not None:
            result = kinds.check(kind, None, application, tolerance, from_image=seen)
            return Reading(result, image_sent=True, media_type=media_type, tried=True)
    tried = media_type == "application/pdf" or (has_model and vision and bool(media_type))
    return Reading(kinds.check(kind, None, application, tolerance), media_type=media_type,
                   tried=tried)  # fmt: skip


def differences(result: dict) -> list[dict]:
    """Comparisons that failed and concern an answer the applicant can correct."""
    return [
        {"answer": c["answer"], "label": c["label"], "typed": c["expected"],
         "document": c["found"], "as_read": c.get("as_read"), "document_kind": result["kind"],
         "document_label": result["label"]}
        for c in result.get("checks", [])
        if c["result"] == "failed" and c.get("answer")
    ]  # fmt: skip


def problems(result: dict, *, tried: bool = True) -> list[str]:
    """Faults in a document that no answer can settle: the applicant must upload again.

    - It could not be read although it should have been (a PDF, or a picture with a model).
    - A check failed that is about the document itself, such as an unmasked Aadhaar.
    """
    label = result["label"].lower()
    if result.get("result") == "unreadable":
        if not tried:
            return []  # a picture with no model to read it: a person checks it by eye
        return [f"We could not read your {label}. Upload a clear PDF or a sharp photo of the "
                "right document."]  # fmt: skip
    found = []
    for c in result.get("checks", []):
        if c["result"] != "failed" or c.get("answer"):
            continue
        if c["label"].startswith("Aadhaar is masked"):
            found.append(
                "Your Aadhaar shows the full number. Upload a masked Aadhaar, with only "
                "the last four digits showing (download it from the UIDAI site)."
            )
        else:
            found.append(
                f"{c['label']}: failed (the document shows {c['found']}). Upload the "
                "right document."
            )
    return found
