#!/usr/bin/env python3
"""Writes tests/cron/next.json, the oracle tests/test_cron.fls compares Cron.NextN against.

    python3 tests/make_cron_fixtures.py        # rewrites tests/cron/next.json (stdlib only)

It shares no code or algorithm with libs/Cron.fls: its own regex parser expands each field into a set, and the
fire times come from stepping a naive local datetime forward (a day at a time while the date does not match,
then an hour, a minute, a second) and checking the sets - Python's calendar, not the library's day arithmetic.
Semantics it encodes (as documented in the Cron.fls header): 5 fields fire at second 0, 6 fields lead with
seconds; day-of-week 0-7 with 7 = Sunday, `*` and `a/s` running over 0-7; Vixie's either-day rule when neither
day field starts with `*`; a fixed UTC offset; each search covers the local year it starts in plus 10, never
past year 9999.

{ "cases": [ { "expr", "offset" (minutes), "start" (Unix s), "next": [ up to 5 Unix s ] } ], "invalid": [ expr ] }
"""
import json
import os
import re
from datetime import datetime, timedelta

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cron")
EPOCH = datetime(1970, 1, 1)
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
DAYS = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"]
MACROS = {"@YEARLY": "0 0 1 1 *", "@ANNUALLY": "0 0 1 1 *", "@MONTHLY": "0 0 1 * *", "@WEEKLY": "0 0 * * 0",
          "@DAILY": "0 0 * * *", "@MIDNIGHT": "0 0 * * *", "@HOURLY": "0 * * * *"}
ITEM = re.compile(r"^(?:(\*)|([0-9]{1,2}|[A-Z]{3})(?:-([0-9]{1,2}|[A-Z]{3}))?)(?:/([0-9]{1,2}))?$")


def value(tok, lo, hi, names):
    if tok.isdigit():
        v = int(tok)
    elif names and tok in names:
        v = names.index(tok) + lo
    else:
        return None
    return v if lo <= v <= hi else None


def field(text, lo, hi, names=None):
    out = set()
    for item in text.split(","):
        m = ITEM.match(item)
        if not m:
            return None
        star, a, b, step = m.groups()
        if star:
            first, last = lo, hi
        else:
            first = value(a, lo, hi, names)
            last = value(b, lo, hi, names) if b else (hi if step else first)
            if first is None or last is None or last < first:
                return None
        s = int(step) if step else 1
        if s < 1 or s > hi:
            return None
        out.update(range(first, last + 1, s))
    return out


def parse(expr):
    f = expr.upper().split()
    if len(f) == 1 and f[0] in MACROS:
        f = MACROS[f[0]].split()
    if len(f) not in (5, 6):
        return None
    if len(f) == 5:
        f = ["0"] + f
    sets = [field(f[0], 0, 59), field(f[1], 0, 59), field(f[2], 0, 23), field(f[3], 1, 31),
            field(f[4], 1, 12, MONTHS), field(f[5], 0, 7, DAYS)]
    if any(s is None for s in sets):
        return None
    sec, mins, hours, dom, mon, dow = sets
    dow = {d % 7 for d in dow}
    either = not f[3].startswith("*") and not f[5].startswith("*")
    return sec, mins, hours, dom, mon, dow, either


def day_ok(c, d):
    _, _, _, dom, mon, dow, either = c
    if d.month not in mon:
        return False
    a, b = d.day in dom, (d.isoweekday() % 7) in dow
    return (a or b) if either else (a and b)


def next_after(c, after, off_min):
    """First fire time strictly after `after`, by stepping a naive local datetime; None past the horizon."""
    sec, mins, hours = c[0], c[1], c[2]
    off = off_min * 60
    try:
        t = EPOCH + timedelta(seconds=after + 1 + off)
    except OverflowError:
        return None
    last_year = min(t.year + 10, 9999)
    try:
        while t.year <= last_year:
            if not day_ok(c, t.date()):
                t = datetime(t.year, t.month, t.day) + timedelta(days=1)
            elif t.hour not in hours:
                t = t.replace(minute=0, second=0) + timedelta(hours=1)
            elif t.minute not in mins:
                t = t.replace(second=0) + timedelta(minutes=1)
            elif t.second not in sec:
                t += timedelta(seconds=1)
            else:
                return int((t - EPOCH).total_seconds()) - off
    except OverflowError:       # stepped past 9999-12-31
        pass
    return None


def next_n(c, start, off_min, n=5):
    out, t = [], start
    for _ in range(n):
        t = next_after(c, t, off_min)
        if t is None:
            break
        out.append(t)
    return out


def unix(*a):
    return int((datetime(*a) - EPOCH).total_seconds())


