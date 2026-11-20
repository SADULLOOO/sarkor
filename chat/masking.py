import re

HIDDEN = "***"

CARD_RE = re.compile(r"(?:\d[ -]?){13,19}")
PHONE_RE = re.compile(r"\+?\d[\d\s\-()]{7,}\d")
LINK_RE = re.compile(r"(https?://\S+|www\.\S+|t\.me/\S+|\S+\.(?:com|ru|tj|org|net|me)\b\S*)", re.IGNORECASE)
USERNAME_RE = re.compile(r"@\w{4,}")


def mask_contacts(text):
    """Hide phones, card numbers and links. Returns (new_text, something_was_hidden)."""
    masked = text
    for pattern in (CARD_RE, PHONE_RE, LINK_RE, USERNAME_RE):
        masked = pattern.sub(HIDDEN, masked)
    return masked, masked != text


def has_card_number(text):
    return CARD_RE.search(text) is not None
