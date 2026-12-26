"""The values of one material in the groups Density, Specific Heat, Viscosity and Conductivity, each with its model first."""
from PySide6.QtWidgets import QFormLayout, QGroupBox, QLabel, QWidget

from . import fluid_models
from .desktop_material_page import idle

GROUPS = {
    'Density': ('FLUID_MODEL', 'INC_DENSITY_MODEL', 'INC_DENSITY_INIT', 'THERMAL_EXPANSION_COEFF', 'MATERIAL_DENSITY',
                'GAS_CONSTANT', 'MOLECULAR_WEIGHT', 'THERMODYNAMIC_PRESSURE', 'CRITICAL_TEMPERATURE', 'CRITICAL_PRESSURE',
                'CRITICAL_DENSITY', 'ACENTRIC_FACTOR', 'FLUID_NAME', 'INTERPOLATION_METHOD', 'FILENAMES_INTERPOLATOR',
                'USE_PINN', 'DATADRIVEN_NEWTON_RELAXATION'),
    'Specific Heat': ('SPECIFIC_HEAT_CP', 'CP_POLYCOEFFS', 'GAMMA_VALUE'),
    'Viscosity': ('VISCOSITY_MODEL', 'MIXING_VISCOSITY_MODEL', 'MU_CONSTANT', 'MU_REF', 'MU_T_REF', 'SUTHERLAND_CONSTANT',
                  'MU_POLYCOEFFS'),
    'Conductivity': ('CONDUCTIVITY_MODEL', 'THERMAL_CONDUCTIVITY_CONSTANT', 'PRANDTL_LAM', 'KT_POLYCOEFFS',
                     'TURBULENT_CONDUCTIVITY_MODEL', 'PRANDTL_TURB'),
}
ELASTIC = 'Elastic Properties'          # what is in no other group
UNUSED = 'su2_materials_unused'
HEAT = {'INC_IDEAL_GAS_POLY': 'Polynomial of the temperature', 'FLUID_MIXTURE': 'Constant for each species',
        'STANDARD_AIR': 'Constant, fixed for standard air'}


def heat_model(case, scope):
    """How the specific heat depends on the temperature. The fluid model decides it."""
    if case.get('SOLVER', scope).value in ('HEAT_EQUATION', 'ELASTICITY'):
        return 'Constant'
    return HEAT.get(fluid_models.effective(case, scope), 'Constant')


def _rows(container):
    """key -> its row and the rows without a name below it, each as (name, field), taken out of their forms."""
    found, key = {}, None
    for form in container.findChildren(QFormLayout):
        if not any(_key(form, row) for row in range(form.rowCount())):
            continue                                    # the inside of an editor
        while form.rowCount():
            key = _key(form, 0) or key
            taken = form.takeRow(0)
            label, field = (item and (item.widget() or item.layout()) for item in (taken.labelItem, taken.fieldItem))
            found.setdefault(key, []).append((label, field))
    return found


def _key(form, row):
    label, field = form.itemAt(row, QFormLayout.LabelRole), form.itemAt(row, QFormLayout.FieldRole)
    name = field.widget().objectName() if label and field and field.widget() else ''
    return name[4:] if name.startswith('su2_') else ''


def _form(parent):
    form = QFormLayout(parent)
    form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    return form


def arrange(container, document, scope, folded=True):
    """Put the rows that the page made for each part of the solver into the groups of the material."""
    from su2flow_ui.view.widgets.collapsible_group import CollapsibleGroup
    session, made = document.session, container.findChildren(CollapsibleGroup)
    found = _rows(container)
    waiting = {key for at, key in document.pending if at == scope}
    unused = [k for k in found if k not in waiting and (k not in session.active[scope] or idle(session.case, k, scope))]
    known = {k for keys in GROUPS.values() for k in keys}
    column = container.layout()

    def fill(form, keys):
        for key in keys:
            for label, field in found[key]:
                form.addRow(field) if label is None else form.addRow(label, field)
    for title, keys in (*GROUPS.items(), (ELASTIC, [k for k in found if k not in known])):
        keys = [k for k in keys if k in found and k not in unused]
        if not keys:
            continue
        box = QGroupBox(title, container)
        form = _form(box)
        if title == 'Specific Heat':
            text = QLabel(heat_model(session.case, scope), objectName='materialHeatModel', wordWrap=True)
            text.setToolTip('The fluid model under Density sets it.')
            form.addRow(QLabel('Specific Heat Model'), text)
        fill(form, keys)
        column.addWidget(box)
    if unused:
        section = CollapsibleGroup(f'Not used by these models ({len(unused)})', UNUSED, container)
        section.setObjectName(UNUSED)
        section.setToolTip('The configuration holds these values. The chosen models do not read them.')
        body = QWidget()
        fill(_form(body), unused)
        section.setBodyWidget(body)
        section.setCollapsed(folded)
        column.addWidget(section)
    for group in made:
        column.removeWidget(group)
        group.hide()
        group.deleteLater()
