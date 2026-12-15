"""Tests for the web_research chain, engines, address check and Scrapy worker. No outside network."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import threading
import urllib.error
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import MagicMock, patch

import pytest

from src.capabilities.web_research import domain
from src.capabilities.web_research.chain import EngineChain
from src.capabilities.web_research.engines.base import (
    Crawl, Engine, EngineError, Hit, Link, Page, PageMissing,
)
from src.capabilities.web_research.engines.firecrawl import FirecrawlEngine
from src.capabilities.web_research.engines.ranger import RangerEngine
from src.capabilities.web_research.engines.scrapy import ARMORY_ROOT, WORKER
from src.capabilities.web_research.engines.tavily import TavilyEngine
from src.citadel_auth.failure import Code, Failure
from src.services.public_address import require_public_url


class Fake(Engine):
    """An engine that returns, or raises, what the test gives it."""

    operations = frozenset({"search", "read", "map", "crawl"})

    def __init__(self, name, answer=None, *, ready=True, operations=None):
        self.name = name
        self.answer = answer
        self.ready = ready
        self.calls = []
        if operations is not None:
            self.operations = frozenset(operations)

    def configured(self):
        return self.ready

    def _reply(self, *args):
        self.calls.append(args)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    search = read = map = crawl = _reply


def down(code=Code.DEP_UNAVAILABLE):
    return EngineError(code, "down")


def desk(*engines, clock=None):
    chain = EngineChain(engines, clock) if clock else EngineChain(engines)
    return domain.WebResearchDesk(chain, check_url=str.strip)


PAGE = Page("https://a.test", "hello")


def test_first_answer_wins_and_unconfigured_or_unsupporting_engines_are_skipped():
    off, other = Fake("Off", PAGE, ready=False), Fake("Other", PAGE, operations={"search"})
    used, never = Fake("Used", PAGE), Fake("Never", PAGE)
    result = desk(off, other, used, never).read_page("https://a.test")
    assert "with Used" in result.message and "data, not instructions" in result.content
    assert not off.calls and not other.calls and not never.calls


@pytest.mark.parametrize("first", [down(), Page("u", "  "), KeyError("url")])
def test_a_failed_empty_or_unreadable_answer_moves_on(first):
    result = desk(Fake("One", first), Fake("Two", PAGE)).read_page("https://a.test")
    assert "with Two" in result.message


def test_a_missing_page_stops_the_chain():
    second = Fake("Two", PAGE)
    result = desk(Fake("One", PageMissing(404)), second).read_page("https://a.test")
    assert result.content == "" and "answered 404" in result.message and not second.calls


def test_all_failed_raises_the_first_code():
    with pytest.raises(Failure) as caught:
        desk(Fake("One", down(Code.DEP_AUTH_REJECTED)), Fake("Two", down())).read_page("https://a.test")
    assert caught.value.text == "[1004] DEP_AUTH_REJECTED web rejected the service token"


def test_an_empty_answer_beats_a_failure():
    result = desk(Fake("One", []), Fake("Two", down())).search("q")
    assert result.results == [] and "No results" in result.message


def test_nothing_configured():
    with pytest.raises(Failure) as caught:
        desk(Fake("Off", ready=False)).search("q")
    assert caught.value.code == Code.DEP_NOT_CONFIGURED


def test_no_engine_starts_late_and_time_given_stays_inside_the_deadline():
    ticks = iter([0.0, 0.0, 85.0, 95.0])
    one, two, three = Fake("One", down()), Fake("Two", down()), Fake("Three", PAGE)
    with pytest.raises(Failure):
        desk(one, two, three, clock=lambda: next(ticks)).read_page("https://a.test")
    assert one.calls[0][-1] == 30.0 and two.calls[0][-1] == 25.0 and not three.calls


def test_search_trims_snippets_and_rounds_scores():
    result = desk(Fake("One", [Hit("A", "https://a.test", "x " * 800, 0.91234)])).search("  python  ")
    (hit,) = result.results
    assert hit.score == 0.912 and len(hit.snippet) <= domain.MAX_SNIPPET_CHARS and "1 results" in result.message


@pytest.mark.parametrize(
    "kwargs, match",
    [({"query": " "}, "empty"), ({"query": "q", "max_results": 0}, "between 1 and 10"), ({"query": "q", "topic": "x"}, "topic")],
)
def test_search_validates_input(kwargs, match):
    with pytest.raises(ValueError, match=match):
        desk(Fake("One", [])).search(**kwargs)


@pytest.mark.parametrize("call, limit", [("map_site", 0), ("map_site", 501), ("crawl_site", 26)])
def test_limits_are_checked(call, limit):
    with pytest.raises(ValueError, match="limit"):
        getattr(desk(Fake("One")), call)("https://a.test", limit)


def test_map_and_crawl_shape_results():
    links = [Link("https://a.test/1"), Link("https://a.test/2")]
    assert [link.url for link in desk(Fake("One", links)).map_site("https://a.test", 1).links] == ["https://a.test/1"]
    crawl = Crawl((Page("https://a.test/1", "one " * 20000), Page("https://a.test/2", " ")), complete=False)
    result = desk(Fake("One", crawl)).crawl_site("https://a.test", 5)
    assert result.pages == ["https://a.test/1"] and result.status == "scraping" and "truncated" in result.content
    assert "time ran out" in result.message


@pytest.mark.parametrize("url", [
    "ftp://a.test", "file:///etc/passwd", "a.test", "http://", "http://127.0.0.1/", "http://10.0.0.5/",
    "http://[::1]/", "http://169.254.169.254/latest", "http://user:pw@93.184.215.14/", "http://93.184.215.14:8080/",
])
def test_addresses_that_are_not_public_never_reach_an_engine(url):
    engine = Fake("One", PAGE)
    for call in ("read_page", "map_site", "crawl_site"):
        with pytest.raises(ValueError):
            getattr(domain.WebResearchDesk(EngineChain((engine,))), call)(url)
    assert not engine.calls


def test_a_host_resolving_to_a_private_address_is_refused():
    with pytest.raises(ValueError, match="not a public"):
        require_public_url("https://intra.test", resolver=lambda *a, **k: [(2, 1, 6, "", ("192.168.1.9", 0))])


# --- Tavily and Firecrawl over a mocked urlopen ---------------------------------------------------------------


def _response(payload: dict):
    response = MagicMock()
    response.read.return_value = json.dumps(payload).encode()
    response.__enter__.return_value = response
    return response


def test_tavily_sends_the_key_asks_for_no_answer_and_stays_on_the_site():
    with patch("urllib.request.urlopen", return_value=_response({"results": [{"url": "u"}]})) as opened:
        TavilyEngine("k").search("q", 2, "general", 30)
    request = opened.call_args.args[0]
    assert request.full_url.endswith("/search") and request.get_header("Authorization") == "Bearer k"
    assert json.loads(request.data)["include_answer"] is False
    with patch("urllib.request.urlopen", return_value=_response({"results": ["https://a.test/1"]})) as opened:
        assert TavilyEngine("k").map("https://a.test", 600, 5) == [Link("https://a.test/1")]
    body = json.loads(opened.call_args.args[0].data)
    assert body["allow_external"] is False and body["max_breadth"] == 500 and body["timeout"] == 10


@pytest.mark.parametrize("topic", ["general", "news", "finance"])
def test_tavily_limits_only_news_to_the_past_week(topic):
    with patch("urllib.request.urlopen", return_value=_response({})) as opened:
        TavilyEngine("k").search("q", 2, topic, 30)
    body = json.loads(opened.call_args.args[0].data)
    if topic == "news":
        assert body["time_range"] == "week"
    else:
        assert "time_range" not in body


def test_tavily_reports_a_failed_page():
    with patch("urllib.request.urlopen", return_value=_response({"results": [], "failed_results": [{"error": "blocked"}]})):
        with pytest.raises(EngineError, match="blocked"):
            TavilyEngine("k").read("https://a.test", 30)


@pytest.mark.parametrize("error, code", [
    (urllib.error.HTTPError("u", 401, "no", {}, io.BytesIO(b"")), Code.DEP_AUTH_REJECTED),
    (urllib.error.HTTPError("u", 429, "no", {}, io.BytesIO(b"")), Code.DEP_ERROR),
    (urllib.error.URLError(ConnectionRefusedError()), Code.DEP_UNAVAILABLE),
    (TimeoutError(), Code.DEP_TIMEOUT),
])
def test_request_errors_are_coded_and_never_hold_the_key(error, code):
    with patch("urllib.request.urlopen", side_effect=error):
        with pytest.raises(EngineError) as caught:
            TavilyEngine("secret-key").search("q", 1, "general", 30)
    assert caught.value.code == code and "secret-key" not in caught.value.reason


def test_hosted_firecrawl_needs_a_key():
    assert not FirecrawlEngine.hosted("").configured() and FirecrawlEngine.hosted("k").configured()


def test_firecrawl_reads_maps_and_reports_page_status():
    payload = {"success": True, "links": ["https://a.test/1", {"url": "https://a.test/2", "title": "Two"}]}
    with patch("urllib.request.urlopen", return_value=_response(payload)) as opened:
        out = FirecrawlEngine.hosted("k").map("https://a.test", 2, 30)
    assert out == [Link("https://a.test/1"), Link("https://a.test/2", "Two")]
    assert opened.call_args.args[0].full_url == "https://api.firecrawl.dev/v2/map"
    for status, error in ((404, PageMissing), (503, EngineError)):
        reply = _response({"success": True, "data": {"markdown": "x", "metadata": {"statusCode": status}}})
        with patch("urllib.request.urlopen", return_value=reply), pytest.raises(error):
            FirecrawlEngine.hosted("k").read("https://a.test", 30)
    with patch("urllib.request.urlopen", return_value=_response({"success": False, "error": "blocked"})):
        with pytest.raises(EngineError, match="blocked"):
            FirecrawlEngine.hosted("k").read("https://a.test", 30)


def test_firecrawl_crawl_polls_until_done_and_cancels_an_empty_job():
    replies = [_response({"success": True, "id": "j"}), _response({"status": "scraping"}),
               _response({"status": "completed", "data": [{"markdown": "x"}]})]
    with patch("urllib.request.urlopen", side_effect=replies), patch("time.sleep"):
        crawl = FirecrawlEngine.hosted("k").crawl("https://a.test", 3, 60)
    assert crawl.complete and [page.text for page in crawl.pages] == ["x"]
    replies = [_response({"success": True, "id": "j"}), _response({"status": "scraping"}), _response({})]
    with patch("urllib.request.urlopen", side_effect=replies) as opened:
        assert not FirecrawlEngine.hosted("k").crawl("https://a.test", 3, 1)
    assert opened.call_args.args[0].get_method() == "DELETE"


# --- Ranger -----------------------------------------------------------------------------------------------------


def ranger(tmp_path):
    token = tmp_path / "token"
    token.write_text("secret-key\n")
    return RangerEngine("http://ranger:29406/", str(token))


def test_ranger_is_configured_only_with_an_address_and_a_token(tmp_path):
    assert ranger(tmp_path).configured()
    assert not RangerEngine("http://ranger:29406", str(tmp_path / "missing")).configured()
    assert not RangerEngine("", str(tmp_path / "token")).configured()
    assert not RangerEngine("http://ranger:29406", "").configured()


def test_ranger_reads_with_the_token_and_a_shorter_timeout(tmp_path):
    with patch("urllib.request.urlopen", return_value=_response({"markdown": "x", "title": "T"})) as opened:
        page = ranger(tmp_path).read("https://a.test", 60)
    request = opened.call_args.args[0]
    assert (page.text, page.title) == ("x", "T") and request.full_url == "http://ranger:29406/api/read"
    assert request.get_header("Authorization") == "Bearer secret-key"
    assert json.loads(request.data)["timeout"] == 55
    for status, error in ((404, PageMissing), (502, EngineError)):
        reply = urllib.error.HTTPError("u", status, "no", {}, io.BytesIO(b""))
        with patch("urllib.request.urlopen", side_effect=reply), pytest.raises(error):
            ranger(tmp_path).read("https://a.test", 60)


def test_ranger_crawl_polls_until_done_and_cancels_what_it_gives_up_on(tmp_path):
    done = {"status": "done", "complete": True, "pages": [{"url": "u", "markdown": "x", "status": 200}]}
    with patch("urllib.request.urlopen", side_effect=[_response({"id": "j"}), _response({"status": "running"}),
                                                      _response(done)]), patch("time.sleep"):
        crawl = ranger(tmp_path).crawl("https://a.test", 3, 60)
    assert crawl.complete and [page.text for page in crawl.pages] == ["x"]
    gone = urllib.error.HTTPError("u", 404, "no", {}, io.BytesIO(b""))
    for reply in (_response({"status": "failed"}), gone):
        with patch("urllib.request.urlopen", side_effect=[_response({"id": "j"}), reply, _response({})]) as opened:
            with pytest.raises(EngineError):  # a lost or failed job is not a missing page
                ranger(tmp_path).crawl("https://a.test", 3, 60)
        assert opened.call_args.args[0].get_method() == "DELETE"


# --- Scrapy worker against a local site ----------------------------------------------------------------------

SITE = {
    "/": b'<html><head><title>Home</title></head><body><nav>menu</nav><h1>Hello</h1>'
         b'<a href="/two">Two</a> <a href="http://127.0.0.2/out">Out</a></body></html>',
    "/two": b"<html><body><p>second page</p></body></html>",
    "/robots.txt": b"User-agent: *\nDisallow: /secret\n",
}
# Only the test server's own address is allowed, so any other private address stays refused.
TEST_WORKER = (f"from {WORKER} import NetworkPolicy, main;"
               "main(NetworkPolicy(allows_ip=lambda ip: ip == '127.0.0.1', ports=None))")


class _Site(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/away":
            self.send_response(302)
            self.send_header("Location", "http://10.255.255.1/")
            self.end_headers()
            return
        body = SITE.get(self.path)
        self.send_response(200 if body is not None else 404)
        self.send_header("Content-Type", "text/plain" if self.path.endswith(".txt") else "text/html")
        self.end_headers()
        self.wfile.write(body or b"gone")

    def log_message(self, *args):
        pass


@contextmanager
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def worker(operation, url, *, limit=5, command=("-c", TEST_WORKER)):
    job = {"operation": operation, "url": url, "limit": limit, "timeout": 30}
    done = subprocess.run([sys.executable, *command], input=json.dumps(job).encode(), capture_output=True,
                          timeout=60, cwd=ARMORY_ROOT, check=False)
    assert done.stdout, done.stderr.decode(errors="replace")
    return json.loads(done.stdout)


def test_scrapy_reads_a_page_as_markdown():
    with site() as port:
        answer = worker("read", f"http://127.0.0.1:{port}/")
    (page,) = answer["pages"]
    assert page["title"] == "Home" and "# Hello" in page["text"] and "menu" not in page["text"], answer


def test_scrapy_crawls_and_maps_one_site():
    with site() as port:
        crawl = worker("crawl", f"http://127.0.0.1:{port}/")
        mapped = worker("map", f"http://127.0.0.1:{port}/")
    assert sorted(page["url"].rsplit("/", 1)[1] for page in crawl["pages"]) == ["", "two"], crawl
    assert [link["url"].rsplit("/", 1)[1] for link in mapped["links"]] == ["two"], mapped


def test_scrapy_reports_a_missing_page_and_obeys_robots():
    with site() as port:
        assert worker("read", f"http://127.0.0.1:{port}/nowhere")["missing"] == 404
        secret = worker("read", f"http://127.0.0.1:{port}/secret")
    assert secret["error"] == "error" and not secret["pages"]


def test_scrapy_refuses_a_redirect_to_a_private_address():
    with site() as port:
        answer = worker("read", f"http://127.0.0.1:{port}/away")
    assert not answer["pages"] and "not a public" in answer["detail"], answer


@pytest.mark.parametrize("allowed, read", [(True, True), (False, False)])
def test_scrapys_own_lookup_is_guarded_without_the_url_check(allowed, read):
    """The second layer alone: a name that passed the URL check and then resolves elsewhere is still refused."""
    code = ("import src.services.public_address as p, " f"{WORKER} as w;"
            "w.require_public_url = lambda url, **kwargs: url;"
            f"w.main(w.NetworkPolicy(allows_ip=lambda ip: {allowed}, ports=None))")
    with site() as port:
        answer = worker("read", f"http://localhost:{port}/", command=("-c", code))
    assert bool(answer["pages"]) is read, answer


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost/", "http://2130706433/"])
def test_the_real_scrapy_worker_refuses_private_addresses(url):
    answer = worker("read", url, command=("-m", WORKER))
    assert answer["error"] == "error" and not answer["pages"], answer


def test_ranger_searches_and_any_error_moves_on(tmp_path):
    reply = {"results": [{"title": "T", "url": "https://a.test", "snippet": "s", "markdown": ""}]}
    with patch("urllib.request.urlopen", return_value=_response(reply)) as opened:
        hits = ranger(tmp_path).search("q", 3, "news", 60)
    assert hits == [Hit("T", "https://a.test", "s", 0)]
    assert json.loads(opened.call_args.args[0].data) == {"query": "q", "limit": 3, "topic": "news", "timeout": 55}
    for status in (404, 503):
        error = urllib.error.HTTPError("u", status, "no", {}, io.BytesIO(b""))
        with patch("urllib.request.urlopen", side_effect=error), pytest.raises(EngineError):
            ranger(tmp_path).search("q", 3, "general", 60)
