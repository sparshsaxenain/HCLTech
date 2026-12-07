
import re
from datetime import date, datetime
from pathlib import Path

from .config import (
    APPROVAL_STATUSES,
    VISIBILITY_LEVELS,
    CURRENT_STATUSES
)


def clean(value):
    """Remove unnecessary whitespace."""

    return re.sub(r"\s+", " ", str(value)).strip()


def extract_match(pattern, text):
    """Return the first matching metadata value."""

    match = re.search(pattern, text, re.IGNORECASE)

    return clean(match.group(1)) if match else "unknown"


def normalize_date(value, date_order=None):
    """Convert supported dates to ISO format."""

    if not value or value == "unknown":
        return "unknown"

    value = clean(value)

    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        pass

    formats = [
        "%B %d, %Y",
        "%b %d, %Y",
        "%d %B %Y",
        "%d %b %Y"
    ]

    # Only interpret ambiguous numeric dates when
    # the uploader has confirmed the date convention.
    if date_order == "MDY":
        formats.append("%m/%d/%Y")

    elif date_order == "DMY":
        formats.append("%d/%m/%Y")

    for fmt in formats:

        try:
            return datetime.strptime(
                value, fmt
            ).date().isoformat()

        except ValueError:
            continue

    return "unknown"


def extract_metadata(
    filename,
    documents,
    confirmed_metadata=None
):
    """Detect metadata and apply uploader confirmations."""

    confirmed = confirmed_metadata or {}

    # Inspect the beginning of the document.
    header = "\n".join(
        doc.page_content for doc in documents[:3]
    )[:6000]

    title = extract_match(
        r"(?:document title|policy title|fiscal policy|"
        r"system-wide policy|title)\s*:\s*([^\n]+)",
        header
    )

    version = extract_match(
        r"\b(?:version|revision)\s*:\s*"
        r"([A-Za-z0-9][A-Za-z0-9._-]*)",
        header
    )

    raw_date = extract_match(
        r"\beffective\s+date\s*:\s*([^\n]+)",
        header
    )

    policy_id = extract_match(
        r"^([A-Z]{2,}\d[\w.-]*)",
        title
    )

    title_source = "document"

    if title == "unknown":
        title = Path(filename).stem
        title_source = "filename"

    metadata = {
        "title": title,
        "title_source": title_source,
        "policy_id": policy_id,
        "organization": "unknown",
        "version": version,
        "effective_date_raw": raw_date,
        "effective_date": normalize_date(
            raw_date,
            confirmed.get("date_order")
        ),
        "approval_status": "unknown",
        "current_status": "unknown",
        "visibility": "restricted"
    }

    # Explicit metadata confirmation takes precedence.
    for key in [
        "title",
        "policy_id",
        "organization",
        "version",
        "approval_status",
        "current_status",
        "visibility"
    ]:

        value = confirmed.get(key)

        if value is not None and clean(value):
            metadata[key] = clean(value)

    if confirmed.get("title"):
        metadata["title_source"] = "confirmed"

    if confirmed.get("effective_date"):

        value = normalize_date(
            confirmed["effective_date"],
            confirmed.get("date_order")
        )

        if (
            value == "unknown"
            and confirmed["effective_date"] != "unknown"
        ):
            raise ValueError("Invalid effective date.")

        metadata["effective_date"] = value

    for key in [
        "approval_status",
        "current_status",
        "visibility"
    ]:
        metadata[key] = metadata[key].lower()

    if metadata["approval_status"] not in APPROVAL_STATUSES:
        raise ValueError("Invalid approval status.")

    if metadata["visibility"] not in VISIBILITY_LEVELS:
        raise ValueError("Invalid visibility.")

    if metadata["current_status"] not in CURRENT_STATUSES:
        raise ValueError("Invalid current status.")

    if (
        metadata["current_status"] == "current"
        and metadata["approval_status"] in {
            "draft", "superseded"
        }
    ):
        raise ValueError(
            "Draft or superseded policy cannot be current."
        )

    return metadata
