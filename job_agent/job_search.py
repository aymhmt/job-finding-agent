from __future__ import annotations

import json
import re
from datetime import date
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .profile import normalize_profile

TAVILY_SEARCH_URL = "https://api.tavily.com/search"
SEARCH_SOURCE_HINTS = "LinkedIn Jobs Kariyer.net Indeed İŞKUR Techcareer Youthall şirket kariyer sayfaları"
JOB_SOURCE_DOMAINS = {
    "LinkedIn": "linkedin.com",
    "Kariyer.net": "kariyer.net",
    "Indeed": "indeed.com",
    "İŞKUR": "iskur.gov.tr",
    "Techcareer": "techcareer.net",
    "Youthall": "youthall.com",
}
KNOWN_SKILLS = (
    "Python", "Java", "JavaScript", "TypeScript", "C++", "C#", "Go", "Ruby", "PHP",
    "Swift", "Kotlin", "Rust", "SQL", "React", "Angular", "Vue", "Next.js", "Node.js",
    "Django", "Flask", "FastAPI", "Spring", "Docker", "Kubernetes", "AWS", "Azure",
    "GCP", "Git", "Linux", "PostgreSQL", "MySQL", "MongoDB", "Redis", "TensorFlow",
    "PyTorch", "Pandas", "NumPy",
)
DATE_PATTERN = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2}|\d{1,2}[./]\d{1,2}[./]\d{4})(?!\d)")
SALARY_PATTERN = re.compile(
    r"(?:₺\s*[\d.,]+(?:\s*(?:-|–|ile)\s*(?:₺\s*)?[\d.,]+)?|"
    r"[\d.,]+\s*(?:₺|TL|TRY)(?:\s*(?:-|–|ile)\s*[\d.,]+\s*(?:₺|TL|TRY)?)?)",
    re.IGNORECASE,
)


class JobSearchError(RuntimeError):
    """Raised when a job search cannot be completed or the profile lacks search terms."""


def build_search_query(
    profile_data: dict[str, Any],
    positions: list[str] | None = None,
    extra_terms: list[str] | None = None,
) -> str:
    profile = normalize_profile(profile_data)
    preferences = profile["preferences"]
    roles = _unique([item.strip() for item in positions or [] if item.strip()])
    if positions is None:
        roles = preferences["desired_positions"]
    if not roles:
        roles = [profile["career_goals"]] if profile["career_goals"] else []
    skills = _unique(
        profile["technical_skills"]
        + profile["programming_languages"]
        + profile["frameworks_libraries"]
        + profile["expertise_areas"]
    )[:6]
    if not roles and skills:
        roles = [" ".join(skills[:3]) + " developer"]
    if not roles:
        raise JobSearchError("İş araması için Profilim bölümüne en az bir hedef pozisyon ekle.")

    terms = [*roles[:3], *preferences["locations"][:3], *skills]
    if _prefers_remote(preferences.get("remote")):
        terms.append("uzaktan remote")
    if preferences.get("employment_type"):
        terms.append(preferences["employment_type"])
    if preferences["industries"]:
        terms.extend(preferences["industries"][:2])
    terms.extend(extra_terms or [])
    terms.extend(SEARCH_SOURCE_HINTS.split())
    return " ".join(_unique(terms))


def suggested_positions(profile_data: dict[str, Any]) -> list[str]:
    profile = normalize_profile(profile_data)
    preferred = profile["preferences"]["desired_positions"]
    goals = [profile["career_goals"]] if profile["career_goals"] else []
    skills = _unique(
        profile["technical_skills"]
        + profile["programming_languages"]
        + profile["frameworks_libraries"]
        + profile["expertise_areas"]
    )
    aliases = {
        "Python": ("Python Developer", "Backend Developer", "Software Engineer"),
        "SQL": ("Data Analyst", "BI Developer", "Data Engineer"),
        "Java": ("Java Developer", "Backend Developer", "Software Engineer"),
        "JavaScript": ("Frontend Developer", "Full Stack Developer", "Web Developer"),
        "React": ("Frontend Developer", "React Developer", "Full Stack Developer"),
        "Power BI": ("Power BI Developer", "BI Developer", "Data Analyst"),
        "Tableau": ("Tableau Developer", "BI Developer", "Data Analyst"),
        "AWS": ("Cloud Engineer", "DevOps Engineer", "Backend Developer"),
        "Docker": ("DevOps Engineer", "Site Reliability Engineer", "Backend Developer"),
        "Machine Learning": ("Machine Learning Engineer", "Data Scientist", "AI Engineer"),
    }
    suggestions = list(preferred)
    suggestions.extend(goals)
    for skill in skills:
        suggestions.extend(aliases.get(skill, ()))
    return _unique(suggestions)[:30]


