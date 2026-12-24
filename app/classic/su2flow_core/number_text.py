#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The one rule for a typed number: the decimal sign is a point, as in SU2 files, and there are no group signs.

It does not depend on the language of the computer. Text with another sign is never changed or guessed at: it stays in
its box, and ``numberHint`` says what to type.
"""
import re

_GROUP = r"[\s'’٬]"
_OTHER = re.compile(r"[\s'’٬,٫;]")
_LETTERS = re.compile(r"[^0-9\s'’٬,٫;.+\-eE]")
_UNIT = re.compile(r'\s*(?![eE]$)[A-Za-z]+$')
_PARTS = re.compile(r'([+-]?)(.*?)((?:[eE][+-]?[0-9]+)?)')
_RULE = 'The decimal sign is a point. Commas and blanks are not accepted.'


def _readings(body: str) -> list:
    """What ``body`` (no sign, no exponent) can mean as one number."""
    if re.fullmatch(r'[0-9]+\.?[0-9]*|\.[0-9]+', body):
        found = [body]
    elif re.fullmatch(r'[0-9]*[,٫][0-9]+|[0-9]+[,٫]', body):
        found = [re.sub('[,٫]', '.', body)]
    elif (re.fullmatch(rf'[0-9]{{1,3}}({_GROUP}[0-9]{{3}})+([.,٫][0-9]*)?', body)
            or re.fullmatch(r'[0-9]{1,3}(\.[0-9]{3})+[,٫][0-9]*', body)):
        whole, decimals = re.fullmatch(r'(.*?)(?:[,٫]([0-9]*))?', body).groups()
        whole = re.sub(_GROUP, '', whole)
        found = [whole if decimals is None else whole.replace('.', '') + '.' + decimals]
    elif re.fullmatch(r'[0-9]{1,3}(,[0-9]{3})+\.[0-9]*', body):
        found = [body.replace(',', '')]
    elif re.fullmatch(r'[0-9]{1,3}(\.[0-9]{3}){2,}', body):
        found = [body.replace('.', '')]
    else:
        found = []
    if re.fullmatch(r'[1-9][0-9]{0,2}[.,][0-9]{3}', body):       # 1,000 may be one or one thousand
        found.append(re.sub('[.,]', '', body))
    return [reading.removesuffix('.') for reading in found]


def numberHint(text, whole: bool = False) -> str:
    """What to type instead, when ``text`` has a comma, a blank or a group sign, a second point, or a point in a
    ``whole`` number. '' for every other text, also for one with letters."""
    text = str(text or '')
    unit = _UNIT.search(text)       # some boxes also take 12 mm
    unit = unit.group() if unit else ''
    text = text.removesuffix(unit)
    raw = text.strip()
    if not raw or _LETTERS.search(text):
        return ''
    if not _OTHER.search(text) and raw.count('.') < (1 if whole else 2):
        return ''
    sign, body, exponent = _PARTS.fullmatch(raw).groups()
    readings = _readings(body)
    found = [sign + reading + exponent + unit for reading in readings if not whole or reading.isdigit() and not exponent]
    if found:
        rule = 'Commas, points and blanks are not accepted.' if whole else _RULE
        return f'This box takes one {"whole " if whole else ""}number. Write {" or ".join(found)}. {rule}'
    if readings:
        return 'This box takes a whole number, without a decimal sign.'
    return f'This box takes one value. Enter the other values in their own boxes. {_RULE}'
