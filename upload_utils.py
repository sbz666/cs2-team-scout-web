from __future__ import annotations

import hashlib


def unique_uploads(uploaded_files):
    """Return one upload per content hash without copying its buffer."""
    seen = set()
    unique = []
    for uploaded in uploaded_files:
        content = uploaded.getbuffer()
        digest = hashlib.sha256(content).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        unique.append((uploaded, digest))
    return unique
