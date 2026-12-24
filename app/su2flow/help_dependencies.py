"""Keep the classic Help command and dialog aligned with the installed desktop."""

from collections.abc import Sequence
from functools import lru_cache, wraps
from html import escape
from importlib import metadata
import os
import re
import subprocess


def _version(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "Version unavailable"


def _reported_license(output):
    match = re.search(
        r"GNU (Lesser )?General Public License.*?either version ([0-9.]+) "
        r"of the License.*?any later version",
        output,
        re.S,
    )
    if not match:
        return "See FFmpeg build"
    return ("LGPL" if match[1] else "GPL") + " " + match[2] + " or later"


@lru_cache(maxsize=8)
def _ffmpeg(executable):
    if not executable:
        return "Unavailable", "See FFmpeg build"
    try:
        output = subprocess.run(
            [executable, "-L"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return "Version unavailable", "See FFmpeg build"
    match = re.search(r"^ffmpeg version (\S+)", output, re.M)
    return (match[1] if match else "Version unavailable"), _reported_license(output)


class Software(Sequence):
    """Resolve the encoder only when a Help consumer requests the inventory."""

    def __init__(self, original):
        self.rows = [
            (
                name,
                _version(name) if version else "",
                url,
                license_text,
                link,
            )
            for name, version, url, license_text, link in original
        ]
        for name in ("imageio", "imageio-ffmpeg", "pypdf"):
            url = f"https://pypi.org/project/{name}/"
            try:
                info = metadata.metadata(name)
                license_text = info.get("License-Expression") or info.get("License", "")
            except metadata.PackageNotFoundError:
                license_text = ""
            if not re.fullmatch(r"[\w.+ -]{1,36}", license_text):
                license_text = "Package metadata"
            self.rows.append((name, _version(name), url, license_text, url))

    def __len__(self):
        return len(self.rows) + 1

    def __getitem__(self, index):
        if isinstance(index, slice):
            return list(self)[index]
        if index < 0:
            index += len(self)
        if index == len(self.rows):
            from su2flow_ui.base.render import exporters

            exe = (
                os.environ.get("IMAGEIO_FFMPEG_EXE")
                or exporters.shippedFfmpegExe()
                or exporters._ffmpegExe()
            )
            build, license_text = _ffmpeg(exe)
            return (
                "FFmpeg",
                build,
                "https://ffmpeg.org/",
                license_text,
                "https://ffmpeg.org/legal.html",
            )
        if not 0 <= index < len(self.rows):
            raise IndexError(index)
        return self.rows[index]


def install():
    from su2flow_ui.commands.help import rules
    from su2flow_ui.view.main_window.menu.help import license_dialog

    if isinstance(rules.SOFTWARES, Software):
        return
    rules.SOFTWARES = license_dialog.softwares = Software(rules.SOFTWARES)
    original = license_dialog.LicenseDialog.__init__

    @wraps(original)
    def setup(dialog, widget):
        original(dialog, widget)
        dialog.setWindowTitle("Third-party Software Used by SU2Flow")
        grid = dialog._ui.licenses.layout()
        for row, (_, version, _, _, _) in enumerate(rules.SOFTWARES, start=1):
            label = grid.itemAtPosition(row, 0).widget()
            label.setWordWrap(True)
            grid.itemAtPosition(row, 1).widget().setWordWrap(True)
            if version:
                label.setText(
                    label.text() + "<br><small>" + escape(version) + "</small>"
                )
                label.setToolTip(escape(version))
        dialog._ui.licenses.adjustSize()

    license_dialog.LicenseDialog.__init__ = setup
