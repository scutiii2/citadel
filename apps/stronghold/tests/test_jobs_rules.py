import re

import pytest
from src.jobs import rules, vocabulary


@pytest.mark.parametrize("title,desc,types,expected", [
    ("Freelance Video Editor", "", ["CONTRACTOR"], "freelance"),
    ("Web Developer", "Project-based work, remote", [], "freelance"),
    ("Accountant", "Follow all contractual obligations.", ["FULLTIME"], "full_time"),
    ("Clerk", "", ["CONTRACTOR"], "contract"),
    ("Designer", "6-month contract, renewable", [], "contract"),
    ("Staff", "", ["FULLTIME", "CONTRACTOR"], "unknown"),
    ("Barista", "Part-time shifts", [], "part_time"),
    ("Cashier", "", ["PARTTIME"], "part_time"),
    ("Marketing", "", ["INTERN"], "internship"),
    ("Engineer", "Regular employment, full time", [], "full_time"),
    ("Anything", "", [], "unknown"),
    ("Part-Time Full-Stack Developer", "full-time or part-time", [], "part_time"),
    ("Developer", "Open to full-time, part-time, freelance and contractors", [], "unknown"),
    ("Developer", "x" * 1200 + " This is a full-time role.", [], "full_time"),
    ("Developer", "We work on a regular basis with partners.", [], "unknown"),
])
def test_classify(title, desc, types, expected):
    assert rules.classify(title, desc, types) == expected


def test_match_counts_whole_words_and_caps_the_denominator():
    assert rules.match([], "Dev", "python") is None
    assert rules.match(["python", "sql"], "Python Dev", "We use SQL daily") == 100
    assert rules.match(["java"], "JavaScript Dev", "javascript") == 0  # not a whole-word hit
    ten = [f"s{i}" for i in range(10)]
    assert rules.match(ten, "s0 s1 s2 s3", "s4 s5 s6 s7") == 100  # 8 hits, denominator capped at 8
    assert rules.match(ten, "s0", "") == 12


def test_job_key_ignores_case_and_spacing_and_is_hex():
    a = rules.job_key("Python  Dev", "Acme Inc", "Makati")
    assert a == rules.job_key("python dev", "ACME INC", " makati ")
    assert re.fullmatch(r"[0-9a-f]{32}", a)
    assert a != rules.job_key("python dev", "Acme Inc", "Cebu")


def test_suggest_finds_vocabulary_terms_in_resume():
    found = vocabulary.suggest("Built APIs in Python and Django, deployed with Docker. Used Node.js and SQL.")
    assert {"python", "django", "docker", "node.js", "sql"} <= set(found)
    assert "java" not in found
