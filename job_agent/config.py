from __future__ import annotations

import os


def get_openai_api_key() -> str | None:
    value = os.getenv("OPENAI_API_KEY")
    if value and value.strip():
        return value.strip()
    for name, candidate in os.environ.items():
        if name.casefold() == "openai_api_key" and candidate.strip():
            return candidate.strip()
    return None
