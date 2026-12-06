"""Tests for the ATS resume tool: rendering, offering, and result."""

from __future__ import annotations

import asyncio

import pytest

from src.capabilities.generator.utils.ats_resume import ResumeData
from src.services import downloads, identity_context

# Import the ats_resume module and domain to test the tool's internals
from src.capabilities.generator.utils import ats_resume

# Same sample data used by both ATS resume tests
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


@pytest.fixture(autouse=True)
def isolate_downloads_registry():
    """Give each test a fresh download registry."""
    fresh = downloads.DownloadRegistry()
    original = downloads.registry
    downloads.registry = fresh
    yield fresh
    downloads.registry = original


class TestResumeDataValidation:
    def test_name_is_required(self):
        with pytest.raises(Exception):  # ValidationError
            ResumeData(name="")


class TestRenderAndOffer:
    def test_render_docx_renders_successfully(self):
        data = ResumeData(**SAMPLE)
        result = ats_resume.render_docx(data)
        assert len(result) > 0

    def test_render_pdf_renders_successfully(self):
        data = ResumeData(**SAMPLE)
        result = ats_resume.render_pdf(data)
        assert result.startswith(b"%PDF")

    def test_render_pdf_refuses_non_latin1(self):
        with pytest.raises(ValueError, match="DOCX"):
            ats_resume.render_pdf(ResumeData(name="山田 太郎"))

    def test_render_docx_refuses_invalid_font(self):
        with pytest.raises(ValueError, match="font must be one of"):
            ats_resume.render_docx(ResumeData(name="Test"), font="Comic Sans")


class TestFileNaming:
    def test_file_name_sanitizes_special_chars(self):
        data = ResumeData(name="Anne Dela Cruz!", email="anne@example.com")
        assert ats_resume.file_name(data, "docx") == "Anne_Dela_Cruz_Resume.docx"
        assert ats_resume.file_name(data, "pdf") == "Anne_Dela_Cruz_Resume.pdf"

    def test_file_name_handles_special_only_name(self):
        data = ResumeData(name="---!@#$%")
        # Name sanitizes to "Resume" which becomes "Resume_Resume.docx"
        assert ats_resume.file_name(data, "docx") == "Resume_Resume.docx"


class TestToText:
    def test_to_text_includes_all_fields(self):
        data = ResumeData(name="John Doe", email="john@example.com", phone="555-1234", location="NYC", links=["linkedin.com/in/johndoe"], summary="Test summary.")
        text = ats_resume.to_text(data)
        assert "John Doe" in text
        assert "john@example.com" in text
        assert "555-1234" in text
        assert "NYC" in text
        assert "Test summary." in text

    def test_to_text_skips_empty_sections(self):
        data = ResumeData(name="John Doe", skills=["Python"])
        text = ats_resume.to_text(data)
        assert "SKILLS" in text
        assert "EXPERIENCE" not in text
        assert "EDUCATION" not in text

class TestFormats:
    @pytest.fixture(autouse=True)
    def caller(self, monkeypatch):
        monkeypatch.setattr(identity_context, "current_username", lambda: "alice")

    def _desk(self):
        from src.capabilities.generator import domain
        return domain.desk

    def test_all_four_formats_give_four_downloads(self):
        result = self._desk().ats_resume(ResumeData(**SAMPLE), ["docx", "pdf", "markdown", "html"])
        assert result.formats == ["docx", "pdf", "markdown", "html"]
        assert len(result.download_markers) == 4
        for ext in (".docx", ".pdf", ".md", ".html"):
            assert any(ext in m for m in result.download_markers)

    def test_default_is_docx_and_unknown_format_offers_nothing(self, isolate_downloads_registry, monkeypatch):
        desk = self._desk()
        assert desk.ats_resume(ResumeData(**SAMPLE)).formats == ["docx"]
        offered = []
        monkeypatch.setattr(isolate_downloads_registry, "offer", lambda *a: offered.append(a))
        with pytest.raises(ValueError):
            desk.ats_resume(ResumeData(**SAMPLE), ["docx", "rtf"])
        assert offered == []

    def test_markdown_and_html_escape_and_keep_the_sections(self):
        data = ResumeData(**{**SAMPLE, "name": "A <b>& B"})
        md = ats_resume.render_markdown(data).decode()
        assert md.startswith("# A <b>& B") and "## Experience" in md and "- Led a team of 4 engineers." in md
        html = ats_resume.render_html(data).decode()
        assert "A &lt;b&gt;&amp; B" in html and "<b>&" not in html and "<h2>Skills</h2>" in html
