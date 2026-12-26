"""Say once per opening that a project holds settings of an older version that SU2 does not use.

The values stay in the project and are saved again with it. Only values that differ from what a new
project holds count. What SU2Flow writes by itself, or takes from the mesh, is left out.
"""
import asyncio
import copy
import logging

from lxml import etree
from .boundary_names import shown

SECTIONS = {'general': 'general', 'models': 'models', 'materials': 'materials', 'dynamicMesh': 'mesh motion',
            'numericalConditions': 'numerics', 'runCalculation/runConditions': 'run conditions',
            'boundaryConditions': 'boundary conditions', 'cellZones': 'cell zones',
            'initialization': 'initialization', 'multiphase': 'multiphase'}
# Written by SU2Flow itself: the General page, the choice of a turbulence model and the mesh import.
OWN = {'general': ('flowType', 'timeTransient'),
       'models': tuple('turbulenceModels/'+leaf for leaf in (
           'model', 'modelKey', 'k-omega/model', 'des/RANSModel', 'des/DESOptions/delayedDES',
           'des/shieldingFunctions')),
       'boundaryConditions': ('name', 'geometricalType', 'physicalType', 'coupledBoundary', 'pressure',
                              'patchInteraction/type'),
       'cellZones': ('name',)}
NOT_IN_SU2 = ('k-epsilon', 'les')       # turbulence models that this version cannot choose


def leaves(element, skip=(), path=''):
    """Every value below the element with its path."""
    found = []
    for child in element:
        if not isinstance(child.tag, str):
            continue
        name = path+etree.QName(child).localname
        if name in skip:
            continue
        found += leaves(child, skip, name+'/') if len(child) else [(name, (child.text or '').strip())]
    return found


def _find(root, path):
    return root.find('/'.join('{*}'+part for part in path.split('/')))


def _differ(items, fresh, skip):
    """An item, such as one marker, that holds a value a new one does not have."""
    expected = set(leaves(fresh, skip))
    return any(set(leaves(item, skip)) - expected for item in items)


def unused(root, default, boundary, zone):
    """The names of the sections of this project with such values, in a fixed order."""
    found = set()
    for path in ('general', 'models', 'materials', 'dynamicMesh', 'numericalConditions', 'runCalculation/runConditions'):
        now, new, skip = _find(root, path), _find(default, path), OWN.get(path, ())
        if now is not None and sorted(leaves(now, skip)) != sorted(leaves(new, skip)):
            found.add(path)
    model, usual = (_find(tree, 'models/turbulenceModels/model') for tree in (root, default))
    if model is not None and model.text in NOT_IN_SU2 and model.text != usual.text:
        found.add('models')
    for region in root.iterfind('{*}regions/{*}region'):
        for path, fresh, step in (('boundaryConditions', boundary, 'boundaryCondition'), ('cellZones', zone, 'cellZone')):
            if _differ(region.iterfind(f'{{*}}{path}/{{*}}{step}'), fresh, OWN[path]):
                found.add(path)
        start = _find(region, 'initialization')
        if start is not None and any(INITIAL.get(name) != value for name, value in leaves(start)):
            found.add('initialization')
        phases = _find(region, 'multiphase/model')
        second = _find(region, 'secondaryMaterials')
        if (phases is not None and phases.text not in (None, 'off')) or (second is not None and (second.text or '').strip()):
            found.add('multiphase')
    return [name for path, name in SECTIONS.items() if path in found]


# What CoreDB.addRegion writes for a new region. Loading a mesh writes the region again (region_data.py),
# with the last value and without the empty ones, so a missing value is no old setting.
INITIAL = {**{'initialValues/'+name: value for name, value in {
    'velocity/x': '0', 'velocity/y': '0', 'velocity/z': '0', 'pressure': '0', 'temperature': '300',
    'scaleOfVelocity': '1', 'turbulentIntensity': '1', 'turbulentViscosity': '10', 'intermittency': '1',
    'momentumThicknessRe': '200', 'turbulentKineticEnergy': '', 'turbulentDissipationRate': '',
    'specificDissipationRate': '', 'modifiedTurbulentViscosity': '', 'volumeFractions': '',
    'userDefinedScalars': '', 'species': '', 'reynoldsStress': '0'}.items()}, 'advanced/sections': ''}


def message(names):
    return ('This project holds settings of an older version that the solver does not use: '+', '.join(names)
            + '. They are kept in the project file and do not change the case.')


def of_project():
    """The sections of the open project, read from its configuration."""
    from su2flow_ui.coredb import coredb
    from resources import resource
    db = coredb.CoreDB()

    def template(path):
        return etree.parse(resource.file(path)).getroot()
    return unused(copy.deepcopy(db.getXmlTree().getroot()), template(db.XML_PATH), template(db.BOUNDARY_CONDITION_PATH),
                  template(db.CELL_ZONE_PATH))


async def tell(window, db, opening=None):
    """One console line after the opening, below the run log that the console may show first."""
    from su2flow_ui.coredb.project import Project
    if getattr(db, 'su2_unused_told', False):
        return
    db.su2_unused_told = True
    if opening is not None:
        await asyncio.wait([opening])
    await asyncio.sleep(.05)        # desktop_console.restore starts its read one step later
    while (task := getattr(window.consoleView(), '_loadTask', None)) is not None and not task.done():
        await asyncio.wait([task])
    if not Project.loaded() or Project.fileDB() is not db:
        return                      # another project is open by now
    try:
        names = of_project()
    except Exception:  # noqa: BLE001 - a note must never stop an opening
        logging.getLogger(__name__).exception('Could not look for unused settings')
        return
    if names:
        window.appendConsole(shown(message(names)+'\n'))
