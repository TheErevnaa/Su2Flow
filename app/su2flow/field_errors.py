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
        return f'{label} needs a whole number.' if integer else f'{label} needs one number, such as 0.5.'
    if integer and not re.fullmatch(r'[+-]?\d+(?:\.0+)?',text):
        return f'{label} needs a whole number.'
    return ''


def changes(pending):
    n=len(pending)
    return f"{n} change{'s' if n>1 else ''}"


def counted(pending):
    return changes(pending)+' not applied' if pending else ''


def edge(field):
    """The frame of a box: red when it is wrong, amber for a warning, blue while its value waits for Apply."""
    from su2flow_ui.view.theming import status_colors
    color=('#d9534f' if field.property('su2_error') else '#f0ad4e' if field.property('su2_warning') else
           status_colors.accent() if field.property('su2_waiting') else '')
    setOwnStyle(field,f'border: 1px solid {color}' if color else '')


# The beginning of a number. While the user is still typing it the box has its frame, and no line comes and goes.
BEGUN=re.compile(r'[+-]?\.?|[+-]?(?:\d+(?:\.\d*)?|\.\d+)[Ee][+-]?')


def state(field,error='',warning=''):
    """Show at one box what is wrong with it, or that nothing is. The caption stays in the tooltip."""
    from . import box_notes
    field.setProperty('su2_error',error)
    field.setProperty('su2_warning',warning)
    edge(field)
    base=field.property('su2_help') or field.accessibleName()
    field.setToolTip(base+('\n'+(error or warning) if error or warning else ''))
    field.setAccessibleDescription(error or warning)
    box_notes.say(field)


def mark(fields,messages,check=None):
    """One message per box; empty clears it. A marked box is asked again on every edit: ``check(box)`` gives the
    message that is left. Without it the message goes with the first edit, and the next Apply asks again."""
    first=''
    for field,message in zip(fields,messages):
        state(field,message)
        if message and not field.property('su2_checked'):
            _again(field,check)
        first=first or message
    return first


def _again(field,check):
    """Connect a box once. ``watch`` has its own check on every edit."""
    field.setProperty('su2_checked',True)
    def edited(*_):
        if field.property('su2_error'):
            state(field,check(field) if check else '')
    field.textChanged.connect(edited)


def watch(field,help_text='',integer=False,limits=None):
    """Check a number box on every text change. Its own help stays in the tooltip.

    ``limits`` maps the text to (error, warning), see value_ranges.box_problem."""
    field.setProperty('su2_checked',True)
    field.setProperty('su2_help',help_text)
    def check(*_):
        text=field.text().strip()
        message=problem(field.accessibleName(),text,integer=integer)
        warning=''
        if limits and text and not message:
            message,warning=limits(text)
        state(field,message,warning)
    field.textChanged.connect(check)
    check()


def wrong(root):
    """The boxes with an error inside ``root``, in the order in which they were made."""
    from PySide6.QtWidgets import QLineEdit
    boxes=[root] if isinstance(root,QLineEdit) else root.findChildren(QLineEdit)
    return [box for box in boxes if box.property('su2_error') and box.isEnabled()]


def corrections(count):
    return '1 value needs a correction.' if count==1 else f'{count} values need a correction.'


def refused(boxes):
    """The boxes that stop OK, in a window whose boxes are watched. An empty box of a value that is needed counts too."""
    for box in boxes:
        if not box.text().strip():
            state(box,box.accessibleName()+' needs a value.')
    return [box for box in boxes if box.property('su2_error')]


def summary(boxes):
    """The line beside OK: how many values are wrong, and the reason of those that have no line of their own."""
    from .box_notes import told
    return ' '.join([corrections(len(boxes)),*(box.property('su2_error') for box in boxes if not told(box))])


def plain(text):
    """A refusal of a setting as the window shows it: the name on the page in place of the SU2 name in front."""
    from .boundary_names import label,shown
    return shown(re.sub(r'^([A-Z][A-Z0-9]*_[A-Z0-9_]+)(?=[ :/])',lambda m:label(m[1]),str(text)))
