from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Event

import numpy as np
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend import analysis
from backend.caching import AnalysisCache, BoundedCache, identity
from backend.demo import demo_cases
from backend.main import create_app
from backend.models import DigitSample, Statement
from backend.store import Repository, case_id


def cache_fixture():
    case = demo_cases()[0].model_copy(update={"sample": None, "samples": []})
    return case


def annual(row, scale=1, eligible=True):
    return DigitSample(name="Synthetic transactions", source="Synthetic ledger", eligible=eligible,
                       basis=row.basis, currency=row.currency, fiscal_year=row.fiscal_year, unit="crores",
                       population="synthetic", independent_across_years=True,
                       values=[scale * 10 ** (index * 4 / 80) for index in range(80)])


def test_period_hits_range_reuse_and_prior_correction():
    case = cache_fixture()
    cache = AnalysisCache()
    baseline = cache.analyze(case, include_digits=False)
    assert baseline == analysis.analyze(case, include_digits=False)
    assert cache.analyze(case, include_digits=False, start=2026)["periods"] == baseline["periods"][-1:]
    assert cache.periods.stats()["hits"] == 1
    changed = [row.model_copy(update={"amounts": {**row.amounts, "revenue": row.amounts["revenue"] * 1.1}})
               if row.fiscal_year == 2025 else row for row in case.statements]
    altered = case.model_copy(update={"statements": changed})
    result = cache.analyze(altered, include_digits=False)
    assert result == analysis.analyze(altered, include_digits=False)
    assert result["periods"][0] == baseline["periods"][0]
    assert [row["beneish"]["score"] for row in result["periods"][1:]] != [
        row["beneish"]["score"] for row in baseline["periods"][1:]]
    assert cache.periods.stats()["misses"] == len(case.statements) + 2


def test_cross_case_basis_currency_altman_and_methodology_keys(monkeypatch):
    original = cache_fixture()
    cache = AnalysisCache()
    cases = [
        original,
        original.model_copy(update={"symbol": "OTHER"}),
        original.model_copy(update={"statements": [row.model_copy(update={"basis": "Standalone"}) for row in original.statements]}),
        original.model_copy(update={"statements": [row.model_copy(update={"currency": "USD"}) for row in original.statements]}),
        original.model_copy(update={"altman_variant": "original", "company_type": "public_manufacturing"}),
        original.model_copy(update={"sector": "Banking"}),
    ]
    for case in cases:
        assert cache.analyze(case, include_digits=False) == analysis.analyze(case, include_digits=False)
    misses = cache.periods.stats()["misses"]
    assert misses == len(cases) * len(original.statements)
    monkeypatch.setattr(analysis, "FINANCIAL_METHOD_VERSION", "synthetic-next-version")
    cache.analyze(original, include_digits=False)
    assert cache.periods.stats()["misses"] == misses + len(original.statements)


def test_null_shared_across_companies_and_agrees_with_original_inference(monkeypatch):
    case = cache_fixture()
    row = max(case.statements, key=lambda p: p.fiscal_year)
    first, second = annual(row), annual(row, 3)
    cache = AnalysisCache()
    for scope, sample in (("first-company", first), ("second-company", second)):
        actual = cache.annual(scope, sample)
        expected = analysis.analyze_digits(sample)
        assert actual == expected
        raw = analysis.multinomial.rvs(actual["n"], analysis.BENFORD_P, size=30000,
                                       random_state=np.random.default_rng(1729))
        distances = np.max(np.abs(np.cumsum(raw / actual["n"] - analysis.BENFORD_P, axis=1)), axis=1)
        assert actual["p_value"] == (1 + np.count_nonzero(distances >= actual["statistic"] - 1e-12)) / 30001
        assert actual["critical"] == float(np.quantile(distances, .95, method="higher"))
        assert actual["coursework_cutoff"] == 1.36 / actual["n"]**.5
    assert cache.nulls.stats()["misses"] == cache.nulls.stats()["hits"] == 1
    assert cache.nulls.stats()["bytes"] == 30000 * 8
    assert cache.annual("first-company", annual(row, eligible=False))["p_value"] is None
    assert cache.nulls.stats()["hits"] == 1
    monkeypatch.setattr(analysis, "BENFORD_METHOD_VERSION", "synthetic-next-version")
    cache.annual("second-company", second)
    assert cache.nulls.stats()["misses"] == 2


def test_bounded_lru_and_concurrent_calculation():
    cache = BoundedCache("test", max_entries=2, max_bytes=4)
    entered, release = Event(), Event()
    shared = identity("shared")

    def compute():
        entered.set()
        assert release.wait(5)
        return b"ab"

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(cache.resolve, lambda: shared, compute) for _ in range(4)]
        assert entered.wait(5)
        release.set()
        assert [future.result(timeout=5) for future in futures] == [b"ab"] * 4
    assert cache.stats()["misses"] == 1 and cache.stats()["hits"] == 3
    cache.put(identity("old"), b"12")
    cache.get(shared)
    cache.put(identity("new"), b"34")
    assert cache.get(identity("old")) is None
    cache.put(identity("oversize"), b"12345")
    assert cache.stats()["entries"] == 2 and cache.stats()["bytes"] == 4 and cache.stats()["evictions"] == 1


