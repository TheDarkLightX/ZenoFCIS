"""All occurrences of a pattern in a text by the Knuth-Morris-Pratt algorithm
(Knuth, Morris and Pratt 1977): a border table of the pattern lets the scan
resume after a mismatch or a full match without moving back in the text.

(text, pattern): two str values. Result: ('ok', positions) with every start
index i, in increasing order, such that text[i:i+len(pattern)] == pattern;
occurrences may overlap. An empty pattern occurs at every index 0..len(text).
('reject', 'invalid-input') when either argument is not a str.
"""


def _borders(pattern, fallback=True):
    """border[i]: length of the longest proper border of pattern[:i+1]."""
    border, k = [0] * len(pattern), 0
    for i in range(1, len(pattern)):
        if fallback:
            while k and pattern[i] != pattern[k]:
                k = border[k - 1]
        elif pattern[i] != pattern[k]:
            k = 0
        if pattern[i] == pattern[k]:
            k += 1
        border[i] = k
    return border


def _scan(text, pattern, border, resume_after_match):
    found, k = [], 0
    for i, ch in enumerate(text):
        while k and ch != pattern[k]:
            k = border[k - 1]
        if ch == pattern[k]:
            k += 1
        if k == len(pattern):
            found.append(i - len(pattern) + 1)
            k = border[k - 1] if resume_after_match else 0
    return tuple(found)


def occurrences(text, pattern):
    if type(text) is not str or type(pattern) is not str:
        return ('reject', 'invalid-input')
    if not pattern:
        return ('ok', tuple(range(len(text) + 1)))
    return ('ok', _scan(text, pattern, _borders(pattern), True))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_restart_after_match(text, pattern):
    if type(text) is not str or type(pattern) is not str:
        return ('reject', 'invalid-input')
    if not pattern:
        return ('ok', tuple(range(len(text) + 1)))
    return ('ok', _scan(text, pattern, _borders(pattern), False))  # overlapping matches are lost


def mutant_border_without_fallback(text, pattern):
    if type(text) is not str or type(pattern) is not str:
        return ('reject', 'invalid-input')
    if not pattern:
        return ('ok', tuple(range(len(text) + 1)))
    return ('ok', _scan(text, pattern, _borders(pattern, fallback=False), True))


def mutant_empty_pattern_never_occurs(text, pattern):
    if type(text) is not str or type(pattern) is not str:
        return ('reject', 'invalid-input')
    if not pattern:
        return ('ok', ())
    return ('ok', _scan(text, pattern, _borders(pattern), True))
