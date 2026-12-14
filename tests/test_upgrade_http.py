import io
import urllib.error

import pytest

from proveit.upgrade import http


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def opener_factory(plan):
    calls = []

    def opener(req, timeout=0):
        calls.append(req.full_url)
        step = plan.pop(0)
        if isinstance(step, Exception):
            raise step
        return Resp(step)

    return opener, calls


def err(code, remaining=None):
    h = {"x-ratelimit-remaining": remaining} if remaining is not None else {}
    return urllib.error.HTTPError("https://api.github.com/x", code, "m", h, None)


def test_host_allow_list_and_scheme():
    h = http.Http()
    for bad in ("https://evil.example/x", "http://api.github.com/x", "https://api.github.com.evil.io/x"):
        with pytest.raises(http.Refused):
            h.get_bytes(bad)


def test_retries_transient_then_succeeds_and_caches(tmp_path):
    op, calls = opener_factory([err(503), b'{"a": 1}'])
    h = http.Http(tmp_path, opener=op, sleep=lambda s: None, token="t")
    assert h.get_json("https://api.github.com/repos/a/b") == {"a": 1}
    assert h.get_json("https://api.github.com/repos/a/b") == {"a": 1}  # second read comes from the cache
    assert len(calls) == 2 and h.requests == 2


def test_permanent_is_not_retried_and_rate_limit_is_transient():
    op, calls = opener_factory([err(404)])
    with pytest.raises(http.Permanent):
        http.Http(opener=op, sleep=lambda s: None).get_bytes("https://api.github.com/x")
    assert len(calls) == 1
    op, calls = opener_factory([err(403, "0")] * 3)
    with pytest.raises(http.Transient):
        http.Http(opener=op, sleep=lambda s: None).get_bytes("https://api.github.com/x")
    assert len(calls) == http.RETRIES


def test_oversize_body_is_refused():
    op, _ = opener_factory([b"x" * (http.MAX_BYTES + 1)])
    with pytest.raises(http.Refused):
        http.Http(opener=op).get_bytes("https://api.github.com/x")
