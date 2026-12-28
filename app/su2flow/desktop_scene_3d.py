"""Project-confined HTTP export and VTK scene corrections."""
from functools import wraps
import math
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from .desktop_scene_media import KINDS, classify

OP = "results.scenes.export3d"
FORMATS = {"gltf": ".gltf", "x3d": ".x3d", "vrml": ".wrl"}


def describe(op, params):
    if op != OP or "format" not in params:
        return {}
    return {"format": dict(type="string", nullable=False, choices=list(FORMATS),
                           description="Write a numbered 3D scene to project media.")}


def commands(window):
    def export3d(format):
        return _run(window, format)
    return {OP: export3d}


def _suffix(fmt):
    if type(fmt) is not str or fmt not in FORMATS:
        raise ValueError("Choose gltf, x3d or vrml.")
    return FORMATS[fmt]


def _actors(window):
    """Match transforms by exporter parameters so hidden props never shift order."""
    from vtkmodules.vtkCommonTransforms import vtkTransform
    renderer = window.GetRenderers().GetFirstRenderer()
    actors = renderer.GetActors()
    actors.InitTraversal()
    for _ in range(actors.GetNumberOfItems()):
        actor = actors.GetNextActor()
        if not actor.GetVisibility():
            continue
        transform = vtkTransform()
        transform.SetMatrix(actor.GetMatrix())
        angle, x, y, z = transform.GetOrientationWXYZ()
        yield (*transform.GetPosition(), x, y, z, -math.radians(angle), *transform.GetScale()), transform


def _repair_x3d(window, path, name):
    """Only change VTK shape transforms that can be verified against live actors."""
    from vtkmodules.vtkCommonTransforms import vtkTransform
    import numpy as np

    tree = ET.parse(path)
    for meta in tree.findall("./head/meta[@name='filename']"):
        meta.set("content", name)
    actors = list(_actors(window))
    for node in tree.findall("./Scene/Transform/Transform"):
        if node.find("Shape") is None:
            continue
        xyz = [float(value) for value in node.attrib["translation"].split()]
        x, y, z, angle = map(float, node.attrib["rotation"].split())
        scale = [float(value) for value in node.attrib["scale"].split()]
        params = (*xyz, x, y, z, angle, *scale)
        if len(xyz) != 3 or len(scale) != 3 or not all(map(math.isfinite, params)):
            raise ValueError("Invalid X3D actor transform.")
        if angle == 0 and all(s >= 0 for s in scale):
            continue
        # vtkX3DExporter negates angle, and GetScale negates all axes on
        # reflection while GetOrientationWXYZ absorbs the first two signs.
        expected = [t for key, t in actors if np.allclose(key, params, atol=1e-7, rtol=1e-7)]
        if not expected:
            raise ValueError("Could not verify the transformed X3D actor.")
        fixed = [abs(scale[0]), abs(scale[1]), scale[2]]
        transform = vtkTransform()
        transform.Translate(*xyz)
        transform.RotateWXYZ(-math.degrees(angle), x, y, z)
        transform.Scale(*fixed)
        for target in expected:
            if not np.allclose(transform.GetMatrix().GetData(), target.GetMatrix().GetData(),
                               atol=1e-7, rtol=1e-7):
                raise ValueError("This actor transform cannot be represented in X3D.")
        node.set("rotation", " ".join(map(str, (x, y, z, -angle))))
        node.set("scale", " ".join(map(str, fixed)))
    tree.write(path, encoding="utf-8", xml_declaration=True)


def _export(original, window, path, fmt, guard=None):
    from .desktop_scene_export import _publish
    suffix = _suffix(fmt)
    from su2flow_ui.core_utils.file_names import withEnding
    dest = withEnding(path, suffix)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent, prefix=".scene-") as tmp:
        stage = Path(tmp) / dest.name
        written = original(window, stage, fmt)
        if written != stage or list(Path(tmp).iterdir()) != [stage]:
            raise ValueError("Expected a single self-contained 3D export.")
        info = stage.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or classify(stage) != (KINDS[suffix], True)):
            raise ValueError("The scene did not produce a valid model.")
        if fmt == "x3d":
            _repair_x3d(window, stage, dest.name)
            if classify(stage) != (KINDS[suffix], True):
                raise ValueError("The corrected X3D scene was not valid.")
        if guard is not None:
            guard()
        return _publish(stage, dest.parent, dest.name)


def install():
    from su2flow_ui.view.results.workspace import scene_export3d
    original = scene_export3d.export3d
    if getattr(original, "_su2_scene3d", False):
        return

    @wraps(original)
    def export3d(renderWindow, path, fmt="gltf"):
        return _export(original, renderWindow, path, fmt)
    export3d._su2_scene3d = True
    scene_export3d.export3d = export3d


def _run(window, fmt):
    from su2flow_ui.view.results.graphics import scene_tools
    from su2flow_ui.view.results.workspace import scene_export3d
    from su2flow_ui.services.results.media_service import MediaService, mediaUids
    from .desktop_scene_repeats import _active
    from .desktop_images import media_folder

    suffix = _suffix(fmt)
    page, view = _active(window)
    if page.currentTab() != "shot":
        raise ValueError("Open the Screenshot tab in Scenes.")
    page._su2ExportBusy = True
    try:
        doc, graphic = window.su2_document, view._graphic
        folder = media_folder(window).resolve()
        folder.mkdir(parents=True, exist_ok=True)
        target = scene_tools.nextScreenshotPath(folder, suffix, "scene3d")
        uid = mediaUids(folder, [target.name])[target.name]

        def guard():
            if (window.su2_document is not doc or media_folder(window).resolve(strict=True) != folder
                    or page._quietView() is not view or view._graphic is not graphic):
                raise ValueError("Scene changed during export.")

        raw = scene_export3d.export3d.__wrapped__
        path = _export(raw, view._view.renderer().GetRenderWindow(), target, fmt, guard)
        result = dict(format=fmt, id=str(uid), name=target.name, path=str(path), kind=KINDS[suffix],
                      bytes=path.stat().st_size)
        page._export3dFormat.setCurrentIndex(page._export3dFormat.findData(fmt))
        page._export3dResult.setText(path.as_posix())
        if page._macroRecorder.isRecording():
            page._macroRecorder.add("export3d", format=fmt)
        MediaService().announce(path)
        return result
    except Exception:
        raise ValueError("3D export failed. Check the active scene and project media folder.") from None
    finally:
        page._su2ExportBusy = False
