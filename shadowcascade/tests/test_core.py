import math

import pytest

import shadowcascade

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

def _s():
    return shadowcascade.ShadowCascade(3, 1.0, 100.0)

CASES = [
    ("split", lambda: isinstance(_s().split(0), float)),
    ("monotone", lambda: _s().split(0) < _s().split(1)),
    ("last", lambda: abs(_s().split(2) - 100.0) < 1e-6),
    ("density", lambda: isinstance(_s().density(0), float)),
    ("ratio", lambda: abs(_s().density(0) - 1.0) < 0.5),
    ("level", lambda: (_s().level_of(50.0) >= 0)),
    ("bad_levels", lambda: _raises(lambda: shadowcascade.ShadowCascade(0, 1.0, 100.0))),
    ("bad_far", lambda: _raises(lambda: shadowcascade.ShadowCascade(3, 10.0, 1.0))),
    ("bad_dist", lambda: _raises(lambda: _s().level_of(-1.0))),
    ("type", lambda: isinstance(_s().split(0), float)),
    ("det", lambda: _s().split(1) == _s().split(1)),
    ("no_mut", lambda: _s().level_of(5.0) is not None),
    ("dens_type", lambda: isinstance(_s().density(1), float)),
    ("lev_type", lambda: isinstance(_s().level_of(5.0), int)),
    ("float", lambda: isinstance(_s().split(1), float)),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
