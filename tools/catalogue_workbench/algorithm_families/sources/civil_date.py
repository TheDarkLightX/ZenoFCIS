"""Day number and weekday of a proleptic Gregorian date by the era method.
The year is shifted to start on 1 March, so the leap day ends the year; the
shifted year splits into a 400-year era (146097 days) and a year of the era;
the day of the shifted year comes from the linear month formula
(153 * m + 2) // 5 for months counted from March; and the day of the era adds
yoe * 365 + yoe // 4 - yoe // 100 for the leap days already passed. Day 0 is
1970-01-01, a Thursday (Hinnant, chrono-compatible low-level date algorithms;
Reingold and Dershowitz, Calendrical Calculations).

(year, month, day): ints, astronomical year numbering (year 0 is 1 BC). Result:
('ok', (days, weekday)) with days counted from 1970-01-01 (negative before it)
and weekday the ISO number, 1 for Monday to 7 for Sunday. ('reject',
'invalid-input') when an argument is not an int, checked first; ('reject',
'invalid-date') when the month is outside 1..12 or the day outside the month.
"""


def _leap(year, rule='gregorian'):
    if rule == 'no-400-exception':
        return year % 4 == 0 and year % 100 != 0
    if rule == 'only-400':
        return year % 400 == 0
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _month_length(year, month, rule='gregorian'):
    if month == 2:
        return 29 if _leap(year, rule) else 28
    return 30 if month in (4, 6, 9, 11) else 31


def _check(year, month, day, rule='gregorian'):
    if any(type(value) is not int for value in (year, month, day)):
        return ('reject', 'invalid-input')
    if not 1 <= month <= 12 or not 1 <= day <= _month_length(year, month, rule):
        return ('reject', 'invalid-date')
    return None


def _days(year, month, day, january_february=(1, 2), era_of=None):
    shifted = year - (1 if month in january_february else 0)
    era = era_of(shifted) if era_of else shifted // 400
    year_of_era = shifted - era * 400
    march_month = month - 3 if month > 2 else month + 9
    day_of_year = (153 * march_month + 2) // 5 + day - 1
    day_of_era = year_of_era * 365 + year_of_era // 4 - year_of_era // 100 + day_of_year
    days = era * 146097 + day_of_era - 719468
    return ('ok', (days, (days + 3) % 7 + 1))


def days_from_civil(year, month, day):
    refusal = _check(year, month, day)
    return refusal if refusal else _days(year, month, day)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_no_400_year_exception(year, month, day):
    refusal = _check(year, month, day, rule='no-400-exception')  # refuses 29 February 2000
    return refusal if refusal else _days(year, month, day)


def mutant_c_style_era_rounding(year, month, day):
    refusal = _check(year, month, day)
    if refusal:
        return refusal
    # The C idiom for truncating division, kept under floor division: wrong for negative years.
    return _days(year, month, day, era_of=lambda shifted: (shifted if shifted >= 0 else shifted - 399) // 400)


def mutant_february_in_shifted_year(year, month, day):
    refusal = _check(year, month, day)
    return refusal if refusal else _days(year, month, day, january_february=(1,))


def mutant_leap_only_every_400_years(year, month, day):
    refusal = _check(year, month, day, rule='only-400')  # refuses 29 February 2024
    return refusal if refusal else _days(year, month, day)
