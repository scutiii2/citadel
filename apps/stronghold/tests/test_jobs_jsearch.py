import asyncio
import json
from datetime import datetime

import httpx
import pytest
from src.jobs import jsearch, settings


RAW = {
    "job_title": "Python Developer", "employer_name": "Acme", "job_city": "Makati", "job_state": "NCR",
    "job_country": "PH", "job_apply_link": "https://boards.example/j/1", "job_publisher": "Jobstreet",
    "job_posted_at_datetime_utc": "2026-12-05T08:00:00.000Z", "job_description": "Build APIs.",
    "job_employment_types": ["FULLTIME"], "job_is_remote": False,
    "job_min_salary": 30000, "job_max_salary": 45000, "job_salary_currency": "PHP",
}


def test_normalize_maps_fields_and_drops_bad_rows():
    row = jsearch.normalize(RAW)
    assert row["title"] == "Python Developer" and row["company"] == "Acme"
    assert row["location"] == "Makati, NCR, PH" and row["types"] == ["FULLTIME"]
    assert row["salary"] == "PHP 30,000 - 45,000" and row["remote"] is False
    assert jsearch.normalize({**RAW, "job_apply_link": "javascript:alert(1)"}) == {}
    assert jsearch.normalize({**RAW, "employer_name": ""}) == {}
    assert jsearch.normalize({**RAW, "job_employment_types": None, "job_employment_type": "CONTRACTOR"})["types"] == ["CONTRACTOR"]


def test_search_sends_country_ph_and_headers():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["params"] = dict(request.url.params)
        seen["path"] = request.url.path
        seen["key"] = request.headers["x-rapidapi-key"]
        return httpx.Response(200, json={"data": {"jobs": [RAW, {"job_title": ""}], "cursor": "c"}})

    client = jsearch.JSearch(lambda: "k1", transport=httpx.MockTransport(handler))
    rows = asyncio.run(client.search("python", remote=True, types=["FULLTIME", "INTERN"]))
    assert len(rows) == 1
    assert seen["key"] == "k1"
    assert seen["params"]["country"] == "ph" and seen["params"]["work_from_home"] == "true"
    assert seen["params"]["employment_types"] == "FULLTIME,INTERN"
    assert seen["path"] == "/search-v2"


def test_normalize_keeps_a_job_with_empty_employment_types():
    row = jsearch.normalize({**RAW, "job_employment_type": "", "job_employment_types": "", "job_salary_currency": None})
    assert row["types"] == [] and row["salary"].strip().startswith("30,000")


def test_remote_comes_from_the_title_when_the_flag_is_false():
    assert jsearch.normalize({**RAW, "job_title": "Developer (Remote)", "job_is_remote": False})["remote"] is True


def test_search_without_key_and_on_429():
    client = jsearch.JSearch(lambda: "", transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    with pytest.raises(jsearch.JSearchError) as no_key:
        asyncio.run(client.search("x", remote=None, types=[]))
    assert no_key.value.not_configured
    limited = jsearch.JSearch(lambda: "k", transport=httpx.MockTransport(lambda r: httpx.Response(429)))
    with pytest.raises(jsearch.JSearchError) as hit:
        asyncio.run(limited.search("x", remote=None, types=[]))
    assert not hit.value.not_configured


def test_budget_counts_per_month_and_stops_at_the_limit(tmp_path):
    now = [datetime(2026, 12, 6)]
    budget = settings.Budget(tmp_path / "s.db", clock=lambda: now[0])
    budget.set_limit(2)
    assert budget.take() and budget.take() and not budget.take()
    assert budget.used() == 2
    now[0] = datetime(2027, 1, 1)
    assert budget.used() == 0 and budget.take()


# Step 5: One real call (needs the user's JSearch key; skip and report if none)
# Ask the user for the key once. Run a single request with `country=ph` for `developer` and print the first result's key names only (never the key):
#
# powershell
# $h = @{ "X-RapidAPI-Key" = $env:JSEARCH_KEY; "X-RapidAPI-Host" = "jsearch.p.rapidapi.com" }
# (Invoke-RestMethod -Uri "https://jsearch.p.rapidapi.com/search?query=developer&country=ph&num_pages=1" -Headers $h).data | Select-Object -First 3 | ForEach-Object { $_.PSObject.Properties.Name -join "," ; $_.job_country; $_.job_publisher }
#
# Check that the field names in the spec exist, that results are in the Philippines, and which publishers appear.
# If a name differs, fix `normalize` and `RAW` in the test, then re-run Step 4.
# Report the result and the plan's request limit to the user.
# SKIPPED: No JSearch key available. Task 2 Step 5 skipped.