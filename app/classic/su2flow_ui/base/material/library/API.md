# Material library: Python service and API commands

Sections 1 to 5 describe the Python package `su2flow_ui.base.material.library`. It reads the supplied
library and the library of the user. It needs json and numpy only: no Qt and no open case.
Section 6 lists the commands of the two API servers.

```python
from su2flow_ui.base.material.library import (
    default_catalog, MaterialCatalog, CatalogItem, MaterialEntry, LibraryModel, ModelChoice,
    Table1D, Table2D, DataPoints, Reference, BibEntry,
    UserLibrary, UserMaterialSpec, UserLibraryError, LibraryDataError, SOLVER_FAMILIES)
```

## 1. Sources, ids, paths

| source | `item.source` | label (`source_label`) | where | ids |
|---|---|---|---|---|
| shipped library | `'shipped'` | SU2Flow library | `resources/material_library/` via `resources.resource.file()` (read-only) | `index.json` ids (`Water`, `R459A`, `CH4`, `a_b_alumina`) |
| user library | `'user'` | My library | `<settings home>/material_library_user/` | `[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}` |
| SU2Flow classic | `'classic'` | SU2Flow classic | the user's `materials.yaml` (AppSettings) else `resources/materials.yaml` | `classic:<yaml key>` |

`<settings home>` is `AppSettings._settingsPath` when AppSettings has been set up, else
`Path.home()/.SU2Flow` (`paths.user_library_path()`); tests isolate `Path.home()`.
`MaterialCatalog(shipped_path=, user_path=, classic_path=, include_user=True, include_classic=True)`
overrides any of them.

**Shadowing.** A user entry whose id equals a shipped id hides the shipped one in `items()`,
`filter()`, `search()` and `get(id)`. That item has `shadows == 'shipped'` and the label
`entry.SHADOW_LABEL`. The shipped one stays reachable via `get(id, source='shipped')` /
`load_entry(id, source='shipped')` and is listed by `catalog.shadowed()`. Nothing ever writes to
the shipped library (`UserLibrary` refuses a root inside it).

## 2. Catalog

`default_catalog()` is the shared instance (lazy; `reset_default_catalog()` for tests). Construction
reads nothing. The first access reads `index.json` once (about 0.05 s; the guard test allows under
2 s), scans the user folder and parses the classic yaml. Unreadable sources never raise: the reason
goes to `catalog.load_errors` (list of str). `catalog.skipped` says for the user which files of the user
folder no list shows, without folders.

| call | returns |
|---|---|
| `items()` | `list[CatalogItem]`, all visible items (shipped, then user, then classic) |
| `get(id, source=None)` | `CatalogItem` or None |
| `len(c)`, `id in c`, `iter(c)` | |
| `groups()` | `{group: count}` in browser order (`entry.GROUPS`), empty groups left out |
| `categories()` | `{category: count}` |
| `search(text, items=None)` | items ranked best first, see below |
| `filter(text=, category=, group=, phase=, grade=, min_grade=, source=, precompiled_only=, solver_family=)` | `list[CatalogItem]` |
| `suitable(item, family, precompiled_only=False)` | bool |
| `model_summary(item)` | `{(phase, category): [(precompiled, meets_tolerance, fraction, form)]}` of usable models, read from the JSON flags only (no npz) |
| `load_entry(item or id, source=None)` | `MaterialEntry` (LRU cache of 64) |
| `bib`, `reference(key)` | merged `references.bib` + `condensed/_references_*.bib` → `BibEntry` |
| `library_version` | `'foamflow-material-index/1@<12 hex of sha256(index.json)>'`; put it in `libraryOrigin` |
| `index_sha256`, `index` | |
| `refresh()` | re-reads the user folder and classic yaml. `user_library()` edits call it for you |
| `user_library()` | `UserLibrary` on this catalog's user path, with `on_change=self.refresh` |

**CatalogItem** (frozen): `id, name, source, source_label, category, library_category, group,
phases (tuple), aliases (tuple), subcategory, grade, labels (tuple), shadows, file (Path),
has_grid, molWeight, T_range (Tmin, Tmax) or None, fraction ({'basis','min','max'} for solutions),
flags (index flags), key == (source, id)`.

**Search** matches id, name, aliases, chemical formula and CAS number. Ranking:
0 = exact id/name/alias (case-insensitive), exact CAS, or exact formula (case-sensitive, so 'CO' is
not 'Co'; `'H_{2}O_{1}'` is normalised to `'H2O'`); 1 = prefix; 2 = substring; 3 = formula match
ignoring case. Ties go by group order, then name. The first search that needs formula/CAS reads
every entry JSON once (about 0.4 s) and caches the result. An empty text returns the pool unchanged.