EXPRS = [
    # every field form
    "* * * * *", "*/5 * * * *", "0 * * * *", "30 2 * * *", "15,45 * * * *", "0-10 * * * *", "0-30/7 * * * *",
    "5/20 * * * *", "59 23 * * *", "0 0 * * *", "0 */6 * * *", "0 9-17 * * *", "0 9-17/2 * * 1-5",
    "0 0 1 * *", "0 0 15 * *", "0 12 1,15 * *", "0 0 31 * *", "0 0 30 * *", "0 0 29 2 *", "0 0 28 2 *",
    "0 0 1 1 *", "0 0 1-7 * *", "0 0 */10 * *", "0 0 5/10 * *",
    # names and case
    "0 0 * JAN *", "0 0 1 jun-aug *", "0 0 * * MON-FRI", "30 6 * * sat,SUN", "0 0 * DEC fri", "0 0 1 */3 *",
    "0 8 * FEB-APR MON,wed",
    # Sunday as 0 and 7, day-of-week ranges and steps over 0-7
    "0 0 * * 0", "0 0 * * 7", "0 0 * * 5-7", "0 0 * * 1/2", "0 0 * * */3", "0 0 * * 6,7", "0 0 * * 0-7",
    # the either-day rule and its * quirk
    "0 0 13 * 5", "0 0 1,15 * MON", "0 0 */2 * MON", "0 0 1-7 * SUN", "0 0 29 2 MON", "0 12 31 * FRI",
    "0 0 * * MON",
    # macros
    "@yearly", "@annually", "@monthly", "@weekly", "@daily", "@midnight", "@hourly", "@Hourly",
    # seconds form
    "* * * * * *", "*/15 * * * * *", "30 * * * * *", "0 0 0 1 1 *", "10-20/5 30 12 * * *", "59 59 23 31 12 *",
    "0 0 0 29 2 *", "5,10 */2 * * * MON",
    # never fires within the horizon
    "0 0 30 2 *", "0 0 31 4,6,9,11 *",
    # spacing
    "  0\t12   *  * *  ",
]

INVALID = [
    "60 * * * *", "* * * *", "*/0 * * * *", "5-1 * * * *", "L * * * *", "", "   ", "* * * * * * *", "garbage",
    "0 0 ? * MON", "0 0 L * *", "0 0 1W * *", "0 0 * * 5#3", "0 0 * * FRI-MON", "@reboot", "@every 5m",
    "@yearly *", "* * 0 * *", "* * 32 * *", "* 24 * * *", "* * * 13 *", "* * * 0 *", "* * * * 8",
    "1,,2 * * * *", "1- * * * *", "-1 * * * *", "*/ * * * *", "/5 * * * *", "1/2/3 * * * *",
    "* * * JANUARY *", "* * * * MONDAY", "* * * MON *", "* * * * JAN", "001 * * * *", "*/60 * * * *",
    "60 * * * * *", "* * * * * 8", "*-5 * * * *", "1-* * * * *", "* * * * MO", "1.5 * * * *", "+1 * * * *",
    "* * * * */8", "0 0 0 * * * *", "* * * * * ,", "a b c d e",
]

STARTS = [
    unix(2026, 12, 10, 13, 37, 42),
    unix(2024, 2, 28, 23, 59, 59),     # into a leap day
    unix(2023, 12, 31, 23, 59, 30),    # year boundary
    unix(2025, 3, 31, 23, 59, 59),     # month end
    0,                                 # the epoch
    -1,                                # one second before it
    unix(2038, 1, 19, 3, 14, 7),       # 2^31 - 1
    unix(2099, 10, 24, 0, 0, 0),       # across 2100, not a leap year
    unix(2000, 2, 29, 12, 0, 0),       # a leap century
    unix(2026, 6, 30, 23, 59, 0),
]

OFFSETS = [0, 120, -300, 330, 345, -570, 840, -720]


def main():
    cases = []
    for i, e in enumerate(EXPRS):
        c = parse(e)
        assert c is not None, e
        # each expression in UTC, and one in a rotating fixed offset
        for off in (0, OFFSETS[1 + i % (len(OFFSETS) - 1)]):
            for s in STARTS:
                cases.append({"expr": e, "offset": off, "start": s, "next": next_n(c, s, off)})
    # the year-9999 end: a start one minute before it, and one whose local time is already past it
    for e, off in (("* * * * *", 0), ("* * * * *", 120), ("0 0 1 1 *", 0)):
        cases.append({"expr": e, "offset": off, "start": unix(9999, 12, 31, 23, 58, 0),
                      "next": next_n(parse(e), unix(9999, 12, 31, 23, 58, 0), off)})
    for e in INVALID:
        assert parse(e) is None, e
    os.makedirs(HERE, exist_ok=True)
    with open(os.path.join(HERE, "next.json"), "w") as f:
        json.dump({"cases": cases, "invalid": INVALID}, f, separators=(",", ":"))
        f.write("\n")
    print(len(cases), "cases,", len(INVALID), "invalid")


if __name__ == "__main__":
    main()
