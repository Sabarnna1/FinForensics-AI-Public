"""Process-local caching around deterministic analysis and API responses."""

import logging
from collections import Counter, OrderedDict
from hashlib import sha256
from json import loads
from threading import Lock
from time import perf_counter

import numpy as np
import scipy
from pydantic_core import to_json

from . import analysis
from .store import case_id

LOG = logging.getLogger(__name__)


def identity(*parts):
    return sha256(to_json(parts, inf_nan_mode="strings")).digest()


class BoundedCache:
    """Byte- and entry-bounded LRU with striped single-flight on misses."""

    def __init__(self, name, max_entries, max_bytes, size=len):
        self.name, self.max_entries, self.max_bytes, self.size = name, max_entries, max_bytes, size
        self.entries = OrderedDict()
        self.bytes = 0
        self.counts = Counter()
        self.lock = Lock()
        self.stripes = tuple(Lock() for _ in range(32))

    def get(self, key):
        with self.lock:
            item = self.entries.get(key)
            if item is not None:
                self.entries.move_to_end(key)
                self.counts["hits"] += 1
                LOG.debug("cache=%s event=hit entries=%d", self.name, len(self.entries))
                return item[0]
            return None

    def put(self, key, value):
        size = self.size(value)
        if size > self.max_bytes or not self.max_entries:
            self.record("oversized")
            return
        with self.lock:
            previous = self.entries.pop(key, None)
            if previous is not None:
                self.bytes -= previous[1]
            self.entries[key] = (value, size)
            self.bytes += size
            while len(self.entries) > self.max_entries or self.bytes > self.max_bytes:
                _, (_, removed) = self.entries.popitem(last=False)
                self.bytes -= removed
                self.counts["evictions"] += 1
                LOG.debug("cache=%s event=eviction entries=%d bytes=%d", self.name, len(self.entries), self.bytes)

    def record(self, event):
        with self.lock:
            self.counts[event] += 1

    def stats(self):
        with self.lock:
            return {**self.counts, "entries": len(self.entries), "bytes": self.bytes}

    def resolve(self, key_factory, compute, encode=lambda value: value, decode=lambda value: value):
        try:
            key = key_factory()
        except Exception:
            self.record("failures")
            LOG.warning("cache=%s event=key_failure", self.name)
            return compute()
        with self.stripes[key[0] % len(self.stripes)]:
            try:
                hit = self.get(key)
                if hit is not None:
                    return decode(hit)
            except Exception:
                self.record("failures")
                LOG.warning("cache=%s event=read_failure", self.name)
            self.record("misses")
            started = perf_counter()
            result = compute()
            LOG.debug("cache=%s event=calculated duration_ms=%.3f", self.name, 1000 * (perf_counter() - started))
            try:
                self.put(key, encode(result))
            except Exception:
                self.record("failures")
                LOG.warning("cache=%s event=write_failure", self.name)
            return result


def inference_version():
    return (analysis.BENFORD_METHOD_VERSION, np.__version__, scipy.__version__,
            analysis.TRIALS, analysis.SEED, analysis.ALPHA, analysis.BENFORD_P.tolist(), analysis.FAL_P.tolist())


def financial_version():
    return (analysis.FINANCIAL_METHOD_VERSION, analysis.COEFFICIENTS, analysis.INTERCEPT,
            analysis.M_THRESHOLD, analysis.INDEX_RULES, analysis.SIGNAL_RULES,
            analysis.SUPPLEMENTARY, analysis.ALTMAN_MODELS)


def statement_content(row):
    return row.model_dump(mode="json", exclude={"observations"}) if row is not None else None


def calculation_content(row, *, include_observations=False):
    if row is None:
        return None
    excluded = {"documented_inputs"}
    if not include_observations:
        excluded.add("observations")
    content = row.model_dump(mode="json", exclude=excluded)
    if row.fiscal_end is not None:
        content["dated_period_policy"] = analysis.DATED_PERIOD_POLICY_VERSION
    return content


class AnalysisCache:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.responses = BoundedCache("response", 96, 24 * 1024**2)
        self.periods = BoundedCache("financial_period", 1024, 12 * 1024**2)
        self.digits = BoundedCache("digit_result", 256, 2 * 1024**2)
        self.nulls = BoundedCache("ks_null", 12, 12 * 30000 * 8, size=lambda value: len(value[0]))

    def stats(self):
        return {cache.name: cache.stats() for cache in (self.responses, self.periods, self.digits, self.nulls)}

    def changed(self):
        # Successful writes transition to a different content key if their inputs changed.
        self.responses.record("write_events")
        LOG.debug("cache event=committed_write invalidation=content_identity")

    def response(self, kind, scope, content, compute):
        build = lambda: to_json(compute())
        if not self.enabled:
            return build()
        return self.responses.resolve(lambda: identity(kind, scope, financial_version(), analysis.RECEIVABLES_COMPARISON_VERSION,
                                                       inference_version(), content), build)

    def _json(self, cache, key, compute):
        return cache.resolve(key, compute, to_json, loads) if self.enabled else compute()

    def null(self, n, probabilities, trials, seed, alpha):
        build = lambda: analysis.simulate_ks_null(n, probabilities, trials, seed, alpha)
        if not self.enabled:
            return build()
        return self.nulls.resolve(
            lambda: identity(analysis.BENFORD_METHOD_VERSION, np.__version__, scipy.__version__,
                             n, probabilities.tolist(), trials, seed, alpha),
            build,
            lambda result: (result[0].tobytes(), result[1]) if result[0] is not None else (b"", None),
            lambda result: (np.frombuffer(result[0], dtype=np.float64), result[1]) if result[0] else (None, None),
        )

    def annual(self, scope, sample):
        return self._json(self.digits,
                          lambda: identity("sample", scope, inference_version(), sample.model_dump(mode="json")),
                          lambda: analysis.analyze_digits(sample, simulate=self.null))

    def history(self, scope, samples, basis, currency, years=None):
        scope = (scope, basis, currency)

        def pooled(values, name, source, eligible, non_finite):
            return self._json(self.digits,
                lambda: identity("pool", scope, inference_version(), values, name, source, eligible, non_finite),
                lambda: analysis.analyze_digit_values(values, name, source, eligible, non_finite, simulate=self.null))

        return analysis.digit_history(samples, basis, currency, years,
                                      annual_analyzer=lambda sample: self.annual(scope, sample), pool_analyzer=pooled)

    def analyze(self, case, include_digits=True, series=None, start=None, end=None, *, synthetic=False):
        if not self.enabled:
            return analysis.analyze(case, include_digits, series, start, end)
        scope = (synthetic, case_id(case))
        metadata = case.model_dump(mode="json", exclude={"statements", "samples", "sample"})
        method = (financial_version(), analysis.RECEIVABLES_COMPARISON_VERSION)

        def period(current, prior, issuer):
            return self._json(self.periods,
                lambda: identity(scope, method, metadata, calculation_content(current), calculation_content(prior)),
                lambda: analysis.analyze_period(current, prior, issuer))

        return analysis.analyze(case, include_digits, series, start, end, period_analyzer=period,
            sample_analyzer=lambda sample: self.annual((scope, "unassigned"), sample),
            history_analyzer=lambda samples, basis, currency, years: self.history(scope, samples, basis, currency, years))
