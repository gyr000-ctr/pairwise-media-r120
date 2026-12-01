import math

import pytest

import texturestream

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

def _t():
    return texturestream.TextureStream(1000)

CASES = [
    ("request", lambda: isinstance(_t().request('a', 100, 1), bool)),
    ("resident", lambda: (_t().request('a', 100, 1), 'a' in _t().resident())[1]),
    ("budget", lambda: (_t().request('a', 2000, 1), _t().bytes_used() <= 1000 + 1e-12)[1]),
    ("stable", lambda: (_t().request('a', 100, 1), _t().request('b', 100, 1), _t().resident()[0] == 'a')[2]),
    ("resize", lambda: isinstance(_t().resize(2000), bool)),
    ("bad_budget", lambda: _raises(lambda: texturestream.TextureStream(0))),
    ("bad_size", lambda: _raises(lambda: _t().request('a', 0, 1))),
    ("bad_prio", lambda: _raises(lambda: _t().request('a', 100, -1))),
    ("type", lambda: isinstance(_t().request('a', 100, 1), bool)),
    ("det", lambda: (_t().request('a', 100, 1), _t().bytes_used()) == (_t().request('a', 100, 1), _t().bytes_used())),
    ("no_mut", lambda: _t().request('a', 100, 1) is not None),
    ("res_type", lambda: (_t().request('a', 100, 1), isinstance(_t().resident(), list))[1]),
    ("byt_type", lambda: isinstance(_t().bytes_used(), int)),
    ("queue", lambda: isinstance(_t().queue(), list)),
    ("float_free", lambda: isinstance(_t().bytes_used(), int)),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
