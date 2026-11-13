import pytest

from cryptoquanttrading.data.ingest import collect
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from phase12_helpers import BASE, MARKET, TF, batch, candle


class FakeSource:
    def __init__(self, *, fail_on_call=None, missing=frozenset()):
        self.fail_on_call = fail_on_call
        self.missing = missing
        self.calls = []

    def fetch_batch(self, market, timeframe, start, end):
        self.calls.append((start,end))
        if len(self.calls) == self.fail_on_call:
            raise RuntimeError('simulated network interruption')
        candles = [candle(i) for i in range(int((start - BASE) / TF.duration),
                                            int((end - BASE) / TF.duration))
                   if i not in self.missing]
        return batch(*candles)


def test_collect_complete_and_repeat_is_noop(tmp_path):
    catalog = SQLiteCatalog(tmp_path)
    source = FakeSource()
    end = BASE + TF.duration * 5
    result = collect(source, catalog, MARKET, TF, BASE, end, page_limit=2)
    assert result.fetched_windows == 3
    assert result.inserted_candles == 5
    assert result.quality.complete
    repeated = collect(source, catalog, MARKET, TF, BASE, end, page_limit=2)
    assert repeated.fetched_windows == 0
    assert repeated.skipped_complete_windows == 3
    assert len(source.calls) == 3


def test_collect_resumes_after_interruption(tmp_path):
    catalog = SQLiteCatalog(tmp_path)
    failing = FakeSource(fail_on_call=2)
    end = BASE + TF.duration * 6
    with pytest.raises(RuntimeError, match='simulated'):
        collect(failing, catalog, MARKET, TF, BASE, end, page_limit=2)
    assert catalog.count(MARKET, TF, BASE, end) == 2
    subsequent = FakeSource()
    result = collect(subsequent, catalog, MARKET, TF, BASE, end, page_limit=2)
    assert result.skipped_complete_windows == 1
    assert result.fetched_windows == 2
    assert result.quality.complete


def test_collect_does_not_hide_missing_candles(tmp_path):
    catalog = SQLiteCatalog(tmp_path)
    result = collect(FakeSource(missing={2}), catalog, MARKET, TF,
                     BASE, BASE + TF.duration * 4, page_limit=2)
    assert result.quality.missing_count == 1
    assert not result.quality.complete
    # The affected window must be rechecked on a later run.
    new_source = FakeSource()
    healed = collect(new_source, catalog, MARKET, TF,
                     BASE, BASE + TF.duration * 4, page_limit=2)
    assert healed.quality.complete
    assert len(new_source.calls) == 1


def test_collect_progress_callback(tmp_path):
    counts = []
    collect(FakeSource(), SQLiteCatalog(tmp_path), MARKET, TF,
            BASE, BASE + TF.duration * 5, page_limit=2,
            on_window=lambda x,y: counts.append((x,y)))
    assert counts == [(1,3),(2,3),(3,3)]
