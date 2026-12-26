"""The volume fields a case will write, known before there is a result. {name: components}.

Names as SU2 8.6.0 writes them (SU2_CFD/src/output/CFlowOutput.cpp, CFlowCompOutput.cpp, CFlowIncOutput.cpp,
CHeatOutput.cpp, CElasticityOutput.cpp). It only decides which names get a note, so it need not be exact."""
import ast

FLOW = dict.fromkeys(('Pressure', 'Temperature', 'Density', 'Mach', 'Energy', 'Enthalpy', 'Entropy',
                      'Pressure_Coefficient', 'Laminar_Viscosity', 'Eddy_Viscosity', 'Heat_Flux', 'Heat_Capacity',
                      'Thermal_Conductivity', 'Y_Plus', 'Nu_Tilde', 'Turb_Kin_Energy', 'Omega', 'Q_Criterion',
                      'Wall_Distance', 'Vorticity', 'CFL', 'Delta_Time'), 1)
FLOW.update(dict.fromkeys(('Velocity', 'Momentum', 'Skin_Friction_Coefficient', 'Grid_Velocity'), 3))
HEAT = {'Temperature': 1, 'Heat_Flux': 1}
STRUCTURE = dict(dict.fromkeys(('Displacement', 'Velocity', 'Acceleration'), 3),
                 **dict.fromkeys(('Von_Mises_Stress', 'Sxx', 'Syy', 'Sxy', 'Szz', 'Sxz', 'Syz', 'Topology_Density'), 1))


def written(document):
    family = None
    if document is not None:
        from .output_choices import family as of
        family = of(document.session.case, 'master')
    return dict(HEAT if family == 'heat' else STRUCTURE if family == 'structure' else FLOW)


def referenced(text):
    """Names used as values, not as function calls or built-in constants."""
    from su2flow_ui.base.expressions.symbols import CONSTANT_NAMES, RESERVED_PATCH_SYMBOLS
    try:
        tree = ast.parse(text or '0', mode='eval')
    except SyntaxError:
        return set()
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and id(n) not in called
            and n.id not in CONSTANT_NAMES and n.id not in RESERVED_PATCH_SYMBOLS}
