"""Keep every selected media file intact across the classic Images batch writers."""

from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import wraps
from pathlib import Path


@dataclass
class _Batch:
    page: object
    sources: tuple[Path, ...]
    archive: bool
    renamed: list[str] = field(default_factory=list)

    def protected(self, path):
        for target in (path, path.with_suffix(".zip")) if self.archive else (path,):
            try:
                if target in self.sources or target.is_symlink():
                    return True
                target.stat()
            except FileNotFoundError:
                continue
            except OSError:
                return True
            try:
                if any(target.samefile(source) for source in self.sources):
                    return True
            except OSError:
                # An alias cannot be excluded. Never open that target for writing.
                return True
        return False

    def warning(self):
        if len(self.renamed) == 1:
            return f"Numbered as {self.renamed[0]} to preserve selected files."
        return f"Numbered {len(self.renamed)} outputs to preserve selected files."


def install(images):
    page_type = images.ImagesPage
    if getattr(page_type, "_su2_batch_protection", False):
        return
    resolve, status, finish = (
        images.resolveCollision,
        page_type._status,
        page_type._finish,
    )
    current = ContextVar("su2flow_image_batch", default=None)

    def scope(export):
        @wraps(export)
        def wrapped(page, items):
            items = [i for i in items if i is not None]
            sources = tuple(
                dict.fromkeys(
                    Path(i.path) for i in items if i.kind == images.KIND_FILE and i.path
                )
            )
            # The single-document writer must still refuse explicit self-overwrites.
            batch = (
                _Batch(page, sources, page.form.settings.zip)
                if len(items) > 1 and sources
                else None
            )
            token = current.set(batch)
            try:
                return export(page, items)
            finally:
                current.reset(token)

        return wrapped

    @wraps(resolve)
    def safe(path, policy, ask=None, taken=()):
        batch = current.get()
        if batch is None:
            return resolve(path, policy, ask, taken)
        reserved = [*taken, str(path)]
        if not batch.protected(path):
            target = resolve(path, policy, ask, taken)
            if target == path or not batch.protected(target):
                return target
            reserved.append(str(target))
        # Reserve the requested name even if the filesystem cannot stat it.
        # Also exclude aliases of selected files at the numbered ZIP destination.
        for _ in range(1024):
            candidate = resolve(path, "number", None, reserved)
            if not batch.protected(candidate):
                batch.renamed.append(candidate.name)
                return candidate
            reserved.append(str(candidate))
        raise ValueError("Choose another export name to preserve selected files.")

    @wraps(finish)
    def complete(page, summary, folder, s):
        batch = current.get()
        if batch is not None and batch.page is page and batch.renamed:
            summary["warnings"].insert(0, batch.warning())
        return finish(page, summary, folder, s)

    @wraps(status)
    def announce(page, text):
        # Saved plots and pictures report in turn and replace the status.
        batch = current.get()
        if (
            batch is not None
            and batch.page is page
            and batch.renamed
            and batch.warning() not in text
        ):
            text += " " + batch.warning()
        return status(page, text)

    # The command router retains the original local function for direct fallback.
    # Scope both entry points. Spawned export tasks inherit their own context.
    page_type.exportItems = scope(page_type.exportItems)
    page_type.exportItemsLocal = scope(page_type.exportItemsLocal)
    page_type._finish = complete
    page_type._status = announce
    images.resolveCollision = safe
    page_type._su2_batch_protection = True
