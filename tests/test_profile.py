import pytest

from job_agent.profile import normalize_profile, parse_profile_json


def test_normalizes_profile_without_inventing_missing_values():
    profile = normalize_profile(
        {
            "full_name": "",
            "technical_skills": [" Python ", "python", None],
            "certificates": ["SQL, Veri Analizi", "sql", "AI/ML"],
            "languages": ["İngilizce (B1)", "ingilizce (b1)"],
            "unknown": "ignored",
        }
    )

    assert profile["full_name"] is None
    assert profile["technical_skills"] == ["Python"]
    assert profile["certificates"] == ["SQL", "Veri Analizi", "AI/ML"]
    assert profile["languages"] == ["İngilizce (B1)"]
    assert profile["education"] == []
    assert profile["preferences"]["remote"] is None


def test_parse_profile_json_accepts_typographic_double_quotes():
    profile = parse_profile_json('{\n“full_name”: “Muhammet”\n}')

    assert profile == {"full_name": "Muhammet"}


def test_parse_profile_json_requires_an_object():
    with pytest.raises(ValueError, match="JSON nesnesi"):
        parse_profile_json('["Muhammet"]')


def test_normalizes_profile_records_from_resume_json():
    profile = normalize_profile(
        {
            "education": [
                {
                    "institution": "Üniversite",
                    "department": "Bilgisayar Mühendisliği",
                    "end_year": 2026,
                    "status": "Mezun",
                }
            ],
            "projects": [{"name": "Veri analizi", "technologies": ["SQL", "Python"]}],
            "languages": [{"language": "İngilizce", "level": "B1"}],
            "preferences": {"employment_type": ["Tam zamanlı", "Uzaktan"]},
        }
    )

    assert profile["education"][0]["field"] == "Bilgisayar Mühendisliği"
    assert profile["education"][0]["graduation_date"] == "2026"
    assert profile["education"][0]["graduation_status"] == "Mezun"
    assert profile["projects"] == ["name: Veri analizi | technologies: SQL, Python"]
    assert profile["languages"] == ["language: İngilizce | level: B1"]
    assert profile["preferences"]["employment_type"] == "Tam zamanlı, Uzaktan"
