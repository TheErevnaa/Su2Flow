import json
from pathlib import Path
from su2flow_ui import build_info
from su2flow_ui.app_properties import AppProperties

_icon = str(Path(__file__).resolve().parents[2] / 'branding' / 'SU2Flow.png')


def release():
    """The version of SU2Flow. The PACKAGE.json beside the app folder names it in a package, build_info everywhere."""
    try:
        found = json.loads((Path(__file__).resolve().parents[2] / 'PACKAGE.json').read_text(encoding='utf8')).get('version')
    except (OSError, ValueError, AttributeError):
        found = None
    return found if isinstance(found, str) and found else build_info.version


class SU2FlowProperties(AppProperties):
    # 1.1.7 error reports read this name.
    version = release() + ' · SU2 8.6.0'


flowAppProperties = SU2FlowProperties('SU2Flow', 'SU2Flow', _icon, _icon, '.su2flow')
