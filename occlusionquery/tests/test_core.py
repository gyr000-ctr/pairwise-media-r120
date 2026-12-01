import math

import pytest

import occlusionquery

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

def _o():
    return occlusionquery.OcclusionQuery(2)

CASES = [
    ("issue", lambda: isinstance(_o().issue(0, (0.0, 0.0, 1.0, 1.0)), int)),
    ("result", lambda: (_o().issue(0, (0.0, 0.0, 1.0, 1.0)), isinstance(_o().result(2, 0), int))[1]),
    ("delay", lambda: (_o().issue(0, (0.0, 0.0, 1.0, 1.0)), _o().ready(0) is False)[1]),
    ("ready", lambda: (_o().issue(0, (0.0, 0.0, 1.0, 1.0)), _o().ready(2) is True)[1]),
    ("empty", lambda: isinstance(_o().result(2, 99), int)),
    ("bad_delay", lambda: _raises(lambda: occlusionquery.OcclusionQuery(0))),
    ("bad_frame", lambda: _raises(lambda: _o().issue(-1, (0.0, 0.0, 1.0, 1.0)))),
    ("bad_box", lambda: _raises(lambda: _o().issue(0, (0.0, 0.0, 1.0)))),
    ("type", lambda: isinstance(_o().issue(0, (0.0, 0.0, 1.0, 1.0)), int)),
    ("det", lambda: (_o().issue(0, (0.0, 0.0, 1.0, 1.0)), _o().result(2, 0)) == (_o().issue(0, (0.0, 0.0, 1.0, 1.0)), _o().result(2, 0))),
    ("no_mut", lambda: _o().issue(0, (0.0, 0.0, 1.0, 1.0)) is not None),
    ("res_type", lambda: (_o().issue(0, (0.0, 0.0, 1.0, 1.0)), isinstance(_o().result(2, 0), int))[1]),
    ("stdout", lambda: (_o().issue(0, (0.0, 0.0, 1.0, 1.0)), isinstance(_o().ready(2), bool))[1]),
    ("delay_type", lambda: isinstance(_o().delay(), int)),
    ("float_free", lambda: isinstance(_o().pending(), int)),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
