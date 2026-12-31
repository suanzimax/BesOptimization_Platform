"""Offline codec for the two archived SID4 layouts. No device or network I/O."""
from datetime import datetime
from numbers import Integral
import re

_INTEGER = re.compile(rb"(?:0|-?[1-9][0-9]{0,4})")
_SETUP = re.compile(rb"Set-up\t(\d\d)/(\d\d)/(\d{4}) (\d\d):(\d\d):(\d\d) (AM|PM)\n")
_REFERENCE = re.compile(rb"Applied voltages\t(\d{1,2})/(\d{1,2})/(\d{4}) (\d{1,2}):(\d\d):(\d\d) (AM|PM)")


def decode(data):
    if not isinstance(data, bytes) or not 1 <= len(data) <= 4096:
        raise ValueError("Expected 1..4096 bytes")
    first, _, second = data.partition(b"\n")
    reference = first.endswith(b"\r")
    match = (_REFERENCE if reference else _SETUP).fullmatch(second)
    if not match:
        raise ValueError("Unrecognized SID4 layout or timestamp")
    month, day, year, hour, minute, sec = map(int, match.groups()[:6])
    if not 1 <= hour <= 12:
        raise ValueError("Invalid 12-hour clock")
    stamp = datetime(year, month, day, hour % 12 + 12 * (match[7] == b"PM"), minute, sec)
    fields = first.removesuffix(b"\r").split(b"\t")
    if len(fields) != 52 or not all(_INTEGER.fullmatch(v) for v in fields):
        raise ValueError("Expected 52 canonical integers separated by tabs")
    values = tuple(map(int, fields))
    if max(map(abs, values)) > 17000:
        raise ValueError("Outside historical absolute limits")
    return ("Applied voltages" if reference else "Set-up"), values, stamp


def validate(data, baseline):
    kind, values, _ = decode(data)
    ref_kind, ref, _ = decode(baseline)
    if kind != "Set-up" or ref_kind != "Applied voltages":
        raise ValueError("Expected a Set-up candidate and an Applied voltages reference")
    if values[10:] != ref[10:] or any(abs(x - y) > 250 for x, y in zip(values[:10], ref[:10])):
        raise ValueError("Candidate violates historical reference constraints")
    return values


def encode(values, stamp, baseline):
    values = tuple(values)
    if len(values) != 52 or not all(isinstance(v, Integral) and not isinstance(v, bool) for v in values):
        raise ValueError("Expected 52 integers without rounding")
    label = f"{stamp.month:02}/{stamp.day:02}/{stamp.year:04} {stamp.hour % 12 or 12:02}:{stamp.minute:02}:{stamp.second:02}"
    label += " PM" if stamp.hour >= 12 else " AM"
    data = ("\t".join(str(int(v)) for v in values) + "\nSet-up\t" + label + "\n").encode("ascii")
    if validate(data, baseline) != values:
        raise ValueError("Round trip mismatch")
    return data
