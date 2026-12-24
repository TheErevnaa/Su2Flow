"""Find a library material by a part of its name, also in the other English spelling."""
import re
from PySide6.QtCore import QStringListModel,Qt
from PySide6.QtWidgets import QCompleter

SPELLINGS=(('aluminum','aluminium'),('sulfur','sulphur'),('sulfate','sulphate'),('sulfide','sulphide'),('fiber','fibre'),
           ('cesium','caesium'),('mold','mould'),('gray','grey'),('gypsum board','plasterboard'),('polythene','polyethylene'))


def _plain(text):
    """Lower case with one spelling per word."""
    text=text.casefold()
    for first,other in SPELLINGS:
        text=text.replace(other,first)
    return text


def matching(names,wanted):
    """The names that hold every word of ``wanted``. Names that start with it come first."""
    whole=_plain(wanted).strip()
    words=re.findall(r'[^\s,;]+',whole)
    if not words:
        return []
    found=[name for name in names if all(word in _plain(name) for word in words)]
    return sorted(found,key=lambda name:not _plain(name).startswith(whole))


def hint(box,empty):
    """What to do when the text in ``box`` is not an entry of its list."""
    wanted=box.currentText().strip()
    if not wanted:
        return empty
    found=matching([box.itemText(i) for i in range(box.count())],wanted)
    if not found:
        return f'{empty} Nothing in this library matches "{wanted}". Try a shorter name or open the list.'
    more=f' and {len(found)-4} more' if len(found)>4 else ''
    return f'{empty} These fit "{wanted}": '+' · '.join(found[:4])+more


def searchable(box):
    """Typing in the box lists every entry with these words. Choosing one stays with the user."""
    completer=QCompleter(box)
    completer.setModel(QStringListModel(completer))
    completer.setCaseSensitivity(Qt.CaseInsensitive)
    completer.setCompletionMode(QCompleter.UnfilteredPopupCompletion)
    box.setCompleter(completer)
    box.lineEdit().textEdited.connect(lambda text:completer.model().setStringList(
        matching([box.itemText(i) for i in range(box.count())],text)))
    box.setToolTip('Type a part of the name, or open the list.')
