"""Zero Cost Lock: the operator's per-provider free-account attestation.

``VAELTHAR_FREE_TIER`` lists the providers whose account the operator has checked
to be on a free plan, comma separated (``gemini`` or ``gemini,groq,openrouter``).
No inference API attests billing status, so a provider not on this list is never
called, even when its key is present.
"""

import os

KNOWN = ("gemini", "groq", "openrouter")


def confirmed_providers() -> tuple[str, ...]:
    raw = os.environ.get("VAELTHAR_FREE_TIER", "")
    names = [part.strip().casefold() for part in raw.split(",")]
    return tuple(name for name in KNOWN if name in names)


def confirmed(provider: str) -> bool:
    return provider in confirmed_providers()