def test_cache_failures_fall_back_to_calculation(monkeypatch):
    cache = AnalysisCache()
    case = cache_fixture()

    def unavailable(*args):
        raise RuntimeError("synthetic cache failure")

    monkeypatch.setattr(cache.periods, "get", unavailable)
    monkeypatch.setattr(cache.periods, "put", unavailable)
    assert cache.analyze(case, include_digits=False) == analysis.analyze(case, include_digits=False)
    assert cache.periods.stats()["failures"] == 2 * len(case.statements)


def test_dated_market_equity_and_new_preceding_year_invalidate_period():
    issuer = cache_fixture().model_copy(update={"altman_variant": "original", "company_type": "public_manufacturing"})
    latest = max(issuer.statements, key=lambda p: p.fiscal_year)
    snapshot = latest.model_dump()
    snapshot["amounts"]["total_liabilities"] = 800
    snapshot.update(end_month=3, market_equity={"value": 1000, "as_of": f"{latest.fiscal_year}-03-31", "source": "Synthetic price"})
    current = Statement.model_validate(snapshot)
    case = issuer.model_copy(update={"statements": [current]})
    cache = AnalysisCache()
    first = cache.analyze(case)["periods"][0]
    assert first["beneish"]["status"] == "incompatible_periods"
    previous = current.model_copy(update={"fiscal_year": current.fiscal_year - 1, "market_equity": None})
    market = current.market_equity.model_copy(update={"value": 2000})
    revised = case.model_copy(update={"statements": [previous, current.model_copy(update={"market_equity": market})]})
    updated = cache.analyze(revised, start=current.fiscal_year)["periods"][0]
    assert updated == analysis.analyze(revised, start=current.fiscal_year)["periods"][0]
    assert updated["beneish"]["status"] == "calculated"
    assert updated["altman"]["components"][3]["value"] == 2 * first["altman"]["components"][3]["value"]


def test_pool_requires_confirmed_independence_even_when_warm():
    case = cache_fixture()
    latest, previous = sorted(case.statements, key=lambda item: item.fiscal_year)[-2:]
    first, second = annual(latest), annual(previous, 2)
    cache = AnalysisCache()
    scope = ("test", case_id(case))
    args = (first.basis, first.currency)
    good = cache.history(scope, [first, second], *args)
    assert good["pooled"]["suitable"]
    assert cache.history(scope, [first, second], *args) == good
    overlap = second.model_copy(update={"independent_across_years": False})
    assert cache.history(scope, [first, overlap], *args)["pooled"] is None

def test_http_cache_changes_after_persisted_samples_revisions_and_restart(tmp_path):
    path = tmp_path / "cache.sqlite3"
    case = cache_fixture()
    saved = Repository(path)
    saved.store([case])
    row = max(case.statements, key=lambda p: p.fiscal_year)
    key = case_id(case)
    root = f"/api/cases/{key}"
    app = create_app(path)
    with TestClient(app) as client:
        def get(suffix=""):
            return client.get(root + suffix, params={"synthetic": False}).json()

        initial = get()
        assert get() == initial
        assert app.state.analysis_cache.responses.stats()["hits"] == 1
        old_sample = annual(row)
        saved.set_sample(key, old_sample)
        assert get("/digits/history")["annual"][0]["result"]["p_value"] is not None
        updated = get()
        assert updated != initial
        new_sample = annual(row, 7, eligible=False)
        assert client.put(root + "/digits", json=new_sample.model_dump(mode="json")).is_success
        assert get("/digits/history")["annual"][0]["result"]["p_value"] is None
        orig = next(item for item in case.statements if item.fiscal_year == row.fiscal_year - 1)
        revision = orig.model_copy(update={"amounts": {**orig.amounts, "revenue": 1}})
        saved.store([case.model_copy(update={"statements": [revision]})], merge=True, replace=True)
        final = get()
        assert final["analysis"]["periods"] != updated["analysis"]["periods"]
        assert saved.revisions(key)
        with TestClient(create_app(path, cache_enabled=False)) as uncached:
            for suffix in ("", "/digits/history", "/export/csv", "/export/xlsx"):
                params = {"synthetic": False}
                a, b = (client.get(root + suffix, params=params), uncached.get(root + suffix, params=params))
                assert a.is_success and b.is_success
                if suffix == "/export/xlsx":
                    def values(response):
                        with BytesIO(response.content) as buffer:
                            workbook = load_workbook(buffer, read_only=True)
                            try:
                                return list(workbook.active.values)
                            finally:
                                workbook.close()
                    assert values(a) == values(b)
                else:
                    assert a.content == b.content
    restarted = create_app(path)
    with TestClient(restarted) as client:
        assert restarted.state.analysis_cache.responses.stats()["entries"] == 0
        assert client.get(root, params={"synthetic": False}).json() == final
        assert restarted.state.analysis_cache.responses.stats()["misses"] == 1
