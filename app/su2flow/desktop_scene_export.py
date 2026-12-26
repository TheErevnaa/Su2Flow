"""Project-confined exports for the original Scenes screenshot and montage page."""
from functools import wraps
from pathlib import Path
import os
import shutil
import stat
import tempfile

SHOT = "results.scenes.shot"
MONTAGE = "results.scenes.montage"
FORMATS = {".png": "PNG", ".jpg": "JPEG", ".tiff": "TIFF"}
RANGES = {"scale": (1, 8), "quality": (50, 100), "dpi": (72, 2400),
          "samples": (0, 64), "columns": (1, 6)}


class _Refused(ValueError):
    """A fixed user-facing explanation without a filesystem path."""


def _guard_samples(action, active):
    @wraps(action)
    def guarded(page):
        # The native exporter guards positive values only. Off must also be
        # explicit and temporary, especially for transparent VTK captures.
        if page._shotSamples.value() != 0 or not active(page.window()):
            return action(page)
        view = page._quietView()
        if view is None:
            return action(page)
        window = view._view.renderer().GetRenderWindow()
        previous = window.GetMultiSamples()
        try:
            window.SetMultiSamples(0)
            return action(page)
        finally:
            window.SetMultiSamples(previous)
    guarded._su2SampleGuard = True
    return guarded


def install():
    import su2_results
    from su2flow_ui.view.results.workspace.scenes_page import ScenesPage

    for name in ("saveShot", "copyShot"):
        action = getattr(ScenesPage, name)
        if not getattr(action, "_su2SampleGuard", False):
            setattr(ScenesPage, name, _guard_samples(action, su2_results.active))


def describe(op, params):
    if op not in (SHOT, MONTAGE):
        return {}
    specs = {}
    for key, binding in params.items():
        if key == "action":
            item = dict(type="string", choices=["save"] if op == SHOT else ["add", "clear", "save"])
        elif key == "format":
            item = dict(type="string", choices=list(FORMATS))
        elif key in RANGES:
            low, high = RANGES[key]
            item = dict(type="integer", schema={"minimum": low, "maximum": high})
        elif key in ("transparent", "white_paper", "legend", "annotations", "captions", "confirm"):
            item = dict(type="boolean")
            if key == "confirm":
                item["description"] = "Required to clear the current montage."
        elif key == "name":
            item = dict(type="string", schema={"maxLength": 120})
        else:
            continue
        specs[key] = dict(item, nullable=not binding["required"] and binding["default"] is None)
    return specs


RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"{port}{n}" for port in ("COM", "LPT") for n in range(1, 10))}


def _file_name(text):
    """The text of the box File name as one plain file name. Commands write in the media folder of the project only."""
    if not isinstance(text, str) or len(text) > 120:
        raise _Refused("Enter a file name of up to 120 characters.")
    text = text.strip()
    if text and (text.strip(".") == "" or text[-1] == "." or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in text)
                 or Path(text).stem.upper() in RESERVED):
        raise _Refused("Enter a plain file name without a folder.")
    return text


def _validate(op, args, confirm):
    action = args["action"]
    if op == SHOT and action != "save":
        raise _Refused("Choose save. Use the local Copy button for the clipboard.")
    if op == MONTAGE and action not in ("add", "save", "clear"):
        raise _Refused("Choose add, save or clear.")
    if type(confirm) is not bool or (action == "clear" and not confirm):
        raise _Refused("Confirm clearing the current montage.")
    for name, value in args.items():
        if value is None or name == "action":
            continue
        if name == "format":
            if not isinstance(value, str) or value not in FORMATS:
                raise _Refused("Choose .png, .jpg or .tiff.")
        elif name == "name":
            _file_name(value)
        elif name in RANGES:
            low, high = RANGES[name]
            if type(value) is not int or not low <= value <= high:
                raise _Refused(f"Enter an integer from {low} to {high} for {name}.")
        elif type(value) is not bool:
            raise _Refused("Use true or false for each switch.")


def _publish(source, folder, name):
    """Exclusive creation also works on volumes without hard-link support."""
    info = source.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size <= 0:
        raise _Refused("The renderer did not create a regular image.")
    dest = folder / name
    with source.open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise _Refused("The rendered file changed before publication.")
        with dest.open("xb") as target:
            created = os.fstat(target.fileno())
            try:
                shutil.copyfileobj(stream, target)
                target.flush()
                if target.tell() != info.st_size:
                    raise _Refused("The image was incomplete.")
            except Exception:
                target.close()
                if os.path.samestat(created, dest.lstat()):
                    dest.unlink()
                raise
    return dest


