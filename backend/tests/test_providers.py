"""Unit tests for the B2B provider layer — request mapping + response normalization."""
import json

import httpx
import pytest

from app.services.providers import ProviderError, ProviderLead, ProviderQuery
from app.services.providers.apollo import ApolloProvider, _size_ranges
from app.services.providers.pdl import PdlProvider, _size_terms


def mock_client(status: int, payload: dict) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=payload)
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


APOLLO_RESPONSE = {
    "people": [
        {
            "first_name": "Ada", "last_name": "Lovelace", "email": "ada@analytica.io",
            "linkedin_url": "https://linkedin.com/in/ada", "title": "CTO",
            "organization": {"name": "Analytica", "primary_domain": "analytica.io"},
        },
        {
            "first_name": "Alan", "last_name": "Turing", "email": None,
            "linkedin_url": "https://linkedin.com/in/alan", "title": "VP Ops",
            "organization": {"name": "Bletchley", "website_url": "bletchley.co"},
        },
    ]
}

PDL_RESPONSE = {
    "status": 200,
    "data": [
        {
            "first_name": "Grace", "last_name": "Hopper", "work_email": "grace@navy.mil",
            "linkedin_url": "https://linkedin.com/in/grace", "job_title": "CTO",
            "job_company_name": "US Navy", "job_company_website": "navy.mil",
        }
    ],
}


class TestProviderLead:
    def test_to_ingest_item_drops_nones(self):
        lead = ProviderLead(first_name="Ada", corporate_email="a@x.io")
        item = lead.to_ingest_item()
        assert item == {"first_name": "Ada", "corporate_email": "a@x.io"}
        assert "last_name" not in item


class TestApollo:
    async def test_search_maps_people(self):
        p = ApolloProvider("k", client=mock_client(200, APOLLO_RESPONSE))
        leads = await p.search(ProviderQuery(roles=["CTO"], max_results=10))
        assert len(leads) == 2
        assert leads[0].corporate_email == "ada@analytica.io"
        assert leads[0].company_domain == "analytica.io"
        assert leads[1].corporate_email is None
        assert leads[1].company_domain == "bletchley.co"  # website_url fallback

    async def test_401_raises_provider_error(self):
        p = ApolloProvider("bad", client=mock_client(401, {"error": "unauthorized"}))
        with pytest.raises(ProviderError, match="Apollo rejected"):
            await p.search(ProviderQuery())

    def test_size_ranges_overlap(self):
        q = ProviderQuery(company_size_min=50, company_size_max=500)
        ranges = _size_ranges(q)
        assert "51,100" in ranges and "201,500" in ranges
        assert "1,10" not in ranges and "10001,1000000000" not in ranges

    def test_size_ranges_empty_when_unset(self):
        assert _size_ranges(ProviderQuery()) == []


class TestPdl:
    async def test_search_maps_people(self):
        p = PdlProvider("k", client=mock_client(200, PDL_RESPONSE))
        leads = await p.search(ProviderQuery(roles=["CTO"]))
        assert leads[0].corporate_email == "grace@navy.mil"
        assert leads[0].title == "CTO"
        assert leads[0].company_domain == "navy.mil"

    async def test_402_raises_provider_error(self):
        p = PdlProvider("k", client=mock_client(402, {}))
        with pytest.raises(ProviderError, match="credits exhausted"):
            await p.search(ProviderQuery())

    def test_size_terms_overlap(self):
        q = ProviderQuery(company_size_min=50, company_size_max=500)
        terms = _size_terms(q)
        assert "51-200" in terms and "201-500" in terms
        assert "1-10" not in terms and "10001+" not in terms

    async def test_search_sends_es_query(self):
        captured = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["body"] = json.loads(request.content)
            captured["size"] = request.url.params.get("size")
            return httpx.Response(200, json={"data": []})

        p = PdlProvider("k", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        await p.search(ProviderQuery(roles=["CTO", "VP Ops"], geographies=["united states"], max_results=7))
        assert captured["size"] == "7"
        must = captured["body"]["query"]["bool"]["must"]
        # roles OR'd into a should-clause, geo as terms filter
        assert any("should" in json.dumps(clause) for clause in must)
        assert {"terms": {"location_country": ["united states"]}} in must
