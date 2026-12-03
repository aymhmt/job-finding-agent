# Personal Job Agent (V0.1–V0.6)

Türkçe arayüzlü kişisel CV ve iş arama asistanı. CV yükleme/analizi, eksik tercihleri sırayla tamamlama, Tavily Search API üzerinden ilan arama, profille eşleştirip puanlama ve başvuru durumlarını tabloda izleme özelliklerini içerir.

## Kurulum ve çalıştırma

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
streamlit run app.py
```

Uygulama yerel SQLite ile API anahtarı olmadan da açılır. Tavily, OpenAI veya Supabase kullanacaksan `.env` dosyasındaki ilgili değişkenleri doldur. Supabase tablolarını önce [supabase_migration.sql](./supabase_migration.sql) dosyasındaki SQL ile SQL Editor'de oluştur.

Profil ve ilanlar, Supabase yapılandırılmışsa orada; aksi halde `data/job_agent.sqlite3` içinde saklanır. Yerel veritabanı ve `.env` Git tarafından yok sayılır.

## Ücretsiz iş ilanı arama

- [Tavily hesabı oluştur](https://app.tavily.com/home) ve API anahtarını al. Tavily'in [ücretsiz planı](https://www.tavily.com/pricing) şu anda ayda 1.000 API kredisi ve kredi kartı gerektirmeyen kayıt sunuyor; temel arama isteği 1 kredi kullanıyor. Plan koşulları değişebilir.
- Anahtarı uygulamayı başlatmadan önce `TAVILY_API_KEY` ortam değişkeni olarak tanımla. Örnek: `export TAVILY_API_KEY="TAVILY_API_ANAHTARIN"`.
- Uygulama Tavily Search API kullanır; ilan sitelerini doğrudan taramaz.
- Arama öncesi arayüzde ayrıca izin verilir. Sorguda hedef pozisyon, konum, birkaç beceri ve tercihler kullanılabilir; ad, iletişim bilgisi ve CV'nin tam metni arama sağlayıcısına gönderilmez.
- İlan aramasında profilindeki pozisyonlardan seçim yapabilir, özel unvanlar ve ek terimler girebilir; yayın tarihini tümü, son 24 saat, hafta, ay veya yıl olarak filtreleyebilirsin.
- Sonuçlar profilin becerileri, hedef pozisyonu, eğitimi, konumu ve çalışma tercihleriyle yaklaşık puanlanır. Puan ve açıklama yalnızca API'nin başlık/kısa açıklamasına dayanır; eksik bilgiler ve başvuru koşulları orijinal ilanda doğrulanmalıdır.
- İlanlar Supabase'de tutulur. Tablo üzerinden başvuru durumu güncellenebilir.

## CV analizi ve gizlilik

- PDF, DOCX, DOC ve TXT kabul edilir (en fazla 10 MB). Metin tabanlı olmayan/taranmış PDF'ler için OCR henüz desteklenmez.
- Analiz varsayılan olarak yerel kurallarla yapılır. OpenAI analizi için `OPENAI_API_KEY` tanımla ve arayüzde CV metnini API'ye göndermeyi ayrıca onayla.
- Eski `.doc` dosyalarını okumak için `antiword` sistem aracı gerekir. Kurulu değilse DOCX veya PDF olarak dışa aktarıp yükle.
- Yüklenen dosyanın kendisi diske kaydedilmez. CV'den çıkarılan metin ve profil bilgileri, seçili depolama sağlayıcısında (Supabase veya yerel SQLite) saklanır. CV metnini OpenAI'a göndermek için arayüzde ayrıca onay gerekir.

## Testler

```bash
pytest
```

## Depolama

Uygulama varsayılan olarak proje içindeki `data/job_agent.sqlite3` dosyasını kullanır.
`.env` dosyasına Supabase bilgileri eklenirse veriler Supabase'e kaydedilir; bağlantı başarısız olursa uygulama otomatik olarak yerel SQLite deposuna geçer.