**Filters.** A multi-valued argument takes a str or an iterable.
- `category`: an exact browser category or a top-level prefix (`'fluid'`, `'solid'`, `'species'`).
- `phase`: matches if it is in `item.phases`.
- `grade`: exact match. `min_grade`: by the order in `GRADES` =
  `reference > good > estimated > generic > low > unrated (classic) > user`.
- `source`: `'shipped'`, `'user'`, `'classic'`.
- With `text`, the result keeps search ranking; without it, the order is group, then name.

### Browser categories and groups (`entry.classify`)

`category` is the browser category; `library_category` is the value in the JSON. They differ only for
the 53 ht entries flagged `not_a_solid`, which never show as bulk solids:
- 6 gas-layer and 3 liquid-water design values: `category='fluid/generic'`, `phases=['gas'|'liquid']`,
  group "Generic handbook fluids". They hold constants only (rho, cp, kappa; no viscosity). Their
  solid-form models are never offered (`models()` is empty).
- 44 ASHRAE layer/assembly entries (kappa = thickness / R-value): `category='solid/layer'`, group
  "Building layers and assemblies". These are not fluids. They are usable as a solid region with an
  effective conductivity.
- All 53 carry the label and caution `"generic handbook, constant properties"` (`GENERIC_HANDBOOK_LABEL`).
  The layers also carry `LAYER_LABEL`.

Categories (`CATEGORIES`): `fluid/pure, fluid/pseudo-pure, fluid/mixture, fluid/incompressible,
fluid/solution, fluid/humid-air, fluid/generic, solid, solid/layer, species/gas, classic`.
Groups (`GROUPS`, display order): Pure fluids; Mixtures and refrigerant blends; Incompressible
liquids; Solutions (brines, glycols); Humid air; Generic handbook fluids; Solids: metals and alloys;
Solids: cryogenic (NIST) (every NIST-cryogenic solid); Solids: building and insulation (building,
insulation, wood, stone); Solids: other; Building layers and assemblies; Gas species (NASA Glenn);
SU2Flow classic. A user entry goes in the group of its category.
`condensed/` (NASA condensed phases, curated PCM) is not in `index.json`, so it is not in the catalog yet.

### Solver families (`SOLVER_FAMILIES`)

The families `incompressible`, `compressible`, `multiphase`, `combustion` and `solid`. Rules,
evaluated on usable models only (and precompiled models only with `precompiled_only=True`):

| family | suitable when |
|---|---|
| `incompressible` | a liquid or gas phase (same fraction for solutions) has `rhoConst` + `const` transport |
| `compressible` | a liquid/gas/supercritical phase (same fraction) has an eos, a thermo and a transport model |
| `multiphase` | incompressible or compressible |
| `combustion` | has `gas.janaf` (NASA species, fluids with a cp0 fit, classic gases with janaf) |
| `solid` | solid thermo + solid transport models + density (`constants.rho` or `rhoConst`) |

Humid air has no fitted models. It has a (p, T, R) grid. It counts as
suitable for the three fluid families. `precompiled_only` without a family keeps an entry if it is
suitable for at least one family using precompiled models only. The entries it drops are solids
without cp, generic handbook fluids, and the like.

## 3. MaterialEntry

Identity: `id, name, aliases, category, library_category, subcategory, group, phases, labels,
source, source_label, shadows, file, sha256` (sha256 of the JSON bytes; None for classic),
`formula, formula_plain, cas, classic_name` (classic: the yaml key, for the existing classic add path).

Data (each returns a deep copy): `constants, availability, derived, functions` (solid source
functions), `phase_change` (the 7c block or None), `quality, source_info` (the JSON `source`
block; for user entries also `created, modified, origin, imported*`), `note, notes, raw, grid_info`.
- `state(phase, fraction=None)`: the derived default state (rho, cp, mu, kappa, hf, ... at T, p).
- `grade`: `quality.overall`, else 'unrated' (classic) or 'user'. `property_grades`: `{prop: grade}`.
- `cautions`: `quality.cautions` + placement labels.
- `references`: `list[Reference(role, key, entry: BibEntry|None)]`, with `.citation` and `.doi`. A
  key resolves from the entry's own `bib` first (user entries), then the shipped .bib files.
  Comma/semicolon key lists are split. Free text (handbook titles, NASA codes, NIST page URLs) is
  in `reference_notes` (`{role: text}`), never in `references`.
- `bib`: the BibTeX entries stored in a user entry.

Curves:
- `isobars`: `list[IsobarInfo(p, phase, T_range, n, Tsat)]`.
- `isobar(p, phase)`: `{'T','rho','cp','cv','h','s','mu','kappa','a','beta': ndarray}`, NaN where
  unavailable. Raises `LibraryDataError` if there is no such isobar.
