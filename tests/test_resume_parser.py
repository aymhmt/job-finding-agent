from io import BytesIO

from docx import Document

from job_agent.resume_parser import ResumeParseError, extract_text


def test_extracts_text_from_txt_with_turkish_characters():
    assert extract_text("cv.txt", "Özgeçmiş\nPython".encode()) == "Özgeçmiş\nPython"


def test_extracts_text_from_docx():
    document = Document()
    document.add_paragraph("Ada Lovelace")
    document.add_paragraph("Python geliştirici")
    output = BytesIO()
    document.save(output)

    assert "Ada Lovelace" in extract_text("cv.docx", output.getvalue())


def test_rejects_unsupported_and_empty_files():
    try:
        extract_text("cv.rtf", b"data")
    except ResumeParseError as exc:
        assert "Desteklenmeyen" in str(exc)
    else:
        raise AssertionError("Unsupported extension should fail")

    try:
        extract_text("cv.txt", b"")
    except ResumeParseError as exc:
        assert "boş" in str(exc)
    else:
        raise AssertionError("Empty file should fail")
