"""Tests for the resume improver: improving resume wording via Legion agent."""

import asyncio

import pytest

from src.jobs.resume_improver import apply_contract_rules
from src.jobs.rules import JobsError


GOOD = '{"changes": [{"path": "summary", "after": "Experienced software developer."}]}'


def test_apply_contract_accepts_valid_changes():
    resume = {
        "name": "John Doe",
        "summary": "Developer.",
        "experience": [{"title": "Engineer", "company": "Acme", "bullets": ["Built stuff."]}],
        "projects": [{"name": "App", "description": "A tool."}],
        "education": [],
    }
    changes = apply_contract_rules(GOOD, resume)
    assert len(changes) == 1
    assert changes[0] == {"path": "summary", "before": "Developer.", "after": "Experienced software developer."}


def test_changes_are_in_resume_order():
    resume = {
        "summary": "Developer.",
        "experience": [{"bullets": ["A."]}],
        "education": [{"details": "Studied CS."}],
        "projects": [{"description": "Built X.", "bullets": ["Used Y."]}],
    }
    reply = (
        '{"changes": ['
        '{"path": "projects.0.description", "after": "App X"},'
        '{"path": "education.0.details", "after": "Studied"},'
        '{"path": "summary", "after": "Dev"},'
        '{"path": "projects.0.bullets.0", "after": "Used Y tool"},'
        '{"path": "experience.0.bullets.0", "after": "Built it"}'
        ']}'
    )
    changes = apply_contract_rules(reply, resume)
    paths = [c["path"] for c in changes]
    assert paths == ["summary", "experience.0.bullets.0", "education.0.details", "projects.0.description", "projects.0.bullets.0"]


def test_apply_contract_drops_disallowed_paths():
    resume = {
        "name": "John Doe",
        "summary": "Developer.",
        "experience": [],
        "education": [],
        "projects": [],
    }
    changes = apply_contract_rules(
        '{"changes": [{"path": "name", "after": "Jane Doe"}, {"path": "email", "after": "j@x.com"}]}',
        resume
    )
    assert len(changes) == 0


def test_apply_contract_drops_nonexistent_path():
    resume = {
        "summary": "Developer.",
        "experience": [],
        "education": [],
        "projects": [],
    }
    changes = apply_contract_rules(
        '{"changes": [{"path": "experience.10.bullets.0", "after": "Something"}]}',
        resume
    )
    assert len(changes) == 0


def test_apply_contract_drops_empty_original():
    resume = {
        "summary": "",
        "experience": [],
        "education": [],
        "projects": [],
    }
    changes = apply_contract_rules(
        '{"changes": [{"path": "summary", "after": "New summary"}]}',
        resume
    )
    assert len(changes) == 0


def test_apply_contract_drops_empty_after():
    resume = {
        "summary": "Developer.",
        "experience": [],
        "education": [],
        "projects": [],
    }
    changes = apply_contract_rules(
        '{"changes": [{"path": "summary", "after": ""}]}',
        resume
    )
    assert len(changes) == 0


def test_apply_contract_drops_same_as_original():
    resume = {
        "summary": "Developer.",
        "experience": [],
        "education": [],
        "projects": [],
    }
    changes = apply_contract_rules(
        '{"changes": [{"path": "summary", "after": "Developer."}]}',
        resume
    )
    assert len(changes) == 0


def test_apply_contract_drops_longer_than_limit():
    resume = {
        "summary": "Dev.",
        "experience": [],
        "education": [],
        "projects": [],
    }
    long_text = "x" * 1001
    changes = apply_contract_rules(
        f'{{"changes": [{{"path": "summary", "after": "{long_text}"}}]}}',
        resume
    )
    assert len(changes) == 0


def test_apply_contract_drops_longer_than_300_on_non_summary():
    resume = {
        "summary": "Dev.",
        "experience": [{"bullets": ["Built stuff."]}],
        "education": [],
        "projects": [],
    }
    long_text = "x" * 301
    changes = apply_contract_rules(
        f'{{"changes": [{{"path": "experience.0.bullets.0", "after": "{long_text}"}}]}}',
        resume
    )
    assert len(changes) == 0


def test_apply_contract_drops_duplicate_paths():
    resume = {
        "summary": "Dev.",
        "experience": [],
        "education": [],
        "projects": [],
    }
    changes = apply_contract_rules(
        '{"changes": [{"path": "summary", "after": "First rewrite"}, {"path": "summary", "after": "Second rewrite"}]}',
        resume
    )
    assert len(changes) == 1  # second duplicate dropped
    assert changes[0]["after"] == "First rewrite"


def test_apply_contract_drops_numbers_in_other_fields():
    resume = {
        "summary": "Dev.",
        "experience": [{"bullets": ["Built 5 features."]}],
        "education": [],
        "projects": [],
    }
    changes = apply_contract_rules(
        '{"changes": [{"path": "experience.0.bullets.0", "after": "Built 10 features."}]}',
        resume
    )
    assert len(changes) == 0


