"""Read the same CSV as Output's original Export Data buttons, without a file path."""

import base64
from functools import partial
import hashlib
import io

_MAX_CHUNK = 1024 * 1024


def _export(window, index, offset, limit, if_match):
    from su2flow_ui.commands import CommandError
    from su2flow_ui.commands.shell import host

    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= _MAX_CHUNK:
        raise ValueError("Use a nonnegative byte offset and a limit from 1 to 1048576 bytes.")
    output = host.attached("output")
    if output is None or output._shell() is not window._shell:
        raise ValueError("No output area attached to the active document.")
    with io.BytesIO() as stream:
        try:
            if index is None:
                info = output.exportViewer(stream)
            else:
                info = output.exportChart(index, stream)
        except CommandError as exc:
            raise ValueError(str(exc)) from exc
        raw = stream.getvalue()
    digest = hashlib.sha256(raw).hexdigest()
    if if_match is not None and if_match != digest:
        raise ValueError("Chart data changed. Restart the export at byte zero.")
    if offset > len(raw):
        raise ValueError("The offset exceeds the CSV byte length.")
    return dict(columns=info["columns"], rows=info["rows"], total=len(raw), offset=offset,
                sha256=digest, data=base64.b64encode(raw[offset:offset+limit]).decode("ascii"))


def _chart(window, index, offset=0, limit=_MAX_CHUNK, if_match=None):
    if type(index) is not int or index < 0:
        raise ValueError("Specify a nonnegative chart index from docks.charts.list.")
    return _export(window, index, offset, limit, if_match)


def _viewer(window, offset=0, limit=_MAX_CHUNK, if_match=None):
    return _export(window, None, offset, limit, if_match)


def exports(window):
    return {"docks.charts.export": partial(_chart, window),
            "docks.viewer.export": partial(_viewer, window)}
