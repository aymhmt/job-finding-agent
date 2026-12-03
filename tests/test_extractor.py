from job_agent.extractor import _extract_locally


def test_local_extraction_reads_sections_and_does_not_guess_absent_data():
    text = """Ada Lovelace
Eğitim
Ankara Üniversitesi, Bilgisayar Mühendisliği, öğrenimine devam ediyor
Teknik Beceriler
Python, React
Projeler
- Veri analizi uygulaması
Kariyer Hedefi
Veri alanında çalışmak
"""
    profile = _extract_locally(text)

    assert profile["full_name"] == "Ada Lovelace"
    assert profile["education"][0]["field"] == "Bilgisayar Mühendisliği"
    assert profile["programming_languages"] == ["Python"]
    assert profile["frameworks_libraries"] == ["React"]
    assert profile["projects"] == ["Veri analizi uygulaması"]
    assert profile["career_goals"] == "Veri alanında çalışmak"
    assert profile["preferences"]["locations"] == []
    assert profile["preferences"]["salary_expectation"] is None


def test_detects_conflicting_graduation_statements():
    profile = _extract_locally("Eğitim\nMezun oldu. Öğrenimine devam ediyor.")

    assert profile["conflicts"]
    assert profile["conflicts"][0]["field"] == "education.graduation_status"


def test_local_extraction_reads_contact_education_and_experience():
    text = """Zeynep Kaya
zeynep.kaya@example.com | +90 532 123 45 67 | İstanbul
linkedin.com/in/zeynepkaya | github.com/zeynepkaya
Özgeçmiş

Profil
Veri odaklı yazılım mühendisliği mezunu.

Eğitim
İTÜ, Yazılım Mühendisliği, Lisans, 2022 - 2026

İş Deneyimi
2024 - 2026 Data Engineer - Acme Labs
Python, SQL, Apache Kafka ve PostgreSQL

Beceriler
Docker, Git, FastAPI
"""
    profile = _extract_locally(text)

    assert profile["full_name"] == "Zeynep Kaya"
    assert profile["email"] == "zeynep.kaya@example.com"
    assert profile["phone"]
    assert profile["location"] == "İstanbul"
    assert profile["linkedin"] == "linkedin.com/in/zeynepkaya"
    assert profile["github"] == "github.com/zeynepkaya"
    assert profile["education"][0]["institution"] == "İTÜ"
    assert profile["education"][0]["field"] == "Yazılım Mühendisliği"
    assert profile["education"][0]["degree"] == "Lisans"
    assert profile["education"][0]["graduation_date"] == "2022-2026"
    assert "Python" in profile["programming_languages"]
    assert "PostgreSQL" in profile["technical_skills"]


def test_local_extraction_preserves_uppercase_job_and_school_headings():
    text = """HAKKIMDA
Veri bilimi ve yapay zekâ alanında yeni mezun bilgisayar mühendisiyim.
İki adet bitirme projesi teslim ettim.
İŞ DENEYİMİ
DATA ANALYST İNTERN
Point Data Solutions
Eylül 2026 – Ekim 2026
ETL, müşteri segmentasyonu ve RAG sistemi geliştirdim.
EĞİTİM
KARAMANOĞLU
MEHMETBEY ÜNİVERSİTESİ
Bilgisayar Mühendisliği
2022 – 2026
BECERİLER
Python, SQL, Machine Learning, Power BI, Apache Spark
SERTİFİKALAR: SQL Servisleri, Veri Analizi
DİLLER: İngilizce (B1)
"""
    profile = _extract_locally(text)

    assert profile["summary"].startswith("Veri bilimi ve yapay zekâ alanında yeni mezun bilgisayar mühendisiyim.")
    assert len(profile["internships"]) == 1
    assert "DATA ANALYST İNTERN" in profile["internships"][0]
    assert "ETL, müşteri segmentasyonu" in profile["internships"][0]
    assert not profile["work_experience"]
    assert len(profile["education"]) == 1
    assert profile["education"][0]["institution"] == "KARAMANOĞLU MEHMETBEY ÜNİVERSİTESİ"
    assert profile["education"][0]["field"] == "Bilgisayar Mühendisliği"
    assert profile["education"][0]["graduation_date"] == "2022–2026"
    assert "Machine Learning" in profile["technical_skills"]
    assert profile["projects"] == ["İki bitirme projesi (CV'de proje adları ve açıklamaları belirtilmemiş)."]
    assert profile["certificates"] == ["SQL Servisleri", "Veri Analizi"]
    assert profile["languages"] == ["İngilizce (B1)"]
