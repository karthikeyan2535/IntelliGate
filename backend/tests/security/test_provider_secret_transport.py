"""Provider credentials must not appear in URLs or error strings."""
import pytest

from app.providers.gemini_provider import GeminiProvider


@pytest.mark.asyncio
async def test_gemini_authenticates_with_header_not_query():
    secret = "private-fixture-key-for-test-only"
    provider = GeminiProvider(secret)
    async with provider._build_client() as client:
        request = client.build_request("POST", "/v1beta/models/test:generateContent", json={})
        assert request.headers["x-goog-api-key"] == secret
        assert secret not in str(request.url)
        assert "key=" not in str(request.url)
