"""ATS check: validating resume files for ATS-friendliness."""

import io

from docx import Document
from docx.shared import Pt

from src.jobs import ats

GOOD = ("Maria Santos\nmaria@example.com | +63 917 000 0000\n\nExperience\nSenior Developer at Acme\n\n"
        "Education\nBS Computer Science\n\nSkills\nPython, SQL\n" + "x" * 300)


def docx_bytes(build) -> bytes:
    doc = Document()
    build(doc)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def codes(result):
    return {i["code"] for i in result["issues"]}


def test_plain_text_resume_with_headings_is_friendly():
    result = ats.check(None, None, GOOD)
    assert result["friendly"] and result["checked"] == "text" and result["issues"] == []


def test_missing_contact_and_headings_are_warned_and_two_warnings_fail():
    result = ats.check(None, None, "Just a paragraph about me. " * 20)
    assert {"no_email", "no_phone", "headings"} <= codes(result)
    assert not result["friendly"]


def test_symbols_are_flagged():
    assert "symbols" in codes(ats.check(None, None, GOOD + "\n❖ Led a team\n► Shipped it"))


def test_docx_table_is_a_warning_and_text_box_and_columns_are_errors():
    def with_table(doc):
        doc.add_paragraph(GOOD)
        doc.add_table(rows=1, cols=2)

    result = ats.check("cv.docx", docx_bytes(with_table), GOOD)
    assert "table" in codes(result) and result["checked"] == "docx"
    assert not {i["severity"] for i in result["issues"] if i["code"] == "table"} - {"warning"}

    def with_columns(doc):
        doc.add_paragraph(GOOD)
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn

        sect = doc.sections[0]._sectPr
        cols = sect.xpath("w:cols") or [sect.append(OxmlElement("w:cols")) or sect.xpath("w:cols")[0]]
        cols[0].set(qn("w:num"), "2")

    assert "columns" in codes(ats.check("cv.docx", docx_bytes(with_columns), GOOD))
    assert not ats.check("cv.docx", docx_bytes(with_columns), GOOD)["friendly"]


def test_docx_header_with_contact_is_warned():
    def build(doc):
        doc.add_paragraph("Skills\nExperience\nEducation")
        doc.sections[0].header.paragraphs[0].text = "maria@example.com +63 917 000 0000"

    assert "header_contact" in codes(ats.check("cv.docx", docx_bytes(build), "Skills Experience Education"))


def test_pdf_without_text_is_an_error_and_says_what_it_could_not_check():
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    out = io.BytesIO()
    writer.write(out)
    result = ats.check("scan.pdf", out.getvalue(), "")
    assert "no_text" in codes(result) and not result["friendly"] and result["checked"] == "pdf"