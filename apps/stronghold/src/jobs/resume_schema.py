"""Resume data schema for ATS-friendly resume conversion.

This is the Pydantic model used by Stronghold to validate the structured
resume data returned by the resume-writer agent. It matches the schema
defined in apps/armory/src/capabilities/generator/utils/ats_resume.py.
"""

from __future__ import annotations

import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


def _clean(value: str) -> str:
    return _CONTROL.sub("", value).strip()


# Field limits from the spec
_SHORT = Annotated[str, StringConstraints(max_length=120)]  # name, email, phone, location, etc.
_DATE = Annotated[str, StringConstraints(max_length=30)]  # start/end dates
_BULLET = Annotated[str, StringConstraints(max_length=300)]  # bullet points, descriptions
_LINK = Annotated[str, StringConstraints(max_length=200)]  # links
_SKILL = Annotated[str, StringConstraints(max_length=60)]  # skill names
_CERTIFICATION = Annotated[str, StringConstraints(max_length=150)]  # cert names
_SUMMARY = Annotated[str, StringConstraints(max_length=1000)]  # summary

# Max counts
_MAX_BULLETS = 12
_MAX_SKILLS = 60
_MAX_CERTIFICATIONS = 15
_MAX_PROJECTS = 8
_MAX_EXPERIENCE = 15
_MAX_EDUCATION = 6
_MAX_LINKS = 5
_MAX_SKILLS_LIST = 100


class Job(BaseModel):
    """An experience entry."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="", max_length=120)
    company: str = Field(default="", max_length=120)
    location: str = Field(default="", max_length=120)
    start: str = Field(default="", max_length=30)
    end: str = Field(default="", max_length=30)
    bullets: list[str] = Field(default_factory=list, max_length=_MAX_BULLETS)


class School(BaseModel):
    """An education entry."""

    model_config = ConfigDict(extra="forbid")

    school: str = Field(default="", max_length=120)
    degree: str = Field(default="", max_length=120)
    location: str = Field(default="", max_length=120)
    start: str = Field(default="", max_length=30)
    end: str = Field(default="", max_length=30)
    details: str = Field(default="", max_length=300)


class Project(BaseModel):
    """A project entry."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=300)
    bullets: list[str] = Field(default_factory=list, max_length=12)


class ResumeData(BaseModel):
    """Structured resume data for ATS conversion."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    email: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=120)
    location: str = Field(default="", max_length=120)
    links: list[_LINK] = Field(default_factory=list, max_length=_MAX_LINKS)
    summary: _SUMMARY = Field(default="")
    experience: list[Job] = Field(default_factory=list, max_length=_MAX_EXPERIENCE)
    education: list[School] = Field(default_factory=list, max_length=_MAX_EDUCATION)
    skills: list[_SKILL] = Field(default_factory=list, max_length=_MAX_SKILLS)
    certifications: list[_CERTIFICATION] = Field(default_factory=list, max_length=_MAX_CERTIFICATIONS)
    projects: list[Project] = Field(default_factory=list, max_length=_MAX_PROJECTS)

    @field_validator("*", mode="before")
    @classmethod
    def _clean(cls, value):
        """Trim strings and remove control characters."""
        if isinstance(value, str):
            return _clean(value)
        if isinstance(value, list):
            return [_clean(v) if isinstance(v, str) else v for v in value]
        return value

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        """Email must contain @ when provided."""
        if value and "@" not in value:
            raise ValueError("email must contain @")
        return value


# Control characters to strip (except newline/tab which are valid)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def parse_resume(raw: str) -> dict:
    """Parse a model response into a resume dict.

    Strips optional fenced code blocks, parses JSON, and validates
    with the ResumeData schema.

    Raises:
        JobsError(502, "The converter did not return a usable resume. Try again.")
            on any parsing or validation failure.
    """
    import json

    from src.jobs.rules import JobsError

    # Strip optional fenced code block
    text = raw.strip()
    if text.startswith("```"):
        # Try to find matching end fence
        lines = text.split("\n")
        if len(lines) >= 2:
            end_idx = 1
            for i, line in enumerate(lines[1:], 1):
                if line.strip().startswith("```"):
                    end_idx = i
                    break
            text = "\n".join(lines[1:end_idx])

    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise JobsError(502, "The converter did not return a usable resume. Try again.") from error

    try:
        # Validate with the schema
        validated = ResumeData.model_validate(data)
        # Return as dict, removing any computed fields
        return validated.model_dump(exclude_none=True)
    except Exception as error:
        raise JobsError(502, "The converter did not return a usable resume. Try again.") from error


# Sample data for tests - matches the sample in Armory's ats_resume.py
SAMPLE = {
    "name": "Maria Santos",
    "email": "maria@example.com",
    "phone": "+63 917 000 0000",
    "location": "Makati, PH",
    "links": ["linkedin.com/in/mariasantos"],
    "summary": "Backend developer with six years of experience.",
    "experience": [
        {
            "title": "Senior Developer",
            "company": "Acme Corp",
            "location": "Makati",
            "start": "Jan 2021",
            "end": "Present",
            "bullets": ["Led a team of 4 engineers.", "Cut API latency by 40%."],
        }
    ],
    "education": [
        {
            "school": "UP Diliman",
            "degree": "BS Computer Science",
            "location": "Quezon City",
            "start": "2013",
            "end": "2017",
            "details": "",
        }
    ],
    "skills": ["Python", "SQL", "Docker"],
    "certifications": ["AWS Cloud Practitioner"],
    "projects": [
        {
            "name": "Open data API",
            "description": "Public API for city data.",
            "bullets": [],
        }
    ],
}