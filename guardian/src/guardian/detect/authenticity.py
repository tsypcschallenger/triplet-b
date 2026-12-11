"""Stage 2, authenticity (hard): the Twin's HMAC over the parsed envelope. The message keeps the word `HMAC`
(the Twin's interop tests look for it). Sets ctx.hmac_ok: later, only validly signed bad readings count
towards containment, so nobody without the key can get an honest sensor isolated by forging its id.
"""
from __future__ import annotations

from typing import Any

from guardian.detect import Context, Finding
from guardian.signing import reading_signature_ok


def check(reading: dict[str, Any], ctx: Context, key: str) -> list[Finding]:
    ok = "hmac" in reading and reading_signature_ok(reading, key)
    ctx.hmac_ok = ok
    if ok:
        return []
    return [Finding("hmac_invalid", "HMAC mismatch (payload altered in flight or signed with the wrong key)", hard=True)]
