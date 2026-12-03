from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from job_agent.config import get_openai_api_key
from job_agent.database import DatabaseError, SupabaseStore
from job_agent.extractor import extract_profile
from job_agent.job_search import (
    JOB_SOURCE_DOMAINS,
    JobSearchError,
    evaluate_jobs,
    search_tavily,
    suggested_positions,
)
from job_agent.profile import LIST_FIELDS, normalize_profile, parse_profile_json
from job_agent.resume_parser import SUPPORTED_EXTENSIONS, extract_text

PREFERENCE_QUESTIONS = (
    ("locations", "Hangi şehirlerde çalışabilirsin?", "Birden fazla şehir varsa virgülle ayır."),
    ("remote", "Uzaktan çalışmaya açık mısın?", "Örn. Evet, hayır, hibrit veya fark etmez."),
    ("desired_positions", "Hangi pozisyonlarda çalışmak istiyorsun?", "Pozisyon adlarını virgülle ayır."),
    ("employment_type", "Staj mı, tam zamanlı iş mi arıyorsun?", "Örn. staj, tam zamanlı veya ikisi de."),
    ("salary_expectation", "Maaş beklentin nedir?", "İstersen aralık ve para birimi belirtebilirsin."),
    ("industries", "Özellikle çalışmak istediğin sektörler var mı?", "Sektörleri virgülle ayırabilir veya yok yazabilirsin."),
    ("excluded_job_types", "Kesinlikle istemediğin iş türleri var mı?", "Yoksa yok yazabilirsin."),
)
PREFERENCE_LIST_FIELDS = {"locations", "desired_positions", "industries", "excluded_job_types"}
APPLICATION_STATUSES = ("Yeni", "İnceleniyor", "Başvuruldu", "Mülakat", "Teklif", "Reddedildi", "İlgilenmiyorum")

FIELD_LABELS = {
    "technical_skills": "Teknik beceriler",
    "programming_languages": "Programlama dilleri",
    "frameworks_libraries": "Framework ve kütüphaneler",
    "projects": "Projeler",
    "work_experience": "İş deneyimleri",
    "internships": "Staj deneyimleri",
    "certificates": "Sertifikalar",
    "languages": "Yabancı diller",
    "expertise_areas": "Uzmanlık alanları",
}


