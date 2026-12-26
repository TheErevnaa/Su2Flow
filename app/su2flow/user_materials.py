"""The user's material library, the classic material database and case materials on the SU2 desktop.

Three rules apply: files stay in the project folder and never replace one, folder paths of
this computer are not returned, and a material belongs to an SU2 configuration scope.
"""
from functools import wraps
from inspect import signature
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from .desktop_classic_api import FILE_NAME, RESERVED

LIBRARY, DATABASE = 'materials.user_library.', 'materials.database.'
LIMIT = 64*1024*1024
# These never read the open configuration, so pending edits do not matter to them.
LIBRARY_ONLY = frozenset({
    'help.material_library_attribution', 'materials.library.plot', 'materials.material.read_table',
    *(DATABASE+n for n in ('export', 'get', 'import_file', 'set')),
    *(LIBRARY+n for n in ('delete', 'delete_plan', 'duplicate', 'export', 'get', 'import_entry', 'list', 'save_spec',
                          'update', 'transfer_options', 'transfer_preview'))})


# ------------------------------------------------------------------ files
def project_root(window):
    project = getattr(window, '_project', None)
    path = getattr(project, 'path', None)
    if not path:
        raise ValueError('Open a project first. Files stay inside its folder.')
    return Path(path).resolve(strict=True)


def _real(path):
    """True without a link on the way. Windows may report another letter case for the same file."""
    return os.path.normcase(path.resolve()) == os.path.normcase(path)


def inside(window, value, *, existing, suffixes=(), folder=False):
    """A path below the project folder, without links, drives or parent steps."""
    root = project_root(window)
    text = value.replace('\\', '/') if isinstance(value, str) else ''
    parts = text.split('/')
    if folder and text == '.':
        return root
    if not text or not all(FILE_NAME.fullmatch(p) and not RESERVED.fullmatch(p) for p in parts):
        raise ValueError('Give a path relative to the project folder, such as materials/oil.json.')
    path = root.joinpath(*parts)
    if suffixes and path.suffix.lower() not in suffixes:
        raise ValueError('Use one of these file types: '+', '.join(suffixes)+'.')
    if not _real(path):
        raise ValueError('This path uses a link. Choose a real path in the project folder.')
    if existing:
        if not path.is_file():
            raise ValueError(f'The project has no file {text}.')
        if path.stat().st_size > LIMIT:
            raise ValueError('The file is larger than 64 MB.')
    elif not folder and path.exists():
        raise ValueError(f'{text} exists. Choose another name.')
    return path


def _publish(root, pairs):
    """Create every file exclusively, or none."""
    made = []
    try:
        for source, target in pairs:
            target.parent.mkdir(parents=True, exist_ok=True)
            if not _real(target.parent):
                raise ValueError('This path uses a link. Choose a real path in the project folder.')
            with source.open('rb') as stream, target.open('xb') as out:
                made.append(target)
                shutil.copyfileobj(stream, out)
    except BaseException as exc:
        for target in made:
            target.unlink(missing_ok=True)
        if isinstance(exc, FileExistsError):
            raise ValueError('A file with this name exists. Choose another folder or name.') from exc
        raise
    return [target.relative_to(root).as_posix() for _, target in pairs]


# ------------------------------------------------------------------ provider calls
def _shown(text, window):
    from su2flow_ui.base.material.library import paths
    text = str(text)
    folders = [(paths.user_library_path(), 'your library'), (paths.settings_home(), 'the settings folder')]
    try:
        folders.insert(0, (project_root(window), 'the project folder'))
    except (ValueError, OSError):
        pass
    for folder, name in folders:
        for form in (str(folder), folder.as_posix(), str(folder).replace('\\', '\\\\')):
            text = text.replace(form, name)
    return text


def _plain_errors(window, fn):
    from su2flow_ui.commands.errors import CommandError

    @wraps(fn)
    def call(*args, **kwargs):
        signature(fn).bind(*args, **kwargs)
        try:
            return fn(*args, **kwargs)
        except ValueError as exc:
            text = _shown(exc, window)
            if text == str(exc):
                raise
            raise ValueError(text) from exc
        except (CommandError, OSError, KeyError, TypeError, AttributeError, IndexError, BadZipFile, RecursionError) as exc:
            raise ValueError(_shown(exc.args[0] if isinstance(exc, KeyError) and exc.args else exc, window)
                             or 'The input could not be read.') from exc
    return call


