from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".doc", ".txt"}
MAX_FILE_SIZE = 10 * 1024 * 1024


class ResumeParseError(ValueError):
    """Raised when a CV cannot be safely read or has no extractable text."""


def extract_text(filename: str, content: bytes) -> str:
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise ResumeParseError("Desteklenmeyen dosya türü. PDF, DOCX, DOC veya TXT yükleyin.")
    if not content:
        raise ResumeParseError("Dosya boş görünüyor.")
    if len(content) > MAX_FILE_SIZE:
        raise ResumeParseError("Dosya boyutu 10 MB sınırını aşıyor.")

    try:
        if extension == ".pdf":
            text = _pdf_text(content)
        elif extension == ".docx":
            text = _docx_text(content)
        elif extension == ".doc":
            text = _doc_text(content)
        else:
            text = _txt_text(content)
    except ResumeParseError:
        raise
    except Exception as exc:
        raise ResumeParseError(f"CV okunamadı: {exc}") from exc

    text = "\n".join(line.strip() for line in text.splitlines()).strip()
    if not text:
        raise ResumeParseError("Dosyadan okunabilir metin çıkarılamadı.")
    return text


def _pdf_text(content: bytes) -> str:
    from io import BytesIO

    from pypdf import PdfReader

    reader = PdfReader(BytesIO(content))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _docx_text(content: bytes) -> str:
    from io import BytesIO

    from docx import Document

    document = Document(BytesIO(content))
    paragraphs = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        paragraphs.extend(cell.text for row in table.rows for cell in row.cells)
    return "\n".join(paragraphs)


def _doc_text(content: bytes) -> str:
    antiword = shutil.which("antiword")
    if not antiword:
        raise ResumeParseError(
            "Eski .doc dosyalarını okumak için antiword gerekli. "
            "Lütfen antiword kurun veya dosyayı DOCX/PDF olarak kaydedip yükleyin."
        )
    with tempfile.NamedTemporaryFile(suffix=".doc") as source:
        source.write(content)
        source.flush()
        result = subprocess.run(
            [antiword, source.name],
            check=False,
            capture_output=True,
            timeout=20,
        )
    if result.returncode != 0:
        details = result.stderr.decode("utf-8", errors="replace").strip()
        raise ResumeParseError(f".doc dosyası çözümlenemedi: {details or 'antiword hata verdi.'}")
    return result.stdout.decode("utf-8", errors="replace")


def _txt_text(content: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1254", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ResumeParseError("TXT dosyasının karakter kodlaması okunamadı.")