- `grid()`: the full grid npz as a dict of arrays: (p, T); (x, T) for solutions; (p, T, R) for humid air.
- `fractions`, `fraction_basis`: for solutions, models exist per concentration x.
- `data_points`: `{name: DataPoints(name, property, T, values, p, unit, source, note)}` (user entries).
- `array(npz, key)`, `npz_keys(npz)`: raw npz access, cached (`allow_pickle=False`; paths outside the
  entry folder are refused). Every file is closed after reading.

### Models

- `models(phase=, category=, form=, fraction=, precompiled_only=, meets_tolerance_only=, include_invalid=False)`
  returns `list[LibraryModel]`. **Invalid models are excluded by default and must never be offered.**
- `model(key)` returns any model, invalid included. Check `.usable`.
- `all_models()` returns `{key: LibraryModel}` including invalid ones, for QA.
- A model is invalid when the JSON says `invalid`, for example R459A
  `liquid.icoTabulatedTransport`, "non-finite values in mu table". It is also marked invalid at load
  time when any of its npz tables is non-finite or missing, and when it is a solid form on a
  generic handbook fluid.
- JSON `null` models (form not available) are absent.

`LibraryModel` attributes:

| attribute | meaning |
|---|---|
| `key` | full key: `'liquid.hPolynomial'`, `'x=0.3.liquid.Andrade'`, `'constIsoSolid'`, `'saturation.Antoine'` |
| `form` | library form name (`'icoTabulatedTransport'`) |
| `category` | `eos`, `thermo`, `transport`, `liquid` (liquidProperties), `saturation`, `surfaceTension` or `mechanical` (solidDisplacement) |
| `phase` | `liquid`, `gas`, `supercritical` or `solid`; None for saturation and surfaceTension |
| `fraction` | the concentration x for solutions, else None |
| `T_range` | (lo, hi), or None for a constant with no stated range. Comes from low/high for top-level 2-D tables |
| `p` | float, (lo, hi) or `'saturation'` |
| `max_rel_err`, `rms_rel_err` | float or None. NASA janaf uses `max_rel_err_cp`. 2-D `rhoTabulated` refs carry no error: None |
| `meets_tolerance` | True, False or None (unknown). The library tolerance is 0.5 % (`DEFAULT_TOLERANCE`) |
| `precompiled` | from the JSON, else the `entry.PRECOMPILED` table. `needs_compiler` = not precompiled |
| `origin`, `notes`, `raw` | |
| `invalid`, `usable` | `invalid` is the reason or None; `usable` = not invalid |
| `property_errors()` | `{'mu': e, 'kappa': e}` for models with several properties |
| `covers(T_lo, T_hi)` | True when `T_range` contains the window |
| `parameter_names()`, `table_refs()` | library keywords present; `[(keyword, npz ref dict)]` |

`parameters(resolve_tables=True)` returns exactly the keywords of the form (`entry.PARAMETERS[form]`,
in that order, those present):
- scalars and coefficient lists as stored (`rhoCoeffs`/`CpCoeffs`/`muCoeffs` have 8, `C` 5,
  `Andrade` 5, janaf 7 + 7);
- 1-D tables: `Table1D(x, y)`, with `to_pairs()` giving `[[T, v], ...]` and `.finite`;
- 2-D tables: `Table2D(low=(p, T), high=(p, T), values)`, where `values` is m × n with rows = p,
  plus `p_axis`, `T_axis`, `.finite`. `rhoTabulated` returns `{'rho': Table2D}`. `hTabulated`
  returns `hf, sf, hs, Cp, Cv`. `tabulated` returns `mu, kappa`;
- `function1Temperature` and `temperatureDependent` return `{'values': Table1D}`;
- each `liquidProperties` function is `{'type': 'NSRDS5', 'coeffs': {...}, 'T_range', ...}` or
  `{'type': 'table', 'values': Table1D, ...}`;
- `const` returns `mu`, `kappa` and `Pr`.
- `resolve_tables=False` returns the raw npz ref dicts instead of arrays.

These are library forms, not SU2 models. The `materials.` commands in section 6 turn them into constants or
polynomials that SU2 reads, and report the error.

`best_model(category, phase=None, *, fraction=None, T_window=None, tolerance=None, precompiled_only=False)`
returns a `ModelChoice(model, meets_tolerance, needs_compiler, reason)` or None. The order is:
1. Candidates are the usable models whose T_range covers `T_window`.
2. Among the precompiled models within tolerance, pick the lowest `max_rel_err`.
3. Else pick any model within tolerance (`needs_compiler` = not precompiled). The UI must warn when
   `needs_compiler` is True.
