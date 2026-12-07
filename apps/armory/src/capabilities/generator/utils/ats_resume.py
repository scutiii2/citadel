"""ATS-friendly resume: data model and DOCX/PDF/Markdown/HTML renderers. One column, standard headings, no tables or images."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

FORMATS = ("docx", "pdf", "markdown", "html")
EXTENSIONS = {"docx": "docx", "pdf": "pdf", "markdown": "md", "html": "html"}
FONTS = ("Calibri", "Arial", "Times New Roman")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
# One look for DOCX, PDF and HTML: dark ink for name and headings, grey for secondary lines.
INK, GREY, TEXT, RULE = "1F3A5F", "4A4A4A", "1A1A1A", "C9D1DC"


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


@dataclass(frozen=True)
class Entry:
    """One item of a section: a bold title with its dates, the lines under it, and bullets."""

    title: str = ""
    details: tuple[str, ...] = ()
    dates: str = ""
    bullets: tuple[str, ...] = ()

    def plain(self) -> str:
        """The line under the title in the text and Markdown outputs."""
        return _line(*self.details, self.dates)

    def headline(self) -> tuple[str, str, str]:
        """(title, right-hand dates, line under it) for the styled outputs. Without a title the dates join that line."""
        sub = ", ".join(p for p in self.details if p)
        if self.title:
            return self.title, self.dates, sub
        return "", "", _line(sub, self.dates)


def _blocks(data: ResumeData) -> list[tuple[str, list[Entry]]]:
    """Sections as (title, entries). Empty sections are dropped."""
    out: list[tuple[str, list[Entry]]] = []
    if data.summary:
        out.append(("Summary", [Entry(details=(data.summary,))]))
    if data.experience:
        out.append(("Experience", [Entry(j.title, (j.company, j.location), _span(j.start, j.end), tuple(j.bullets)) for j in data.experience]))
    if data.education:
        out.append(("Education", [Entry(s.degree or s.school, (s.school if s.degree else "", s.location), _span(s.start, s.end), (s.details,) if s.details else ()) for s in data.education]))
    if data.skills:
        out.append(("Skills", [Entry(details=(", ".join(data.skills),))]))
    if data.certifications:
        out.append(("Certifications", [Entry(bullets=tuple(data.certifications))]))
    if data.projects:
        out.append(("Projects", [Entry(p.name, (p.description,), bullets=tuple(p.bullets)) for p in data.projects]))
    return out


def _header_lines(data: ResumeData) -> list[str]:
    """Contact details, then links, as the lines under the name."""
    return [line for line in (_line(data.email, data.phone, data.location), _line(*data.links)) if line]


def to_text(data: ResumeData) -> str:
    lines = [data.name, _contact(data)]
    for title, entries in _blocks(data):
        lines += ["", title.upper()]
        for entry in entries:
            lines += [x for x in (entry.title, entry.plain()) if x] + [f"- {b}" for b in entry.bullets]
    return "\n".join(line for i, line in enumerate(lines) if line or i > 0).strip() + "\n"


def render_markdown(data: ResumeData) -> bytes:
    lines = [f"# {data.name}", "", _contact(data)]
    for title, entries in _blocks(data):
        lines += ["", f"## {title}"]
        for entry in entries:
            bold, plain = entry.title, entry.plain()
            if bold:
                lines += ["", f"**{bold}**"]
            if plain:
                lines += ["", plain] if not bold else [plain + "  "]
            if entry.bullets:
                lines += [""] + [f"- {b}" for b in entry.bullets]
    return ("\n".join(lines).replace("\n\n\n", "\n\n").strip() + "\n").encode("utf-8")


def render_html(data: ResumeData, font: str = "Calibri") -> bytes:
    from html import escape as e

    if font not in FONTS:
        raise ValueError(f"font must be one of {', '.join(FONTS)}")
    out = [f"<header><h1>{e(data.name)}</h1>" + "".join(f'<p class="meta">{e(line)}</p>' for line in _header_lines(data)) + "</header>"]
    for title, entries in _blocks(data):
        out.append(f"<h2>{e(title)}</h2>")
        for entry in entries:
            bold, dates, sub = entry.headline()
            if bold:
                out.append(f"<h3><span>{e(bold)}</span> <span>{e(dates)}</span></h3>")
            if sub:
                out.append(f'<p class="{"sub" if bold else "body"}">{e(sub)}</p>')
            if entry.bullets:
                out.append("<ul>" + "".join(f"<li>{e(b)}</li>" for b in entry.bullets) + "</ul>")
    body = "\n".join(out)
    css = (f'body{{font-family:"{font}",Carlito,Arial,sans-serif;max-width:48rem;margin:2rem auto;padding:0 1rem;line-height:1.35;color:#{TEXT}}}'
           f'h1,h2,h3,p,ul{{margin:0}}header{{padding-bottom:.6rem;border-bottom:2px solid #{INK}}}h1{{color:#{INK};font-size:2.2rem;line-height:1.15}}'
           f'.meta{{color:#{GREY};font-size:.92rem}}h2{{margin:1.1rem 0 .45rem;padding-bottom:.15rem;border-bottom:1px solid #{RULE};color:#{INK};font-size:1.05rem;letter-spacing:.08em;text-transform:uppercase}}'
           f'h3{{display:flex;justify-content:space-between;gap:1rem;margin-top:.7rem;font-size:1.05rem}}h2+h3{{margin-top:0}}'
           f'h3 span+span{{color:#{GREY};font-size:.9rem;font-weight:400;white-space:nowrap}}.sub{{color:#{GREY};font-style:italic}}ul{{padding-left:1.2rem}}li{{margin-top:.15rem}}')
    return (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>{e(data.name)} - Resume</title>'
            f'<style>{css}</style></head><body>\n{body}\n</body></html>\n').encode("utf-8")


def _bottom_border(properties, color: str, size: int) -> None:
    """Draws a line under a paragraph (size in eighths of a point). A border keeps the file free of shapes."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    border = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for key, value in (("val", "single"), ("sz", str(size)), ("space", "3"), ("color", color)):
        bottom.set(qn(f"w:{key}"), value)
    border.append(bottom)
    properties.insert_element_before(border, "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:spacing", "w:ind", "w:jc", "w:rPr", "w:sectPr", "w:pPrChange")


