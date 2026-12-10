"""Core API limits and URL-import SSRF regression coverage."""
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.api.v1.coding import SubmitProblemRequest
from app.ingestion.importer import ProblemImporter


@pytest.mark.parametrize("url", [
    "http://codeforces.com/problemset/problem/1/A",
    "https://codeforces.com.evil.example/problemset/problem/1/A",
    "https://evil.example/codeforces.com/problemset/problem/1/A",
    "https://codeforces.com@127.0.0.1/problemset/problem/1/A",
    "https://127.0.0.1/?url=codeforces.com",
    "https://codeforces.com:8443/problemset/problem/1/A",
    "https://user:password@codeforces.com/problemset/problem/1/A",
    "https://codeforces.com/admin",
    "https://leetcode.com/graphql",
    "file:///codeforces.com/problemset/problem/1/A",
    "https://[broken",
])
@pytest.mark.asyncio
async def test_import_rejects_untrusted_urls_without_network(monkeypatch, url):
    importer = ProblemImporter()
    cf = AsyncMock()
    lc = AsyncMock()
    monkeypatch.setattr(importer, "_import_codeforces", cf)
    monkeypatch.setattr(importer, "_import_leetcode", lc)
    with pytest.raises(ValueError):
        await importer.import_from_url(url)
    cf.assert_not_called()
    lc.assert_not_called()


@pytest.mark.parametrize("url,method,canonical", [
    ("https://codeforces.com/problemset/problem/1/A?x=1#fragment", "_import_codeforces", "https://codeforces.com/problemset/problem/1/A"),
    ("https://www.codeforces.com/contest/1/problem/A", "_import_codeforces", "https://www.codeforces.com/contest/1/problem/A"),
    ("https://codeforces.com/gym/100000/problem/A", "_import_codeforces", "https://codeforces.com/gym/100000/problem/A"),
    ("https://codeforces.com/group/abc123/contest/1/problem/A", "_import_codeforces", "https://codeforces.com/group/abc123/contest/1/problem/A"),
    ("https://leetcode.com/problems/two-sum/description/", "_import_leetcode", "https://leetcode.com/problems/two-sum/description/"),
])
@pytest.mark.asyncio
async def test_valid_problem_urls(monkeypatch, url, method, canonical):
    importer = ProblemImporter()
    fetch = AsyncMock(return_value="problem")
    monkeypatch.setattr(importer, method, fetch)
    assert await importer.import_from_url(url) == "problem"
    fetch.assert_awaited_once_with(canonical)


@pytest.mark.parametrize("change", [
    {"max_attempts": 0}, {"max_attempts": 100},
    {"cost_budget_usd": None}, {"cost_budget_usd": float("inf")},
    {"cost_budget_usd": -1}, {"cost_budget_usd": 10},
    {"latency_budget_ms": 0}, {"latency_budget_ms": 999999},
    {"language": "bash"}, {"routing_mode": "unknown"},
    {"statement": "x" * 100001}, {"test_cases": []},
    {"test_cases": [{"input": "x" * 65537, "expected": "1"}]},
    {"test_cases": [{"input": "1", "expected": "1"}] * 26},
    {"problem_id": "not-a-uuid"},
])
def test_submission_limits(change):
    payload = {"title": "Sum", "statement": "Sum the numbers.",
               "test_cases": [{"input": "1", "expected": "1"}]}
    with pytest.raises(ValidationError):
        SubmitProblemRequest(**(payload | change))


def test_normal_submission_defaults():
    request = SubmitProblemRequest(statement="Sum the numbers.",
                                   test_cases=[{"input": "1", "expected": "1"}])
    assert request.max_attempts == 3
    assert request.cost_budget_usd == .05
    assert request.routing_mode == "intelligent"


@pytest.mark.asyncio
async def test_codeforces_reader_fallback_returns_full_statement(monkeypatch):
    import httpx

    html = """
    <div class="problem-statement">
      <div class="header">
        <div class="title">A. New Problem</div>
        <div class="time-limit">2 seconds</div>
        <div class="memory-limit">256 megabytes</div>
      </div>
      <div><p>Find the answer.</p></div>
      <div class="input-specification"><div class="section-title">Input</div><p>One integer n.</p></div>
      <div class="output-specification"><div class="section-title">Output</div><p>Print n.</p></div>
      <div class="sample-tests"><div class="sample-test">
        <div class="input"><pre>7</pre></div>
        <div class="output"><pre>7</pre></div>
      </div></div>
      <div class="note"><div class="section-title">Note</div><p>It is seven.</p></div>
    </div>
    """
    requested_urls = []

    class MockClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, headers=None):
            requested_urls.append((url, headers))
            request = httpx.Request("GET", url)
            if url == "https://codeforces.com/contest/999/problem/A":
                return httpx.Response(403, request=request)
            return httpx.Response(200, text=html, request=request)

    monkeypatch.setattr("app.ingestion.importer.httpx.AsyncClient", MockClient)
    imported = await ProblemImporter()._import_codeforces(
        "https://codeforces.com/contest/999/problem/A"
    )

    assert imported.title == "New Problem"
    assert "Find the answer." in imported.statement
    assert "Input\nOne integer n." in imported.statement
    assert "Output\nPrint n." in imported.statement
    assert "Note\nIt is seven." in imported.statement
    assert imported.sample_test_cases == [{"input": "7\n", "expected": "7\n"}]
    assert requested_urls[1][0] == (
        "https://r.jina.ai/https://codeforces.com/contest/999/problem/A"
    )
    assert requested_urls[1][1]["X-Return-Format"] == "html"


@pytest.mark.asyncio
async def test_codeforces_import_rejects_metadata_only_fallback(monkeypatch):
    import httpx

    class MockClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, headers=None):
            request = httpx.Request("GET", url)
            return httpx.Response(403, request=request)

    monkeypatch.setattr("app.ingestion.importer.httpx.AsyncClient", MockClient)
    with pytest.raises(ValueError, match="complete Codeforces statement"):
        await ProblemImporter()._import_codeforces(
            "https://codeforces.com/contest/999/problem/A"
        )
