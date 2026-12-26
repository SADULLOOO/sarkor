import re

HIDDEN = "***"

CARD_RE = re.compile(r"(?:\d[ -]?){13,19}")
PHONE_RE = re.compile(r"\+?\d[\d\s\-().]{7,}\d")
DATE_RE = re.compile(
    r"(\b20\d\d-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])\b"
    r"|\b(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|1[0-2])\.20\d\d\b)"
)
LINK_RE = re.compile(r"(https?://\S+|www\.\S+|t\.me/\S+|\S+\.(?:com|ru|tj|org|net|me)\b\S*)", re.IGNORECASE)
USERNAME_RE = re.compile(r"@\w{4,}")


def _hide_phone(match):
    value = match.group()
    digits = re.sub(r"\D", "", value)
    # "09.00 18.00" is working hours, not a phone.
    if "." in value and len(digits) < 9:
        return value
    return HIDDEN


def mask_contacts(text):
    """Hide phones, card numbers and links. Returns (new_text, something_was_hidden)."""
    parts = []
    for part in DATE_RE.split(text):
        if not DATE_RE.fullmatch(part):
            part = CARD_RE.sub(HIDDEN, part)
            part = PHONE_RE.sub(_hide_phone, part)
        parts.append(part)

    masked = "".join(parts)
    masked = LINK_RE.sub(HIDDEN, masked)
    masked = USERNAME_RE.sub(HIDDEN, masked)
    return masked, masked != text


def has_card_number(text):
    return CARD_RE.search(text) is not None