def _confirm(value, text):
    if value is not True:
        raise ValueError(f'Set confirm to true. {text}')


def _id(value):
    """The library builds file names from ids, so check them before any file is touched."""
    from su2flow_ui.base.material.library.user_library import ID_RE
    if not isinstance(value, str) or not ID_RE.fullmatch(value) or RESERVED.fullmatch(value) or value.endswith('.'):
        raise ValueError('Use letters, digits and _ . + - in an id, starting with a letter or digit.')
    return value


def _flag(value, name):
    if type(value) is not bool:
        raise ValueError(f'{name} is true or false.')
    return value


def _replacing(entry_id, overwrite, confirm):
    from .user_materials_transfer import catalog
    if _flag(overwrite, 'overwrite') and entry_id is not None and catalog().user_library().exists(entry_id):
        _confirm(confirm, f'This replaces {entry_id} in your library.')


def _yaml(path):
    """Plain data only. Aliases are refused because a small file can expand without bound."""
    import yaml

    class Loader(yaml.SafeLoader):
        def compose_node(self, parent, index):
            if self.check_event(yaml.AliasEvent):
                raise ValueError('YAML aliases are not accepted in a material database.')
            return super().compose_node(parent, index)
    try:
        return yaml.load(path.read_text(encoding='utf-8-sig'), Loader=Loader)
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        raise ValueError(f'{path.name} is not a readable YAML file.') from exc


def _npz_size(folder, data):
    """Check the table archives that the entry names before NumPy opens them."""
    names, stack = set(), [data]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            if isinstance(item.get('npz'), str):
                names.add(item['npz'])
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    for name in names:
        if not FILE_NAME.fullmatch(name) or not name.lower().endswith('.npz'):
            raise ValueError('The entry names a table file outside its folder.')
        path = folder/name
        if not path.is_file() or not _real(path):
            raise ValueError(f'The table file {name} is missing next to the entry.')
        with ZipFile(path) as archive:
            if sum(i.file_size for i in archive.infolist()) > 4*LIMIT:
                raise ValueError(f'The tables in {name} are too large.')


# ------------------------------------------------------------------ contracts
_TEXT, _FLAG, _NUM = {'type': 'string'}, {'type': 'boolean'}, {'type': 'number'}


def _object(**properties):
    return dict(type='object', properties=properties)


def _list(item):
    return dict(type='array', items=item)


def _arg(kind, description, nullable=False, **extra):
    return dict(type=kind, nullable=nullable, description=description, **extra)


ENTRY = _arg('string', 'Id of a material in your library, from materials.user_library.list.')
SCOPE = _arg('string', 'Existing configuration scope: master or a zone name. The solver keeps one material per scope.')
PHASE = _arg('string', 'gas, liquid or solid. Required for a constant-density fluid, because the solver does not store its phase.', True,
             choices=['gas', 'liquid', 'solid'])
OVERWRITE = _arg('boolean', 'Replace an entry with the same id. Needs confirm.')
REPLACE = _arg('boolean', 'Set true to replace an existing entry. Not needed for a new one.')
NEW_NAME = _arg('string', 'Entry name. Null keeps the suggested name.', True)
NEW_ID = _arg('string', 'Entry id. Null makes a free one from the name.', True)
FITS = _arg('object', 'More fitted models by model key. Each joins only if the configuration uses the same model.', True)
POINTS = _arg('array', 'Measured data: name, property, T in K, values, p in Pa, unit, source and note.', True,
              schema={'items': {'type': 'object'}})
FORCE = _arg('array', 'Model keys from fits that join in any case.', True, schema={'items': _TEXT})
MATERIALS = _arg('object', 'Materials by name, in the form that materials.database.get returns.')
KELVIN = {'exclusiveMinimum': 0}
TRANSFER = dict(
    entry_id=ENTRY,
    model=_arg('string', 'Model that receives the values.', choices=[
        'CONSTANT_DENSITY', 'BOUSSINESQ', 'INC_IDEAL_GAS', 'INC_IDEAL_GAS_POLY', 'IDEAL_GAS', 'VW_GAS', 'PR_GAS', 'CONSTANT_VISCOSITY',
        'SUTHERLAND', 'POLYNOMIAL_VISCOSITY', 'CONSTANT_CONDUCTIVITY', 'POLYNOMIAL_CONDUCTIVITY', 'CONSTANT_PRANDTL', 'SOLID',
        'ELASTICITY', 'THERMAL_EXPANSION']),
    minimum=_arg('number', 'Lower temperature in K. Stay within the saved range.', schema=KELVIN),
    maximum=_arg('number', 'Upper temperature in K. Stay within the saved range.', schema=KELVIN),
    phase=_arg('string', 'Phase of the saved material. Null if only one fits.', True, choices=['gas', 'liquid', 'supercritical', 'solid']),
    pressure=_arg('number', 'Pressure in Pa. Null if no source depends on it, or to use the pressure saved with the models.', True, schema=KELVIN),
    sources=_arg('object', 'Data source per property (rho, cp, cv, mu, kappa, pr, E, nu or alphav), from transfer_options. Needed only if there are several.', True),
    unknown_range=_arg('boolean', 'Set true to accept data that were saved without a temperature range.'))