def _save(window, page, op, args):
    from PySide6.QtCore import QSignalBlocker
    from PIL import Image
    from su2flow_ui.commands import session
    from su2flow_ui.services.results.media_service import MediaService, mediaUids
    from su2flow_ui.view.results.graphics.scene_tools import nextScreenshotPath, withEnding
    from .desktop_images import media_folder

    folder = media_folder(window).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    doc = window.su2_document
    media = MediaService()
    old_folder, old_name = page._shotFolder.text(), page._shotName.text()
    wanted, given = "", args.get("name")
    if op == SHOT:
        wanted = _file_name(old_name if args["name"] is None else args["name"])
        args = {k: v for k, v in args.items() if k != "name"}
    suffix = (args["format"] or page._shotSuffix()) if op == SHOT else ".png"
    stem = "screenshot" if op == SHOT else "montage"
    if wanted:
        wanted = Path(withEnding(wanted, suffix)).name
        if (folder / wanted).exists():
            raise _Refused("A file of that name exists already. Choose another name.")
    # The original provider announces the path it was handed. Only announce
    # the final library item after the private staging area has been removed.
    with tempfile.TemporaryDirectory(dir=folder, prefix=".scene-") as tmp:
        try:
            with QSignalBlocker(media):
                page._shotName.setText("")
                page._shotFolder.setText(tmp)
                reply = session().call(op, args)
        finally:
            page._shotFolder.setText(old_folder)
            page._shotName.setText(old_name if op == MONTAGE or given is None else given)
        source = Path(tmp) / f"{stem}-0001{suffix}"
        if (reply.get("path") != str(source) or source.resolve(strict=True) != source
                or source.is_symlink() or source.stat().st_nlink != 1):
            raise _Refused("The expected scene image was not written.")
        with Image.open(source) as image:
            if image.format != FORMATS[suffix]:
                raise _Refused("The exported image has an unexpected format.")
            size = image.size
            image.verify()
        if window.su2_document is not doc or media_folder(window).resolve(strict=True) != folder:
            raise _Refused("The active project changed during export.")
        name = wanted or nextScreenshotPath(folder, suffix, stem).name
        path = _publish(source, folder, name)
    uid = mediaUids(folder, [name])[name]
    media.announce(path)
    page._updateShotFile()
    message = page.tr("Saved {0}").format(path.as_posix())
    if op == MONTAGE:
        from su2flow_ui.view.widgets.narrow_widgets import say
        say(page._montageCount, message, path)
    elif hasattr(window, "statusBar"):
        window.statusBar().showMessage(message, 8000)
    result = dict(action="save", id=str(uid), name=name, dimensions=list(size), bytes=path.stat().st_size)
    if op == MONTAGE:
        result["tiles"] = len(page._montageTiles)
    return result


def _run(window, op, args, confirm=False):
    from su2flow_ui.commands import session
    from su2flow_ui.commands.shell import host
    from su2flow_ui.view.results.graphics import scene_tools
    from .desktop_scene_tools import _require_idle
    import su2_results

    _validate(op, args, confirm)
    try:
        provider = host.attached("results_scenes")
        if provider is None or not su2_results.active(window):
            raise _Refused("Open Scenes with a loaded mesh.")
        page = provider.page()
        if page.window() is not window or not page.isVisibleTo(window) or page.currentTab() != "shot":
            raise _Refused("Open the Screenshot tab in Scenes.")
        if page._macroPlaying:
            raise _Refused("Wait for the current macro to finish.")
        if getattr(page, "_su2ExportBusy", False):
            raise _Refused("Wait for the current scene export.")
        if op == SHOT or args["action"] == "add":
            if page._quietView() is None:
                raise _Refused("Show a graphic in the current viewport.")
            try:
                _require_idle(page, scene_tools.runSweep)
            except ValueError:
                raise _Refused("Wait for the current preview or sweep.") from None
        elif args["action"] == "save" and not page._montageTiles:
            raise _Refused("Add a view before saving a montage.")
        page._su2ExportBusy = True
        try:
            from .desktop_scene_macros import record_success
            if args["action"] == "save":
                result = _save(window, page, op, args)
            else:
                session().call(op, args)
                result = dict(action=args["action"], tiles=len(page._montageTiles))
            record_success(page, op, args["action"])
            return result
        finally:
            page._su2ExportBusy = False
    except _Refused:
        raise
    except Exception:
        raise ValueError("Scene export failed. Check the active view and project media folder.") from None


def commands(window):
    def shot(action, format=None, scale=None, quality=None, dpi=None, samples=None,
             transparent=None, white_paper=None, legend=None, annotations=None, name=None):
        return _run(window, SHOT, dict(action=action, format=format, scale=scale, quality=quality,
                    dpi=dpi, samples=samples, transparent=transparent, white_paper=white_paper,
                    legend=legend, annotations=annotations, name=name))

    def montage(action, columns=None, captions=None, confirm=False):
        return _run(window, MONTAGE, dict(action=action, columns=columns, captions=captions), confirm)

    return {SHOT: shot, MONTAGE: montage}
