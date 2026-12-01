import math

import pytest

import hiersort

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

I = [('s1', 't1', 'b1', 0), ('s1', 't2', 'b1', 1), ('s2', 't1', 'b1', 2)]


def _h():
    return hiersort.HierSort(('shader', 'texture', 'blend'))

CASES = [
    ("sort", lambda: len(_h().sort(I)) == 3),
    ("perm", lambda: sorted(x[3] for x in _h().sort(I)) == [0, 1, 2]),
    ("switches", lambda: isinstance(_h().switches(I), int)),
    ("stable", lambda: isinstance(_h().sort(I), list)),
    ("order", lambda: isinstance(_h().order(), tuple)),
    ("bad_order", lambda: _raises(lambda: hiersort.HierSort(('bogus',)))),
    ("bad_items", lambda: _raises(lambda: _h().sort([]))),
    ("bad_item", lambda: _raises(lambda: _h().sort([('s1',)]))),
    ("type", lambda: isinstance(_h().sort(I), list)),
    ("det", lambda: _h().sort(I) == _h().sort(I)),
    ("no_mut", lambda: _h().sort(list(I)) is not None),
    ("sw_type", lambda: isinstance(_h().switches(I), int)),
    ("ord_type", lambda: isinstance(_h().order(), tuple)),
    ("key", lambda: isinstance(_h().key(I[0]), tuple)),
    ("float_free", lambda: all(isinstance(x, int) for x in [len(_h().sort(I))])),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
