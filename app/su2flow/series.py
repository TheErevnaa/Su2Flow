"""Time values shared by the native reader, desktop API and project storage."""
from decimal import Decimal, InvalidOperation
import math
from typing import NamedTuple

def time_key(value):
    try:
        t=Decimal(str(value).strip())
    except InvalidOperation:
        raise ValueError('Enter a numeric time in seconds.') from None
    if not t.is_finite() or not math.isfinite(float(t)) or (t and not float(t)):
        raise ValueError('A finite time representable by the reader is required.')
    return str(t) if t else '0'

def timeline(rows):
    result=sorted(((time_key(t),item) for t,item in rows),key=lambda x:Decimal(x[0]))
    if not result:
        raise ValueError('Select at least one solution.')
    for (a,_),(b,_) in zip(result,result[1:]):
        if math.isclose(float(a),float(b),rel_tol=1e-9,abs_tol=1e-12):
            raise ValueError(f'Times {a} and {b} are indistinguishable to the reader.')
    return result

class Series(NamedTuple):
    selected: str
    frames: tuple  # (seconds, suffix, bytes)
    moving: bool = False