4. Else pick the most accurate candidate, with `meets_tolerance=False`.

`tolerance=None` uses the stored `meets_tolerance` flag. A number compares it against `max_rel_err`.

## 4. User library

`lib = catalog.user_library()` (preferred), or `UserLibrary(root=None, on_change=None, shipped_path=None)`.
One entry is stored as `<root>/<id>.json` plus `<root>/<id>.models.npz` (when it has tables or data
points), in format `foamflow-material/1` (the name of the file format is kept, so that older libraries open). A user entry also stores `phases`, `bib` (self-contained
references), `data_points` (arrays under `data/<name>` in the npz), `note`, `references_unresolved`
and `source.{tool, created, modified, origin}`. Writes are atomic (temporary file, then
`os.replace`). JSON floats must be finite.

| call | effect |
|---|---|
| `ids()`, `exists(id)`, `json_path(id)`, `npz_path(id)` | |
| `load(id)` | `MaterialEntry` with source 'user' (prefer `catalog.load_entry` for bib resolution and the shadow flag) |
| `save_new(spec, *, entry_id=None, overwrite=False)` | returns the saved `MaterialEntry` (all write calls do). The id defaults to `make_id(spec.name)`. An existing id raises `FileExistsError`. An id that differs only in case, or an invalid id, raises `UserLibraryError` |
| `update(id, changes)` | changes the named JSON fields of the file as it is now. Models and tables stay (`KeyError` if the entry is missing) |
| `duplicate(id, *, new_id=None, new_name=None)` | copies both files with a new id, name and origin. Defaults: `unique_id('<id>_copy')`, name "<name> (copy)" |
| `save_copy_of(entry, *, new_id=None, name=, note=, overwrite=, catalog_version=)` | copies ANY entry (shipped, classic, user) into the user library; the default id is a free form of `entry.id` (`classic:` → `classic_`). Invalid models are dropped. `new_id` equal to a shipped id makes it shadow that entry. `source.origin = {source, id, sha256, library_version}` |
| `delete(id)` | moves the JSON and npz to a new folder below `deleted` and returns it (`KeyError` if missing). The UI should confirm first |
| `export(id, dest_dir)` | copies `<id>.json` (+ `<id>.models.npz`) and returns the paths. Refuses to replace a file |
| `import_entry(json_path, *, new_id=None, overwrite=False)` | takes a user export or a shipped entry JSON with its npz in the same folder. Checks the schema, the category, finite values, and that every referenced array exists. Rewrites npz references for a new id, copies isobars, and drops the (p, T) `grid`. Refusals raise `UserLibraryError` |
| `unique_id(base)` | a free id (`base`, `base_2`, ...) |

Every write calls `on_change`. With `catalog.user_library()` that is `catalog.refresh()`.

`UserMaterialSpec` fields: `name` (required); `category` (one of `CATEGORIES` except `classic`;
default `fluid/pure`); `phases`; `constants`; `models`; `data_points` (list of `DataPoints`, or dicts
of its fields); `references` (role → key or list); `bib` (key → `BibEntry`, `{'type','fields'}`, or
BibTeX text; or the whole thing as one BibTeX string); `note`; `aliases`; `formula`; `cas`;
`subcategory`; `grade` (default `'user'`); `cautions`; `origin` (dict, free form: for example
`{'case_material': 'water', 'library_id': 'Water', 'library_version': ...}`); `phase_change`.

- `UserMaterialSpec.from_entry(entry, name=None, note=None, catalog_version=None)` prefills a spec
  from an entry, with tables resolved (classic entries map to `solid` or `fluid/pure`).
- `models` maps a model key (see §3) to `{library keyword: value, ...}`, plus optional metadata
  `T_range, p, max_rel_err, rms_rel_err, meets_tolerance, precompiled, origin, category, notes,
  order, mu_max_rel_err, kappa_max_rel_err, fit`.
- Values may be numbers, lists, `Table1D` (x strictly increasing, at least 2 points), an (n, 2)
  array, `Table2D`, or liquidProperties function dicts.
- An unknown form, an unknown keyword, a phase prefix that is not a phase, or a non-finite value
  raises `UserLibraryError`, with the message naming the model and keyword.
- `precompiled` defaults from `PRECOMPILED`; `origin` defaults to `'user'`. Given `max_rel_err`,
  `meets_tolerance` is derived from it at 0.5 %.

## 5. Errors

- `LibraryDataError(ValueError)`: malformed entry, missing npz or array, or a missing isobar.
- `UserLibraryError(ValueError)`: a refused save or import. The message is user-facing.
- `KeyError`: an unknown id.
- `FileExistsError`: `save_new` without `overwrite` on an existing id.

