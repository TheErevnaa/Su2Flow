from pathlib import Path
from PySide6.QtCore import QResource

for name in ('icons.rcc','graphics.rcc'):
    if not QResource.registerResource(str(Path(__file__).with_name(name))):
        raise RuntimeError(f'Cannot register original UI icons from {name}')
