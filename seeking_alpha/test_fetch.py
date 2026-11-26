"""Offline tests for the Seeking Alpha transport: how a session is kept and
replaced, the exit ladder of a refused call, what an answer is read as.

    python -m pytest seeking_alpha/test_fetch.py -q

No network: egress.exit_session is replaced by a fake that records the
calls it is given.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from seeking_alpha import fetch  # noqa: E402


class Response:
    def __init__(self, status=200, payload=None, text=None):
        self.status_code = status
        self._payload = payload
        self.text = text if text is not None else "{}"
        self.headers = {"content-type": "application/json"}

    def json(self):
        if self._payload is None:
            raise ValueError("not JSON")
        return self._payload


class Cookies(dict):
    pass


class Session:
    def __init__(self, exit_name, answers, log):
        self.exit_name, self.answers, self.log = exit_name, answers, log
        self.cookies = Cookies()
        self.closed = False

    def get(self, url, headers=None, timeout=None):
        self.log.append((self.exit_name, id(self), url, dict(headers or {})))
        answer = self.answers.pop(0) if self.answers else Response(200, {"data": []})
        if isinstance(answer, Exception):
            raise answer
        self.cookies["machine_cookie"] = "set-by-the-site"
        return answer

    def close(self):
        self.closed = True


@pytest.fixture
def site(monkeypatch):
    """A fake site: `site.answers` is what the next calls get, `site.log` what was sent."""
    class Site:
        answers, log, sessions = [], [], []
    state = Site()
    state.answers, state.log, state.sessions = [], [], []

    def exit_session(exit_name, impersonate=None):
        assert impersonate == config.SEEKING_ALPHA_IMPERSONATE
        session = Session(exit_name, state.answers, state.log)
        state.sessions.append(session)
        return session

    monkeypatch.setattr(fetch.egress, "exit_session", exit_session)
    monkeypatch.setattr(fetch.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(config, "SEEKING_ALPHA_EXIT", "pool-a")
    monkeypatch.setattr(config, "SEEKING_ALPHA_FALLBACK_EXITS", ("pool-a", "pool-b", "pool-c"))
    monkeypatch.setattr(config, "SEEKING_ALPHA_TRIES", 4)
    monkeypatch.setattr(config, "SEEKING_ALPHA_SESSION_CALLS", 3)
    fetch._local.__dict__.clear()
    yield state
    fetch._local.__dict__.clear()


def test_query_string_is_written_as_the_page_writes_it():
    assert fetch.query_string([("filter[since]", 0), ("include", "author,primaryTickers"), ("skip", None),
                               ("comment_ids[]", 1), ("comment_ids[]", 2), ("slugs", "shop:ca,brk.b")]) == \
        "filter[since]=0&include=author%2CprimaryTickers&comment_ids[]=1&comment_ids[]=2&slugs=shop%3Aca%2Cbrk.b"


def test_a_call_is_sent_like_the_page_sends_it(site):
    site.answers.append(Response(200, {"data": {"id": "146"}}))
    assert fetch.fetch_symbol("aapl") == {"data": {"id": "146"}}
    exit_name, _, url, headers = site.log[0]
    assert exit_name == "pool-a" and url == "https://seekingalpha.com/api/v3/symbols/aapl"
    assert headers == {**fetch.API_HEADERS, "referer": "https://seekingalpha.com/symbol/AAPL"}
    assert "accept-language" not in headers and "user-agent" not in headers         # the session's own


def test_the_data_hosts_get_their_own_headers(site):
    fetch.fetch_quotes(["aapl", "shop:ca"])
    fetch.fetch_chart(146, "1Y")
    assert site.log[0][2] == "https://finance-api.seekingalpha.com/real_time_quotes?sa_slugs=aapl%2Cshop%3Aca"
    assert site.log[1][2] == "https://static.seekingalpha.com/cdn/finance-api/lua_charts?period=1Y&ticker_id=146"
    assert site.log[0][3] == fetch.DATA_HEADERS and site.log[0][3]["origin"] == "https://seekingalpha.com"


def test_nothing_is_carried_to_the_next_call(site):
    fetch.fetch_splits("aapl")
    assert site.sessions[0].cookies == {}


def test_a_session_serves_its_calls_then_a_fresh_exit_replaces_it(site):
    for _ in range(7):
        fetch.fetch_splits("aapl")
    used = [session_id for _, session_id, _, _ in site.log]
    assert len(set(used[:3])) == 1 and len(set(used[3:6])) == 1 and used[0] != used[3] != used[6]
    assert len(site.sessions) == 3 and site.sessions[0].closed and site.sessions[1].closed and not site.sessions[2].closed


def test_a_refused_call_moves_down_the_ladder_on_fresh_sessions(site):
    block = Response(403, {"appId": "PXxgCxM9By", "blockScript": "/x/captcha.js"}, text='{"appId":"PXxgCxM9By"}')
    site.answers.extend([block, block, block, Response(200, {"data": [1]})])
    assert fetch.fetch_splits("aapl") == {"data": [1]}
    assert [entry[0] for entry in site.log] == ["pool-a", "pool-a", "pool-b", "pool-c"]
    assert len({entry[1] for entry in site.log}) == 4                               # no refused session is used again
    assert all(session.closed for session in site.sessions[:3])


def test_the_tries_run_out(site):
    site.answers.extend([Response(403, {"appId": "x"})] * 4)
    with pytest.raises(fetch.SeekingAlphaBlocked):
        fetch.fetch_splits("aapl")
    assert len(site.log) == 4


def test_a_transport_failure_is_retried(site):
    site.answers.extend([ConnectionError("reset"), Response(200, {"data": []})])
    assert fetch.fetch_splits("aapl") == {"data": []}
    assert len(site.log) == 2


@pytest.mark.parametrize("answer,error,calls", [
    (Response(404, {"errors": [{"detail": "Record Not Found"}]}), fetch.SeekingAlphaNotFound, 1),
    (Response(400, {"errors": [{"detail": "Parameter page[size] cannot be greater than 100"}]}), fetch.SeekingAlphaBadRequest, 1),
])
def test_final_answers_are_not_retried(site, answer, error, calls):
    site.answers.append(answer)
    with pytest.raises(error) as raised:
        fetch.fetch_symbol("zzzzqq")
    assert len(site.log) == calls
    if error is fetch.SeekingAlphaBadRequest:
        assert "cannot be greater than 100" in str(raised.value)


def test_a_page_where_json_was_expected_is_a_block(site):
    site.answers.extend([Response(200, None, text="<html>Access to this page has been denied</html>"),
                         Response(200, {"data": []})])
    assert fetch.fetch_splits("aapl") == {"data": []}
    assert len(site.log) == 2


def test_a_5xx_is_an_upstream_error(site):
    site.answers.extend([Response(503, {})] * 4)
    with pytest.raises(fetch.SeekingAlphaUpstreamError) as raised:
        fetch.fetch_splits("aapl")
    assert not isinstance(raised.value, fetch.SeekingAlphaBlocked)


def test_list_links(site):
    fetch.fetch_symbol_list("aapl", "news", 2, until=1793491200, category="dividend_news")
    fetch.fetch_symbol_list("aapl", "analysis", 1, rating="4")
    fetch.fetch_symbol_list("aapl", "transcripts", 1)
    fetch.fetch_news_list("m-a", 3)
    fetch.fetch_articles_list("stock-ideas/technology", 1)
    fetch.fetch_comments("news", "4675784", ["1", "2"])
    urls = [entry[2] for entry in site.log]
    assert urls[0] == ("https://seekingalpha.com/api/v3/symbols/aapl/news?filter[since]=0&filter[until]=1793491200"
                       "&filter[category]=dividend_news&id=aapl&include=author%2CprimaryTickers%2CsecondaryTickers%2Csentiments%2CotherTags"
                       "&isMounting=true&lang=en&page[size]=40&page[number]=2")
    assert "filter[sentiments][]=4" in urls[1] and "filter[category]" not in urls[1]
    assert "filter[only]=transcripts" in urls[2]
    assert "filter[category]=market-news%3A%3Am-a" in urls[3] and "author" not in urls[3] and "page[size]=25" in urls[3]
    assert "filter[category]=stock-ideas%3A%3Atechnology" in urls[4]
    assert urls[5].startswith("https://seekingalpha.com/api/v3/news/4675784/comments?comment_ids[]=1&comment_ids[]=2&include=user")
    assert site.log[3][3]["referer"] == "https://seekingalpha.com/market-news/m-a"
