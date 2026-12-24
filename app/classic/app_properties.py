import json
from pathlib import Path
from su2flow_ui.app_properties import AppProperties

_icon = str(Path(__file__).resolve().parents[2] / 'branding' / 'SU2Flow.png')


def release():
    """The version of a packaged SU2Flow, from the PACKAGE.json beside the app folder. A source tree has none."""
    try:
        found = json.loads((Path(__file__).resolve().parents[2] / 'PACKAGE.json').read_text(encoding='utf8')).get('version')
    except (OSError, ValueError, AttributeError):
        found = None
    return found if isinstance(found, str) and found else 'preview'


class SU2FlowProperties(AppProperties):
    # 1.1.7 error reports read this name.
    version = release() + ' · SU2 8.6.0'


flowAppProperties = SU2FlowProperties('SU2Flow', 'SU2Flow', _icon, _icon, '.su2flow')
