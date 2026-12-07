"""ATS resume renderer: one column, standard headings, no tables or images."""

import io
import re

import pytest
from docx import Document
from pypdf import PdfReader

from src.capabilities.generator.utils import ats_resume as r

SAMPLE = {
    "name": "Maria Santos", "email": "maria@example.com", "phone": "+63 917 000 0000",
    "location": "Makati, PH", "links": ["linkedin.com/in/mariasantos"],
    "summary": "Backend developer with six years of experience.",
    "experience": [{"title": "Senior Developer", "company": "Acme Corp", "location": "Makati",
                    "start": "Jan 2021", "end": "Present",
                    "bullets": ["Led a team of 4 engineers.", "Cut API latency by 40%."]}],
    "education": [{"school": "UP Diliman", "degree": "BS Computer Science", "location": "Quezon City",
                   "start": "2013", "end": "2017", "details": ""}],
    "skills": ["Python", "SQL", "Docker"], "certifications": ["AWS Cloud Practitioner"],
    "projects": [{"name": "Open data API", "description": "Public API for city data.", "bullets": []}],
}


def test_docx_is_one_plain_column_and_complete():
    doc = Document(io.BytesIO(r.render_docx(r.ResumeData(**SAMPLE))))
    assert not doc.tables and not doc.inline_shapes and len(doc.sections) == 1
    assert not any(p.text for p in doc.sections[0].header.paragraphs + doc.sections[0].footer.paragraphs)
    xml = doc.element.xml
    assert "txbxContent" not in xml and not re.search(r'w:cols[^>]*w:num="[2-9]', xml)
    headings = [p.text for p in doc.paragraphs if p.style.name == "Heading 1"]
    assert headings == ["Summary", "Experience", "Education", "Skills", "Certifications", "Projects"]
    text = "\n".join(p.text for p in doc.paragraphs)
    for needle in ("Maria Santos", "maria@example.com", "Acme Corp", "Led a team of 4 engineers.", "Python, SQL, Docker"):
        assert needle in text
    assert [p.text for p in doc.paragraphs if p.style.name == "List Bullet"][:2] == ["Led a team of 4 engineers.", "Cut API latency by 40%."]


def test_empty_sections_are_left_out_and_text_matches_order():
    data = r.ResumeData(name="Ana Cruz", skills=["Excel"])
    doc = Document(io.BytesIO(r.render_docx(data)))
    assert [p.text for p in doc.paragraphs if p.style.name == "Heading 1"] == ["Skills"]
    assert r.to_text(data).splitlines()[0] == "Ana Cruz"


def test_pdf_has_extractable_text_and_refuses_non_latin1():
    pdf = r.render_pdf(r.ResumeData(**SAMPLE))
    assert pdf.startswith(b"%PDF")
    text = "".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)
    assert "Acme Corp" in text and "Cut API latency by 40%." in text
    with pytest.raises(ValueError, match="DOCX"):
        r.render_pdf(r.ResumeData(name="山田 太郎"))


def test_dates_sit_beside_the_title_in_docx_and_pdf():
    data = r.ResumeData(**SAMPLE)
    doc = Document(io.BytesIO(r.render_docx(data)))
    assert "Senior Developer\tJan 2021 - Present" in [p.text for p in doc.paragraphs]
    text = "".join(page.extract_text() for page in PdfReader(io.BytesIO(r.render_pdf(data))).pages)
    assert text.index("Senior Developer") < text.index("Jan 2021 - Present") < text.index("Acme Corp, Makati")


def test_limits_unknown_fields_and_file_name():
    with pytest.raises(ValueError):
        r.ResumeData(name="x", unknown="y")
    with pytest.raises(ValueError):
        r.ResumeData(name="x", skills=["a"] * 61)
    assert r.ResumeData(name=" Ana\x00 Cruz ").name == "Ana Cruz"
    assert r.file_name(r.ResumeData(name="Ana Dela Cruz!"), "docx") == "Ana_Dela_Cruz_Resume.docx"
