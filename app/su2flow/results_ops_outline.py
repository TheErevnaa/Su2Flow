"""Show in Folder on the Images and Animations rows of the Results outline."""
from functools import wraps


def open_folder(window):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    from .desktop_images import media_folder
    folder = media_folder(window)
    folder.mkdir(parents=True, exist_ok=True)
    if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
        window.appendConsole(f'Results media folder: {folder}\n')


def install():
    from su2flow_ui.view.results.workspace import results_workspace_page as pages
    from . import desktop_volume
    Page, Menu = pages.ResultsWorkspacePage, pages.QMenu
    original = Page._extraCategoryMenu
    if getattr(original, 'su2_folder', False):
        return

    @wraps(original)
    def menu(page, item, position):
        rows = page._tree._categoryItems
        window = desktop_volume._active()
        kinds = (pages.ResultsCategory.IMAGES, pages.ResultsCategory.ANIMATIONS)
        if window is None or not any(item is rows.get(kind) for kind in kinds):
            return original(page, item, position)

        class WithFolder(Menu):
            def exec(self, *args):
                pages.QMenu = Menu      # menus opened from here on are not this one
                self.addSeparator()
                self.addAction(page.tr('Show in Folder'), lambda: open_folder(window))
                return super().exec(*args)
        # The base builds and shows its menu in one call, in this thread.
        pages.QMenu = WithFolder
        try:
            return original(page, item, position)
        finally:
            pages.QMenu = Menu
    menu.su2_folder = True
    Page._extraCategoryMenu = menu
