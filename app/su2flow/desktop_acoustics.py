"""Welch options for a numeric SU2 pressure history."""
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QComboBox, QCheckBox,
    QListWidget, QAbstractItemView, QLineEdit, QLabel, QMessageBox)
from .boundary_names import shown
from .acoustics import analyze, history_options, physical_rows, su2


class AcousticDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('SU2 pressure spectra')
        self.resize(480, 550)
        self.root = parent.root
        self.name = parent.files.currentText()
        form = QFormLayout(self)
        self.probes = QListWidget()
        self.probes.setSelectionMode(QAbstractItemView.MultiSelection)
        signals, axes, _ = history_options(self.name, parent.source, self.root)
        self.probes.addItems(signals)
        form.addRow('Pressure columns', self.probes)
        self.last_per_step = None
        try:
            indices = physical_rows(parent.source)
        except ValueError as exc:
            form.addRow(QLabel(shown(exc), wordWrap=True))
        else:
            if indices is not None:
                self.last_per_step = QCheckBox('Use the last recorded row per physical step')
                form.addRow(self.last_per_step)
                form.addRow(QLabel(f'{len(parent.source["Cur_Time"])} rows cover {len(indices)} physical steps. '
                                   'Check inner convergence. Skip and segment counts use physical steps.',
                                   wordWrap=True))
        self.time = QComboBox()
        self.time.addItem('Use sample rate')
        self.time.addItems(axes)
        self.time.setCurrentText('Cur_Time')
        form.addRow('Time in seconds', self.time)
        self.rate = QLineEdit()
        self.rate.setEnabled(self.time.currentIndex() == 0)
        self.time.currentIndexChanged.connect(lambda i: self.rate.setEnabled(i == 0))
        form.addRow('Sample rate (Hz)', self.rate)
        self.fields = {}
        for key, label, value in [
            ('pressure_scale','Pressure scale (Pa per unit)','1'),
            ('reference_pressure','Reference pressure (Pa)','0.00002'),
            ('skip_samples','Skip initial samples','0'),
            ('segment_length','Samples per segment',''),
            ('overlap','Overlap fraction','0.5'),
            ('window','Window',list(su2.WINDOWS)),
            ('detrend','Detrend',['mean','none','linear'])]:
            if isinstance(value, list):
                field = QComboBox()
                field.addItems(value)
            else:
                field = QLineEdit(value)
            self.fields[key] = field
            form.addRow(label, field)
        self.fields['segment_length'].setPlaceholderText('Automatic, up to 1024')
        self.custom_units = QCheckBox('Use my own pressure conversion')
        self.custom_units.setToolTip('Use my conversion for edited or custom pressure data')
        form.addRow(self.custom_units)
        self.unit_note = QLabel(wordWrap=True)
        form.addRow(self.unit_note)
        self.probes.itemSelectionChanged.connect(self.update_units)
        self.custom_units.toggled.connect(self.update_units)
        self.update_units()
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.calculate)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def update_units(self):
        from .acoustic_units import context, UNKNOWN
        selected = [item.text() for item in self.probes.selectedItems()]
        info = context(self.root,self.name,selected) if selected else None
        scale = self.fields['pressure_scale']
        manual = self.custom_units.isChecked()
        if not scale.isModified():
            scale.setText('' if manual or (info and info['required']) else '1')
        scale.setPlaceholderText('Enter Pa per recorded unit')
        hint = 'Use the same verified conversion for every selected signal.' if manual else (
            info['message'] if info else UNKNOWN)
        self.unit_note.setText('Use uniformly spaced samples. '+hint)

    def calculate(self):
        try:
            options = dict(custom_pressure_units=self.custom_units.isChecked())
            if not self.fields['pressure_scale'].text().strip():
                raise ValueError('Enter the pressure scale in Pa per recorded unit.')
            if self.last_per_step is not None:
                options['last_per_step'] = self.last_per_step.isChecked()
            for key, field in self.fields.items():
                if isinstance(field, QComboBox):
                    options[key] = field.currentText()
                elif key == 'segment_length' and not field.text().strip():
                    continue
                else:
                    convert = int if key in ('skip_samples','segment_length') else float
                    options[key] = convert(field.text())
            if self.time.currentIndex():
                options['time'] = self.time.currentText()
            else:
                options['sample_rate'] = float(self.rate.text())
            self.result_data = analyze(self.root, self.name,
                [item.text() for item in self.probes.selectedItems()], **options)
        except Exception as exc:
            QMessageBox.warning(self, 'SU2 pressure spectra', shown(exc))
            return
        self.accept()