SU2 cases are written by the commands below.

`phase_change` reads the melting data of an entry: `solid_liquid(entry)`, `is_pcm(entry)`, `problems(...)`,
`block_problems(block)`, `to_block(...)` and `window_problems(...)`. `catalog.filter(pcm=True)` lists entries
with melting data. SU2 8.6.0 has no melting model, so SU2Flow only shows and keeps these data.

## 6. API commands

Send `POST /v1/ops/<command>` with the arguments as a JSON object. `GET /v1/catalogue` returns the same
contract from the running program. If this list and the catalogue differ, the catalogue is right.

- **Bold** arguments are required. For the others the default is shown.
- Units are SI. Temperatures are in K and pressures in Pa.
- A command with `confirm` changes something. It refuses until you send `confirm=true`. For the three commands
  that write a library entry (`import_entry`, `save_spec`, `save_material`) this is needed only to replace an
  existing entry.
- Read the `preview`, `review` or `plan` answer before you confirm.
- `scope` is `master` or the name of a zone.

### Solids

| Command | Arguments | Does |
|---|---|---|
| `materials.solids.list` | query = `""`, properties = `"thermal"` | Lists the library solids with their temperature range in K. |
| `materials.solids.preview` | **material**, temperature = `null`, properties = `"thermal"` | Returns density, heat capacity and conductivity of a solid at one temperature, or its elastic constants and density, with units. |
| `materials.solids.apply` | **material**, temperature = `null`, scope = `"master"`, confirm = `false` | Writes the density, heat capacity and conductivity of a solid to an SI heat conduction case or zone, or its elastic constants and density to a structural one. One undo step. |

### Liquids

| Command | Arguments | Does |
|---|---|---|
| `materials.liquid.list` | query = `""` | Lists the library liquids with their pressure in Pa and temperature range in K. |
| `materials.liquid.preview` | **material**, **pressure**, **minimum**, **maximum**, scope = `"master"` | Matches constant density, heat capacity, viscosity and conductivity of a liquid at the initial temperature and returns the largest error over the interval. |
| `materials.liquid.apply` | **material**, **pressure**, **minimum**, **maximum**, **tolerance**, scope = `"master"`, confirm = `false` | Writes the constant properties of a liquid to a scope when the error is within tolerance. One undo step. |
| `materials.liquid.review` | scope = `"master"` | Returns the liquid last written to a scope and whether the configuration still matches it. |

### Viscosity and conductivity

| Command | Arguments | Does |
|---|---|---|
| `materials.transport.list` | query = `""`, model = `null` | Lists library materials with viscosity or conductivity data and their temperature range in K. |
| `materials.transport.preview` | **material**, **phase**, **pressure**, **model**, **minimum**, **maximum**, stored = `false` | Fits one SU2 viscosity or conductivity model over a temperature interval and returns its values and largest relative error. |
| `materials.transport.apply` | **material**, **phase**, **pressure**, **model**, **minimum**, **maximum**, **tolerance**, stored = `false`, scope = `"master"`, confirm = `false` | Writes a fitted viscosity or conductivity model to a scope when the error is within tolerance. One undo step. |
| `materials.transport.review` | **model**, scope = `"master"` | Returns the transport fit last written for one model in a scope and whether it still matches. |

### Gases and fluid models

| Command | Arguments | Does |
|---|---|---|
| `materials.fluid.list` | query = `""`, model = `null` | Lists the library fluids that a fluid model can take. Answer: Library records for the model. |
| `materials.fluid.preview` | **material**, **phase**, **pressure**, **model**, **minimum**, **maximum**, **temperature** | Works out the constants of one fluid model from library data. Writes nothing. Answer: Constants matched at one temperature. Errors are relative fractions over the interval. |
| `materials.fluid.apply` | **material**, **phase**, **pressure**, **model**, **minimum**, **maximum**, **tolerance**, scope = `"master"`, confirm = `false` | Writes the constants of one fluid model from library data. Refused above the accepted error. One undo step. Answer: Constants matched at one temperature. Errors are relative fractions over the interval. |
| `materials.fluid.review` | scope = `"master"` | Checks earlier transfers of library fluids against the configuration. Answer: Saved transfers that still reproduce the configuration. |

### Solutions and humid air

