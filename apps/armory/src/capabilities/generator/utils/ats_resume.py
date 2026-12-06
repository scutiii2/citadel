"""ATS-friendly resume: data model and DOCX/PDF/Markdown/HTML renderers. One column, standard headings, no tables or images."""

from __future__ import annotations

import io
import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

FORMATS = ("docx", "pdf", "markdown", "html")
EXTENSIONS = {"docx": "docx", "pdf": "pdf", "markdown": "md", "html": "html"}
FONTS = ("Calibri", "Arial", "Times New Roman")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _clean(value: str) -> str:
    return _CONTROL.sub("", value).strip()


Short = Annotated[str, StringConstraints(max_length=120)]
Date = Annotated[str, StringConstraints(max_length=30)]
Bullet = Annotated[str, StringConstraints(max_length=300)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def _strip(cls, value):
        if isinstance(value, str):
            return _clean(value)
        if isinstance(value, list):
            return [_clean(v) if isinstance(v, str) else v for v in value]
        return value


class Job(_Model):
    title: Short = ""
    company: Short = ""
    location: Short = ""
    start: Date = ""
    end: Date = ""
    bullets: list[Bullet] = Field(default_factory=list, max_length=12)


class School(_Model):
    school: Short = ""
    degree: Short = ""
    location: Short = ""
    start: Date = ""
    end: Date = ""
    details: Bullet = ""


class Project(_Model):
    name: Short = ""
    description: Bullet = ""
    bullets: list[Bullet] = Field(default_factory=list, max_length=12)


class ResumeData(_Model):
    name: Short = Field(min_length=1)
    email: Short = ""
    phone: Short = ""
    location: Short = ""
    links: list[Annotated[str, StringConstraints(max_length=200)]] = Field(default_factory=list, max_length=5)
    summary: Annotated[str, StringConstraints(max_length=1000)] = ""
    experience: list[Job] = Field(default_factory=list, max_length=15)
    education: list[School] = Field(default_factory=list, max_length=6)
    skills: list[Annotated[str, StringConstraints(max_length=60)]] = Field(default_factory=list, max_length=60)
    certifications: list[Annotated[str, StringConstraints(max_length=150)]] = Field(default_factory=list, max_length=15)
    projects: list[Project] = Field(default_factory=list, max_length=8)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        if value and "@" not in value:
            raise ValueError("email must contain @")
        return value


def file_name(data: ResumeData, ext: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9]+", "_", data.name).strip("_") or "Resume"
    return f"{stem}_Resume.{ext}"


def _contact(data: ResumeData) -> str:
    return " | ".join(p for p in (data.email, data.phone, data.location, *data.links) if p)


def _line(*parts: str, sep: str = " | ") -> str:
    return sep.join(p for p in parts if p)


def _span(start: str, end: str) -> str:
    # ASCII hyphen: the PDF path must stay Latin-1 encodable.
    return " - ".join(p for p in (start, end) if p)


def _blocks(data: ResumeData) -> list[tuple[str, list[tuple[str, str, list[str]]]]]:
    """Sections as (title, entries); an entry is (bold line, plain line, bullets). Empty sections are dropped."""
    out: list[tuple[str, list[tuple[str, str, list[str]]]]] = []
    if data.summary:
        out.append(("Summary", [("", data.summary, [])]))
    if data.experience:
        out.append(("Experience", [(j.title, _line(j.company, j.location, _span(j.start, j.end)), j.bullets) for j in data.experience]))
    if data.education:
        out.append(("Education", [(s.degree or s.school, _line(s.school if s.degree else "", s.location, _span(s.start, s.end)), [s.details] if s.details else []) for s in data.education]))
    if data.skills:
        out.append(("Skills", [("", ", ".join(data.skills), [])]))
    if data.certifications:
        out.append(("Certifications", [("", "", list(data.certifications))]))
    if data.projects:
        out.append(("Projects", [(p.name, p.description, p.bullets) for p in data.projects]))
    return out


def to_text(data: ResumeData) -> str:
    lines = [data.name, _contact(data)]
    for title, entries in _blocks(data):
        lines += ["", title.upper()]
        for bold, plain, bullets in entries:
            lines += [x for x in (bold, plain) if x] + [f"- {b}" for b in bullets]
    return "\n".join(line for i, line in enumerate(lines) if line or i > 0).strip() + "\n"


def render_markdown(data: ResumeData) -> bytes:
    lines = [f"# {data.name}", "", _contact(data)]
    for title, entries in _blocks(data):
        lines += ["", f"## {title}"]
        for bold, plain, bullets in entries:
            if bold:
                lines += ["", f"**{bold}**"]
            if plain:
                lines += ["", plain] if not bold else [plain + "  "]
            if bullets:
                lines += [""] + [f"- {b}" for b in bullets]
    return ("\n".join(lines).replace("\n\n\n", "\n\n").strip() + "\n").encode("utf-8")


def render_html(data: ResumeData, font: str = "Calibri") -> bytes:
    from html import escape as e

    if font not in FONTS:
        raise ValueError(f"font must be one of {', '.join(FONTS)}")
    out = [f"<h1>{e(data.name)}</h1>", f"<p>{e(_contact(data))}</p>"]
    for title, entries in _blocks(data):
        out.append(f"<h2>{e(title)}</h2>")
        for bold, plain, bullets in entries:
            if bold:
                out.append(f"<h3>{e(bold)}</h3>")
            if plain:
                out.append(f"<p>{e(plain)}</p>")
            if bullets:
                out.append("<ul>" + "".join(f"<li>{e(b)}</li>" for b in bullets) + "</ul>")
    body = "\n".join(out)
    return (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>{e(data.name)} - Resume</title>'
            f'<style>body{{font-family:"{font}",sans-serif;max-width:48rem;margin:2rem auto;padding:0 1rem;line-height:1.4}}'
            f'h2{{border-bottom:1px solid #000;font-size:1.1rem;text-transform:uppercase}}h3{{margin:.8rem 0 0;font-size:1rem}}p{{margin:.2rem 0}}</style>'
            f'</head><body>\n{body}\n</body></html>\n').encode("utf-8")


def render_docx(data: ResumeData, font: str = "Calibri") -> bytes:
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor

    if font not in FONTS:
        raise ValueError(f"font must be one of {', '.join(FONTS)}")
    doc = Document()
    section = doc.sections[0]
    section.left_margin = section.right_margin = Inches(0.8)
    section.top_margin = section.bottom_margin = Inches(0.7)
    for name, size in (("Normal", 11), ("Heading 1", 12), ("List Bullet", 11)):
        style = doc.styles[name]
        style.font.name, style.font.size, style.font.color.rgb = font, Pt(size), RGBColor(0, 0, 0)
        style.paragraph_format.space_after = Pt(2)
    doc.styles["Heading 1"].font.bold = True
    doc.styles["Heading 1"].paragraph_format.space_before = Pt(10)
    doc.core_properties.title = doc.core_properties.author = data.name

    head = doc.add_paragraph()
    run = head.add_run(data.name)
    run.bold, run.font.size = True, Pt(16)
    if _contact(data):
        doc.add_paragraph(_contact(data))
    for title, entries in _blocks(data):
        doc.add_heading(title, level=1)
        for bold, plain, bullets in entries:
            if bold:
                doc.add_paragraph().add_run(bold).bold = True
            if plain:
                doc.add_paragraph(plain)
            for bullet in bullets:
                doc.add_paragraph(bullet, style="List Bullet")
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def render_pdf(data: ResumeData) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, SimpleDocTemplate
    from xml.sax.saxutils import escape

    text = to_text(data)
    try:
        text.encode("latin-1")
    except UnicodeEncodeError as error:
        raise ValueError("A PDF supports Latin letters only. Use DOCX for this resume.") from error
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=11, leading=14, spaceAfter=2)
    bold = ParagraphStyle("bold", parent=body, fontName="Helvetica-Bold")
    heading = ParagraphStyle("h", parent=bold, fontSize=12, spaceBefore=10)
    title = ParagraphStyle("t", parent=bold, fontSize=16, leading=20)
    bullet = ParagraphStyle("b", parent=body, leftIndent=14, bulletIndent=2)
    flow = [Paragraph(escape(data.name), title)]
    if _contact(data):
        flow.append(Paragraph(escape(_contact(data)), body))
    for section_title, entries in _blocks(data):
        flow.append(Paragraph(escape(section_title), heading))
        for b, plain, bullets in entries:
            if b:
                flow.append(Paragraph(escape(b), bold))
            if plain:
                flow.append(Paragraph(escape(plain), body))
            flow += [Paragraph(escape(x), bullet, bulletText="•") for x in bullets]
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, leftMargin=0.8 * inch, rightMargin=0.8 * inch,
                      topMargin=0.7 * inch, bottomMargin=0.7 * inch, title=data.name, author=data.name).build(flow)
    return buffer.getvalue()