def render_docx(data: ResumeData, font: str = "Calibri") -> bytes:
    from docx import Document
    from docx.enum.text import WD_TAB_ALIGNMENT
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    if font not in FONTS:
        raise ValueError(f"font must be one of {', '.join(FONTS)}")
    ink, grey, text = (RGBColor.from_string(color) for color in (INK, GREY, TEXT))
    doc = Document()
    section = doc.sections[0]
    section.left_margin = section.right_margin = Inches(0.75)
    section.top_margin = section.bottom_margin = Inches(0.65)
    width = section.page_width - section.left_margin - section.right_margin
    for name, size, color, after in (("Normal", 10.5, text, 1), ("Heading 1", 11, ink, 5), ("List Bullet", 10.5, text, 1)):
        style = doc.styles[name]
        style.font.name, style.font.size, style.font.color.rgb = font, Pt(size), color
        style.paragraph_format.space_after = Pt(after)
        fonts = style.element.rPr.rFonts
        # The built-in styles name theme fonts, which would win over the chosen one.
        for attribute in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            fonts.attrib.pop(qn(f"w:{attribute}"), None)
    heading = doc.styles["Heading 1"]
    heading.font.bold = heading.font.all_caps = True
    heading.paragraph_format.space_before = Pt(12)
    _bottom_border(heading.element.get_or_add_pPr(), RULE, 6)
    doc.core_properties.title = doc.core_properties.author = data.name

    head = doc.add_paragraph()
    run = head.add_run(data.name)
    run.bold, run.font.size, run.font.color.rgb = True, Pt(23), ink
    for line in _header_lines(data):
        head = doc.add_paragraph()
        run = head.add_run(line)
        run.font.size, run.font.color.rgb = Pt(9.5), grey
    _bottom_border(head._p.get_or_add_pPr(), INK, 14)

    for title, entries in _blocks(data):
        doc.add_heading(title, level=1)
        for index, entry in enumerate(entries):
            bold, dates, sub = entry.headline()
            if bold:
                line = doc.add_paragraph()
                line.paragraph_format.keep_with_next = True
                line.paragraph_format.space_before = Pt(7 if index else 0)
                line.add_run(bold).bold = True
                if dates:
                    line.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)
                    run = line.add_run("\t" + dates)
                    run.font.size, run.font.color.rgb = Pt(9.5), grey
            if sub:
                run = doc.add_paragraph().add_run(sub)
                if bold:
                    run.italic, run.font.color.rgb = True, grey
            for bullet in entry.bullets:
                doc.add_paragraph(bullet, style="List Bullet")
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _headline_flowable(title: str, dates: str, style):
    """A bold title with its dates on the right, without a table: the title is written first, then the dates."""
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import Flowable, Paragraph
    from xml.sax.saxutils import escape

    size = 9.5

    class Headline(Flowable):
        keepWithNext = 1

        def wrap(self, available_width, available_height):
            self.width = available_width
            self.text = Paragraph(escape(title), style)
            taken = stringWidth(dates, "Helvetica", size) + 12 if dates else 0
            self.height = self.text.wrap(available_width - taken, available_height)[1]
            return self.width, self.height

        def getSpaceBefore(self):
            return style.spaceBefore

        def draw(self):
            self.text.drawOn(self.canv, 0, 0)
            if dates:
                self.canv.setFont("Helvetica", size)
                self.canv.setFillColor(HexColor(f"#{GREY}"))
                self.canv.drawRightString(self.width, self.height - style.fontSize, dates)

    return Headline()


