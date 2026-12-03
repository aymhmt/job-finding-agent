from __future__ import annotations

import json
import re
from typing import Any

from .profile import normalize_profile

SKILL_TERMS = {
    "programming_languages": (
        "Python", "Java", "JavaScript", "TypeScript", "C++", "C#", "C", "Go", "Golang",
        "Ruby", "PHP", "Swift", "Kotlin", "Rust", "SQL", "R", "MATLAB", "Scala", "Dart",
        "Kotlin", "Objective-C", "Perl", "Shell", "Bash",
    ),
    "frameworks_libraries": (
        "React", "Angular", "Vue", "Next.js", "Node.js", "Django", "Flask", "FastAPI",
        "Spring", "Spring Boot", "ASP.NET", "Express", "TensorFlow", "PyTorch", "Pandas",
        "NumPy", "scikit-learn", ".NET", "Laravel", "Tailwind", "Bootstrap", "Hibernate",
        "Redux", "OpenAI", "Hugging Face",
    ),
    "technical_skills": (
        "Docker", "Kubernetes", "AWS", "Azure", "GCP", "Git", "Linux", "PostgreSQL",
        "MySQL", "MongoDB", "Redis", "Power BI", "Tableau", "Figma", "Excel", "GitHub",
        "GitLab", "Jira", "Confluence", "Terraform", "Ansible", "CI/CD", "REST API",
        "GraphQL", "Apache Kafka", "Snowflake", "Databricks", "Airflow", "ELT", "ETL",
        "Machine Learning", "Deep Learning", "Data Analysis", "Data Science",
        "Data Visualization", "Data Warehousing", "Data Modeling", "Feature Engineering",
        "Anomaly Detection", "DAX", "RAG", "Backend Development", "GitHub Actions",
        "Apache Spark", "dbt", "Agile/Scrum", "SDLC", "Churn Analysis",
        "Customer Segmentation", "Data Pipeline", "Natural Language to SQL",
    ),
}

SECTION_ALIASES = {
    "education": ("eğitim", "education", "akademik"),
    "technical_skills": ("teknik beceriler", "technical skills", "skills", "beceriler", "yetkinlikler", "yetenekler", "competencies"),
    "projects": ("projeler", "projects", "kişisel projeler"),
    "work_experience": ("iş deneyimi", "deneyim", "work experience", "employment", "professional experience", "kariyer deneyimi"),
    "internships": ("staj", "internship", "internships"),
    "certificates": ("sertifika", "sertifikalar", "certification", "certificates"),
    "languages": ("yabancı dil", "diller", "dil", "languages"),
    "career_goals": ("kariyer hedef", "kariyer hedefi", "kariyer amacı", "career objective", "career goals", "career aspiration"),
    "summary": ("profil özeti", "profil", "profile summary", "professional summary", "hakkımda", "hakkimda", "about"),
}


def extract_profile(text: str, api_key: str | None = None) -> dict[str, Any]:
    """Analyze CV text locally by default; send it to OpenAI only with an explicit key."""
    if api_key:
        return _extract_with_openai(text, api_key)
    return _extract_locally(text)


def _extract_with_openai(text: str, api_key: str) -> dict[str, Any]:
    from openai import OpenAI

    client = OpenAI(api_key=api_key, timeout=30)
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        response_format={"type": "json_object"},
        messages=[
            {
                "role": "system",
                "content": (
                    "Profesyonel bir CV bilgi çıkarma motorusun. Metinde açıkça bulunmayan bilgi uydurma; "
                    "belirsiz alanları null veya boş liste yap. Ad, e-posta, telefon ve profilleri yalnızca "
                    "CV'de açıkça verilmişse çıkar. Eğitimleri kurum, bölüm, derece, mezuniyet durumu ve tarih "
                    "alanlarıyla ayrı nesneler halinde dön. Deneyim ve projeleri anlamlı, kısa metinler halinde "
                    "tekilleştirilmiş listelerde tut. Çelişkileri conflicts alanında field, values ve question "
                    "alanlarıyla belirt. İş tercihlerini yalnızca CV'de açıkça ifade edilmişse preferences alanına koy. "
                    "Yalnızca JSON nesnesi döndür."
                ),
            },
            {"role": "user", "content": text[:30000]},
        ],
    )
    content = response.choices[0].message.content
    if not content:
        raise ValueError("OpenAI boş analiz sonucu döndürdü.")
    return normalize_profile(json.loads(content))