def search_tavily(
    profile_data: dict[str, Any],
    api_key: str,
    count: int = 20,
    *,
    positions: list[str] | None = None,
    extra_terms: list[str] | None = None,
    time_range: str | None = None,
    include_domains: list[str] | None = None,
) -> list[dict[str, str]]:
    if not api_key.strip():
        raise JobSearchError("Tavily API anahtarı tanımlı değil.")
    if time_range not in (None, "day", "week", "month", "year"):
        raise JobSearchError("Yayın tarihi filtresi geçerli bir seçenek değil.")
    if count < 1 or count > 50:
        raise JobSearchError("Sonuç sayısı 1 ile 50 arasında seçilmelidir.")

    profile = normalize_profile(profile_data)
    role_titles = _unique([item.strip() for item in (positions or profile["preferences"]["desired_positions"]) if item.strip()])
    if not role_titles:
        role_titles = suggested_positions(profile)
    role_titles = role_titles[:5]
    if not role_titles:
        raise JobSearchError("İş araması için en az bir hedef pozisyon seçin.")

    queries = [build_search_query(profile, positions=role_titles, extra_terms=extra_terms)]
    queries.extend(
        build_search_query(profile, positions=[role], extra_terms=extra_terms)
        for role in role_titles
    )
    queries = list(dict.fromkeys(queries))
    per_query = max(5, min(20, -(-count // len(queries))))
    results: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    for query in queries:
        if len(results) >= count:
            break
        request_payload: dict[str, Any] = {
            "query": query,
            "search_depth": "advanced",
            "max_results": per_query,
            "topic": "general",
            "country": "turkey",
            "language": "tr",
            "include_answer": False,
            "include_raw_content": False,
            "include_published_date": True,
        }
        if time_range:
            request_payload["time_range"] = time_range
        if include_domains:
            request_payload["include_domains"] = _unique(include_domains)
        request_data = json.dumps(request_payload).encode("utf-8")
        request = Request(
            TAVILY_SEARCH_URL,
            data=request_data,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key.strip()}",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise JobSearchError(f"Tavily arama isteği başarısız oldu (HTTP {exc.code}).") from exc
        except URLError as exc:
            raise JobSearchError(f"Tavily API'ye bağlanılamadı: {exc.reason}") from exc
        except TimeoutError as exc:
            raise JobSearchError("Tavily API zaman aşımına uğradı.") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise JobSearchError("Tavily geçersiz bir yanıt döndürdü.") from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise JobSearchError("Tavily beklenmeyen bir yanıt döndürdü.")
        for item in payload["results"]:
            if not isinstance(item, dict):
                continue
            url = item.get("url")
            title = item.get("title")
            if not isinstance(url, str) or not isinstance(title, str) or not _is_web_url(url):
                continue
            if url in seen_urls:
                continue
            seen_urls.add(url)
            results.append({
                "title": title.strip(),
                "url": url,
                "description": str(item.get("content") or "").strip(),
                "published": str(item.get("published_date") or ""),
            })
            if len(results) >= count:
                break
    return results


def evaluate_job(result: dict[str, str], profile_data: dict[str, Any]) -> dict[str, Any] | None:
    profile = normalize_profile(profile_data)
    preferences = profile["preferences"]
    title = result.get("title", "").strip()
    description = result.get("description", "").strip()
    url = result.get("url", "").strip()
    if not title or not _is_web_url(url):
        return None

    text = f"{title} {description}".casefold()
    excluded = [term for term in preferences["excluded_job_types"] if _contains(text, term)]
    if excluded:
        return None

    score = 0
    reasons: list[str] = []
    skills = _unique(
        profile["technical_skills"]
        + profile["programming_languages"]
        + profile["frameworks_libraries"]
        + profile["expertise_areas"]
    )
    roles = preferences["desired_positions"]
    if not roles and profile["career_goals"]:
        roles = [profile["career_goals"]]
    if not roles and skills:
        roles = [" ".join(skills[:3]) + " developer"]
    if roles:
        exact_role = next((role for role in roles if _contains(text, role)), None)
        if exact_role:
            score += 30
            reasons.append(f"İstenen pozisyonla eşleşiyor: {exact_role}.")
        elif any(_token_overlap(role, title) for role in roles):
            score += 16
            reasons.append("İlan başlığında hedef pozisyonla ilişkili kelimeler var.")

    matched_skills = [skill for skill in skills if _contains(text, skill)]
    skill_weight = 20
    if skills:
        score += round(skill_weight * min(len(matched_skills), 5) / min(len(skills), 5))
    if matched_skills:
        reasons.append(f"Eşleşen beceriler: {', '.join(matched_skills[:5])}.")

    locations = preferences["locations"]
    matched_location = next((location for location in locations if _contains(text, location)), None)
    work_mode = _work_mode(text)
    remote_preference = _remote_preference(preferences.get("remote"))
    if matched_location:
        score += 10
        reasons.append(f"Tercih edilen konumla eşleşiyor: {matched_location}.")
    elif remote_preference is True and work_mode == "Uzaktan":
        score += 10
        reasons.append("Uzaktan çalışma tercihinle eşleşiyor.")
    elif not locations and remote_preference is None:
        score += 5

    if remote_preference is True:
        if work_mode == "Uzaktan":
            score += 10
            reasons.append(f"Çalışma şekli tercihinle eşleşiyor: {work_mode}.")
        else:
            score += 5
    elif remote_preference is False:
        if work_mode != "Uzaktan":
            score += 10
            reasons.append(f"İlan uzaktan değil; tercihinle uyumlu olabilir ({work_mode or 'şekil belirtilmemiş'}).")
    else:
        score += 10

    employment_preference = preferences.get("employment_type")
    if employment_preference:
        employment_match = _employment_type_match(employment_preference, text)
        if employment_match is True:
            score += 5
            reasons.append(f"İş türü tercihinle eşleşiyor: {employment_preference}.")
        elif employment_match is None:
            score += 2
    else:
        score += 2

    education_terms = _unique(
        [
            str(item.get("field") or "")
            for item in profile["education"]
            if isinstance(item, dict)
        ]
    )
    matching_education = next((term for term in education_terms if term and _contains(text, term)), None)
    if matching_education:
        score += 10
        reasons.append(f"Eğitim alanın ilanda geçiyor: {matching_education}.")
    else:
        score += 5

    experience_terms = (
        profile["expertise_areas"]
        + profile["work_experience"]
        + profile["internships"]
        + profile["projects"]
    )
    if any(_contains(text, term) or _token_overlap(term, text) for term in experience_terms):
        score += 5
        reasons.append("İlan özeti deneyim, staj, proje veya uzmanlık alanlarınla örtüşüyor.")

    career_goals = profile["career_goals"]
    if career_goals and _token_overlap(career_goals, text):
        score += 5

    industries = preferences["industries"]
    if industries:
        if any(_contains(text, industry) for industry in industries):
            score += 5
            reasons.append("İlan sektör tercihinle eşleşiyor.")
    else:
        score += 2

    company = _company_from_title(title)
    city = matched_location or _city_from_text(text)
    salary_match = SALARY_PATTERN.search(f"{title} {description}")
    deadline = _deadline_from_text(description)
    published = _format_date(result.get("published", ""))
    missing_skills = [
        skill for skill in KNOWN_SKILLS
        if _contains(text, skill) and not any(_contains(skill.casefold(), user_skill.casefold()) for user_skill in skills)
    ]
    if missing_skills:
        reasons.append(f"Özette profilde görünmeyen beceriler: {', '.join(missing_skills[:5])}.")
    if not matched_skills and skills:
        reasons.append("Kısa arama özeti beceri uyumunu doğrulamak için yeterli bilgi içermiyor.")
    reasons.append("Puan yalnızca arama sonucu başlığı ve kısa özetine göre yaklaşık hesaplandı.")

    return {
        "company": company or "Belirtilmemiş",
        "position": title,
        "city": city or "Belirtilmemiş",
        "work_mode": work_mode or "Belirtilmemiş",
        "salary": salary_match.group(0) if salary_match else "Belirtilmemiş",
        "listing_date": published or "Belirtilmemiş",
        "deadline": deadline or "Belirtilmemiş",
        "fit_score": max(0, min(100, score)),
        "fit_reason": " ".join(reasons),
        "original_url": url,
        "application_status": "Yeni",
        "source": urlparse(url).hostname or "",
    }


def evaluate_jobs(results: list[dict[str, str]], profile_data: dict[str, Any]) -> list[dict[str, Any]]:
    evaluated = [evaluate_job(result, profile_data) for result in results]
    jobs = [job for job in evaluated if job is not None]
    return sorted(jobs, key=lambda job: job["fit_score"], reverse=True)


def _contains(text: str, phrase: str) -> bool:
    normalized_text = text.casefold()
    normalized_phrase = phrase.casefold().strip()
    return bool(
        normalized_phrase
        and re.search(rf"(?<!\w){re.escape(normalized_phrase)}(?!\w)", normalized_text, flags=re.UNICODE)
    )


def _token_overlap(role: str, title: str) -> bool:
    ignored = {"and", "or", "the", "of", "ve", "ile", "uzman", "developer", "engineer"}
    role_tokens = {token for token in re.findall(r"\w+", role.casefold()) if len(token) > 2 and token not in ignored}
    title_tokens = set(re.findall(r"\w+", title.casefold()))
    return bool(role_tokens & title_tokens)


def _prefers_remote(value: str | None) -> bool:
    if not value:
        return False
    normalized = value.casefold()
    return any(term in normalized for term in ("evet", "yes", "remote", "uzaktan", "açığım"))


def _remote_preference(value: str | None) -> bool | None:
    if not value:
        return None
    normalized = value.casefold()
    if any(term in normalized for term in ("farketmez", "fark etmez", "either", "no preference")):
        return None
    if any(term in normalized for term in ("hayır", "hayir", "no", "ofisten", "onsite")):
        return False
    if _prefers_remote(value):
        return True
    return None


def _work_mode(text: str) -> str | None:
    if any(term in text for term in ("hibrit", "hybrid")):
        return "Hibrit"
    if any(term in text for term in ("uzaktan", "remote", "work from home")):
        return "Uzaktan"
    if any(term in text for term in ("ofiste", "on-site", "onsite", "office-based")):
        return "Ofisten"
    return None


def _employment_type_match(preference: str, text: str) -> bool | None:
    normalized = preference.casefold()
    if any(term in normalized for term in ("ikisi", "both", "farketmez", "fark etmez")):
        return None
    if any(term in normalized for term in ("staj", "intern")):
        return any(term in text for term in ("staj", "intern", "internship"))
    if any(term in normalized for term in ("tam zaman", "full-time", "full time")):
        return any(term in text for term in ("tam zaman", "full-time", "full time"))
    if any(term in normalized for term in ("yarı zaman", "part-time", "part time")):
        return any(term in text for term in ("yarı zaman", "part-time", "part time"))
    return None


def _city_from_text(text: str) -> str | None:
    cities = (
        "İstanbul", "Ankara", "İzmir", "Bursa", "Antalya", "Eskişehir", "Kocaeli",
        "Konya", "Adana", "Gaziantep", "Mersin", "Sakarya", "Kayseri", "Trabzon",
    )
    return next((city for city in cities if _contains(text, city)), None)


def _company_from_title(title: str) -> str | None:
    match = re.search(r"\s+(?:at|@)\s+([^|–—-]+)", title, flags=re.IGNORECASE)
    return match.group(1).strip(" -|") if match else None


def _deadline_from_text(text: str) -> str | None:
    for match in DATE_PATTERN.finditer(text):
        prefix = text[max(0, match.start() - 40):match.start()].casefold()
        if any(term in prefix for term in ("son başvuru", "başvuru tarihi", "deadline", "apply by", "apply before")):
            return _format_date(match.group(1))
    return None


def _format_date(value: str) -> str | None:
    if not value:
        return None
    candidate = value[:10]
    try:
        parsed = date.fromisoformat(candidate)
    except ValueError:
        parts = re.fullmatch(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", candidate)
        if parts:
            try:
                parsed = date(int(parts.group(3)), int(parts.group(2)), int(parts.group(1)))
            except ValueError:
                return None
        else:
            try:
                parsed = parsedate_to_datetime(value).date()
            except (TypeError, ValueError, OverflowError):
                return None
    return parsed.isoformat()


def _is_web_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname) and not parsed.username and not parsed.password


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value.strip() for value in values if isinstance(value, str) and value.strip()))
