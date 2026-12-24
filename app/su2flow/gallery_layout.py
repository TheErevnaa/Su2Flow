"""Keep the original Results controls usable in the narrow side panel."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QLabel, QSizePolicy
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QPlainTextEdit, QVBoxLayout
from .gallery_status import summary
from su2flow_ui.view.results.workspace.results_workspace_page import _MediaSavedToast


def details(label):
    dialog=QDialog(label)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.setWindowTitle('Image export details')
    layout=QVBoxLayout(dialog)
    message=QPlainTextEdit(dialog)
    message.setReadOnly(True)
    message.setPlainText(label.toolTip())
    layout.addWidget(message)
    close=QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    close.rejected.connect(dialog.reject)
    layout.addWidget(close)
    dialog.resize(560,250)
    dialog.open()
    message.setFocus()


def install(page_type):
    rebuild=page_type._rebuildChips
    def chips(page):
        rebuild(page)
        for key,label,selected,total in page.model.chipCounts():
            button=page._chips[key]
            count=f'{selected}/{total}' if selected else str(total)
            button.setToolTip(f'{label} · {selected} of {total} selected')
            button.setText(f'{label} {count}')
        page._chipRow.invalidate()
        page._chipHolder.updateGeometry()
    page_type._rebuildChips=chips

    status=page_type._status
    def show_status(page,text):
        status(page,text)
        label=page.statusLabel
        if not hasattr(label,'_detailsKeys'):
            label._detailsKeys=[]
            label.setAccessibleName('Image export status. Press Enter for full details.')
            for key in ('Return','Enter'):
                shortcut=QShortcut(key,label)
                shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
                shortcut.activated.connect(lambda: details(label))
                label._detailsKeys.append(shortcut)
        label.setFocusPolicy(Qt.FocusPolicy.TabFocus if text else Qt.FocusPolicy.NoFocus)
        label.setToolTip(text)
        label.setAccessibleDescription(text)
        fit_status(page,text)

    def fit_status(page,text):
        label=page.statusLabel
        width=max(80,min(285,page.contentsRect().width()-24))
        metrics=label.fontMetrics()
        def fit(line):
            return metrics.elidedText(line,Qt.TextElideMode.ElideMiddle,width)
        def fit_name(header,name):
            remaining=width-metrics.horizontalAdvance(header+' ')
            if remaining<40 or not name:
                return header
            return header+' '+metrics.elidedText(name,Qt.TextElideMode.ElideMiddle,remaining)
        label.setText(summary(text,fit,fit_name))
    page_type._status=show_status

    resize=page_type.resizeEvent
    def resized(page,event):
        resize(page,event)
        note=page.layout().itemAt(0).widget()
        if isinstance(note,QLabel) and note.wordWrap():
            if not hasattr(note,'_fullIntro'):
                note._fullIntro=note.text()
                note.setToolTip(note.text())
                note.setAccessibleDescription(note.text())
            # Three filter rows plus wrapped selection and export rows need
            # space even on platforms with a small default label font.
            short=page.height()<max(450,26*note.fontMetrics().height())
            note.setText('Select images to export.' if short else note._fullIntro)
            page.layout().setSpacing(3 if short else 6)
        if getattr(page,'lastStatus',''):
            fit_status(page,page.lastStatus)
    page_type.resizeEvent=resized

    init=_MediaSavedToast.__init__
    def setup(toast,parent=None):
        init(toast,parent)
        layout=toast.layout()
        layout.setDirection(QBoxLayout.Direction.TopToBottom)
        toast._label.setMinimumWidth(0)
        toast._label.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        actions=QHBoxLayout()
        for button in (toast._open,toast._show,toast._dismiss):
            layout.removeWidget(button)
            actions.addWidget(button)
        layout.addLayout(actions)
        parent.layout().insertWidget(parent.layout().indexOf(parent._pageHost),toast)
    _MediaSavedToast.__init__=setup

    def reposition(toast):
        if toast._path:
            name=toast.tr('Saved {0}').format(toast._path.name)
            toast._label.setToolTip(str(toast._path))
            width=max(60,toast.parentWidget().contentsRect().width()-48)
            toast._label.setText(toast._label.fontMetrics().elidedText(
                name,Qt.TextElideMode.ElideMiddle,width))
    _MediaSavedToast.reposition=reposition