def _extract_locally(text: str) -> dict[str, Any]:
    profile = normalize_profile({})
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if lines and _looks_like_name(lines[0]):
        profile["full_name"] = lines[0]

    normalized_text = text.casefold()
    profile["email"] = _extract_email(text)
    profile["phone"] = _extract_phone(text)
    profile["linkedin"] = _extract_url(text, "linkedin")
    profile["github"] = _extract_url(text, "github")
    profile["location"] = _extract_location(text)
    for field, terms in SKILL_TERMS.items():
        profile[field] = [term.strip() for term in terms if _contains_term(normalized_text, term.strip())]
    profile["technical_skills"] = _unique(
        profile["technical_skills"] + profile["frameworks_libraries"] + profile["programming_languages"]
    )

    sections = _read_sections(lines)
    for section, target in (("projects", "projects"), ("certificates", "certificates"), ("languages", "languages")):
        profile[target] = _split_extracted_items(sections.get(section, []))
    for experience in _experience_records(sections.get("work_experience", [])):
        if any(term in _normalize_for_match(experience) for term in ("intern", "staj")):
            profile["internships"].append(experience)
        else:
            profile["work_experience"].append(experience)
    profile["education"] = _education_entries(sections.get("education", []))
    if not profile["projects"] and re.search(
        r"\b(?:iki|two)\s+(?:adet\s+)?(?:bitirme|capstone)\s+proje",
        _normalize_for_match(text),
    ):
        profile["projects"] = ["İki bitirme projesi (CV'de proje adları ve açıklamaları belirtilmemiş)."]
    goals = sections.get("career_goals", [])
    if goals:
        profile["career_goals"] = " ".join(goals)
    summary = sections.get("summary", [])
    if summary:
        profile["summary"] = " ".join(summary)
        if any(term in _normalize_for_match(profile["summary"]) for term in ("yeni mezun", "fresh graduate")):
            for entry in profile["education"][:1]:
                entry["graduation_status"] = entry["graduation_status"] or "Mezun"
    career_text = sections.get("career_goals", [])
    if career_text:
        profile["career_goals"] = " ".join(career_text)
    elif profile["summary"]:
        goal = re.search(
            r"[^.!?]*(?:gelecekte|hedefliyorum|istiyorum|amaçlıyorum)[^.!?]*[.!?]?",
            profile["summary"],
            flags=re.IGNORECASE,
        )
        if goal:
            profile["career_goals"] = goal.group(0).strip()
    profile["expertise_areas"] = _unique(
        profile["frameworks_libraries"]
        + profile["programming_languages"]
        + [
            skill for skill in profile["technical_skills"]
            if any(term in _normalize_for_match(skill) for term in (
                "data science", "machine learning", "deep learning", "data analysis",
                "data visualization", "data modeling", "feature engineering",
                "anomaly detection", "churn analysis", "customer segmentation", "rag",
            ))
        ]
    )

    if _has_both_graduation_states(normalized_text):
        profile["conflicts"].append(
            {
                "field": "education.graduation_status",
                "values": ["mezun", "öğrenimine devam ediyor"],
                "question": "CV'de mezuniyet durumu için birbiriyle çelişen ifadeler var. Güncel durumun nedir?",
            }
        )
    return profile


