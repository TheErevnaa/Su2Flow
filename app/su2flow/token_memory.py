"""The words of long configuration values, split once per text.

The generator splits the value of every setting again for each question about the case. With hundreds of design
variables the four long lists cost 17 ms each time, and one edit asks about 40 times. The split depends on the text
alone, so the words of the last few long texts are kept. The generator files stay as they are.
"""
from collections import OrderedDict
from threading import Lock

LONG, KEPT = 2000, 24                  # characters, texts
CHARACTERS = 2_000_000                 # of all kept texts together

_words = OrderedDict()
_lock = Lock()


def remembered(split):
    def tokenize_value(value_text):
        if type(value_text) is not str or len(value_text) < LONG:
            return split(value_text)
        with _lock:
            words = _words.get(value_text)
            if words is not None:
                _words.move_to_end(value_text)
        if words is None:
            words = tuple(split(value_text))           # an empty value raises and is not kept
            with _lock:
                if len(value_text) <= CHARACTERS:
                    _words[value_text] = words
                while len(_words) > KEPT or sum(map(len, _words)) > CHARACTERS:
                    _words.popitem(last=False)
        return list(words)                             # callers may change their list
    tokenize_value.split = split
    return tokenize_value


def install():
    from core.su2model import document
    from core.su2model.codecs import _common
    for module in (document, _common):
        if not hasattr(module.tokenize_value, 'split'):
            module.tokenize_value = remembered(module.tokenize_value)