def render_pdf(data: ResumeData) -> bytes:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate
    from xml.sax.saxutils import escape

    try:
        to_text(data).encode("latin-1")
    except UnicodeEncodeError as error:
        raise ValueError("A PDF supports Latin letters only. Use DOCX for this resume.") from error
    ink, grey = HexColor(f"#{INK}"), HexColor(f"#{GREY}")
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=10, leading=13.5, textColor=HexColor(f"#{TEXT}"))
    bold = ParagraphStyle("bold", parent=body, fontName="Helvetica-Bold", fontSize=10.5, leading=14)
    sub = ParagraphStyle("sub", parent=body, fontName="Helvetica-Oblique", textColor=grey)
    meta = ParagraphStyle("meta", parent=body, fontSize=9.5, leading=13, textColor=grey)
    heading = ParagraphStyle("h", parent=bold, textColor=ink, spaceBefore=12, keepWithNext=1)
    title = ParagraphStyle("t", parent=bold, fontSize=22, leading=26, textColor=ink)
    bullet = ParagraphStyle("b", parent=body, leftIndent=12, bulletIndent=2, spaceBefore=1.5)

    def rule(color: str, thickness: float, before: float, after: float):
        line = HRFlowable(width="100%", color=HexColor(f"#{color}"), thickness=thickness, spaceBefore=before, spaceAfter=after)
        line.keepWithNext = 1
        return line

    flow = [Paragraph(escape(data.name), title), *(Paragraph(escape(line), meta) for line in _header_lines(data)), rule(INK, 1.8, 5, 0)]
    for section_title, entries in _blocks(data):
        flow += [Paragraph(escape(section_title.upper()), heading), rule(RULE, 0.75, 1, 5)]
        for index, entry in enumerate(entries):
            name, dates, line = entry.headline()
            if name:
                flow.append(_headline_flowable(name, dates, ParagraphStyle("e", parent=bold, spaceBefore=7 if index else 0)))
            if line:
                flow.append(Paragraph(escape(line), sub if name else body))
            flow += [Paragraph(escape(x), bullet, bulletText="•") for x in entry.bullets]
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, leftMargin=54, rightMargin=54, topMargin=48, bottomMargin=48,
                      title=data.name, author=data.name).build(flow)
    return buffer.getvalue()