def _read_sections(lines: list[str]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines:
        inline_section = _inline_section(line)
        if inline_section:
            current, value = inline_section
            result.setdefault(current, [])
            if value:
                result[current].append(value)
            continue
        heading = _section_for(line)
        if heading:
            current = heading
            result.setdefault(current, [])
        elif current:
            result[current].append(line.lstrip("•*- \t"))
    return result


def _inline_section(line: str) -> tuple[str, str] | None:
    normalized = _normalize_for_match(line).strip()
    for section, aliases in SECTION_ALIASES.items():
        for alias in sorted(aliases, key=len, reverse=True):
            match = re.match(rf"^{re.escape(alias)}\s*[:：]\s*(.*)$", normalized)
            if match:
                separator = re.search(r"[:：]", line)
                value = line[separator.end():].strip() if separator else ""
                return section, value
    return None


def _split_extracted_items(lines: list[str]) -> list[str]:
    return _unique(
        [
            item.strip().lstrip("•*- ")
            for line in lines
            for item in re.split(r"[,;،]\s*", line)
            if item.strip().lstrip("•*- ")
        ]
    )


def _experience_records(lines: list[str]) -> list[str]:
    records: list[str] = []
    current: list[str] = []
    has_title_heading = False
    for line in lines:
        is_title_heading = _is_uppercase_heading(line) and not _section_for(line) and len(line) <= 55
        if is_title_heading:
            has_title_heading = True
            if current and not _is_uppercase_heading(current[-1]):
                records.append(" ".join(current))
                current = []
        current.append(line.strip())
    if current:
        records.append(" ".join(current))
    return records if has_title_heading else ([" ".join(lines)] if lines else [])


def _section_for(line: str) -> str | None:
    cleaned = re.sub(r"[:：\s]+$", "", _normalize_for_match(line)).strip()
    if len(cleaned) > 60:
        return None
    for section, aliases in SECTION_ALIASES.items():
        if any(cleaned == alias or cleaned.startswith(alias + " ") for alias in aliases):
            return section
    return None


def _looks_like_section_heading(line: str) -> bool:
    original = line.strip()
    cleaned = original.rstrip(":：")
    words = cleaned.split()
    return (
        len(words) <= 5
        and len(cleaned) <= 45
        and bool(cleaned)
        and (cleaned.isupper() or original.endswith((":", "：")))
    )


def _education_entry(line: str) -> dict[str, str | None]:
    lowered = _normalize_for_match(line)
    status = None
    if any(term in lowered for term in ("mezun", "graduated", "degree awarded")):
        status = "Mezun"
    elif any(term in lowered for term in ("devam", "ongoing", "expected", "öğrenci")):
        status = "Devam ediyor"
    field = None
    field_aliases = (
        ("bilgisayar mühendisliği", "Bilgisayar Mühendisliği"),
        ("computer science", "Computer Science"),
        ("computer engineering", "Computer Engineering"),
        ("yazılım mühendisliği", "Yazılım Mühendisliği"),
        ("software engineering", "Software Engineering"),
        ("data science", "Data Science"),
        ("endüstri mühendisliği", "Endüstri Mühendisliği"),
        ("elektrik elektronik", "Elektrik Elektronik"),
        ("elektrik-elektronik", "Elektrik-Elektronik"),
        ("işletme", "İşletme"),
    )
    for term, label in field_aliases:
        if term in lowered:
            field = label
            break

    institution = line
    degree = None
    graduation_date = None
    parts = [part.strip() for part in re.split(r"\s*[|,]\s*", line) if part.strip()]
    if len(parts) >= 2:
        institution = parts[0]
    elif " - " in line:
        parts = [part.strip() for part in line.split(" - ", 1)]
        institution = parts[0]

    degree_match = re.search(
        r"\b(lisans|önlisans|yüksek lisans|doktora|bachelor(?:'?s)?|master(?:'?s)?|associate|phd)\b",
        line,
        flags=re.IGNORECASE,
    )
    if degree_match:
        degree = degree_match.group(1).strip()

    date_match = re.search(r"\b(20\d{2}|19\d{2})(?:\s*(?:-|–|/)\s*(20\d{2}|19\d{2}))?\b", line)
    if date_match:
        graduation_date = date_match.group(0).replace(" ", "")

    return {
        "institution": institution,
        "field": field,
        "degree": degree.title() if degree else None,
        "graduation_status": status,
        "graduation_date": graduation_date,
    }


def _education_entries(lines: list[str]) -> list[dict[str, str | None]]:
    date_pattern = re.compile(r"\b(?:19|20)\d{2}\s*(?:-|–|/)\s*(?:(?:19|20)\d{2}|present|current)\b", re.IGNORECASE)
    date_indexes = [index for index, line in enumerate(lines) if date_pattern.search(line)]
    if not date_indexes:
        return [_education_entry(line) for line in lines]

    entries: list[dict[str, str | None]] = []
    previous_date_index = -1
    for date_index in date_indexes:
        inline_entry = _education_entry(lines[date_index])
        inline_has_details = bool(inline_entry["field"]) or (
            inline_entry["institution"] != lines[date_index].strip()
            and bool(re.search(r"[^\W\d_]", inline_entry["institution"] or "", re.UNICODE))
        )
        if inline_has_details:
            entries.append(inline_entry)
            previous_date_index = date_index
            continue

        lower_bound = max(previous_date_index + 1, date_index - 8)
        field_index = next(
            (
                index
                for index in range(date_index - 1, lower_bound - 1, -1)
                if _education_entry(lines[index])["field"]
            ),
            None,
        )
        anchor = field_index if field_index is not None else date_index
        institution_lines: list[str] = []
        cursor = anchor - 1
        while cursor >= lower_bound and _is_uppercase_heading(lines[cursor]) and len(institution_lines) < 5:
            institution_lines.insert(0, lines[cursor].strip())
            cursor -= 1

        if not institution_lines and field_index is None:
            candidate = lines[date_index - 1].strip() if date_index > lower_bound else ""
            if candidate and not date_pattern.search(candidate):
                institution_lines = [candidate]

        field = _education_entry(lines[field_index])["field"] if field_index is not None else None
        context_lines = lines[max(lower_bound, anchor - 1):date_index + 1]
        context = " ".join(context_lines)
        degree_pattern = r"\b(lisans|önlisans|yüksek lisans|doktora|bachelor(?:'?s)?|master(?:'?s)?|associate|phd)\b"
        degree_match = re.search(degree_pattern, context, flags=re.IGNORECASE)
        if not degree_match and field_index is not None and date_index + 1 < len(lines):
            following = lines[date_index + 1].strip()
            field_name = re.escape(_education_entry(lines[field_index])["field"] or "")
            following_degree = re.match(
                rf"^{field_name}\s+{degree_pattern}",
                following,
                flags=re.IGNORECASE,
            ) if field_name else None
            degree_match = following_degree
        institution = " ".join(institution_lines) or None
        if not degree_match and institution and re.search(r"\blisesi\b", institution, re.IGNORECASE):
            degree = "Lise"
        else:
            degree = degree_match.group(1).strip() if degree_match else None
        status = "Mezun" if re.search(r"\b(mezun|graduated)\b", context, re.IGNORECASE) else None
        entries.append({
            "institution": institution,
            "field": field,
            "degree": degree.title() if degree else None,
            "graduation_status": status,
            "graduation_date": date_pattern.search(lines[date_index]).group(0).replace(" ", ""),
        })
        previous_date_index = date_index
    return entries


def _is_uppercase_heading(line: str) -> bool:
    letters = re.sub(r"[^\w]", "", line, flags=re.UNICODE)
    return bool(letters) and letters == letters.upper()


def _normalize_for_match(value: str) -> str:
    return value.casefold().replace("\u0307", "")


def _looks_like_name(line: str) -> bool:
    lowered = line.casefold()
    if len(line) > 70 or any(char.isdigit() for char in line):
        return False
    if any(term in lowered for term in ("curriculum", "özgeçmiş", "resume", "cv", "@")):
        return False
    words = re.findall(r"[^\W\d_]+", line, flags=re.UNICODE)
    return 2 <= len(words) <= 5 and not _section_for(line)


def _extract_email(text: str) -> str | None:
    match = re.search(r"(?<![\w.-])[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}(?![\w.-])", text, re.IGNORECASE)
    return match.group(0).strip() if match else None


def _extract_phone(text: str) -> str | None:
    match = re.search(
        r"(?<!\d)(?:\+?90[\s.-]*)?(?:0?\s*\(?\d{3}\)?[\s.-]*\d{3}[\s.-]*\d{2}[\s.-]*\d{2})(?!\d)",
        text,
    )
    return re.sub(r"\s+", " ", match.group(0).strip()) if match else None


def _extract_url(text: str, domain: str) -> str | None:
    if domain == "linkedin":
        match = re.search(r"(?:https?://(?:www\.)?linkedin\.com/in/[A-Za-z0-9_-]+|linkedin\.com/in/[A-Za-z0-9_-]+)", text, re.IGNORECASE)
        return match.group(0).rstrip(".,;") if match else None
    match = re.search(
        rf"https?://(?:www\.)?{re.escape(domain)}\.com/[^\s<>)\]]+",
        text,
        re.IGNORECASE,
    )
    if match:
        return match.group(0).rstrip(".,;")
    match = re.search(rf"{re.escape(domain)}\.com/[A-Za-z0-9_.-]+", text, re.IGNORECASE)
    return match.group(0).rstrip(".,;") if match else None


def _extract_location(text: str) -> str | None:
    cities = (
        "İstanbul", "Ankara", "İzmir", "Bursa", "Antalya", "Eskişehir", "Kocaeli",
        "Konya", "Adana", "Gaziantep", "Mersin", "Sakarya", "Kayseri", "Trabzon",
        "Turkey", "Türkiye",
    )
    lowered = text.casefold()
    for city in cities:
        if city.casefold() in lowered:
            return city
    return None


def _contains_term(text: str, term: str) -> bool:
    escaped = re.escape(_normalize_for_match(term))
    normalized_text = _normalize_for_match(text)
    return bool(re.search(rf"(?<!\w){escaped}(?!\w)", normalized_text, flags=re.UNICODE))


def _has_both_graduation_states(text: str) -> bool:
    graduated = any(term in text for term in ("mezun", "graduated", "degree awarded"))
    ongoing = any(term in text for term in ("öğrenimine devam", "devam ediyor", "ongoing", "currently studying"))
    return graduated and ongoing


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))
