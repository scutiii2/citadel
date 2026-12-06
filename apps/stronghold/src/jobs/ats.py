"""ATS check: validating resume files for ATS-friendliness.

Checks for common ATS problems like: no text extraction, tables, columns,
text boxes, images, headers/footers with contact info, missing contact info,
missing section headings, and unusual symbols/characters.
"""

from __future__ import annotations

import re

from lxml import etree
from docx.oxml.ns import qn
from datetime import datetime, timezone
from typing import Any

from docx import Document
from pypdf import PdfReader


# Regex patterns for contact info detection
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE_RE = re.compile(r"\+?[\d\s().-]{7,}")  # 7+ digits with optional formatting

# Standard section titles (case-insensitive)
_SECTION_TITLES = {
    "summary", "profile",
    "experience", "work experience", "employment",
    "education",
    "skills",
    "certifications", "awards",
    "projects",
}

# Unicode ranges for problematic symbols/arrows/dingbats
_SYMBOLS_RE = re.compile(r"[❖►✓➢◆■□✔➤★☆→➡️⇨⇦➔➕➟➝⋔⋦⋧⋨⋩⋪⋫⋬⋭⋮⋯⋰⋱⋲⋳⋴⋵⋶⋷⋸⋹⋺⋻⋼⋽⋾⋿]")


def check(filename: str | None, content: bytes | None, text: str) -> dict[str, Any]:
    """Check a resume file/text for ATS-friendliness.

    Args:
        filename: The filename (used for type detection)
        content: Raw file bytes (for DOCX/PDF processing)
        text: Extracted text from the file (for text-only checks)

    Returns:
        dict with keys:
        - friendly: bool - True if no errors and ≤1 warning
        - checked: "docx" | "pdf" | "text" - what was checked
        - issues: list of {code, severity, message}
        - checked_at: ISO timestamp
    """
    issues: list[dict[str, str]] = []
    checked: str = "text"

    # Determine file type and run appropriate checks
    if content and filename:
        filename_lower = filename.lower()
        if filename_lower.endswith(".docx"):
            checked = "docx"
            issues = _check_docx(content, text)
        elif filename_lower.endswith(".pdf"):
            checked = "pdf"
            issues = _check_pdf(content, text)

    # Always run text-based checks (on the extracted or provided text)
    text_issues = _check_text(text or "")
    issues.extend(text_issues)

    # Add note for PDF about what couldn't be checked
    if checked == "pdf" and issues:
        pdf_note_idx = next((i for i, issue in enumerate(issues) if issue["code"] == "no_text"), None)
        if pdf_note_idx is not None:
            issues[pdf_note_idx]["message"] += " Columns and fonts cannot be checked in PDF."

    friendly = not any(i["severity"] == "error" for i in issues) and len([i for i in issues if i["severity"] == "warning"]) <= 1

    return {
        "friendly": friendly,
        "checked": checked,
        "issues": issues,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def _check_docx(content: bytes, text: str) -> list[dict[str, str]]:
    """Check DOCX file for ATS problems."""
    issues = []

    try:
        doc = Document(io.BytesIO(content))

        # Check for tables (warning)
        if doc.tables:
            issues.append({
                "code": "table",
                "severity": "warning",
                "message": "The document contains tables which may not be read correctly by ATS systems.",
            })

        # Check for text boxes (error)
        xml = etree.tostring(doc.element).decode()
        if "txbxContent" in xml:
            issues.append({
                "code": "text_box",
                "severity": "error",
                "message": "The document contains text boxes which are not supported by many ATS systems.",
            })

        # Check for columns (error if 2+)
        cols = doc.sections[0]._sectPr.xpath("w:cols") if doc.sections else []
        if cols:
            num = cols[0].get(qn("w:num"))
            if num and num.isdigit() and int(num) >= 2:
                issues.append({
                    "code": "columns",
                    "severity": "error",
                    "message": "The document has multiple columns which are not supported by ATS systems.",
                })

        # Check for images (warning)
        if doc.inline_shapes:
            issues.append({
                "code": "image",
                "severity": "warning",
                "message": "The document contains images which may not be read correctly by ATS systems.",
            })

        # Check headers/footers for contact info (warning)
        for section in doc.sections:
            for paragraph in section.header.paragraphs + section.footer.paragraphs:
                if _EMAIL_RE.search(paragraph.text) or _PHONE_RE.search(paragraph.text):
                    issues.append({
                        "code": "header_contact",
                        "severity": "warning",
                        "message": "Contact information in headers or footers may not be read correctly by ATS systems. Move it to the body of the document.",
                    })
                    break  # Only report once

    except Exception:
        # If we can't read the DOCX, treat as text only
        pass

    return issues


def _check_pdf(content: bytes, text: str) -> list[dict[str, str]]:
    """Check PDF file for ATS problems."""
    issues = []

    try:
        reader = PdfReader(io.BytesIO(content))
        total_chars = 0

        for page in reader.pages:
            page_text = page.extract_text() or ""
            total_chars += len(page_text)

            # Check for images (warning)
            if page.images:
                issues.append({
                    "code": "image",
                    "severity": "warning",
                    "message": "PDF pages contain images which may not be read correctly by ATS systems.",
                })

        # Check for insufficient text (error if < 200 chars per page)
        if reader.is_encrypted or not text:
            issues.append({
                "code": "no_text",
                "severity": "error",
                "message": "Could not extract text from the PDF. ATS systems may not read scanned PDFs correctly.",
            })
        elif len(reader.pages) > 0 and total_chars < len(reader.pages) * 200:
            issues.append({
                "code": "no_text",
                "severity": "error",
                "message": "The PDF appears to have insufficient extractable text (less than 200 characters per page). ATS systems may not read scanned or image-based PDFs correctly.",
            })

    except Exception:
        # If we can't read the PDF, treat as text only
        if issues:
            issues.append({
                "code": "no_text",
                "severity": "error",
                "message": "Could not read the PDF file.",
            })

    return issues


def _check_text(text: str) -> list[dict[str, str]]:
    """Check plain text for ATS problems."""
    issues = []

    # Check for email (warning)
    if not _EMAIL_RE.search(text):
        issues.append({
            "code": "no_email",
            "severity": "warning",
            "message": "No email address found in the resume body. ATS systems and recruiters need a way to contact you.",
        })

    # Check for phone (warning)
    if not _PHONE_RE.search(text):
        issues.append({
            "code": "no_phone",
            "severity": "warning",
            "message": "No phone number found in the resume body. ATS systems and recruiters often use this to contact candidates.",
        })

    # Check for section headings (warning)
    found_headings = set()
    for line in text.splitlines():
        line_stripped = line.strip().upper()
        for title in _SECTION_TITLES:
            if line_stripped.startswith(title.upper()):
                found_headings.add(title.upper())
                break

    if len(found_headings) < 2:
        issues.append({
            "code": "headings",
            "severity": "warning",
            "message": "Fewer than 2 standard section headings found. ATS systems use headings to organize your resume.",
        })

    # Check for symbols/arrow characters (warning)
    if _SYMBOLS_RE.search(text):
        issues.append({
            "code": "symbols",
            "severity": "warning",
            "message": "Unusual symbols or arrow characters found. ATS systems may not parse these correctly.",
        })

    return issues


# Need io for _check_docx and _check_pdf
import io  # noqa: E402