| Command | Arguments | Does |
|---|---|---|
| `materials.solution.list` | query = `""`, model = `null` | Lists the library solutions, liquid mixtures and humid air, with their composition limits. |
| `materials.solution.preview` | **material**, **pressure**, **model**, **minimum**, **maximum**, **temperature**, composition = `null` | Calculates solution or humid air properties at a composition and pressure in Pa, as SU2 constants or polynomials, with the errors. |
| `materials.solution.apply` | **material**, **pressure**, **model**, **minimum**, **maximum**, **tolerance**, composition = `null`, scope = `"master"`, confirm = `false` | Writes the solution or humid air properties to a scope when the error is within tolerance. One undo step. |
| `materials.solution.review` | scope = `"master"` | Returns the solution last written to a scope and whether the configuration still matches it. |

### Gas mixtures and species

| Command | Arguments | Does |
|---|---|---|
| `materials.mixture.preview` | **species**, **minimum**, **maximum**, turbulent_prandtl = `null`, lewis = `null`, scope = `"master"` | Works out the property lists of a mixture from library data. Writes nothing. Answer: Species lists in SPECIES_INIT order, the remainder species last. |
| `materials.mixture.apply` | **species**, **minimum**, **maximum**, **tolerance**, turbulent_prandtl = `null`, lewis = `null`, scope = `"master"`, confirm = `false` | Writes the property lists of a mixture from library data. Refused above the accepted error. One undo step. Answer: Species lists in SPECIES_INIT order, the remainder species last. |
| `materials.mixture.review` | scope = `"master"` | Returns the mixture last written to a scope and whether the configuration still matches it. |
| `materials.species_diffusion.convert` | **quantity**, **value**, **density**, viscosity = `null`, conductivity = `null`, heat_capacity = `null` | Converts between diffusivity, Schmidt number and Lewis number from the given fluid properties. Changes nothing. |
| `materials.species_diffusion.apply` | **model**, **values**, turbulent = `null`, scope = `"master"`, confirm = `false` | Sets the species diffusivity model and its values in a scope. One undo step. |
| `materials.reference_state.evaluate` | **species**, **temperature**, pressure = `100000.0` | Returns enthalpy in J/kg and entropy in J/(kg K) of a species at a temperature and pressure. |
| `materials.reference_state.convert` | **species**, **quantity**, **value**, **source**, **target** | Converts an enthalpy or entropy value from one reference state to another. Changes nothing. |
| `materials.nonequilibrium.set_composition` | **target**, **fractions**, scope = `"master"`, confirm = `false` | Sets the species mass fractions of the freestream, inlet or wall of a thermochemical nonequilibrium case. One undo step. |
| `materials.mixture.get` | scope = `"master"` | Reads the species of a mixture and their properties. Answer: Species of FLUID_MIXTURE with the values SU2 reads for each. The remainder species is last. |
| `materials.species.remove_plan` | **index**, scope = `"master"` | Shows what materials.species.remove would change. Answer: Every list that materials.species.remove would shorten. Nothing is written. |
| `materials.species.remove` | **index**, scope = `"master"`, confirm = `false` | Removes one species from the mixture. Answer: One species taken out of every list as one undo step. |

### Library of the user

| Command | Arguments | Does |
|---|---|---|
| `materials.user_library.list` | none | Lists the materials of your library in their groups. |
| `materials.user_library.get` | **entry_id** | Returns one material of your library with its details and content. |
| `materials.user_library.update` | **entry_id**, **settings**, confirm = `false` | Changes the name, category, aliases, formula, CAS number or note of a library material. |
| `materials.user_library.duplicate` | **entry_id**, new_id = `null` | Copies a library material to a new id. |
| `materials.user_library.delete_plan` | **entry_id** | Returns what deleting a library material would remove. Deletes nothing. |
| `materials.user_library.delete` | **entry_id**, confirm = `false` | Moves the files of a library material to the deleted folder of the library. The case is unchanged. |
| `materials.user_library.export` | **entry_id**, **directory** | Writes a library material to files in a project folder. |
| `materials.user_library.import_entry` | **path**, new_id = `null`, overwrite = `false`, confirm = `false` | Adds a material file to your library. Replacing an entry needs overwrite and confirm. |
| `materials.user_library.save_spec` | **spec**, entry_id = `null`, overwrite = `false`, confirm = `false` | Saves a material description as a library entry. The case is unchanged. Replacing an entry needs overwrite and confirm. |
| `materials.user_library.case_spec` | scope = `"master"`, phase = `null`, fits = `null`, data_points = `null`, force_fits = `null` | Returns the material of a scope as a description that materials.user_library.save_spec accepts. |
| `materials.user_library.save_preview` | scope = `"master"`, phase = `null`, name = `null`, entry_id = `null` | Shows the name, id and content that saving the material of a scope would give. Saves nothing. |
| `materials.user_library.save_material` | scope = `"master"`, phase = `null`, name = `null`, entry_id = `null`, note = `null`, overwrite = `false`, confirm = `false` | Saves the material of a scope as a library entry. The case is unchanged. Replacing an entry needs overwrite and confirm. |
| `materials.user_library.transfer_options` | **entry_id**, model = `null` | Lists the SU2 models a library material can fill and what each needs. |
| `materials.user_library.transfer_preview` | **entry_id**, **model**, **minimum**, **maximum**, **temperature**, phase = `null`, pressure = `null`, sources = `null`, unknown_range = `false` | Fits a library material to one SU2 model over a temperature range in K and returns the values and errors. Changes nothing. |
| `materials.user_library.transfer_apply` | **entry_id**, **model**, **minimum**, **maximum**, **tolerance**, phase = `null`, pressure = `null`, sources = `null`, temperature = `null`, unknown_range = `false`, scope = `"master"`, confirm = `false`, sha256 = `null` | Writes a library material to a scope as one SU2 model when the error is within tolerance. With the sha256 of the preview, a material changed since then is refused. One undo step. |
| `materials.user_library.transfer_review` | scope = `"master"` | Returns the library materials last written to a scope and whether they still match. |

