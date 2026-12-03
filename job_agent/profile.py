from __future__ import annotations

import json
from copy import deepcopy
from typing import Any


PROFILE_TEMPLATE: dict[str, Any] = {
    "full_name": None,
    "email": None,
    "phone": None,
    "location": None,
    "linkedin": None,
    "github": None,
    "summary": None,
    "education": [],
    "technical_skills": [],
    "programming_languages": [],
    "frameworks_libraries": [],
    "projects": [],
    "work_experience": [],
    "internships": [],
    "certificates": [],
    "languages": [],
    "expertise_areas": [],
    "career_goals": None,
    "preferences": {
        "locations": [],
        "remote": None,
        "desired_positions": [],
        "employment_type": None,
        "salary_expectation": None,
        "industries": [],
        "excluded_job_types": [],
    },
    "conflicts": [],
    "conflict_resolutions": {},
}

LIST_FIELDS = (
    "technical_skills",
    "programming_languages",
    "frameworks_libraries",
    "projects",
    "work_experience",
    "internships",
    "certificates",
    "languages",
    "expertise_areas",
)


def parse_profile_json(value: str) -> dict[str, Any]:
    """Parse profile JSON, accepting typographic double quotes from rich text."""
    normalized = value.replace("“", '"').replace("”", '"')
    parsed = json.loads(normalized)
    if not isinstance(parsed, dict):
        raise ValueError("Profilin en üst seviyesi bir JSON nesnesi olmalı.")
    return parsed


def empty_profile() -> dict[str, Any]:
    return deepcopy(PROFILE_TEMPLATE)


def normalize_profile(data: Any) -> dict[str, Any]:
    """Keep only the known profile shape and normalize user-facing list values."""
    source = data if isinstance(data, dict) else {}
    profile = empty_profile()

    full_name = source.get("full_name")
    profile["full_name"] = full_name.strip() if isinstance(full_name, str) and full_name.strip() else None
    for field in ("email", "phone", "location", "linkedin", "github", "summary"):
        profile[field] = _optional_string(source.get(field))

    for field in LIST_FIELDS:
        profile[field] = _string_list(source.get(field))
        if field == "certificates":
            profile[field] = _string_list(
                [
                    certificate
                    for item in profile[field]
                    for certificate in item.split(",")
                ]
            )

    education = source.get("education")
    if isinstance(education, list):
        for item in education:
            if isinstance(item, dict):
                profile["education"].append(
                    {
                        "institution": _optional_string(item.get("institution")),
                        "field": _optional_string(item.get("field") or item.get("department")),
                        "degree": _optional_string(item.get("degree")),
                        "graduation_status": _optional_string(
                            item.get("graduation_status") or item.get("status")
                        ),
                        "graduation_date": _optional_string(
                            item.get("graduation_date") or item.get("end_year")
                        ),
                    }
                )
            elif isinstance(item, str) and item.strip():
                profile["education"].append(
                    {
                        "institution": item.strip(),
                        "field": None,
                        "degree": None,
                        "graduation_status": None,
                        "graduation_date": None,
                    }
                )

    profile["career_goals"] = _optional_string(source.get("career_goals"))
    preferences = source.get("preferences")
    if isinstance(preferences, dict):
        for key in profile["preferences"]:
            value = preferences.get(key)
            if key in ("locations", "desired_positions", "industries", "excluded_job_types"):
                profile["preferences"][key] = _string_list(value)
            elif key == "employment_type" and isinstance(value, list):
                profile["preferences"][key] = ", ".join(
                    item.strip() for item in value if isinstance(item, str) and item.strip()
                ) or None
            else:
                profile["preferences"][key] = _optional_string(value)

    conflicts = source.get("conflicts")
    if isinstance(conflicts, list):
        profile["conflicts"] = [item for item in conflicts if isinstance(item, dict)]
    resolutions = source.get("conflict_resolutions")
    if isinstance(resolutions, dict):
        profile["conflict_resolutions"] = {
            str(key): str(value).strip()
            for key, value in resolutions.items()
            if isinstance(value, str) and value.strip()
        }
    return profile


def _optional_string(value: Any) -> str | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _string_list(value: Any) -> list[str]:
    if isinstance(value, str):
        values = value.splitlines()
    elif isinstance(value, list):
        values = value
    else:
        values = []
    result: list[str] = []
    seen: set[str] = set()
    for item in values:
        if isinstance(item, str):
            cleaned = item.strip().lstrip("•*- \t")
            normalized = cleaned.casefold().replace("\u0307", "")
            if cleaned and normalized not in seen:
                result.append(cleaned)
                seen.add(normalized)
        elif isinstance(item, dict):
            cleaned = _flatten_mapping(item)
            normalized = cleaned.casefold().replace("\u0307", "")
            if cleaned and normalized not in seen:
                result.append(cleaned)
                seen.add(normalized)
    return result


def _flatten_mapping(value: dict[str, Any]) -> str:
    parts = []
    for key, item in value.items():
        if isinstance(item, list):
            content = ", ".join(
                str(part).strip()
                for part in item
                if isinstance(part, (str, int, float)) and str(part).strip()
            )
        elif isinstance(item, (str, int, float)):
            content = str(item).strip()
        else:
            continue
        if content:
            parts.append(f"{key}: {content}")
    return " | ".join(parts)