PREVIEW = _object(material=_TEXT, name=_TEXT, sha256=_TEXT, model=_TEXT, phase=_TEXT, pressure={'type': ['number', 'null']},
                  sources=dict(type='object', additionalProperties=_TEXT), interval=_list(_NUM), temperature=_NUM, unknown_range=_FLAG,
                  reference={'type': 'object', 'description': 'Reference states saved with the source models. The solver does not receive them.'},
                  fields=_list(_object(key=_TEXT, value={'type': ['number', 'array']}, unit=_TEXT)),
                  errors=dict(type='object', additionalProperties=_object(error=_NUM, worst=_NUM)), max_error=_NUM,
                  curve={'type': 'object', 'description': 'Rows of temperature in K, saved value and value.'}, notes=_list(_TEXT))
SAVED = _object(id=_TEXT, message=_TEXT)
SNAPSHOT = _object(format=_TEXT, su2_version=_TEXT, scope=_TEXT, context={'type': 'object'},
                   settings={'type': 'object', 'description': 'Text of each material setting, or null if it is not written in this scope.'},
                   reviews={'type': 'object', 'description': 'Saved library reviews of this scope.'})


# ------------------------------------------------------------------ commands
def commands(window):
    from su2flow_ui.commands.materials import library as browser, tables, userfiles
    from . import user_materials_case as case, user_materials_transfer as transfer
    ops = {}

    def command(name, result, /, **contract):
        def add(fn):
            params = signature(fn).parameters
            if set(params) != set(contract):
                raise RuntimeError(f'{name}: the argument contract does not match its signature.')
            call = _plain_errors(window, fn)
            call._su2_contract, call._su2_result = contract, result
            ops[name] = call
            return call
        return add

    def session():
        return window.su2_document.session

    @command('help.material_library_attribution', _object(files=_list(_object(title=_TEXT, name=_TEXT, markdown=_FLAG, text=_TEXT))))
    def attribution():
        from su2flow_ui.commands.help.ops import material_library_attribution
        return dict(files=material_library_attribution()['files'])

    @command('materials.library.plot', {'type': 'object', 'description': 'Curves, data sets, models and notes of the library plot.'},
             key=_arg('array', 'Source and id: shipped, user or classic, then the material id.', schema={'items': _TEXT, 'minItems': 2, 'maxItems': 2}),
             fraction=_arg('number', 'Listed composition of a solution.', True),
             window=_arg('array', 'Minimum and maximum temperature in K. Null for the whole range.', True,
                         schema={'items': _NUM, 'minItems': 2, 'maxItems': 2}),
             picks=_arg('object', 'Chosen model key per phase and category, such as gas/eos. Null for the suggested ones.', True),
             dataset=_arg('integer', 'Index of the reference data set. Null for the first.', True, schema={'minimum': 0}),
             property=_arg('string', 'Property to plot, such as rho, cp, mu or kappa.', True),
             model=_arg('string', 'Model key drawn over the data.', True))
    def plot(key, fraction=None, window=None, picks=None, dataset=None, property=None, model=None):
        return browser.plot(key, fraction, window, picks, dataset, property, model)

    # -------------------------------------------------------------- one case material
    @command('materials.material.snapshot', SNAPSHOT, scope=SCOPE)
    def snapshot(scope='master'):
        return case.snapshot(session(), scope)

    @command('materials.material.restore', _object(scope=_TEXT, changed=_list(_TEXT)),
             snapshot=_arg('object', 'Unchanged result of materials.material.snapshot.', schema=SNAPSHOT),
             confirm=_arg('boolean', 'Set true to replace the material settings of that scope. Undo restores them.', required_for_action=True))
    def restore(snapshot, confirm=False):
        return case.restore(session(), snapshot, confirm)

    @command('materials.material.read_table',
             _object(key=_TEXT, unit=_TEXT, pLow=_NUM, pHigh=_NUM, TLow=_NUM, THigh=_NUM, values=_list(_list({'type': ['string', 'number']})),
                     table={'type': 'object', 'description': 'The table in the form that materials.user_library.save_spec takes.'}, note=_TEXT),
             key=_arg('string', 'Property of the table.', choices=['rho', 'hs', 'Cp', 'Cv', 'mu', 'kappa']),
             path=_arg('string', 'CSV file in the project folder. Rows are pressures in Pa, columns are temperatures in K.'))
    def read_table(key, path):
        from su2flow_ui.base.material.tabulated import TABLE_PROPERTIES
        source = inside(window, path, existing=True, suffixes=('.csv', '.txt'))
        result = tables.read_table(key, str(source))
        unit = next(p.unit for p in TABLE_PROPERTIES if p.key == key)
        ends = [[float(result[a]), float(result[b])] for a, b in (('pLow', 'TLow'), ('pHigh', 'THigh'))]
        return dict(result, key=key, unit=unit,
                    table={'$table2d': dict(low=ends[0], high=ends[1], values=[[float(v) for v in row] for row in result['values']])},
                    note='The solver does not read this table. Save it in your library, then transfer values at one pressure.')

    # -------------------------------------------------------------- the user library
    @command(LIBRARY+'list', _object(groups=_list(_object(group=_TEXT, entries=_list(_object(id=_TEXT, name=_TEXT, shadows=_FLAG)))),
                                     empty=_FLAG, message=_TEXT))
    def list_():
        return {k: v for k, v in userfiles.list_().items() if k != 'folder'}

    @command(LIBRARY+'get', _object(id=_TEXT, name=_TEXT, category=_TEXT, aliases=_list(_TEXT), formula=_TEXT, cas=_TEXT, note=_TEXT,
                                    info=_list(_TEXT), content=_list(_TEXT)), entry_id=ENTRY)
    def get(entry_id):
        return userfiles.get(_id(entry_id))

    @command(LIBRARY+'update', SAVED, entry_id=ENTRY,
             settings=_arg('object', 'New name, category, aliases, formula, cas or note. Fields left out are kept.'),
             confirm=_arg('boolean', 'Set true to change the saved entry.', required_for_action=True))
    def update(entry_id, settings, confirm=False):
        _confirm(confirm, 'This changes the saved entry.')
        if not isinstance(settings, dict) or not settings:
            raise ValueError('Give at least one field to change.')
        return userfiles.update(_id(entry_id), settings)

    @command(LIBRARY+'duplicate', SAVED, entry_id=ENTRY, new_id=NEW_ID)
    def duplicate(entry_id, new_id=None):
        return userfiles.duplicate(_id(entry_id), None if new_id is None else _id(new_id))

    @command(LIBRARY+'delete_plan', _object(id=_TEXT, question=_TEXT), entry_id=ENTRY)
    def delete_plan(entry_id):
        return userfiles.delete_plan(_id(entry_id))

    @command(LIBRARY+'delete', SAVED, entry_id=ENTRY,
             confirm=_arg('boolean', 'Set true after reading materials.user_library.delete_plan.', required_for_action=True))
    def delete(entry_id, confirm=False):
        _confirm(confirm, 'This takes the entry out of your library.')
        return userfiles.delete(_id(entry_id))

    @command(LIBRARY+'export', _object(files=_list(_TEXT), message=_TEXT), entry_id=ENTRY,
             directory=_arg('string', 'Folder inside the project folder, or "." for the project folder. It is created if needed. Existing files are kept.'))
    def export(entry_id, directory):
        _id(entry_id)
        folder = inside(window, directory, existing=False, folder=True)
        with TemporaryDirectory(prefix='su2-material-') as temp:
            made = [Path(p) for p in userfiles.export(entry_id, temp)['paths']]
            files = _publish(project_root(window), [(p, folder/p.name) for p in made])
        return dict(files=files, message='Exported '+', '.join(files)+'.')

    @command(LIBRARY+'import_entry', SAVED, path=_arg('string', 'Exported entry (.json) in the project folder. Its table file stays next to it.'),
             new_id=NEW_ID, overwrite=OVERWRITE, confirm=REPLACE)
    def import_entry(path, new_id=None, overwrite=False, confirm=False):
        source = inside(window, path, existing=True, suffixes=('.json',))
        data = json.loads(source.read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            raise ValueError(f'{source.name} is not a material entry.')
        entry_id = _id(data.get('id') if new_id is None else new_id)
        _npz_size(source.parent, data)
        _replacing(entry_id, overwrite, confirm)
        lib = transfer.catalog().user_library()
        if new_id is None and not overwrite and lib.exists(entry_id):
            entry_id = lib.unique_id(entry_id)
        return userfiles.import_entry(str(source), entry_id, overwrite)

    @command(LIBRARY+'save_spec', _object(id=_TEXT, name=_TEXT),
             spec=_arg('object', 'Material in the form of materials.user_library.case_spec, with SI values.'),
             entry_id=NEW_ID, overwrite=OVERWRITE, confirm=REPLACE)
    def save_spec(spec, entry_id=None, overwrite=False, confirm=False):
        from su2flow_ui.base.material.library import make_id
        if not isinstance(spec, dict) or not isinstance(spec.get('name'), str):
            raise ValueError('Give a material with a name.')
        entry_id = _id(make_id(spec['name']) if entry_id is None else entry_id)
        _replacing(entry_id, overwrite, confirm)
        return userfiles.save_spec(spec, entry_id, overwrite)

    @command(LIBRARY+'case_spec', _object(spec={'type': 'object', 'description': 'The material as materials.user_library.save_spec takes it.'}),
             scope=SCOPE, phase=PHASE, fits=FITS, data_points=POINTS, force_fits=FORCE)
    def case_spec(scope='master', phase=None, fits=None, data_points=None, force_fits=None):
        from su2flow_ui.base.material.case_library import mergeModel
        from su2flow_ui.commands.materials.specdata import data_point_from_data, spec_to_data
        made = case.spec(session(), scope, phase)
        if not isinstance(fits or {}, dict) or not all(isinstance(m, dict) for m in (fits or {}).values()):
            raise ValueError('fits holds one object per model key.')
        if not isinstance(data_points or [], list) or not isinstance(force_fits or [], list):
            raise ValueError('data_points and force_fits are lists.')
        made.data_points = [data_point_from_data(p) for p in data_points or []]
        ignored = []
        for key, model in (fits or {}).items():
            if key in made.models or key in (force_fits or []):
                mergeModel(made.models, key, model)
            else:
                ignored.append(key)
        if ignored:
            raise ValueError('The configuration does not use '+', '.join(ignored)+'. Remove these fits or name them in force_fits.')
        return dict(spec=spec_to_data(made))

    @command(LIBRARY+'save_preview', _object(name=_TEXT, entry_id=_TEXT, note=_TEXT, content=_list(_TEXT), exists=_FLAG, notes=_list(_TEXT)),
             scope=SCOPE, phase=PHASE, name=NEW_NAME, entry_id=NEW_ID)
    def save_preview(scope='master', phase=None, name=None, entry_id=None):
        from su2flow_ui.base.material.library import make_id
        made = case.spec(session(), scope, phase)
        name = made.name if name is None else name
        lib = transfer.catalog().user_library()
        entry_id = lib.unique_id(make_id(name)) if entry_id is None else _id(entry_id)
        return dict(name=name, entry_id=entry_id, note=made.note or '', content=userfiles._content(made),
                    exists=lib.exists(entry_id), notes=userfiles._notes(made, entry_id))

    @command(LIBRARY+'save_material', _object(id=_TEXT, name=_TEXT), scope=SCOPE, phase=PHASE, name=NEW_NAME, entry_id=NEW_ID,
             note=_arg('string', 'Note kept with the entry.', True), overwrite=OVERWRITE, confirm=REPLACE)
    def save_material(scope='master', phase=None, name=None, entry_id=None, note=None, overwrite=False, confirm=False):
        from su2flow_ui.base.material.library import make_id
        made = case.spec(session(), scope, phase)
        made.name = (made.name if name is None else name).strip()
        if not made.name:
            raise ValueError('A material needs a name.')
        made.note = (note or '').strip() or None
        lib = transfer.catalog().user_library()
        entry_id = lib.unique_id(make_id(made.name)) if entry_id is None else _id(entry_id)
        _replacing(entry_id, overwrite, confirm)
        entry = lib.save_new(made, entry_id=entry_id, overwrite=overwrite)
        return dict(id=entry.id, name=entry.name)

    # -------------------------------------------------------------- into SU2 settings
    @command(LIBRARY+'transfer_options', _object(material=_TEXT, name=_TEXT, sha256=_TEXT, options=_list(_object(
                 phase=_TEXT, model=_TEXT, usable=_FLAG, reason=_TEXT, sources={'type': 'object'}))),
             entry_id=ENTRY, model={**TRANSFER['model'], 'nullable': True, 'description': 'Show one model only.'})
    def transfer_options(entry_id, model=None):
        return transfer.options(entry_id, model)

    @command(LIBRARY+'transfer_preview', PREVIEW, **TRANSFER,
             temperature=_arg('number', 'Temperature in K at which the values match the saved models.', schema=KELVIN))
    def transfer_preview(entry_id, model, minimum, maximum, temperature, phase=None, pressure=None, sources=None, unknown_range=False):
        return transfer.preview(entry_id, model, minimum, maximum, temperature, phase, pressure, sources, unknown_range)

    @command(LIBRARY+'transfer_apply', PREVIEW, **TRANSFER, scope=SCOPE,
             tolerance=_arg('number', 'Maximum relative error as a fraction.', schema={'minimum': 0, 'exclusiveMaximum': 1}),
             temperature=_arg('number', 'Solid temperature in K. Leave null for a fluid, which uses the case temperature.', True, schema=KELVIN),
             confirm=_arg('boolean', 'Set true after reviewing the preview.', required_for_action=True),
             sha256=_arg('string', 'sha256 of the preview. The transfer is refused if the saved material changed since then. Null skips this check.', True))
    def transfer_apply(entry_id, model, minimum, maximum, tolerance, phase=None, pressure=None, sources=None, temperature=None,
                       unknown_range=False, scope='master', confirm=False, sha256=None):
        return transfer.apply(session(), entry_id, model, minimum, maximum, tolerance, phase, pressure, sources, temperature,
                              unknown_range, scope, confirm, sha256)

    @command(LIBRARY+'transfer_review', _object(reviews=_list({'type': 'object'}), models=_list(_TEXT), errors=_list(_TEXT), notes=_list(_TEXT)), scope=SCOPE)
    def transfer_review(scope='master'):
        if scope not in session().case.scopes():
            raise ValueError('Choose an existing configuration scope.')
        errors, notes = transfer.audit(session().case, scope)
        return dict(reviews=[dict(row, library=transfer.library_state(row)) for row in transfer.saved(session().case, scope)[0]],
                    models=transfer.available(session(), scope), errors=errors, notes=notes)

    # -------------------------------------------------------------- the classic database
    @command(DATABASE+'get', _object(materials={'type': 'object'}, columns=_list(_TEXT)))
    def database_get():
        return userfiles.database_get()

    @command(DATABASE+'set', _object(count={'type': 'integer'}), materials=MATERIALS,
             confirm=_arg('boolean', 'Set true to replace the whole classic database with these materials.', required_for_action=True))
    def database_set(materials, confirm=False):
        _confirm(confirm, 'This replaces the whole classic database.')
        return userfiles.database_set(materials)

    @command(DATABASE+'export', _object(file=_TEXT, count={'type': 'integer'}),
             path=_arg('string', 'New YAML file (.yaml or .yml) in the project folder.'),
             materials={**MATERIALS, 'nullable': True, 'description': 'Materials to write. Null writes the stored database.'})
    def database_export(path, materials=None):
        target = inside(window, path, existing=False, suffixes=('.yaml', '.yml'))
        with TemporaryDirectory(prefix='su2-material-') as temp:
            source = Path(temp)/target.name
            count = userfiles.database_export(str(source), materials)['count']
            file, = _publish(project_root(window), [(source, target)])
        return dict(file=file, count=count)

    @command(DATABASE+'import_file', _object(materials={'type': 'object'}),
             path=_arg('string', 'YAML file (.yaml or .yml) in the project folder.'),
             clear=_arg('boolean', 'Return only the imported materials, without the stored ones.'),
             materials={**MATERIALS, 'nullable': True, 'description': 'Materials to add to. Null uses the stored database.'})
    def database_import(path, clear=False, materials=None):
        loaded = userfiles._validated(_yaml(inside(window, path, existing=True, suffixes=('.yaml', '.yml'))), 'path')
        if _flag(clear, 'clear'):
            return dict(materials=loaded)
        base = userfiles.database_get()['materials'] if materials is None else userfiles._validated(materials)
        return dict(materials={**base, **loaded})

    return ops
