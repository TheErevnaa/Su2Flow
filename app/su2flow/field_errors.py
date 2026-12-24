"""Show an entry error at the box that caused it."""
import re
from .own_style import setOwnStyle

NUMBER=re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?')


def decimal_comma(text):
    """Advice for 0,35. It may still be two values, so nothing is converted."""
    text=text.strip()
    return f' For a decimal number write {text.replace(",",".")}.' if re.fullmatch(r'[+-]?\d+,\d+(?:[Ee][+-]?\d+)?',text) else ''


def problem(label,text,optional=True,integer=False):
    """Explain one box. The text is never split or moved."""
    text=text.strip()
    if not text:
        return '' if optional else f'{label} needs a value.'
    if re.fullmatch(NUMBER.pattern+r'\s*(?![Ee][+-]?\d)[A-Za-z°%][^\s,;()]*',text):
        return f'{label} takes the number only. The unit is in the label.'
    parts=[p for p in re.split(r'[\s,;()]+',text) if p]
    if len(parts)>1 or re.search(r'[,;()]',text):
        return f'This box takes one value, {label}. Enter the other values in their own boxes.'+decimal_comma(text)
    if not NUMBER.fullmatch(text):
        return f'{label} needs one number with a decimal point.'
    if integer and not re.fullmatch(r'[+-]?\d+(?:\.0+)?',text):
        return f'{label} needs a whole number.'
    return ''


def counted(pending):
    n=len(pending)
    return f"{n} pending SU2 edit{'s' if n>1 else ''}" if n else ''


def mark(fields,messages):
    """One message per box; empty clears it. The caption stays in the tooltip."""
    first=''
    for field,message in zip(fields,messages):
        field.setProperty('su2_error',message)
        setOwnStyle(field,'border: 1px solid #d9534f' if message else '')
        field.setToolTip(field.accessibleName()+('\n'+message if message else ''))
        field.setAccessibleDescription(message)
        first=first or message
    return first


def watch(field,help_text='',integer=False,limits=None):
    """Check a number box on every text change. Its own help stays in the tooltip.

    ``limits`` maps the text to (error, warning), see value_ranges.box_problem."""
    def check(*_):
        text=field.text().strip()
        message=problem(field.accessibleName(),text,integer=integer)
        warning=''
        if limits and text and not message:
            message,warning=limits(text)
        mark([field],[message])
        field.setProperty('su2_warning',warning)
        if warning and not message:
            field.setStyleSheet('border: 1px solid #f0ad4e')
            field.setAccessibleDescription(warning)
        field.setToolTip(help_text+('\n'+(message or warning) if message or warning else ''))
    field.textChanged.connect(check)
    check()
