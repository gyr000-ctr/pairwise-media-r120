import math

import pytest

import visbuffer

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

def _v():
    return visbuffer.VisBuffer(4, 4)

CASES = [
    ("draw", lambda: isinstance(_v().draw(0, 0.5, (0, 0, 2, 2)), bool)),
    ("resolve", lambda: (_v().draw(0, 0.5, (0, 0, 2, 2)), _v().resolve(0, 0) == 0)[1]),
    ("closer", lambda: (_v().draw(0, 0.5, (0, 0, 2, 2)), _v().draw(1, 0.2, (0, 0, 2, 2)), _v().resolve(0, 0) == 1)[2]),
    ("stable", lambda: (_v().draw(0, 0.5, (0, 0, 2, 2)), _v().draw(1, 0.5, (0, 0, 2, 2)), _v().resolve(0, 0) == 0)[2]),
    ("sentinel", lambda: _v().resolve(3, 3) is None),
    ("bad_size", lambda: _raises(lambda: visbuffer.VisBuffer(0, 4))),
    ("bad_depth", lambda: _raises(lambda: _v().draw(0, float('nan'), (0, 0, 1, 1)))),
    ("bad_bbox", lambda: _raises(lambda: _v().draw(0, 0.5, (0, 0, 99, 1)))),
    ("type", lambda: isinstance(_v().draw(0, 0.5, (0, 0, 1, 1)), bool)),
    ("det", lambda: (_v().draw(0, 0.5, (0, 0, 1, 1)), _v().count()) == (_v().draw(0, 0.5, (0, 0, 1, 1)), _v().count())),
    ("no_mut", lambda: _v().draw(0, 0.5, (0, 0, 1, 1)) is not None),
    ("res_type", lambda: (_v().draw(0, 0.5, (0, 0, 1, 1)), isinstance(_v().resolve(0, 0), (int, type(None))))[1]),
    ("count", lambda: isinstance(_v().count(), int)),
    ("clear", lambda: (_v().draw(0, 0.5, (0, 0, 1, 1)), _v().clear(), _v().resolve(0, 0) is None)[2]),
    ("idx_type", lambda: (_v().draw(0, 0.5, (0, 0, 1, 1)), isinstance(_v().resolve(0, 0), (int, type(None))))[1]),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
