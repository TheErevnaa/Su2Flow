# -*- coding: utf-8 -*-
"""The controls of the window that the declared operations belong to, from ``covers.json``."""
import json
from pathlib import Path

COVERS = json.loads(Path(__file__).with_name('covers.json').read_text(encoding='utf-8'))
