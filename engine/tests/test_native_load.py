"""Windows Smart App Control blocks a native extension on first load; model loading must retry, not fail."""
import pytest

from providers import base
from providers.base import ProviderError, load_native_model

BLOCK = ImportError("DLL load failed while importing _pairwise_fast: An Application Control policy has blocked this file.")


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(base.time, "sleep", lambda _s: None)


def test_retries_until_the_block_clears():
    calls = []

    def fn():
        calls.append(1)
        if len(calls) < 3:
            raise BLOCK
        return "model"

    assert load_native_model(fn, "embedding model") == "model"
    assert len(calls) == 3


def test_persistent_block_becomes_readable_provider_error():
    def fn():
        raise BLOCK

    with pytest.raises(ProviderError) as info:
        load_native_model(fn, "embedding model", attempts=2)
    assert "Windows blocked a native library" in info.value.message


def test_unrelated_import_errors_are_not_retried():
    calls = []

    def fn():
        calls.append(1)
        raise ImportError("No module named 'nope'")

    with pytest.raises(ImportError):
        load_native_model(fn, "embedding model")
    assert len(calls) == 1


def test_embedder_retries_a_blocked_load(monkeypatch):
    from providers.embeddings import LocalHFEmbeddingProvider

    p = LocalHFEmbeddingProvider("fake/model-for-test")
    attempts = []

    class FakeModel:
        def eval(self):
            return self

    def uncached():
        attempts.append(1)
        if len(attempts) == 1:
            raise BLOCK
        return object(), FakeModel()

    monkeypatch.setattr(p, "_load_uncached", uncached)
    try:
        p._load()
        assert p.is_loaded() and len(attempts) == 2
    finally:
        LocalHFEmbeddingProvider._cache.pop("fake/model-for-test", None)