def load_css() -> None:
    css_path = Path(__file__).parent / "assets" / "style.css"
    if css_path.exists():
        st.markdown(f"<style>{css_path.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def comma_list(value: str) -> list[str]:
    return list(dict.fromkeys(item.strip() for item in value.split(",") if item.strip()))


def education_to_lines(education: list[dict[str, Any]]) -> str:
    return "\n".join(
        " | ".join(
            str(item.get(key) or "")
            for key in ("institution", "field", "degree", "graduation_status", "graduation_date")
        ).strip(" |")
        for item in education
    )


def education_from_line(line: str) -> dict[str, str | None]:
    parts = [part.strip() or None for part in line.split("|")]
    parts += [None] * (5 - len(parts))
    return dict(zip(("institution", "field", "degree", "graduation_status", "graduation_date"), parts[:5]))


def next_preference(profile: dict[str, Any], skipped: set[str]) -> tuple[str, str, str] | None:
    preferences = profile["preferences"]
    for key, question, hint in PREFERENCE_QUESTIONS:
        value = preferences.get(key)
        missing = not value if isinstance(value, (str, list, type(None))) else False
        if missing and key not in skipped:
            return key, question, hint
    return None


@st.cache_resource
def get_store() -> SupabaseStore:
    return SupabaseStore()


def save_profile(profile: dict[str, Any], resume_text: str = "") -> bool:
    try:
        get_store().save_profile(profile, resume_text)
        return True
    except DatabaseError as exc:
        st.error(f"Kayıt işlemi başarısız: {exc}")
        return False


def save_jobs(jobs: list[dict[str, Any]]) -> bool:
    try:
        get_store().save_jobs(jobs)
        return True
    except DatabaseError as exc:
        st.error(f"İlanlar kaydedilemedi: {exc}")
        return False


def profile_completion(profile: dict[str, Any]) -> int:
    preferences = profile["preferences"]
    checks = [
        bool(profile["full_name"]),
        bool(profile["education"]),
        bool(profile["technical_skills"] or profile["programming_languages"]),
        bool(preferences["desired_positions"]),
        bool(preferences["locations"]),
        bool(preferences["remote"]),
        bool(preferences["employment_type"]),
    ]
    return round(sum(checks) / len(checks) * 100)


st.set_page_config(page_title="Personal Job Agent", page_icon="🧭", layout="wide")
load_dotenv(Path(__file__).parent / ".env")
load_css()

if "profile_draft" not in st.session_state:
    loaded_profile = None
    loaded_jobs = []
    try:
        store = get_store()
        loaded_profile = store.load_profile()
        loaded_jobs = store.load_jobs()
        st.session_state.storage_label = store.storage_label
    except DatabaseError as exc:
        st.session_state.storage_label = "Yerel SQLite"
        st.warning(f"Bulut depolama kullanılmadı; yerel depoya geçiliyor. {exc}")
    if loaded_profile:
        resume_text = loaded_profile.pop("_resume_text", "")
        st.session_state.profile_draft = normalize_profile(loaded_profile)
        st.session_state.resume_text = resume_text
    else:
        st.session_state.profile_draft = normalize_profile({})
        st.session_state.resume_text = ""
    st.session_state.job_listings = loaded_jobs
    st.session_state.skipped_preferences = set()

profile = st.session_state.profile_draft
completion = profile_completion(profile)

with st.sidebar:
    st.markdown('<div class="brand-mark">PJA</div>', unsafe_allow_html=True)
    st.markdown("### Personal Job Agent")
    st.caption("CV odaklı kariyer asistmanı")
    st.progress(completion)
    st.caption(f"Profil tamamlanma: %{completion}")
    st.divider()
    st.markdown("**ANA MENÜ**")
    active_page = st.radio(
        "Sayfa seç",
        options=["CV & başlangıç", "Profilim", "İş ilanları"],
        captions=["CV analizi ve genel bakış", "Bilgilerin ve tercihlerin", "Fırsatları keşfet ve takip et"],
        label_visibility="collapsed",
        key="active_page",
    )
    st.divider()
    st.markdown("**Depolama**")
    st.caption(st.session_state.get("storage_label", "Yerel SQLite"))
    openai_enabled = bool(get_openai_api_key())
    tavily_enabled = bool(os.getenv("TAVILY_API_KEY") or os.getenv("Tavily_Api_Key"))
    st.markdown(f"{'🟢' if openai_enabled else '⚪'} OpenAI  {'Hazır' if openai_enabled else 'Yerel analiz'}")
    st.markdown(f"{'🟢' if tavily_enabled else '⚪'} Tavily  {'Hazır' if tavily_enabled else 'Anahtar bekleniyor'}")

page_headers = {
    "CV & başlangıç": ("KARİYER MERKEZİ", "CV & başlangıç", "CV’nizi analiz edin, öne çıkan bilgileri görün ve sonraki adımı belirleyin."),
    "Profilim": ("KİŞİSEL ALANINIZ", "Profilim", "Deneyiminizi, becerilerinizi ve iş tercihlerinizi tek bir yerde yönetin."),
    "İş ilanları": ("FIRSATLAR", "İş ilanları", "Size uygun ilanları farklı kaynaklardan keşfedin ve başvurularınızı takip edin."),
}
eyebrow, page_title, page_description = page_headers[active_page]
st.markdown(f'<div class="page-eyebrow">{eyebrow}</div>', unsafe_allow_html=True)
st.title(page_title)
st.caption(page_description)

if active_page == "CV & başlangıç":
    metric_col1, metric_col2, metric_col3, metric_col4 = st.columns(4)
    metric_col1.metric("Profil tamamlanma", f"%{completion}")
    metric_col2.metric("Kaydedilen ilan", len(st.session_state.job_listings))
    metric_col3.metric("Beceri", len(profile["technical_skills"] + profile["programming_languages"]))
    metric_col4.metric("Hedef ünvan", len(profile["preferences"]["desired_positions"]))

    left, right = st.columns([1.15, 1], gap="large")
    with left:
        st.markdown('<div class="section-heading">1. CV yükleyin</div>', unsafe_allow_html=True)
        uploaded_file = st.file_uploader(
            "CV dosyası",
            type=[extension[1:] for extension in SUPPORTED_EXTENSIONS],
            help="PDF, DOCX, DOC veya TXT; en fazla 10 MB.",
        )
        api_key = get_openai_api_key()
        use_openai = st.checkbox(
            "CV metnini analiz için OpenAI'a gönder",
            value=False,
            disabled=not api_key,
            help="Bu seçenek işaretlenmeden analiz tamamen yerel kurallarla yapılır.",
        )
        if not api_key:
            st.caption("OpenAI anahtarı bulunmuyor; yerel analiz kullanılacak.")
        if st.button("CV'yi analiz et", type="primary", use_container_width=True, disabled=uploaded_file is None):
            try:
                cv_text = extract_text(uploaded_file.name, uploaded_file.getvalue())
                extracted = extract_profile(cv_text, api_key if use_openai else None)
                previous_preferences = profile["preferences"]
                if any(previous_preferences.values()):
                    extracted["preferences"] = previous_preferences
                st.session_state.profile_draft = normalize_profile(extracted)
                st.session_state.resume_text = cv_text
                st.session_state.skipped_preferences = set()
                save_profile(st.session_state.profile_draft, cv_text)
                st.success("CV analiz edildi; bulguları inceleyip düzenleyebilirsiniz.")
            except Exception as exc:
                st.error(f"CV analiz edilemedi: {exc}")

    with right:
        st.markdown('<div class="section-heading">2. Profil durumu</div>', unsafe_allow_html=True)
        if st.session_state.resume_text:
            skills = list(dict.fromkeys(profile["technical_skills"] + profile["programming_languages"]))
            st.markdown(f"**{profile.get('full_name') or 'CV profili'}**")
            st.caption("CV'den çıkarılan bilgiler")
            st.progress(completion)
            st.write(f"• %{completion} profil tamamlanma")
            st.write(f"• {len(profile['education'])} eğitim kaydı")
            st.write(f"• {len(skills)} beceri")
            st.write(f"• {len(profile['projects'])} proje")
        else:
            st.info("Analiz edilen bir CV bulunmuyor.")

    if st.session_state.resume_text:
        st.markdown('<div class="section-heading">3. Tercihlerinizi tamamlayın</div>', unsafe_allow_html=True)
        pending = next_preference(profile, st.session_state.skipped_preferences)
        if pending:
            key, question, hint = pending
            st.markdown(f"**{question}**")
            st.caption(hint)
            with st.form(f"preference_{key}"):
                answer = st.text_input("Yanıt")
                submitted = st.form_submit_button("Kaydet ve devam et", type="primary")
                skipped = st.form_submit_button("Şimdilik geç")
            if submitted:
                if answer.strip():
                    profile["preferences"][key] = comma_list(answer) if key in PREFERENCE_LIST_FIELDS else answer.strip()
                    st.session_state.profile_draft = normalize_profile(profile)
                    save_profile(st.session_state.profile_draft, st.session_state.resume_text)
                    st.rerun()
                else:
                    st.warning("Yanıt girin veya soruyu geçin.")
            if skipped:
                st.session_state.skipped_preferences.add(key)
                st.rerun()
        else:
            st.success("Tercihler tamamlandı.")

        with st.expander("Çıkarılan profili JSON olarak incele ve düzenle"):
            with st.form("structured_profile_editor"):
                structured_profile = st.text_area(
                    "Profil JSON",
                    value=json.dumps(profile, ensure_ascii=False, indent=2),
                    height=420,
                )
                apply_structured = st.form_submit_button("Profil değişikliklerini uygula")
            if apply_structured:
                try:
                    parsed_profile = parse_profile_json(structured_profile)
                    updated = normalize_profile(parsed_profile)
                    st.session_state.profile_draft = updated
                    save_profile(updated, st.session_state.resume_text)
                    st.success("Profil güncellendi.")
                except (json.JSONDecodeError, ValueError) as exc:
                    st.error(f"Profil JSON'u uygulanamadı: {exc}")

elif active_page == "Profilim":
    st.markdown('<div class="section-heading">Profil bilgileri</div>', unsafe_allow_html=True)
    with st.form("profile_editor"):
        full_name = st.text_input("Ad ve soyad", value=profile.get("full_name") or "")
        contact_col1, contact_col2 = st.columns(2)
        with contact_col1:
            email = st.text_input("E-posta", value=profile.get("email") or "")
            phone = st.text_input("Telefon", value=profile.get("phone") or "")
        with contact_col2:
            location = st.text_input("Konum", value=profile.get("location") or "")
            linkedin = st.text_input("LinkedIn", value=profile.get("linkedin") or "")
        github = st.text_input("GitHub", value=profile.get("github") or "")
        education_lines = st.text_area("Eğitim", value=education_to_lines(profile["education"]), height=120)
        edited_lists = {
            field: st.text_area(FIELD_LABELS[field], value="\n".join(profile[field]), height=100)
            for field in LIST_FIELDS
        }
        career_goals = st.text_area("Kariyer hedefleri", value=profile.get("career_goals") or "")
        st.markdown("**İş tercihleri**")
        preferences = profile["preferences"]
        preference_inputs = {
            "locations": st.text_input("Şehirler", value=", ".join(preferences["locations"])),
            "remote": st.text_input("Uzaktan çalışma", value=preferences["remote"] or ""),
            "desired_positions": st.text_input("İstenen pozisyonlar", value=", ".join(preferences["desired_positions"])),
            "employment_type": st.text_input("İş türü", value=preferences["employment_type"] or ""),
            "salary_expectation": st.text_input("Maaş beklentisi", value=preferences["salary_expectation"] or ""),
            "industries": st.text_input("Sektörler", value=", ".join(preferences["industries"])),
            "excluded_job_types": st.text_input("İstenmeyen iş türleri", value=", ".join(preferences["excluded_job_types"])),
        }
        submitted_profile = st.form_submit_button("Değişiklikleri kaydet", type="primary")
    if submitted_profile:
        updated = normalize_profile(profile)
        updated["full_name"] = full_name.strip() or None
        updated["email"] = email.strip() or None
        updated["phone"] = phone.strip() or None
        updated["location"] = location.strip() or None
        updated["linkedin"] = linkedin.strip() or None
        updated["github"] = github.strip() or None
        updated["education"] = [education_from_line(line) for line in education_lines.splitlines() if line.strip()]
        for field, value in edited_lists.items():
            updated[field] = [line.strip().lstrip("•*- ") for line in value.splitlines() if line.strip()]
        updated["career_goals"] = career_goals.strip() or None
        for key, value in preference_inputs.items():
            updated["preferences"][key] = comma_list(value) if key in PREFERENCE_LIST_FIELDS else value.strip() or None
        st.session_state.profile_draft = updated
        save_profile(updated, st.session_state.resume_text)
        st.success("Profil kaydedildi.")

elif active_page == "İş ilanları":
    st.markdown('<div class="section-heading">İlan keşfi</div>', unsafe_allow_html=True)
    tavily_api_key = os.getenv("TAVILY_API_KEY") or os.getenv("Tavily_Api_Key")
    date_options = {"Tüm tarihler": None, "Son 24 saat": "day", "Son 1 hafta": "week", "Son 1 ay": "month", "Son 1 yıl": "year"}
    title_options = suggested_positions(profile)
    selected_title_defaults = [
        title for title in profile["preferences"]["desired_positions"]
        if title in title_options
    ][:3]
    with st.form("job_search"):
        selected_positions = st.multiselect(
            "Başvurulabilir pozisyon ünvanları",
            options=title_options,
            default=selected_title_defaults,
            help="Profil, beceriler ve kariyer hedefine göre genişletilmiş ünvan listesi.",
        )
        additional_positions = st.text_input("Ek ünvanlar", placeholder="Junior Data Analyst, BI Developer")
        additional_terms = st.text_input("Ek arama terimleri", placeholder="uzaktan, yeni mezun, Python")
        selected_date = st.selectbox("Yayınlanma tarihi", options=list(date_options))
        selected_sources = st.multiselect(
            "İlan siteleri",
            options=list(JOB_SOURCE_DOMAINS),
            default=["LinkedIn", "Kariyer.net", "İŞKUR", "Techcareer", "Youthall"],
            help="Boş bırakılırsa tüm internet siteleri aranır.",
        )
        result_count = st.select_slider("En fazla ilan sayısı", options=[10, 20, 30, 40, 50], value=30)
        consent = st.checkbox(
            "Arama verilerinin Tavily'e gönderilmesini onaylıyorum.",
            disabled=not tavily_api_key,
        )
        search_submitted = st.form_submit_button("Uygun ilanları ara", type="primary", disabled=not tavily_api_key)
    if not tavily_api_key:
        st.info("Arama için .env dosyanıza TAVILY_API_KEY ekleyin.")
    if search_submitted:
        if not consent:
            st.warning("Aramadan önce gönderim izni vermelisiniz.")
        else:
            try:
                positions = list(dict.fromkeys(selected_positions + comma_list(additional_positions)))
                results = search_tavily(
                    profile,
                    tavily_api_key or "",
                    count=result_count,
                    positions=positions,
                    extra_terms=comma_list(additional_terms),
                    time_range=date_options[selected_date],
                    include_domains=[
                        JOB_SOURCE_DOMAINS[source]
                        for source in selected_sources
                        if source in JOB_SOURCE_DOMAINS
                    ],
                )
                jobs = evaluate_jobs(results, profile)
                st.session_state.job_listings = jobs
                save_jobs(jobs)
                st.success(f"{len(jobs)} uygun ilan bulundu.")
            except JobSearchError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"İlan araması tamamlanamadı: {exc}")

    if st.session_state.job_listings:
        jobs = st.session_state.job_listings
        status_filter = st.pills("Durum filtresi", ["Tümü", *APPLICATION_STATUSES], selection_mode="single", default="Tümü")
        visible_jobs = jobs if status_filter == "Tümü" else [job for job in jobs if job.get("application_status", "Yeni") == status_filter]
        rows = [
            {
                "Şirket": job.get("company", "Belirtilmemiş"),
                "Pozisyon": job.get("position", ""),
                "Şehir": job.get("city", "Belirtilmemiş"),
                "Çalışma": job.get("work_mode", "Belirtilmemiş"),
                "Maaş": job.get("salary", "Belirtilmemiş"),
                "İlan tarihi": job.get("listing_date", "Belirtilmemiş"),
                "Puan": job.get("fit_score", 0),
                "Açıklama": job.get("fit_reason", ""),
                "İlan": job.get("original_url", ""),
                "Durum": job.get("application_status", "Yeni"),
            }
            for job in visible_jobs
        ]
        df = pd.DataFrame(rows)
        edited = st.data_editor(
            df,
            hide_index=True,
            use_container_width=True,
            disabled=[column for column in df.columns if column != "Durum"],
            column_config={
                "Puan": st.column_config.ProgressColumn("Puan", min_value=0, max_value=100, format="%d"),
                "İlan": st.column_config.LinkColumn("İlan", display_text="İlanı aç"),
                "Durum": st.column_config.SelectboxColumn("Durum", options=APPLICATION_STATUSES, required=True),
            },
            key="jobs_editor",
        )
        for row in edited.to_dict(orient="records"):
            for job in jobs:
                if job.get("original_url") == row["İlan"]:
                    job["application_status"] = row["Durum"]
        save_jobs(jobs)
        st.caption("Puanlar kısa arama sonuçlarına göre tahmini hesaplanır; koşulları orijinal ilandan doğrulayın.")
    else:
        st.info("Henüz ilan bulunmuyor. Profilinizi tamamladıktan sonra ilk aramanızı başlatın.")
