"""Reuse valid public KAP snapshots and defer member lookup until required."""

from collections import OrderedDict
from copy import deepcopy
from threading import Lock
from time import monotonic

from bist_radar.fundamentals.provider import FundamentalProvider

SNAPSHOT_TTL = 3600.0
MAX_SNAPSHOTS = 256


class FundamentalSnapshotCache:
    def __init__(self, *, clock=monotonic):
        self._clock = clock
        self._lock = Lock()
        self._entries = OrderedDict()

    def get(self, symbol, fetch):
        with self._lock:
            now = self._clock()
            cached = self._entries.get(symbol)
            if cached is not None and cached[0] > now:
                self._entries.move_to_end(symbol)
                return deepcopy(cached[1])

            # Failed reports are never cached as valid snapshots.
            snapshot = fetch()
            self._entries[symbol] = (self._clock() + SNAPSHOT_TTL, deepcopy(snapshot))
            self._entries.move_to_end(symbol)
            while len(self._entries) > MAX_SNAPSHOTS:
                self._entries.popitem(last=False)
            return snapshot


snapshot_cache = FundamentalSnapshotCache()


class LazyFundamentalProvider(FundamentalProvider):
    def __init__(self, factory, *, cache=snapshot_cache):
        self._factory = factory
        self._provider = None
        self._cache = cache

    def get_snapshot(self, symbol):
        symbol = symbol.strip().upper()

        def fetch():
            if self._provider is None:
                self._provider = self._factory()
            return self._provider.get_snapshot(symbol=symbol)

        return self._cache.get(symbol, fetch)