def test_apply_contract_allows_numbers_in_summary_when_present_in_resume():
    resume = {
        "summary": "Developer with 5 years experience.",
        "experience": [],
        "education": [],
        "projects": [],
    }
    # Numbers found in the submitted resume are allowed in summary
    changes = apply_contract_rules(
        '{"changes": [{"path": "summary", "after": "Over 5 years of experience."}]}',
        resume
    )
    assert len(changes) == 1  # number 5 appears in the submitted resume


def test_apply_contract_drops_numbers_in_summary_when_not_in_resume():
    resume = {
        "summary": "Developer.",
        "experience": [],
        "education": [],
        "projects": [],
    }
    # Adding a new number not in the resume should be dropped
    changes = apply_contract_rules(
        '{"changes": [{"path": "summary", "after": "Developer with 5 years experience."}]}',
        resume
    )
    assert len(changes) == 0


def test_apply_contract_strips_whitespace():
    resume = {
        "summary": "Developer.",
        "experience": [],
        "education": [],
        "projects": [],
    }
    changes = apply_contract_rules(
        '{"changes": [{"path": "summary", "after": "  New summary with spaces  "}]}',
        resume
    )
    assert len(changes) == 1
    assert changes[0]["after"] == "New summary with spaces"


def test_apply_contract_strips_fenced_code_block():
    resume = {
        "summary": "Developer.",
        "experience": [],
        "education": [],
        "projects": [],
    }
    changes = apply_contract_rules(
        '```json\n{"changes": [{"path": "summary", "after": "Improved"}]}' + '\n```',
        resume
    )
    assert len(changes) == 1


def test_apply_contract_empty_result():
    resume = {
        "summary": "Developer.",
        "experience": [],
        "education": [],
        "projects": [],
    }
    changes = apply_contract_rules('{"changes": []}', resume)
    assert len(changes) == 0


def test_apply_contract_bad_json_raises_502():
    resume = {"summary": "", "experience": [], "education": [], "projects": []}
    with pytest.raises(JobsError) as exc:
        apply_contract_rules("not json at all", resume)
    assert exc.value.status == 502


def test_apply_contract_missing_changes_key_raises_502():
    resume = {"summary": "", "experience": [], "education": [], "projects": []}
    with pytest.raises(JobsError) as exc:
        apply_contract_rules('{"result": []}', resume)
    assert exc.value.status == 502


def test_apply_contract_changes_not_list_raises_502():
    resume = {"summary": "", "experience": [], "education": [], "projects": []}
    with pytest.raises(JobsError) as exc:
        apply_contract_rules('{"changes": {}}', resume)
    assert exc.value.status == 502


def test_a_full_stop_or_hyphen_beside_a_number_is_not_a_new_number():
    resume = {"summary": "", "experience": [{"bullets": ["Cut reports from 40 minutes to 6", "Taught 2019-2021 intakes"]}]}
    reply = ('{"changes": [{"path": "experience.0.bullets.0", "after": "Cut report time from 40 minutes to 6."},'
             '{"path": "experience.0.bullets.1", "after": "Taught intakes from 2019 to 2021."}]}')
    assert len(apply_contract_rules(reply, resume)) == 2


class FakeDirectory:
    def __init__(self, agent):
        self.agent = agent

    async def get(self, agent_id):
        assert agent_id == "resume-improver"
        return self.agent


class FakeAgent:
    url = "http://agent"


class FakeGateway:
    def __init__(self, answer):
        self.answer, self.prompts = answer, []

    async def interpret(self, url, caller, text):
        self.prompts.append(text)
        return {"response": self.answer}


class FakeUsage:
    def __init__(self, blocked=False):
        self.blocked, self.recorded = blocked, []

    async def check(self, uid):
        return "limit" if self.blocked else None

    async def record(self, *args, **kwargs):
        self.recorded.append(args)


class Caller:
    uid, username, email = "u1", "u", "u@x"


def test_improve_records_usage():
    from src.jobs.resume_improver import ResumeImprover

    gateway, usage = FakeGateway(GOOD), FakeUsage()
    improver = ResumeImprover(FakeDirectory(FakeAgent()), gateway, usage)
    resume = {"summary": "Dev.", "experience": [], "education": [], "projects": []}
    changes = asyncio.run(improver.improve(Caller(), resume))
    assert len(changes) == 1
    assert usage.recorded
    # The model only knows the field names if the prompt spells them out.
    assert "experience.<i>.bullets.<j>" in gateway.prompts[0]


def test_missing_agent_is_503():
    from src.jobs.resume_improver import ResumeImprover

    with pytest.raises(JobsError) as exc:
        asyncio.run(ResumeImprover(FakeDirectory(None), FakeGateway(GOOD), FakeUsage()).improve(Caller(), {}))
    assert exc.value.status == 503


def test_usage_limit_is_429():
    from src.jobs.resume_improver import ResumeImprover

    with pytest.raises(JobsError) as exc:
        asyncio.run(ResumeImprover(FakeDirectory(FakeAgent()), FakeGateway(GOOD), FakeUsage(True)).improve(Caller(), {}))
    assert exc.value.status == 429