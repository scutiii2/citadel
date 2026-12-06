"""Skill terms the page suggests when a resume is saved. The user edits the list; nothing here is a model."""

from __future__ import annotations

import re

TERMS = (
    "python java javascript typescript c# c++ php ruby go rust kotlin swift sql nosql html css react vue angular "
    "node.js django flask fastapi laravel spring .net docker kubernetes aws azure gcp linux git ci/cd jenkins "
    "terraform ansible postgresql mysql mongodb redis excel power bi tableau sap salesforce figma photoshop "
    "illustrator premiere seo sem copywriting social media customer service data entry bookkeeping accounting "
    "payroll quickbooks virtual assistant project management scrum agile qa testing selenium cypress devops "
    "machine learning data analysis pandas numpy tensorflow pytorch"
).split()
# Two-word terms are rebuilt below; single tokens above stay as written.
_PHRASES = (
    "power bi", "social media", "customer service", "data entry", "virtual assistant", "project management",
    "machine learning", "data analysis",
)
_SINGLE = [t for t in TERMS if t not in {w for p in _PHRASES for w in p.split()}]
VOCABULARY = sorted(set(_SINGLE) | set(_PHRASES))


def suggest(resume_text: str) -> list[str]:
    text = resume_text.lower()
    return [t for t in VOCABULARY if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", text)]
