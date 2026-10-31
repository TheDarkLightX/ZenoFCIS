"""Reference and finite domain for the proleptic Gregorian day number.

The reference counts days from 1 January of year 1: 365 per earlier year, plus
the leap years among them, counted as multiples of 4 less multiples of 100
plus multiples of 400 (with floor division this count also steps correctly
below year 1), plus the lengths of the earlier months of the year from a table,
plus the day less one; day 0 is the count for 1970-01-01. The weekday comes
from Zeller's congruence, independently of the day count. No shifted year, era
or month formula.
"""


def _leap(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _leap_years_through(year):
    return year // 4 - year // 100 + year // 400


def _lengths(year):
    return (31, 29 if _leap(year) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _ordinal(year, month, day):
    return 365 * (year - 1) + _leap_years_through(year - 1) + sum(_lengths(year)[:month - 1]) + day - 1


def _zeller_iso_weekday(year, month, day):
    if month < 3:
        month, year = month + 12, year - 1
    h = (day + 13 * (month + 1) // 5 + year + year // 4 - year // 100 + year // 400) % 7
    return (h + 5) % 7 + 1  # h = 0 is Saturday; ISO 1 is Monday


def reference(year, month, day):
    if type(year) is not int or type(month) is not int or type(day) is not int:
        return ('reject', 'invalid-input')
    if month < 1 or month > 12 or day < 1 or day > _lengths(year)[month - 1]:
        return ('reject', 'invalid-date')
    days = _ordinal(year, month, day) - _ordinal(1970, 1, 1)
    return ('ok', (days, _zeller_iso_weekday(year, month, day)))


# Centuries test the 100 and 400 rules; -4, 1968, 1972 and 2024 are ordinary leap years.
YEARS = tuple(sorted({centre + offset for centre in range(-400, 2401, 100) for offset in range(-2, 3)}
                     | set(range(1968, 1973)) | {-4, 2024}))


def cases():
    """For 152 years (every year within 2 of a multiple of 100 from -400 to
    2400, 1968..1972, -4 and 2024), every month 0..13 with every day 0..32
    (70224 cases); four malformed inputs."""
    for year in YEARS:
        for month in range(14):
            for day in range(33):
                yield (year, month, day)
    yield (True, 1, 1)
    yield (2000, '1', 1)
    yield (2000, 1, None)
    yield (2000, 1, False)
