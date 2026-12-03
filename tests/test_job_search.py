import json
from unittest.mock import patch

import pytest

from job_agent.job_search import (
    JobSearchError,
    build_search_query,
    evaluate_job,
    search_tavily,
    suggested_positions,
)
from job_agent.profile import normalize_profile


def _profile():
    return normalize_profile(
        {
            "full_name": "Ada Lovelace",
            "technical_skills": ["Python", "SQL"],
            "education": [{"field": "Computer Engineering"}],
            "expertise_areas": ["Data Engineering"],
            "career_goals": "Data Engineer",
            "preferences": {
                "locations": ["İstanbul"],
                "remote": "Evet",
                "desired_positions": ["Data Engineer"],
                "employment_type": "Tam zamanlı",
                "salary_expectation": "Paylaşma",
                "industries": ["Teknoloji"],
                "excluded_job_types": ["Staj"],
            },
        }
    )


def test_search_query_uses_job_preferences_without_personal_identifiers():
    query = build_search_query(_profile())

    assert "Data Engineer" in query
    assert "İstanbul" in query
    assert "Python" in query
    assert "Ada Lovelace" not in query
    assert "Paylaşma" not in query


def test_search_query_accepts_selected_titles_and_additional_terms():
    query = build_search_query(
        _profile(),
        positions=["BI Developer"],
        extra_terms=["yeni mezun", "uzaktan"],
    )

    assert "BI Developer" in query
    assert "yeni mezun" in query
    assert "uzaktan" in query
    assert " Data Engineer " not in f" {query} "
    assert "İstanbul" in query


def test_evaluates_fit_and_filters_excluded_job_types():
    profile = _profile()
    suitable = evaluate_job(
        {
            "title": "Data Engineer at Example",
            "description": "Python SQL İstanbul uzaktan Computer Engineering",
            "url": "https://example.com/jobs/data-engineer",
            "published": "2026-11-20T12:00:00Z",
        },
        profile,
    )
    excluded = evaluate_job(
        {
            "title": "Data Engineer Staj",
            "description": "Python",
            "url": "https://example.com/jobs/intern",
            "published": "",
        },
        profile,
    )

    assert suitable is not None
    assert 0 <= suitable["fit_score"] <= 100
    assert "Python" in suitable["fit_reason"]
    assert suitable["company"] == "Example"
    assert suitable["listing_date"] == "2026-11-20"
    assert excluded is None


def test_does_not_accept_non_web_links():
    job = evaluate_job(
        {"title": "Python Developer", "description": "Python", "url": "javascript:alert(1)", "published": ""},
        _profile(),
    )

    assert job is None


def test_search_uses_tavily_api_and_returns_only_http_links():
    response_body = json.dumps(
        {
            "results": [
                {"title": "Python Developer", "url": "https://example.com/job", "content": "Python role"},
                {"title": "Duplicate", "url": "https://example.com/job", "content": ""},
                {"title": "Unsafe", "url": "javascript:alert(1)", "content": ""},
            ]
        }
    ).encode()
    with patch("job_agent.job_search.urlopen") as mocked_urlopen:
        mocked_urlopen.return_value.__enter__.return_value.read.return_value = response_body
        results = search_tavily(_profile(), "test-key")
        request = mocked_urlopen.call_args.args[0]

    assert len(results) == 1
    assert results[0]["url"] == "https://example.com/job"
    assert request.get_header("Authorization") == "Bearer test-key"
    assert request.get_method() == "POST"
    assert "Ada Lovelace" not in request.data.decode("utf-8")


def test_search_sends_selected_filters_to_tavily():
    response_body = json.dumps({"results": []}).encode()
    with patch("job_agent.job_search.urlopen") as mocked_urlopen:
        mocked_urlopen.return_value.__enter__.return_value.read.return_value = response_body
        search_tavily(
            _profile(),
            "test-key",
            positions=["BI Developer"],
            extra_terms=["yeni mezun"],
            time_range="week",
        )
        request = mocked_urlopen.call_args.args[0]

    payload = json.loads(request.data.decode("utf-8"))
    assert payload["time_range"] == "week"
    assert "BI Developer" in payload["query"]
    assert "yeni mezun" in payload["query"]
    assert " Data Engineer " not in f" {payload['query']} "


def test_search_rejects_unsupported_time_range():
    with pytest.raises(JobSearchError, match="Yayın tarihi"):
        search_tavily(_profile(), "test-key", time_range="last-week")


def test_suggested_positions_expands_profile_skills():
    positions = suggested_positions(_profile())

    assert "Data Engineer" in positions
    assert "Data Analyst" in positions
    assert "BI Developer" in positions


def test_search_sends_result_limit_and_source_domains():
    response_body = json.dumps({"results": []}).encode()
    with patch("job_agent.job_search.urlopen") as mocked_urlopen:
        mocked_urlopen.return_value.__enter__.return_value.read.return_value = response_body
        search_tavily(
            _profile(),
            "test-key",
            count=30,
            include_domains=["linkedin.com", "kariyer.net"],
        )
        request = mocked_urlopen.call_args.args[0]

    payload = json.loads(request.data.decode("utf-8"))
    assert payload["search_depth"] == "advanced"
    assert payload["include_domains"] == ["linkedin.com", "kariyer.net"]
    assert payload["max_results"] <= 20
