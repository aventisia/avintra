from __future__ import annotations

from collections import OrderedDict


def remember[T](cache: OrderedDict[str, T], key: str, default: T, limit: int) -> T:
    value = cache.setdefault(key, default)
    cache.move_to_end(key)
    while len(cache) > limit:
        cache.popitem(last=False)
    return value
