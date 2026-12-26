"""Content fingerprint: the identity of a section's text."""

import hashlib
import re


def fingerprint(text: str) -> str:
    norm = re.sub(r"\s+", " ", text).strip()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()