### Library browser

| Command | Arguments | Does |
|---|---|---|
| `materials.library.plot` | **key**, fraction = `null`, window = `null`, picks = `null`, dataset = `null`, property = `null`, model = `null` | Reads the curves of one property of a library material. Answer: Curves, data sets, models and notes of the library plot. |
| `materials.library.search` | text = `""`, phase = `null`, min_grade = `null`, pcm = `false` | Searches the material libraries by name, phase and data grade. Answer: Entries of the shipped, classic and user libraries. T_range is in K. |
| `materials.library.entry` | **key**, fraction = `null`, window = `null`, picks = `null` | Reads one material of a library. Answer: Constants, property models, cautions and references of one entry. |
| `materials.library.add` | **key**, model = `null`, tmin = `null`, tmax = `null`, tolerance = `null`, pressure = `null`, phase = `null`, temperature = `null`, scope = `"master"`, confirm = `false` | Transfers one library material to the configuration. Answer: Values written to the configuration as one undo step, with their errors. |

### Material of the case

| Command | Arguments | Does |
|---|---|---|
| `materials.material.snapshot` | scope = `"master"` | Returns the material options of a scope, to be put back later with materials.material.restore. |
| `materials.material.restore` | **snapshot**, confirm = `false` | Puts the material options of a snapshot back into its scope. One undo step. |
| `materials.material.read_table` | **key**, **path** | Reads a property table from a CSV file in the project and returns its values. Changes nothing. |
| `materials.material.get` | scope = `"master"` | Reads the material settings of one scope. Answer: Material of one configuration. Settings of the page in groups. Each field has key, label, value, raw, is_set, default, applicable, inherited_from, options and unit. unit is null where none is known. |
| `materials.material.apply_fit` | **prop**, **form**, **coeffs**, T_range = `null`, scope = `"master"` | Writes given coefficients for one property. Refused when the current models would not use them. Answer: Fit written as one undo step. A matching viscosity or conductivity model is chosen with it. |

### Former material database

| Command | Arguments | Does |
|---|---|---|
| `materials.database.get` | none | Returns the material database of this computer: values by material name, and the columns. |
| `materials.database.set` | **materials**, confirm = `false` | Replaces the material database of this computer. The open case is unchanged. |
| `materials.database.export` | **path**, materials = `null` | Writes the material database, or the given materials, to a YAML file in the project. |
| `materials.database.import_file` | **path**, clear = `false`, materials = `null` | Reads materials from a YAML file and returns them merged with the database. Store them with materials.database.set. |

### Polynomials and other commands

| Command | Arguments | Does |
|---|---|---|
| `materials.list` | query = `""` | Lists the library gases that have NASA-9 heat capacity data, with name and molecular weight. |
| `materials.properties` | **material** | Returns the molecular weight, temperature intervals in K, source and licence of one library gas. |
| `materials.preview` | **material**, **minimum**, **maximum** | Fits the heat capacity of a library gas in J/(kg K) to an SU2 polynomial over a temperature interval and returns the errors. |
| `materials.apply` | **material**, **minimum**, **maximum**, **tolerance**, scope = `"master"`, confirm = `false` | Writes the fitted heat capacity polynomial and molecular weight of a gas when the error is within tolerance. One undo step. |
| `materials.compatibility` | query = `""`, offset = `0`, limit = `100` | Lists library materials with the SU2 models that can take them and the reason for each refusal. Answer: One page of library records. |
| `materials.add` | **names**, model = `null`, tmin = `null`, tmax = `null`, tolerance = `null`, pressure = `null`, phase = `null`, temperature = `null`, scope = `"master"`, confirm = `false` | Transfers one library material, or every species of a mixture, to the configuration. Answer: Values written to the configuration as one undo step, with their errors. |
| `materials.remove_plan` | scope = `"master"` | Shows what materials.remove would unset. Answer: Material settings that materials.remove would unset, and what then applies. Nothing is written. |
| `materials.remove` | scope = `"master"`, confirm = `false` | Removes the material settings of one configuration, so the SU2 defaults apply. Answer: Material settings unset as one undo step. |

### Fixed choices

| Argument | Commands | Choices |
|---|---|---|
| `properties` | `solids.list`, `solids.preview` | `thermal`, `structural` |
| `model` | `transport.list`, `transport.preview`, `transport.apply`, `transport.review` | `CONSTANT_VISCOSITY`, `CONSTANT_CONDUCTIVITY`, `SUTHERLAND`, `POLYNOMIAL_VISCOSITY`, `POLYNOMIAL_CONDUCTIVITY` |
| `phase` | `transport.preview`, `transport.apply`, `fluid.preview`, `fluid.apply` | `gas`, `liquid`, `supercritical` |
| `model` | `fluid.list`, `fluid.preview`, `fluid.apply` | `IDEAL_GAS`, `VW_GAS`, `PR_GAS`, `INC_IDEAL_GAS`, `BOUSSINESQ`, `CONSTANT_PRANDTL` |
| `model` | `solution.list`, `solution.preview`, `solution.apply` | `CONSTANT_DENSITY`, `BOUSSINESQ`, `INC_IDEAL_GAS`, `INC_IDEAL_GAS_POLY`, `CONSTANT_VISCOSITY`, `SUTHERLAND`, `POLYNOMIAL_VISCOSITY`, `CONSTANT_CONDUCTIVITY`, `POLYNOMIAL_CONDUCTIVITY`, `CONSTANT_PRANDTL` |
| `quantity` | `species_diffusion.convert` | `diffusivity`, `schmidt`, `lewis` |
| `model` | `species_diffusion.apply` | `CONSTANT_DIFFUSIVITY`, `CONSTANT_SCHMIDT`, `CONSTANT_LEWIS`, `UNITY_LEWIS` |
| `quantity` | `reference_state.convert` | `enthalpy`, `entropy` |
| `target` | `nonequilibrium.set_composition` | `freestream`, `inlet`, `wall` |
| `phase` | `user_library.case_spec`, `user_library.save_preview`, `user_library.save_material` | `gas`, `liquid`, `solid` |
| `model` | `user_library.transfer_options`, `user_library.transfer_preview`, `user_library.transfer_apply` | `CONSTANT_DENSITY`, `BOUSSINESQ`, `INC_IDEAL_GAS`, `INC_IDEAL_GAS_POLY`, `IDEAL_GAS`, `VW_GAS`, `PR_GAS`, `CONSTANT_VISCOSITY`, `SUTHERLAND`, `POLYNOMIAL_VISCOSITY`, `CONSTANT_CONDUCTIVITY`, `POLYNOMIAL_CONDUCTIVITY`, `CONSTANT_PRANDTL`, `SOLID` |
| `phase` | `user_library.transfer_preview`, `user_library.transfer_apply`, `library.add`, `add` | `gas`, `liquid`, `supercritical`, `solid` |
| `phase` | `library.search` | `liquid`, `gas`, `supercritical`, `solid` |
| `min_grade` | `library.search` | `reference`, `good`, `estimated`, `generic` |
| `key` | `material.read_table` | `rho`, `hs`, `Cp`, `Cv`, `mu`, `kappa` |
| `prop` | `material.apply_fit` | `rho`, `Cp`, `mu`, `kappa` |
| `form` | `material.apply_fit` | `const`, `polynomial`, `Boussinesq`, `sutherland` |

### Notes

- **`properties`** belongs to `materials.solids.list` and `materials.solids.preview`. `thermal` gives density, heat
  capacity and conductivity for the heat equation. `structural` gives the modulus of elasticity, the Poisson ratio
  and the density for the elasticity solver. `materials.solids.apply` has no such argument. It takes the kind from
  the solver of `scope`.
- `temperature` in the solids commands is `null` for a constant solid and for structural values.
- `materials.library.add`: `key` is `[source, id]` with the source `shipped` or `user`. A shipped solid takes only
  `temperature`. The other materials need `tmin`, `tmax` and `tolerance`. The source `classic` is refused.
- Commands without `confirm` that write: `materials.material.apply_fit` (one undo step),
  `materials.user_library.duplicate` and the two `export` commands.
- Measured data: `materials.material.read_table` reads the file and `materials.material.apply_fit` writes a fit.
