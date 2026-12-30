"""A short explanation at every entry box.

A box of an SU2 key takes the text of the key. A box without a key takes the text of its object name, or of the name
under which its window holds it ('Class.attribute'). The row builder of the setup pages calls ``row``. Every other box
gets its text when it is shown, pointed at or focused (``install``). A box whose creator wrote a hint keeps it.
The text for screen readers is the same text without the last line, which holds the SU2 name.
"""
from functools import lru_cache
import re

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import (QLabel, QAbstractSpinBox, QCheckBox, QComboBox, QFormLayout, QLineEdit, QPlainTextEdit,
                               QRadioButton, QSlider, QTextEdit, QWidget)

ENTRIES = (QLineEdit, QComboBox, QAbstractSpinBox, QCheckBox, QRadioButton, QPlainTextEdit, QTextEdit, QSlider)
_UNIT = re.compile(r'\s*[\[(][^\[\]()]*[\])]$')

KEYS = {
    'AOA': 'Angle that turns the flow from the X axis of the mesh towards Z, in 2D towards Y. It is the angle of attack of a body that lies along X.',
    'SIDESLIP_ANGLE': 'Angle that turns the flow from the X axis of the mesh towards Y, only in 3D. It is the sideslip angle of a body that lies along X.',
    'USE_VECTORIZATION': 'Vectorized version of the JST and Roe schemes. No effect in this version: the solver always uses it where one exists.',
    'VENKAT_LIMITER_COEFF': 'Coefficient of the Venkatakrishnan limiters, 0.05 by default. Larger values limit less and may allow oscillations.',
    'MULTIPOINT_OUTLET_VALUE': 'Outlet value of each operating point, such as a back pressure or a mass flow, in the unit of the outlet boundary.',
    'ACTDISK_TYPE': 'How the actuator disk values are read: jumps of variables, a thrust, a mass flow, a power or a blade model. Jumps of variables is the default.',
    'CANTERA_COMBUSTION': 'Adds the chemical reactions of the detailed chemistry to the species equations. Off unless the flow burns.',
    'CENTRIFUGAL_FORCE': 'Adds the centrifugal force of the rotation about the centre of motion.',
    'CFL_ADAPT': 'Raises or lowers the CFL number of each cell as the solution converges, within the limits given for it.',
    'CONDUCTIVITY_MODEL': 'How the laminar thermal conductivity is found: constant, from a Prandtl number, a polynomial or a property library. A constant Prandtl number is usual.',
    'CONFIG_LIST': 'Configuration files of the zones, in the order of the zones in the mesh. A case with several zones needs them.',
    'CONSTANT_LEWIS_NUMBER': 'Lewis number of each species, used by the diffusivity model with constant Lewis numbers. There is one value more than transported species.',
    'CONV_NUM_METHOD_ADJFLOW': 'Scheme for the convective terms of the adjoint flow equations.',
    'CONV_WINDOW_STARTITER': 'Time step after the start of averaging at which the windowed convergence check begins. The default is 15.',
    'CUSTOM_OBJFUNC': 'Formula of your own objective, built from monitored output values and mathematical functions.',
    'DIRICHLET_SURFACE_BOUNDARY': 'Holds the edges of the design surface fixed while the gradient is smoothed on the surface.',
    'DISCADJ_LIN_PREC': 'Preconditioner of the linear solver of the discrete adjoint. The default is ILU.',
    'DISCADJ_LIN_SOLVER': 'Linear solver of the discrete adjoint equations. The default is FGMRES.',
    'DV_VALUE': 'Size of the change of each design variable: a length in the unit of the mesh, or degrees for a rotation.',
    'FFD_DEGREE': 'Degree of the polynomial of each deformation box in its three directions. A higher degree gives more control points.',
    'FIN_DIFF_STEP': 'Step of a design variable for gradients by finite differences. About 0.001 times the reference length is advised.',
    'FREESTREAM_PRESSURE': 'Static pressure of the free stream in Pa, or psf in US units; the default 101325 is not converted for US. '
                           'With a Reynolds number in a viscous flow the solver calculates the pressure instead.',
    'FREESTREAM_TEMPERATURE': 'Static temperature of the free stream in K, or R in US units. The default 288.15 is in K and is not converted for US.',
    'FREESTREAM_VELOCITY': 'Velocity of the free stream in X, Y and Z. SU2 computes it anew from the Mach number and the flow angles, or from the initial velocity.',
    'GEO_BOUNDS': 'Lower and upper limit of the geometry analysis: along Y for a wing, along X for a fuselage, angles in degrees for a nacelle.',
    'GEO_NACELLE_LOCATION': 'Highlight point X, Y, Z of the nacelle in the unit of the mesh, then tilt and toe angle in degrees. A 2D case does not use it.',
    'GRAD_LINEAR_SOLVER': 'Linear solver of the gradient smoothing equations. The default is FGMRES.',
    'GRAVITY_FORCE': 'Adds gravity as a source term to compressible flow and to structures. Incompressible flow uses a body force or the Boussinesq density instead.',
    'GUST_DIR': 'Direction in which the gust pushes the flow. The default is Y, and Z needs a 3D mesh.',
    'HOLD_GRID_FIXED': 'Deforms only the mesh inside the given box and holds the rest fixed.',
    'HYBRID_RANSLES': 'Detached eddy variant of the Spalart-Allmaras model, which resolves large eddies away from walls. Off by default.',
    'INCONSISTENT_DISC': 'Lets the discrete adjoint use its own scheme and sensor settings instead of those of the flow.',
    'INC_DENSITY_REF': 'Density that makes the equations dimensionless, in kg/m^3 or slug/ft^3, 1 by default. It acts only with scaling by reference values.',
    'INC_INLET_TYPE': 'What each incompressible inlet prescribes, a velocity or a pressure, in the order of the inlets.',
    'INC_OUTLET_TYPE': 'What each incompressible outlet prescribes, a pressure or a mass flow, in the order of the outlets.',
    'INC_TEMPERATURE_INIT': 'Temperature at the start, 288.15 K by default, or R in US units. It acts only with the energy equation.',
    'INC_TEMPERATURE_REF': 'Temperature that makes the equations dimensionless, in K or R, 1 by default. It acts only with scaling by reference values.',
    'INC_VELOCITY_REF': 'Velocity that makes the equations dimensionless, in m/s or ft/s, 1 by default. It acts only with scaling by reference values.',
    'INLET_MATCHING_TOLERANCE': 'Largest distance between a point of the inlet profile file and its mesh point, in m or ft. The default is 1e-6.',
    'INNER_ITER': 'Iterations inside each time step or coupling step. A steady case with one zone can give its iteration count here.',
    'INTEGRATED_HEATFLUX': 'Reads the value of a heat flux wall as the total heat over the wall instead of the heat per area.',
    'INV_DESIGN_CP': 'Compares the surface pressure coefficient with a target during design runs. A plain flow run ignores it.',
    'INV_DESIGN_HEATFLUX': 'Compares the surface heat flux with a target during design runs. A plain flow run ignores it.',
    'KIND_MUSCL_RAMP': 'Shape of the change from first to second order: linear in the iterations or a smooth cosine curve. Linear is the default.',
    'KIND_STREAMWISE_PERIODIC': 'Drives a flow that repeats in the stream direction, by a pressure drop or a mass flow; off by default. It needs a pair of periodic boundaries.',
    'KNOWLES_B': 'Constant B of the Knowles material law. The default is 1.',
    'KNOWLES_N': 'Constant N of the Knowles material law. The default is 1.',
    'KT_POLYCOEFFS': 'Coefficients of the conductivity as a polynomial of the temperature in K, up to the fourth power. For incompressible flow in SI units.',
    'LEVELS_TIME_ACCURATE_LTS': 'Number of levels of local time stepping that stays accurate in time, for the DG solver. The default is 1.',
    'LINEAR_SOLVER': 'Method that solves the linear equations of each implicit step. FGMRES is the default and usual choice.',
    'LINEAR_SOLVER_INNER': 'Second solver that runs inside the preconditioner of the outer linear solver. None is the default.',
    'LINEAR_SOLVER_SMOOTHER_RELAXATION': 'Relaxation factor of the linear solver when a smoother is used. The default is 1.',
    'MARKER_ACTDISK': 'The two faces of each actuator disk with its operating values for takeoff and cruise. The disk type decides what the values mean.',
    'MARKER_ANALYZE_AVERAGE': 'How values on the analyzed boundaries are averaged, by area or by mass flux. Mass flux is the default.',
    'MARKER_DEFORM_MESH_INTERNAL': 'Internal boundaries that move with the mesh deformation by radial basis functions.',
    'MARKER_ENGINE_INFLOW': 'Boundaries at the fan face of an engine with their target: a Mach number, a mass flow or a pressure.',
    'MARKER_INLET': 'Inlet boundaries with two values and the flow direction. By default the values are total temperature and total pressure.',
    'MARKER_MOVING': 'Boundaries that move, such as moving or deforming walls, one for each kind of surface motion.',
    'MARKER_NEARFIELD': 'Surface inside the mesh where the pressure is read for the equivalent area. It applies no boundary condition.',
    'MARKER_NORMAL_DISPL': 'Displacement normal to a boundary. SU2 8.6.0 reads it and never applies it, so use the displacement boundary instead.',
    'MARKER_WALL_SPECIES': 'Species condition on each wall: a mass flux in kg/(m^2 s) or a mass fraction, one for each species.',
    'MATERIAL_DENSITY': 'Density of each solid material in kg/m^3, or slug/ft^3 in US units. The default 7854 is steel in kg/m^3 and is not converted.',
    'MATERIAL_REFERENCE_TEMPERATURE': 'Temperature at which heat expansion causes no stress, in K or R. The default 288.15 is in K and is not converted for US.',
    'MG_SMOOTH_EARLY_EXIT': 'Stops the smoothing on a grid level early once its residual has dropped far enough.',
    'MG_STARTUP_CONVERGENCE': 'Orders of magnitude the residual must drop before the multigrid start moves to a finer grid. It is negative, -2 by default.',
    'MIXING_VISCOSITY_MODEL': 'Rule that combines the viscosities of the species of a fluid mixture, after Wilke or Davidson. Davidson is the default.',
    'MOLECULAR_WEIGHT': 'Molecular weight in g/mol, 28.96 for air, one value for each species of a mixture. It acts for incompressible flow.',
    'MU_CONSTANT': 'Constant laminar viscosity in Pa s, one value for each species of a mixture. Air has about 1.716e-5 Pa s.',
    'MU_POLYCOEFFS': 'Coefficients of the viscosity as a polynomial of the temperature in K, up to the fourth power. For incompressible flow in SI units.',
    'MU_REF': "Reference viscosity of Sutherland's law in Pa s, one value for each species of a mixture. Air has 1.716e-5 Pa s.",
    'MU_T_REF': "Reference temperature of Sutherland's law in K, one value for each species of a mixture. Air has 273.15 K.",
    'MUSCL_HEAT': 'Uses second order reconstruction for the heat equation of incompressible flow. It needs an upwind scheme.',
    'MUSCL_KAPPA_HEAT': 'Blend of the reconstruction for the heat equation, from -1 for one-sided to 1 for central. The default is 0.',
    'NUM_METHOD_GRAD_RECON': 'Gradient method used only for the second order reconstruction. When empty, the general gradient method is used.',
    'OBJECTIVE_FUNCTION': 'Quantity whose sensitivity the adjoint computes. Several quantities are added with their weights.',
    'OBJECTIVE_WEIGHT': 'Weight of each objective in their sum, in the order of the objectives.',
    'OPT_ACCURACY': 'Accuracy at which the optimizer stops. A smaller value asks for a better optimum and more steps.',
    'OPT_BOUND_LOWER': 'Lowest value of every design variable in the optimizer, a length or an angle as for the variable itself.',
    'OPT_BOUND_UPPER': 'Highest value of every design variable in the optimizer, a length or an angle as for the variable itself.',
    'OPT_LINE_SEARCH_BOUND': 'Largest surface movement that one box deformation may make, in the unit of the mesh.',
    'PREDICTOR_ORDER': 'Order of the prediction of the structure displacement between coupling steps: 0, 1 or 2. The default is 0.',
    'RADIAL_BASIS_FUNCTION_PARAMETER': 'Radius within which a boundary point acts on other points, in the unit of the mesh. The default is 1.',
    'RAMP_MOTION_FRAME': 'Raises or lowers the speed of a rotating or moving frame step by step at the start of the run.',
    'RAMP_MOTION_FRAME_COEFF': 'Initial frame speed, iterations between updates and the iteration that ends the ramp.',
    'RAMP_MUSCL': 'Changes step by step from first to second order accuracy at the start of the run. Off by default.',
    'RAMP_MUSCL_COEFF': 'Start iteration, update interval and length in iterations of the ramp to second order.',
    'RAMP_MUSCL_POWER': 'Exponent of the ramp to second order: below 1 it rises early, above 1 it rises late. The default is 1.',
    'RAMP_OUTLET': 'Raises or lowers the outlet pressure or mass flow step by step. It needs a non-reflecting Giles outlet.',
    'READ_BINARY_RESTART': 'Reads the restart file in the binary form of SU2 instead of as text. On by default.',
    'REF_AREA': 'Area for the force coefficients in m^2 or in^2, 1 by default; 0 computes it from the mesh. In 2D enter the chord length in m or in.',
    'REF_VELOCITY': 'Velocity scale of incompressible flow. SU2 8.6.0 replaces it, so it has no effect.',
    'REF_VISCOSITY': 'Viscosity scale of incompressible flow. SU2 8.6.0 replaces it, so it has no effect.',
    'REFERENCE_GEOMETRY': 'Compares the structure with a target shape, for the objective on the target geometry.',
    'REFERENCE_NODE': 'Number of the mesh point whose displacement the node objective uses.',
    'RESTART_ITER': 'Time step from which a run in time continues, 1 by default. The number of time steps must be larger.',
    'SAVE_LIBROM': 'Saves snapshots of the solution for a reduced order model. It needs an SU2 build with that library.',
    'SCHMIDT_NUMBER_LAMINAR': 'Ratio of viscosity to mass diffusion in laminar flow, for the constant Schmidt number model. The default is 1.',
    'SINE_LOAD': 'Applies the structural load as a sine wave in time. It acts only when the load is not ramped.',
    'SINE_LOAD_COEFF': 'Load factor amplitude, frequency in Hz and phase in radians of the sine load.',
    'SLOPE_LIMITER_ADJTURB': 'Limiter of the adjoint turbulence equations. It has no effect in SU2 8.6.0.',
    'SLOPE_LIMITER_HEAT': 'Limiter of the reconstruction of the heat equation of incompressible flow. None by default.',
    'SMOOTHING_EPSILON2': 'Scale of the second term of the smoothing operator for gradients. The default is 1.',
    'SPECIFIC_HEAT_CP': 'Heat capacity at constant pressure in J/(kg K), about 1005 for air; also used for solids. In US units it is not converted.',
    'SPECIFIED_INLET_PROFILE': 'Takes the inlet values from a profile file instead of the constants of the inlet boundary.',
    'STREAMWISE_PERIODIC_OUTLET_HEAT': 'Heat in W taken out at the periodic outlet; 0 takes out what the heat flux walls put in.',
    'SUBSONIC_ENGINE_VALUES': 'Flow inside the subsonic engine region: Mach number, angle of attack, sideslip angle, pressure and temperature.',
    'SUTHERLAND_CONSTANT': "Sutherland constant of the viscosity law in K, one value for each species of a mixture. Air has 110.4 K.",
    'THERMAL_CONDUCTIVITY_CONSTANT': 'Constant thermal conductivity in W/(m K), about 0.0257 for air; also used by the heat solver. In US units it is not converted.',
    'TIME_INT_STRUCT_COEFFS': 'Coefficients of an older time method for structures that cannot be selected. Newmark uses its own two values.',
    'TIME_ITER': 'Number of physical time steps of the run, 1 by default. A continued run needs more than its start step.',
    'TIME_MARCHING': 'How the run advances in time: steady, time stepping, dual time stepping or harmonic balance. Steady is the default.',
    'TOPOL_OPTIM_OUTFILE': 'Name of the file that receives the derivatives of the objective with respect to the design densities.',
    'TOPOL_OPTIM_SIMP_MINSTIFF': 'Stiffness left in empty elements, as a fraction of the elasticity modulus. The default is 0.001.',
    'UNST_ADJOINT_ITER': 'Time step of the flow run at which the adjoint starts and runs backwards. It must be at least the number of time steps.',
    'UPDATE_IH': 'Number of updates during a run at a fixed lift or moment. It has no effect in SU2 8.6.0.',
    'UQ_COMPONENT': 'Limit state of the turbulent stresses used to estimate the model uncertainty of SST: 1, 2 or 3. The default is 1.',
    'USE_PINN': 'Uses a neural network with built-in physics for the fluid properties of the data-driven model.',
    'VISCOSITY_MODEL': "How the laminar viscosity is found: constant, Sutherland's law, a polynomial or a property library. Sutherland's law is the default.",
    'WINDOW_START_ITER': 'Time step at which averaging of the results starts. It must not be before the step at which the run starts.',
    'WRT_RESTART_OVERWRITE': 'Writes the restart file over the previous one; off keeps one file for each iteration. A run in time needs it on.',
    'WRT_SURFACE_OVERWRITE': 'Writes the surface files over the previous ones; off keeps files for each iteration. A run in time needs it on.',
    'WRT_VOLUME_OVERWRITE': 'Writes the volume files over the previous ones; off keeps files for each iteration. A run in time needs it on.',
}


# Boxes without a key: object name, 'Class.attribute' of the window that holds the box, or 'Class:name of the box'.
def _each(names, text):
    return {name: text for name in names.split()}


def _xyz(stem, what):
    return {stem + axis: f'{axis} part of {what}.' for axis in 'XYZ'}


def _vec(stem, what):
    return {f'{stem}_{axis.lower()}': f'{axis} coordinate of {what}, in the length unit of the case.' for axis in 'XYZ'}


BOXES = {}
# -- mesh windows
BOXES.update({
    'rotationAngle': 'Angle by which the mesh is turned about the axis, in degrees. A positive angle follows the right-hand rule.',
    **{f'origin{a}': f'{a} coordinate of the point where this starts or about which it turns, in the length unit of the case.' for a in 'XYZ'},
    **{f'axis{a}': f'{a} part of the direction of the rotation axis. Only the direction matters.' for a in 'XYZ'},
    **{f'offset{a}': f'Distance by which the mesh is moved along {a}, in the length unit of the case.' for a in 'XYZ'},
    **{f'factor{a}': f'Factor that multiplies every {a} coordinate of the mesh. 1 keeps the size, 0.001 turns millimetres into metres.' for a in 'XYZ'},
})
# -- surfaces for reports: points, lines, planes, spheres, disks, iso-surfaces
BOXES.update({
    **{f'center{a}': f'{a} coordinate of the centre, in the length unit of the mesh.' for a in 'XYZ'},
    **{f'normal{a}': f'{a} part of the direction that stands square on the surface. Only the direction matters.' for a in 'XYZ'},
    **{f'point1{a}': f'{a} coordinate of the first point, in the length unit of the mesh.' for a in 'XYZ'},
    **{f'point2{a}': f'{a} coordinate of the second point, in the length unit of the mesh.' for a in 'XYZ'},
    **{f'coordinate{a}': f'{a} coordinate of the point at which values are read.' for a in 'XYZ'},
    'outerRadius': 'Outer radius of the disk, in the length unit of the mesh.',
    'innerRadius': 'Radius of the hole in the middle of the disk; 0 gives a full disk.',
    'radius': 'Radius of the sphere, in the length unit of the mesh.',
    'radialSamples': 'Number of sampling points from the centre outwards. More points give a finer picture and take longer.',
    'circumferentialSamples': 'Number of sampling points around the circle.',
    'longitudeSamples': 'Number of sampling points around the sphere.',
    'latitudeSamples': 'Number of sampling points from pole to pole.',
    'numberOfSamples': 'Number of evenly spaced sampling points along the line.',
    'point1Samples': 'Number of sampling points along the first side.',
    'point2Samples': 'Number of sampling points along the second side.',
    'maxNumberOfSamplingPoints': 'Largest number of points that are sampled for the drawing.',
    'isoValues': 'Values of the field at which surfaces are drawn, in the unit of the field.',
    'surfacesPerValue': 'Number of surfaces drawn for each value, spaced evenly apart.',
    'spacing': 'Step of the field value between neighbouring surfaces, in the unit of the field.',
    'snapOntoBoundary': 'Boundary onto which the point is moved, so that values are read on the wall.',
})
# -- report windows
BOXES.update({
    'reportType': 'How the values are combined: a sum, an average, an integral or the smallest or largest value.',
    'surface': 'Surfaces over which the value is computed.',
    'volume': 'Zone over which the value is computed.',
    'fieldVariable': 'Field whose values are combined.',
    'specificationMethod': 'Whether the flow direction is given as vectors or as angles of attack and sideslip.',
    **{f'dragDirection{a}': f'{a} part of the direction along which drag is measured, usually the flow direction.' for a in 'XYZ'},
    **{f'liftDirection{a}': f'{a} part of the direction along which lift is measured, square to the drag direction.' for a in 'XYZ'},
    **{f'centerOfRotation{a}': f'{a} coordinate of the point about which the moment is measured.' for a in 'XYZ'},
    'AoA': 'Angle between the flow and the chord in the plane of lift and drag, in degrees.',
    'AoS': 'Angle of the flow from the side, in degrees.',
})
BOXES.update(_each('age heatTransferCoefficient machNumber q totalPressure vorticity wallHeatFlux wallShearStress wallYPlus',
                   'Adds this quantity to the fields that are computed after the run.'))
# -- graphic windows of the earlier form
BOXES.update({
    'relevantScaffoldsOnly': 'Takes the colour range from the surfaces that this graphic shows, not from the whole case.',
    'useCustomRange': 'Sets the colour range by hand instead of from the values of the field.',
    'streamlinesIntegrateForward': 'Traces the lines from the seeds with the flow.',
    'streamlinesIntegrateBackward': 'Traces the lines from the seeds against the flow.',
    'scaleFactor': 'Factor on the length of the arrows. 1 is the normal length.',
    'vectorFixedLength': 'Draws every arrow with the same length, so that only the direction is shown.',
    'lineStyle': 'Shape of the streamlines, such as plain lines, tubes or ribbons.',
    'lineWidth': 'Width of the streamlines.',
})
# -- new project
BOXES.update({
    'region': 'Zone of the mesh whose surfaces are listed.',
    'projectName': 'Name of the new project; it becomes the name of its folder.',
    'projectLocation': 'Folder in which the project folder is made.',
    'suffix': 'Ending of the name of the project folder.',
})
# -- charts of the outline pages
BOXES.update({
    'chartLegendOrientation': 'Whether the entries of the chart legend stand below each other or side by side.',
    'chartLegendPosition': 'Corner of the chart in which the legend stands.',
    'chartLegendVisible': 'Shows the box that names each curve of the chart.',
    'chartLogY': 'Draws the vertical axis with a logarithmic scale, as usual for residuals.',
    'chartSeries': 'Curve whose line and marker you change below.',
    'chartSeriesMarker': 'Symbol drawn at the points of the selected curve.',
    'chartSeriesStyle': 'Solid, dashed or dotted line of the selected curve.',
    'chartSeriesVisible': 'Shows or hides the selected curve.',
    'chartSeriesWidth': 'Width of the line of the selected curve, in pixels.',
    'chartTitle': 'Title above the chart.',
    'chartXAuto': 'Sets the range of the horizontal axis from the data.',
    'chartYAuto': 'Sets the range of the vertical axis from the data.',
    'chartXLabel': 'Text along the horizontal axis.',
    'chartYLabel': 'Text along the vertical axis.',
    'chartXMax': 'Largest value shown on the horizontal axis.',
    'chartXMin': 'Smallest value shown on the horizontal axis.',
    'chartYMax': 'Largest value shown on the vertical axis.',
    'chartYMin': 'Smallest value shown on the vertical axis.',
})
# -- colour map and graphic editor
BOXES.update({
    'aboveColor': 'Colour of values above the range, as #rrggbb.',
    'belowColor': 'Colour of values below the range, as #rrggbb.',
    'useAboveRangeColor': 'Paints values above the range in their own colour.',
    'useRangeColors': 'Paints values below the range in their own colour.',
    'clipToRange': 'Hides the parts whose value lies outside the colour range.',
    'cmapRangeMode': 'Where the colour range comes from: this time step, all steps, what is visible or your own numbers.',
    'useCustomColorScheme': 'Uses colours that you set yourself.',
    'usePresetColorScheme': 'Uses one of the ready colour schemes.',
    'useNodeValues': 'Colours by values at the mesh points, blended across each cell, instead of one value per cell.',
    'field': 'Field that the graphic shows or colours by.',
    'fieldComponent': 'Part of a vector field that is shown: its size or one direction.',
    'fieldDisplayName': 'Title written above the colour bar.',
    'numberOfLevels': 'Number of colour steps or contour lines, commonly 10 to 30.',
    'name': 'Name under which the graphic is listed.',
    'preview': 'Marks on the model the points from which the lines start.',
    'count': 'Number of points from which lines are traced.',
    'seeds': 'Number of points from which lines are traced.',
    'seedType': 'Where the lines start: on a surface, at a point, along a line, on a circle, on a grid or in a sphere.',
    'patch': 'Wall on which the lines are drawn.',
    'maxLength': 'Longest path of a line, as a multiple of the size of the model.',
    'maxSteps': 'Largest number of steps for one line before it stops.',
    'stepSize': 'Length of one tracing step, as a fraction of the size of a cell. Smaller steps are more exact.',
    'terminalSpeed': 'A line stops where the flow is slower than this speed.',
    'tolerance': 'Allowed relative error of one tracing step. Smaller values are more exact and slower.',
    'slider': 'Time of the results that are shown.',
    'vectorField': 'Vector field whose direction the arrows or lines follow.',
    'vec3EditE_x': 'X coordinate of this point, in the length unit of the case.',
    'vec3EditE_y': 'Y coordinate of this point, in the length unit of the case.',
    'vec3EditE_z': 'Z coordinate of this point, in the length unit of the case.',
    'results.graphicEditor.seeds.vec3EditE_x': 'X coordinate of the seed, in the length unit of the case.',
    'results.graphicEditor.seeds.vec3EditE_y': 'Y coordinate of the seed, in the length unit of the case.',
    'results.graphicEditor.seeds.vec3EditE_z': 'Z coordinate of the seed, in the length unit of the case.',
    'results.graphicEditor.definition.maxSteps': 'Largest number of steps for one line before it stops.',
    'results.graphicEditor.direction': 'Traces the lines with the flow, against it or both ways.',
    'results.graphicEditor.integrator': 'Method that follows the lines through the velocity field. The adaptive one is usual.',
    'results.graphicEditor.item': 'Surface or object that the graphic is drawn on.',
    'results.graphicEditor.search': 'Shows only the entries whose name holds this text.',
    'results.graphicEditor.vortexMethod': 'Criterion that finds vortices in the velocity field. Q-criterion is usual.',
    'results.graphicEditor.vortexSmooth': 'Smooths the vortex surface for the drawing only.',
    'results.graphicEditor.vortexValue': 'Value of the vortex criterion at which its surface is drawn.',
    'results.graphicEditor.unsteadyMode': 'Steady lines follow one time. Pathlines follow moving tracers; streaklines show dye released from the seeds.',
})
BOXES.update(_each('results.graphicEditor.mqf.cellAspectRatio results.graphicEditor.mqf.cellDeterminant '
                   'results.graphicEditor.mqf.cellVolume results.graphicEditor.mqf.faceWeight '
                   'results.graphicEditor.mqf.nonOrthoAngle results.graphicEditor.mqf.skewness',
                   'Includes this measure of mesh quality in the report.'))
# -- pictures, animations, case report
BOXES.update({
    'results.animations.camera': 'Whether the view stays fixed, follows a marker or moves as recorded.',
    'results.animations.format': 'Kind of video or image files that are written.',
    'results.animations.fps': 'Pictures shown in one second of the video, commonly 25 or 30.',
    'results.animations.frameStart': 'First time step that is written to the animation.',
    'results.animations.frameEnd': 'Last time step that is written to the animation.',
    'results.animations.step': 'Writes every time step, or only every second, fifth and so on.',
    'results.animations.sweepSteps': 'Number of pictures over the whole sweep.',
    'results.animations.timeFrom': 'Time at which the animation starts, in seconds.',
    'results.animations.timeTo': 'Time at which the animation ends, in seconds.',
    'results.animations.turns': 'Number of turns of the camera around the model.',
    'results.animations.type': 'What moves: the time, the camera around or along a path, a cut through the model or the screen.',
    'results.caseReport.author': 'Name of the author, printed in the report.',
    'results.caseReport.org': 'Organisation, printed in the report.',
    'results.caseReport.title': 'Title of the report.',
    'results.caseReport.notes': 'Your own remarks, printed in the report.',
    'results.caseReport.folder': 'Folder into which the report is written.',
    'results.caseReport.format': 'Kind of file of the report.',
    'results.caseReport.paper': 'Size of the printed page.',
    'results.caseReport.media': 'Puts the pictures and videos ticked on the Images page into the report.',
    'results.caseReport.open': 'Opens the report once it is written.',
    'results.images.aa': 'Smooths jagged edges; a higher number is smoother and slower.',
    'results.images.after.clip': 'Puts the finished picture on the clipboard.',
    'results.images.after.open': 'Opens the folder of the pictures once they are written.',
    'results.images.allShown': 'Ticks all pictures of the list.',
    'results.images.cam': 'View from which each picture is taken: its saved view or the current one.',
    'results.images.dpi': 'Dots per inch stored in the file, commonly 300 for print.',
    'results.images.fmt': 'Kind of picture file.',
    'results.images.mult': 'Makes the picture this many times larger than the view, for sharp prints.',
    'results.images.pattern': 'Pattern from which the file names are built.',
    'results.images.pngc': 'Compression of PNG files. More makes smaller files and takes longer; the picture stays the same.',
    'results.images.times': 'Which time steps are written: the current one, all or a range.',
    'results.images.zip': 'Also packs the written files into one compressed archive.',
    'results.montage.captions': 'Writes a caption under each view of the combined picture.',
    'results.montage.columns': 'Number of views side by side in the combined picture.',
    'results.shot.annotations': 'Includes the notes of the scene in the picture.',
    'results.shot.dpi': 'Dots per inch stored in the file, commonly 300 for print.',
    'results.shot.format': 'Kind of picture file.',
    'results.shot.legend': 'Includes the colour bar in the picture.',
    'results.shot.name': 'Name of the picture file.',
    'results.shot.quality': 'Quality of a JPEG file from 1 to 100. Higher keeps more detail in a larger file.',
    'results.shot.samples': 'Samples per dot that smooth jagged edges. 0 switches smoothing off.',
    'results.shot.scale': 'Makes the picture this many times larger than the view.',
    'results.shot.transparent': 'Leaves the background clear, for PNG and TIFF files.',
    'results.shot.whitePaper': 'Draws on a white background with dark text, for print.',
    'results.macro.list': 'Recorded series of actions that can be played again.',
})
# -- charts of the results
BOXES.update({
    'results.plots.compare.plot': 'Second chart shown beside this one for comparison.',
    'results.plots.decimals': 'Number of digits after the point of the axis numbers.',
    'results.plots.export.fontSize': 'Size of the text in the written chart, in points.',
    'results.plots.export.format': 'Kind of file of the written chart.',
    'results.plots.export.height': 'Height of the written chart.',
    'results.plots.export.width': 'Width of the written chart.',
    'results.plots.export.legend': 'Includes the box that names the curves in the written chart.',
    'results.plots.export.lineWidth': 'Thickness of the curves in the written chart.',
    'results.plots.export.marker': 'Symbol drawn on the curves in the written chart.',
    'results.plots.font': 'Kind of letters of the chart.',
    'results.plots.grid': 'Draws grid lines across the chart.',
    'results.plots.logX': 'Draws the horizontal axis with a logarithmic scale; all values must be above 0.',
    'results.plots.logY': 'Draws the vertical axis with a logarithmic scale; all values must be above 0.',
    'results.plots.minorTicks': 'Draws small marks between the numbered marks of the axes.',
    'results.plots.name': 'Name under which the chart is listed.',
    'results.plots.reverseX': 'Makes the horizontal axis grow from right to left.',
    'results.plots.series.0.style': 'Whether the curve is drawn as a line, as points or both.',
    'results.plots.showStats': 'Writes the lowest, highest, mean and root mean square value under the chart.',
    'results.plots.tickDirection': 'Whether the marks of the axes point outwards, inwards or across.',
    'results.plots.tickSize': 'Size of the numbers on the axes.',
    'results.plots.ticks': 'Largest number of numbered marks on each axis.',
    'results.plots.xFormat': 'How the numbers of the horizontal axis are written.',
    'results.plots.yFormat': 'How the numbers of the vertical axis are written.',
    'results.plots.xLabel': 'Title of the horizontal axis.',
    'results.plots.yLabel': 'Title of the vertical axis.',
})
# -- quantities
BOXES.update({
    'results.quantities.export.autoSave': 'Writes the table to its file each time the values are computed.',
    'results.quantities.export.exportHeader': 'Writes a first line with the names of the columns.',
    'results.quantities.export.exportPrecision': 'Number of significant digits of the written values.',
    'results.quantities.export.exportUnits': 'Writes a line with the unit of each column.',
    'results.quantities.export.includeInCaseReport': 'Puts this table into the case report.',
    'results.quantities.export.overTime': 'Writes one line for every stored time of the run.',
    'results.quantities.flux.field': 'Flow rate that is added up over each boundary: mass or volume.',
    'results.quantities.flux.filter': 'Shows only the boundaries whose name holds this text.',
    'results.quantities.flux.includeNet': 'Adds a line with the sum over the boundaries, which should be near 0.',
    **_xyz('results.quantities.force.center', 'the point about which the moment is measured'),
    **_xyz('results.quantities.force.drag', 'the direction along which drag is measured'),
    **_xyz('results.quantities.force.lift', 'the direction along which lift is measured'),
    **_xyz('results.quantities.force.pitch', 'the axis of the pitching moment'),
    **_xyz('results.quantities.force.torqueAxis', 'the axis about which the torque is measured'),
    'results.quantities.force.rotationSpeed': 'Speed of rotation, used to compute power from the torque.',
    **_xyz('results.quantities.functionObject.dir', 'the direction used by this quantity'),
    'results.quantities.functionObject.layerCount': 'Number of layers into which the zone is divided.',
    'results.quantities.functionObject.preview': 'Shows the settings that SU2 would need to extract this quantity.',
    'results.quantities.functionObject.region': 'Zone from which the values are taken.',
    'results.quantities.point.snap': 'Moves the point onto the nearest face of a boundary.',
    'results.quantities.point.snapBoundary': 'Boundary onto which the point is moved.',
    'results.quantities.point.x': 'X coordinate of the point at which values are read.',
    'results.quantities.point.y': 'Y coordinate of the point at which values are read.',
    'results.quantities.point.z': 'Z coordinate of the point at which values are read.',
    'results.quantities.surface.field': 'Field whose values are combined over the surfaces.',
    'results.quantities.surface.perSurface': 'Writes one line for each surface and then one for all together.',
    'results.quantities.surface.region': 'Zone whose surfaces are used.',
    'results.quantities.surface.reportType': 'How the values are combined: a sum, an average, an integral or the smallest or largest value.',
    'results.quantities.volume.field': 'Field whose values are combined over the zone.',
    'results.quantities.volume.reportType': 'How the values are combined: a sum, an average, an integral or the smallest or largest value.',
})
BOXES.update(_each(' '.join('results.quantities.collateral.fields.' + n for n in ('machNumber', 'wallHeatFlux', 'wallYPlus')),
                   'Adds this quantity to the fields that are computed after the run.'))
# -- scenes
BOXES.update({
    'results.scenes.tool.ambient': 'Brightness of the light that falls evenly from all sides.',
    'results.scenes.tool.headlight': 'Brightness of the light that shines from the camera.',
    'results.scenes.tool.camDuration': 'Length of the camera flight, in seconds.',
    'results.scenes.tool.camFps': 'Pictures written for one second of the camera flight, commonly 30.',
    'results.scenes.tool.fontAuto': 'Picks a text colour that can be read on the background.',
    'results.scenes.tool.fontBold': 'Writes the text of the scene in bold.',
    'results.scenes.tool.fontItalic': 'Writes the text of the scene in italics.',
    'results.scenes.tool.fontFamily': 'Kind of letters of the text of the scene.',
    'results.scenes.tool.link': 'Turns and zooms all views together.',
    'results.scenes.tool.logo': 'Shows your own picture, such as a logo, in the scene.',
    'results.scenes.tool.mirror': 'Shows the other half of a symmetric model by mirroring it.',
    'results.scenes.tool.notePlace': 'Where the note stands in the view.',
    'results.scenes.tool.noteSize': 'Size of the letters of the note, in points.',
    'results.scenes.tool.noteText': 'Text of the note.',
    'results.scenes.tool.orbitFrames': 'Number of pictures of one full turn around the model.',
    'results.scenes.tool.parallel': 'Draws without perspective, so that equal lengths look equal.',
    'results.scenes.tool.periodic': 'Repeats a sector of the model around an axis to show the whole.',
    'results.scenes.tool.ruler': 'Shows a bar that gives the size of the model.',
    'results.scenes.tool.stampCase': 'Writes the name of the case into the view.',
    'results.scenes.tool.stampTime': 'Writes the time of the shown result into the view.',
    'results.scenes.tool.sweepAxis': 'Direction along which the cut moves.',
    'results.scenes.tool.sweepSteps': 'Number of positions of the moving cut.',
    'results.scenes.tool.tfps': 'Time steps shown in one second while playing.',
    'results.scenes.tool.tloop': 'Starts again at the first time once the last is reached.',
})
BOXES.update(_each('results.scenes.tool.cav.+X results.scenes.tool.cav.+Y results.scenes.tool.cav.+Z results.scenes.tool.cav.ISO',
                   'Adds a view from this side to the set of views.'))
# -- surface editor and time bar
BOXES.update({
    'results.surfaceEditor.N': 'Number of points from which lines are traced.',
    **_vec('results.surfaceEditor.bmin', 'the lower corner of the box'),
    **_vec('results.surfaceEditor.bmax', 'the upper corner of the box'),
    **_vec('results.surfaceEditor.p1', 'the first point'),
    **_vec('results.surfaceEditor.p2', 'the second point'),
    'results.surfaceEditor.comp': 'Part of a vector field that is used: its size or one direction.',
    'results.surfaceEditor.export.allTimes': 'Writes one file for every stored time.',
    'results.surfaceEditor.export.format': 'Kind of file to which the surface is written.',
    'results.surfaceEditor.expr': 'Condition on the field values that selects the cells.',
    'results.surfaceEditor.field': 'Field on which this surface or selection is based.',
    'results.surfaceEditor.interp': 'Whether values are taken cell by cell or blended at the mesh points.',
    'results.surfaceEditor.method': 'Draws one value, several values or evenly spaced values.',
    'results.surfaceEditor.val': 'Value of the field at which the surface is drawn.',
    'results.timeFollowLatest': 'Always shows the newest result while a run writes files.',
    'results.timeLoop': 'Starts again at the first time once the last is reached.',
})
# -- materials
BOXES.update({
    'libraryGradeFilter': 'Shows only materials whose data is at least this well founded.',
    'libraryPhaseFilter': 'Shows only liquids, gases, solids or another state.',
    'librarySearch': 'Words of the name or formula of the material you look for.',
    'librarySuitableFilter': 'Hides materials that the physics of this case cannot use.',
    'libraryNameEdit': 'Name under which the material is kept in your library.',
    'libraryNoteEdit': 'Your own remark about this material, such as the source of its values.',
    'offerMinimum': 'Lowest temperature for which the property is fitted, in K.',
    'offerMaximum': 'Highest temperature for which the property is fitted, in K.',
    'offerPhase': 'State of the fluid whose data is offered.',
    'offerPressure': 'Pressure at which the data of the library was taken.',
    'fitCurve': 'Kind of curve that is fitted to the points, such as a polynomial.',
    'fitEntry': 'Library entry whose data is fitted.',
    'fitSource': 'Where the points come from: a library entry or your own table.',
    'fitTable': 'Your points, one pair per line: temperature in K, then the value.',
    'fitTolerance': 'Largest error of the fitted curve that is accepted, in percent.',
    'userLibraryAliases': 'Other names of the material, one on each line.',
    'userLibraryCas': 'Registry number of the substance, if it has one.',
    'userLibraryCategory': 'Group of the library in which the material is listed.',
    'userLibraryFormula': 'Chemical formula of the substance.',
    'userLibraryName': 'Name of the material.',
    'userLibraryNote': 'Your own remark about this material.',
    'FluidImport.low': 'Lowest temperature for which the properties are fitted, in K.',
    'FluidImport.high': 'Highest temperature for which the properties are fitted, in K.',
    'FluidImport.tolerance': 'Largest error of the fitted curves that is accepted, in percent.',
    'LiquidImport.low': 'Lowest temperature for which the properties are taken, in K.',
    'LiquidImport.high': 'Highest temperature for which the properties are taken, in K.',
    'LiquidImport.pressure': 'Pressure at which the data of the liquid was taken.',
    'LiquidImport.tolerance': 'Largest error that is accepted when a property is taken as constant or fitted, in percent.',
    'SolidImport.temperature': 'Temperature at which the properties of the solid are read, in K.',
    'SolutionImport.low': 'Lowest temperature for which the properties are fitted, in K.',
    'SolutionImport.high': 'Highest temperature for which the properties are fitted, in K.',
    'SolutionImport.humidity': 'Water content of the air as a share of saturation at the initial temperature, from 0 to 100 percent.',
    'SolutionImport.pressure': 'Pressure at which the data of the mixture was taken.',
    'SolutionImport.tolerance': 'Largest error of the fitted curves that is accepted, in percent.',
    'TransportImport.bars': 'State and pressure of the data that is used.',
    'TransportImport.low': 'Lowest temperature for which viscosity and conductivity are fitted, in K.',
    'TransportImport.high': 'Highest temperature for which viscosity and conductivity are fitted, in K.',
    'TransportImport.stored': "Takes the Sutherland values stored in the library instead of fitting new ones.",
    'TransportImport.tolerance': 'Largest error at the checked points that is accepted, in percent.',
    'UserImport.material': 'Material of your own library that is used.',
    'UserImport.phase': 'State of the material, liquid or gas.',
    'UserImport.low': 'Lowest temperature for which the properties are taken, in K.',
    'UserImport.high': 'Highest temperature for which the properties are taken, in K.',
    'UserImport.pressure': 'Pressure at which the properties are evaluated, in Pa; 101325 is standard air pressure.',
    'UserImport.sources{}': 'Stored data from which this property is taken.',
    'UserImport.tolerance': 'Largest error of the fitted curves that is accepted, in percent.',
    'UserImport.unknown': 'Uses data even when it does not say for which temperatures it holds.',
})
# -- windows of the setup pages
BOXES.update({
    'AcousticDialog.fields{}': 'Pascals that one unit of this signal stands for; 1 when the signal is already in Pa.',
    'AcousticDialog.rate': 'Number of samples of the signal in one second, used when the file has no time column.',
    'AcousticDialog.time': 'Column that holds the time in seconds, or the sample rate instead.',
    'BoundaryDialog.roles{}': 'Uses this boundary also for this purpose, besides its condition.',
    'BoundaryDialog:Condition': 'What the flow does at this boundary, such as wall, inlet, outlet or far field.',
    'ExtraFiles.rows[]': 'Further file that the run needs; it is copied into the run folder.',
    'InletDialog.dimension': 'Whether the point that tests the formulas is in 2D or 3D.',
    'InletDialog.point{}': 'Coordinate of the point at which the formulas are tried out, in m.',
    'ThermalDialog.point{}': 'Coordinate of the point at which the formulas are tried out, in m.',
    'WrapperDialog.dimension': 'Whether the point that tests the formulas is in 2D or 3D.',
    'WrapperDialog.point{}': 'Coordinate of the point at which the formulas are tried out, in m.',
    'MonitorDialog.field': 'Field whose value is followed during the run.',
    'MonitorDialog.name': 'Name of this monitor in lists and charts.',
    'MonitorDialog.report': 'How the field is combined over the boundary, such as an average or an integral.',
    'Components.fields[]:X': 'X part of this vector.',
    'Components.fields[]:Y': 'Y part of this vector.',
    'Components.fields[]:Z': 'Z part of this vector.',
    'ListEditor.choose': 'Output quantity to add. While the list is empty, the solver writes its usual ones, such as the iteration number and residuals.',
    'OutputEditor.choose': 'Output quantity that can be added to the list.',
    'NativePanel.scope': 'Zone whose settings are shown; Master holds the settings common to all zones.',
    'ParameterGroup.scope': 'Zone whose settings are shown; Master holds the settings common to all zones.',
    'Package.gradient': 'How the sensitivity of the objective is computed, usually with the discrete adjoint.',
    'Package.mode': 'What is run: an optimization, one adjoint run or a mesh deformation.',
    'Package.optimizer': 'Method that searches for the better shape; SLSQP is usual.',
    'Package.ranks': 'Number of parallel processes of each solver run, at most the number of cores.',
    'SurfaceFiles.fields': 'Field of the surface file that is shown.',
    'SurfaceFiles.files': 'Surface file that is opened.',
    'Turbulence.lm': 'Adds the transition from laminar to turbulent flow after Langtry and Menter.',
    'Turbulence:SST 1994m': 'Uses the 1994 version of the SST model.',
    'Turbulence:SST 2003m': 'Uses the 2003 version of the SST model.',
    'Turbulence:Uncertainty quantification (UQ)': 'Changes the turbulent stresses to estimate the uncertainty of the model.',
    'Turbulence:Vorticity production': 'Computes the turbulence production from the vorticity instead of the strain.',
    'DoEDialog.doeScale': 'Whether the values of this parameter are spread evenly or on a logarithmic scale.',
    'UserParametersDialog:QLineEdit': 'Names of the settings that vary, separated as the label shows.',
    'ThermalDialog:QCheckBox': 'Gives this boundary its own formula.',
    'WrapperDialog:QCheckBox': 'Gives this place its own formula for the quantity named.',
    'MainWindow:HexField': 'Colour as #rrggbb, six hexadecimal digits.',
    'bins': 'Number of bars of the histogram.',
    'contourMode': 'Draws filled colours, lines, bands or filled colours with lines.',
    'cumulative': 'Adds the values up step by step along the axis.',
    'designHistoryPlotWhat': 'Quantity of the design history that is drawn.',
    'doeScale_AOA': 'Whether the angles are spread evenly or on a logarithmic scale.',
    'clearOldCases': 'Removes the cases that are already in the list before the file is read.',
    'file': 'File with the table of cases, one case on each line.',
    'filter': 'Shows only the entries whose name holds this text.',
    'treeFilter': 'Shows only the entries whose name holds this text.',
    'navigatorFilter': 'Shows only the pages whose name holds this text.',
    'antiAliasing': 'Smooths jagged edges in the 3D view; more samples are smoother and slower.',
    'gpu': 'Graphics card that draws the 3D view.',
    'analysis_combo': 'Whether the solid is only heated or also deforms.',
    'include': 'Solves the energy equation, so that temperature is computed.',
    'notInclude': 'Leaves out the energy equation; the temperature stays fixed.',
    'offRadio': 'Computes no heat radiation.',
    'lookFaces': 'Paints the faces of the surfaces, not only their edges.',
    'lookOpacity': 'How solid the surfaces look, from 0 for invisible to 100 percent.',
    'levels': 'Number of colour steps.',
    'n': 'Number of points that are sampled.',
    'p1_x': 'X coordinate of the start of the line, in m.', 'p1_y': 'Y coordinate of the start of the line, in m.',
    'p1_z': 'Z coordinate of the start of the line, in m.', 'p2_x': 'X coordinate of the end of the line, in m.',
    'p2_y': 'Y coordinate of the end of the line, in m.', 'p2_z': 'Z coordinate of the end of the line, in m.',
    'rbFullFact': 'Runs every combination of the chosen values.',
    'rbLHS': 'Spreads a chosen number of runs evenly over the ranges (Latin hypercube).',
    'rbSobol': 'Spreads runs over the ranges with a Sobol sequence, which can be extended later.',
    'spnSamples': 'Number of runs, more for more parameters.',
    'txtPreview': 'Table of the runs that will be made.',
    'steady': 'Computes one flow state that does not change in time.',
    'transient_': 'Computes how the flow changes in time.',
    'typeLocalMachine': 'Runs the solver in several parallel processes on this computer.',
    'typeSerial': 'Runs the solver in one process.',
    'shell.console.filter': 'Shows all output lines or only warnings and errors.',
    'shell.console.search': 'Text that is looked for in the output.',
    'shell.residuals.window': 'Draws the whole run or only the last iterations.',
    'shell.residuals.windowCount': 'Number of last iterations that are drawn.',
})
# -- the boundary window: one box for each value of a condition
_DISK = {'pressure jump': 'Rise of the pressure across the disk, in the pressure unit of the case.',
         'temperature jump': 'Rise of the temperature across the disk, in the temperature unit of the case.',
         'rev/min': 'Speed of rotation of the rotor in revolutions per minute, used by the blade element method.',
         'BC thrust': 'Thrust that the disk applies to the flow.',
         'target net thrust': 'Net thrust that the run drives the disk to.',
         'drag minus thrust': 'Coefficient by which the thrust exceeds the drag, made with the dynamic pressure and the '
                              'reference area; 0 balances them.',
         'target mass flow': 'Mass flow through the disk that the run drives to.',
         'target power': 'Power that the run drives the disk to.'}
_BOUNDARY = {
    'Rotation centre': 'Point about which the periodic partner is turned, in the length unit of the case.',
    'Rotation angles': 'Angle by which one side is turned onto the other about each axis, in degrees; 0 for a straight shift.',
    'Translation': 'Shift from one periodic side to the other, in the length unit of the case.',
    'Not used for this type': 'This disk type does not read the value.',
    'Total temperature': 'Temperature of the entering gas brought to rest, in K or R. About 288 K for air at sea level.',
    'Temperature': 'Static temperature of the entering fluid, in K or R.',
    'Density': 'Density of the entering fluid, in kg/m^3 or slug/ft^3.',
    'Total pressure': 'Pressure of the entering gas brought to rest, in Pa or psf.',
    'Total pressure (absolute)': 'Pressure of the entering gas brought to rest, in Pa or psf, counted from vacuum.',
    'Total pressure (gauge)': 'Pressure of the entering fluid brought to rest, in Pa or psf, above the pressure level of the case.',
    'Velocity magnitude or total pressure': 'Choose the type first; it says which of the two this number is.',
    'Velocity magnitude': 'Speed of the entering fluid, in m/s or ft/s.',
    'Flow direction': 'Direction of the entering flow. Only the direction matters, not its length.',
    'Static pressure': 'Static pressure at the boundary, in Pa or psf.',
    'Static pressure (absolute)': 'Static pressure at the boundary, in Pa or psf, counted from vacuum.',
    'Static pressure at mid-span (absolute)': 'Static pressure at half the blade height, in Pa or psf, counted from vacuum.',
    'Static temperature': 'Static temperature at the boundary, in K or R.',
    'Static density': 'Static density at the boundary, in kg/m^3 or slug/ft^3.',
    'Pressure or density': 'Choose the type first; it says which of the two this number is.',
    'Temperature, velocity or density': 'Choose the type first; it says which of these the number is.',
    'Flow direction or Mach number': 'Choose the type first; it says which of the two these numbers are.',
    'Mach number': 'Velocity along this axis divided by the speed of sound.',
    'Riemann type': 'Which pair of values is prescribed at this boundary.',
    'Giles type': 'Which values the non-reflecting boundary prescribes.',
    'Pressure or mass flow': 'Choose the type first; it says which of the two this number is.',
    'Temperature or relaxation factor': 'Choose the type first; it says which of the two this number is.',
    'Target mass flow': 'Mass flow that the outlet drives to, in kg/s or slug/s.',
    'Mass-flow relaxation factor': 'Share of each correction of the mass flow that is applied, between 0 and 1.',
    'Under-relaxation (average)': 'Share of each correction of the mean values that is applied, between 0 and 1.',
    'Under-relaxation (Fourier)': 'Share of each correction of the waves along the boundary that is applied, between 0 and 1.',
    'Fan face Mach': 'Mach number that the run drives to at the fan face.',
    'Fan face mass flow': 'Mass flow that the run drives to through the fan face, in kg/s or slug/s.',
    'Fan face pressure (absolute)': 'Static pressure that the run drives to at the fan face, in Pa or psf.',
    'Total nozzle temperature': 'Temperature of the nozzle gas brought to rest, in K or R.',
    'Total nozzle pressure (absolute)': 'Pressure of the nozzle gas brought to rest, in Pa or psf.',
    'Velocity': 'Velocity of the entering supersonic flow, in m/s or ft/s.',
    'Back pressure (static, absolute)': 'Pressure held at the outlet, in Pa or psf, counted from vacuum, such as 101325 Pa for air outside.',
    'Back pressure or target mass flow': 'Choose the type first; it says which of the two this number is.',
    'Wall temperature': 'Temperature held on the wall, in K or R.',
    'Total heat rate of the wall': 'Heat into the fluid over this whole wall; the solver divides it by the area of the wall.',
    'Total heat rate of the wall per metre of depth': 'Heat into the fluid over the length of this wall in the plane, for one metre of depth. This also holds for an axisymmetric case.',
    'Total heat rate of the wall per foot of depth': 'Heat into the fluid over the length of this wall in the plane, for one foot of depth. This also holds for an axisymmetric case.',
    'Heat flux': 'Heat per area through the wall in W/m^2 (SI); a positive value heats the fluid and 0 is insulated.',
    'Heat-transfer coefficient': 'Heat passed per area and degree between the wall and its surroundings, in W/(m^2 K) in SI.',
    'Reservoir temperature': 'Temperature of the surroundings that exchange heat with the wall, in K or R.',
    'Normal displacement': 'Displacement square to the boundary, in the length unit of the case.',
    'Pressure': 'Pressure that pushes on the surface, in Pa or psf.',
    'Damping constant': 'Force per area and speed that resists the motion of the surface.',
    'Load (traction)': 'Force per area on the surface, in Pa or psf, along the direction given.',
    'Multiplier': 'Factor on the value beside it; 1 keeps the value.',
    'Direction': 'Direction of the load or displacement. Only the direction matters, not its length.',
    'Displacement': 'Distance by which the surface is moved, in the length unit of the case.',
}
for _when in ('Takeoff', 'Cruise'):
    _BOUNDARY.update({f'{_when} {name}': f'{text} {_when} value.' for name, text in _DISK.items()})
BOXES.update({f'BoundaryDialog:{label}': text for label, text in _BOUNDARY.items()})
# -- further boxes of windows
BOXES.update({
    'InletDialog:Density': 'Writes your own formula for the density at this inlet.',
    'InletDialog:Direction': 'Writes your own formula for the flow direction at this inlet.',
    'InletDialog:Speed': 'Writes your own formula for the speed at this inlet.',
    'InletDialog:Total pressure': 'Writes your own formula for the total pressure at this inlet.',
    'InletDialog:Total temperature': 'Writes your own formula for the total temperature at this inlet.',
    'AcousticDialog.fields[]:Detrend': 'Removes the mean value or a straight trend from the signal before the spectrum is computed.',
    'AcousticDialog.fields[]:Overlap fraction': 'Share by which neighbouring segments of the signal overlap, commonly 0.5.',
    'AcousticDialog.fields[]:Pressure scale': 'Pascals that one unit of this signal stands for; 1 when the signal is already in Pa.',
    'AcousticDialog.fields[]:Reference pressure': 'Pressure that stands for 0 dB, in Pa; 2e-5 Pa is usual in air and 1e-6 Pa in water.',
    'AcousticDialog.fields[]:Samples per segment': 'Number of samples in each piece of the signal. More samples give a finer frequency step.',
    'AcousticDialog.fields[]:Skip initial samples': 'Number of samples at the start that are left out, for example while the flow still settles.',
    'AcousticDialog.fields[]:Window': 'Weighting that each segment gets before the spectrum is computed. Hann is usual.',
    'BoundaryDialog.roles[]:Forces and heat flux': 'Adds this boundary to the surfaces on which forces and heat flux are computed.',
    'BoundaryDialog.roles[]:Surface averages': 'Adds this boundary to the surfaces over which mean values are computed.',
    'BoundaryDialog.roles[]:Surface output': 'Writes the surface results of this boundary to the surface file.',
    'Boxes.fields[]:Back pressure (static gauge)': 'Static pressure held at the outlet, in Pa or psf, above the pressure level of the case.',
    'Boxes.fields[]:Flow direction X': 'X part of the direction of the entering flow. Only the direction matters, not its length.',
    'Boxes.fields[]:Flow direction Y': 'Y part of the direction of the entering flow. Only the direction matters, not its length.',
    'Boxes.fields[]:Flow direction Z': 'Z part of the direction of the entering flow. Only the direction matters, not its length.',
    'Boxes.fields[]:Sand-grain roughness height': 'Height of the sand grains that stands for the roughness of the wall, in m; 0 is a smooth wall.',
    'Boxes.fields[]:Species 1 condition': 'Whether the flux or the value of this species is prescribed at the boundary.',
    'Boxes.fields[]:Species 1 flux or value': 'Flux of this species through the boundary, or its value there, as chosen beside it.',
    'Boxes.fields[]:Wall emissivity': 'Share of the radiation of a black body that the wall gives off, from 0 to 1.',
    'Boxes.fields[]:Wall function': 'Model that covers the layer next to the wall instead of resolving it with a fine mesh.',
    'InletDialog.point[]:t': 'Time at which the formulas are tried out, in s.',
    'InletDialog.point[]:x': 'X coordinate of the point at which the formulas are tried out, in m.',
    'InletDialog.point[]:y': 'Y coordinate of the point at which the formulas are tried out, in m.',
    'InletDialog.point[]:z': 'Z coordinate of the point at which the formulas are tried out, in m.',
    'MarkerInputs.rows[]:Boundary 1': 'Name of a mesh boundary that belongs to this entry.',
    'MeshQualityDialog.orientation_marker': 'Boundary whose faces are highlighted in the view.',
    'MonitorDialog.quantity': 'Force or moment that is followed during the run.',
    'MonitorDialog.amount': 'Coefficient, or the force or moment itself with its unit.',
    'MonitorDialog.where': 'All boundaries of the forces together, or boundaries chosen for this report.',
    'MonitorDialog.component': 'Part of the vector, or its length.',
    'MonitorDialog.each': 'Writes and plots one more value for every boundary.',
    'MonitorDialog.time': 'Writes the average over the time steps next to the value. Needs a time-dependent run.',
    'MonitorDialog.settle': 'The run ends early once this value hardly changes any more.',
    'MonitorDialog.average': 'Draws a second curve: the mean of the last iterations. The history file stays the same.',
    'RecordDialog.controls[]:Kind': 'Kind of shape parameter, such as a bump on an airfoil or a point of a deformation box.',
    'RecordDialog.controls[]:Scale': 'Factor on the step of this variable that the optimizer takes; 1 is usual.',
    'RecordDialog.controls[]:Used for': 'Objective or constraint that this entry belongs to.',
    'RecordDialog.controls[]:Value': 'Limit or target value of this constraint.',
    'SolutionImport.model': 'Way the property is written for the solver, such as a constant or a polynomial.',
    'UserImport.model': 'Way the property is written for the solver, such as a constant or a polynomial.',
    'UserImport.sources[]': 'Stored data from which this property is taken.',
    'ThermalDialog.point[]:t': 'Time at which the formulas are tried out, in s.',
    'ThermalDialog.point[]:x': 'X coordinate of the point at which the formulas are tried out, in m.',
    'ThermalDialog.point[]:y': 'Y coordinate of the point at which the formulas are tried out, in m.',
    'ThermalDialog.point[]:z': 'Z coordinate of the point at which the formulas are tried out, in m.',
    'WrapperDialog.point[]:t': 'Time at which the formulas are tried out, in s.',
    'WrapperDialog.point[]:x': 'X coordinate of the point at which the formulas are tried out, in m.',
    'WrapperDialog.point[]:y': 'Y coordinate of the point at which the formulas are tried out, in m.',
    'WrapperDialog.point[]:z': 'Z coordinate of the point at which the formulas are tried out, in m.',
    'Zones.filename': 'Name of the mesh file of this zone.',
    'design.surface': 'Side of the airfoil on which the bump is placed: 0 for the lower and 1 for the upper surface.',
    'design.x_loc': 'Position of the peak of the bump along the chord, from 0 at the nose to 1 at the tail.',
    'plane_stress_cb': 'Treats a 2D solid as a thin plate that is free to shrink across; otherwise it is held (plane strain).',
    'thermal_stress_cb': 'Includes the stresses that come from heating and cooling of the solid.',
    'renderingMode': 'Whether the 3D view shows surfaces, their edges or a wire frame.',
    'results.export3d.format': 'Kind of file to which the 3D scene is written.',
    'results.graphicEditor.deformed': 'Draws the model in its deformed shape.',
    'results.plots.chart': 'Kind of chart, such as lines, bars or a histogram.',
    'results.plots.legend': 'Where the legend of the chart stands, or that it is hidden.',
    'results.plots.line.from': 'Where the two ends of the line come from: typed here or a line of the scene.',
    'results.plots.series.0.field': 'Field that this curve shows.',
    'results.plots.times': 'Time steps at which the values are read.',
    'results.scenes.tool.stampCorner': 'Corner of the view in which the case name and time are written.',
    'shell.meshQuality.highlight': 'Marks the cells that fail a check in the 3D view and lets you save them as a surface.',
    'shell.meshQuality.region': 'Zone of the mesh that is checked.',
    'su2_boundary_kind': 'What the flow does at this boundary, such as wall, inlet, outlet or far field.',
    'su2_boundary_type': 'Which quantities are prescribed at this boundary.',
    'xAxis': 'Quantity along the horizontal axis of the chart.',
    'shell.meshQuality.nonOrthThreshold': 'Angle between the line joining cell centres and the face normal; 0° is ideal. SU2 Orthogonality is another angle, ideal at 90°.',
})
BOXES.update({
    'legendFormatStyle': 'How the numbers of the legend are written. Automatic uses the same decimals and powers of ten only when needed.',
    'rangeMin': 'Lowest value of the field, shown for reference.',
    'rangeMax': 'Highest value of the field, shown for reference.',
    'customRangeMin': 'Value of the field that gets the colour at the bottom of the colour bar.',
    'customRangeMax': 'Value of the field that gets the colour at the top of the colour bar.',
})
BOXES.update({
    'ChartsDialog.boxes[]': 'Draws a curve of this value while the solver runs.',
    'NumericRows.constant': 'Opacity used for all levels, from 0 for invisible to 1 for solid.',
    'NumericRows.mode': 'How the opacity of the colours is set: solid, one value or points along the colour bar.',
    'Records.scope': 'Zone whose settings are shown; Master holds the settings common to all zones.',
    'WindowPanel.scope': 'Zone whose settings are shown; Master holds the settings common to all zones.',
    'accuracy': 'Sets the length of the steps and the allowed error of the tracing by hand.',
    'clip': 'Hides the parts whose value lies below the minimum or above the maximum.',
    'useRange': 'Sets the lowest and highest value of the colour bar by hand.',
    'colormap': 'Set of colours that stands for the values. Cool to Warm is usual.',
    'column': 'Number or name of the column of the file that holds the signal.',
    'design.meshBoxes': 'Deformation box that the mesh file already holds.',
    'direction': 'Traces the lines with the flow, against it or both ways.',
    'explicitLevels': 'Values at which levels are drawn, in the unit of the field, instead of evenly spaced ones.',
    'fields': 'Fields whose values are read along the line, by their names in the results.',
    'legendFormat': 'Number of digits of the numbers on the legend.',
    'legendLabels': 'Number of numbered marks on the legend, commonly 5.',
    'legendOrientation': 'Whether the colour bar stands upright or lies flat.',
    'legendShow': 'Shows the colour bar with its numbers.',
    'legendTitle': 'Title written above the colour bar.',
    'live': 'Reads the history of a running solver again every 2 seconds.',
    'logY': 'Draws the vertical axis with a logarithmic scale; all values must be above 0.',
    'output': 'Quantity along the horizontal axis: frequency, period or Strouhal number.',
    'p1': 'Start of the line as x, y and z in m.',
    'p2': 'End of the line as x, y and z in m.',
    'pathArrowSpacing': 'Distance between the arrows along a line, counted in points of the line.',
    'pathArrows': 'Draws arrows on the lines that show which way the flow runs.',
    'pathPattern': 'Whether the lines are solid, dashed or dotted.',
    'results.animations.background': 'Background of the video: as on screen, white or clear (only for single PNG pictures).',
    'results.animations.bitrate': 'Amount of data of one second of video. Automatic suits most cases.',
    'results.animations.legend': 'Shows the colour bar in the video.',
    'results.animations.loop': 'Lets the animation start again after its end.',
    'results.animations.quality': 'Quality of the video. Higher keeps more detail in a larger file.',
    'results.animations.resolution': 'Width and height of the video in pixels, such as 1920 by 1080.',
    'results.animations.scale': 'Makes the video this many times larger than the chosen size.',
    'results.animations.stamp': 'Writes the time of each picture into the video.',
    'results.caseReport.template': 'Saved set of report settings that can be applied.',
    'results.images.ann': 'Includes the notes of the scene in the picture.',
    'results.images.axes': 'Includes the small arrows that show the X, Y and Z directions.',
    'results.images.cx0': 'Left edge of the part of the view that is kept, in percent of its width.',
    'results.images.cy0': 'Top edge of the part of the view that is kept, in percent of its height.',
    'results.images.cx1': 'Right edge of the part of the view that is kept, in percent of its width.',
    'results.images.cy1': 'Bottom edge of the part of the view that is kept, in percent of its height.',
    'results.images.jq': 'Quality of a JPEG file from 50 to 100. Higher keeps more detail in a larger file.',
    'results.images.legend': 'Includes the colour bar in the picture.',
    'results.images.margin': 'Empty border left around the model after trimming, in pixels.',
    'results.images.mmw': 'Width of the picture when printed, in mm.',
    'results.images.paper': 'Draws on a white background with dark text, for print.',
    'results.images.pdf1': 'Puts all pictures into one PDF file, one on each page.',
    'results.images.ph': 'Height of the picture in pixels, such as 1080.',
    'results.images.pw': 'Width of the picture in pixels, such as 1920.',
    'results.images.recipe.cmap': 'Set of colours used for this picture.',
    'results.images.recipe.field': 'Field that is shown in this picture.',
    'results.images.recipe.graphic': 'Graphic of the scene that this picture is made from.',
    'results.images.recipe.off': 'Position of the cut plane along the direction square to it, in m.',
    'results.images.recipe.plane': 'Plane along which the model is cut for this picture.',
    'results.images.recipe.res': 'Set of results, such as a run, that this picture shows.',
    'results.images.recipe.t': 'Time of the results shown in this picture, in s.',
    'results.images.recipe.view': 'Direction from which the model is seen.',
    'results.images.rmkeep': 'Makes only the white around the model clear and keeps white areas inside it.',
    'results.images.rmsoft': 'Fades the edge pixels so that no white rim is left.',
    'results.images.rmtol': 'How far from pure white a pixel may be and still be removed. 0 removes only pure white.',
    'results.images.rmw': 'Makes the white areas of the picture clear.',
    'results.images.ruler': 'Shows a bar that gives the size of the model.',
    'results.images.stamp': 'Writes the time of the shown result into the picture.',
    'results.images.tEvery': 'Time between two written pictures, in s.',
    'results.images.tFrom': 'Time of the first picture that is written, in s.',
    'results.images.tTo': 'Time of the last picture that is written, in s.',
    'results.images.tiffc': 'Compression of TIFF files. None of the choices changes the picture.',
    'results.images.title': 'Writes a title into the picture.',
    'results.images.ttl': 'Text of the title of the picture.',
    'results.images.vecres': 'Dots per inch of the parts stored as a picture inside a vector file, commonly 300.',
    'results.plots.curve.fields': 'Fields whose values are read along the curve, by their names in the results.',
    'results.plots.curve.n': 'Number of points along the curve at which values are read. More give a finer curve.',
    'results.plots.curve.pathline.direction': 'Follows the flow from the seed point downstream, upstream or both ways.',
    'results.plots.curve.shape': 'Whether the points are joined by a smooth curve, straight pieces or an arc.',
    'results.plots.curve.xAxis': 'Quantity along the horizontal axis: length along the curve or a coordinate.',
    'results.plots.fft.from': 'Start of the time window that is analysed, in s; auto takes the whole record.',
    'results.plots.fft.to': 'End of the time window that is analysed, in s; auto takes the whole record.',
    'results.plots.fft.quantity': 'Signal from the run history whose frequencies are computed.',
    'results.plots.hist.weight': 'Whether each cell counts by its volume or counts once.',
    'results.plots.kind': 'What the chart shows, such as values along a line, over time or their frequencies.',
    'results.plots.polar.clockwise': 'Lets the angle increase clockwise.',
    'results.plots.polar.zero': 'Side of the circle at which the angle 0 lies.',
    'results.plots.region': 'Zone from which the values are taken.',
    'results.plots.scatter.xField': 'Field whose values stand along the horizontal axis.',
    'results.plots.time.average': 'Length of the moving average that smooths the curves, in s; off keeps the raw values.',
    'results.plots.time.from': 'First time shown, in s; auto takes the start of the record.',
    'results.plots.time.to': 'Last time shown, in s; auto takes the end of the record.',
    'results.plots.timeList.1': 'Time whose results are drawn, in s.',
    'results.plots.timeStat.from': 'First time of the averaging window, in s; auto takes the start.',
    'results.plots.timeStat.to': 'Last time of the averaging window, in s; auto takes the end.',
    'results.plots.timeStat': 'Draws each time as a curve of its own, or their mean or fluctuation.',
    'results.plots.wall.direction': 'Side of the body along which the curve starts, the top or the bottom.',
    'results.plots.wall.fields': 'Fields whose values are read along the wall, by their names in the results.',
    'results.plots.wall.negativeUp': 'Turns the vertical axis so that negative values are at the top, as usual for pressure coefficients.',
    'results.plots.wall.normal': 'Direction square to the plane that cuts the wall into a curve.',
    'results.plots.wall.origin': 'Point through which the cut plane passes, as x, y and z in m.',
    'results.plots.wall.origin_x': 'X coordinate of a point of the cut plane, in m.',
    'results.plots.wall.origin_y': 'Y coordinate of a point of the cut plane, in m.',
    'results.plots.wall.origin_z': 'Z coordinate of a point of the cut plane, in m.',
    'results.plots.wall.patch': 'Wall along which the values are read.',
    'results.plots.wall.start': 'Where the angle or length along the wall begins: front, rear or a point you give.',
    'results.plots.wall.startPoint': 'Point of the wall at which the curve starts, as x, y and z in m.',
    'results.plots.wall.startPoint_x': 'X coordinate of the start point of the curve, in m.',
    'results.plots.wall.startPoint_y': 'Y coordinate of the start point of the curve, in m.',
    'results.plots.wall.startPoint_z': 'Z coordinate of the start point of the curve, in m.',
    'results.plots.wall.xAxis': 'Quantity along the horizontal axis: angle, length along the wall or a coordinate.',
    'results.scenes.tool.angle': 'Angle of one sector of the periodic model, in degrees.',
    'results.scenes.tool.annText': 'Notes of the scene, one on each line, with corner and size.',
    'results.scenes.tool.copies': 'Number of copies of the sector that are shown.',
    'results.scenes.tool.logoCorner': 'Corner of the view in which your picture is placed.',
    'results.scenes.tool.mirrorNormal.x': 'X part of the direction square to the mirror plane. Only the direction matters.',
    'results.scenes.tool.mirrorNormal.y': 'Y part of the direction square to the mirror plane. Only the direction matters.',
    'results.scenes.tool.mirrorNormal.z': 'Z part of the direction square to the mirror plane. Only the direction matters.',
    'results.scenes.tool.mirrorOrigin.x': 'X coordinate of a point of the mirror plane, in m.',
    'results.scenes.tool.mirrorOrigin.y': 'Y coordinate of a point of the mirror plane, in m.',
    'results.scenes.tool.mirrorOrigin.z': 'Z coordinate of a point of the mirror plane, in m.',
    'vectorClampMax': 'Largest value used for the length of an arrow; larger ones are drawn as this. 0 sets no limit.',
    'vectorClampMin': 'Smallest value used for the length of an arrow, in the unit of the field; smaller ones are drawn as this.',
    'vectorColorBy': 'Field that colours the arrows.',
    'vectorFixed': 'Draws every arrow with the same length, so that only the direction is shown.',
    'vectorMax': 'Largest number of arrows that are drawn.',
    'vectorSampling': 'How the arrow places are picked: at random, every n-th point or on a grid.',
    'vectorStride': 'Draws an arrow at every n-th point; 1 draws all.',
    'vectorStyle': 'Shape that stands for the vector, such as an arrow or a cone.',
    'window': 'Weighting that each part of the signal gets before the frequencies are computed. Hann is usual.',
})
BOXES.update({
    'Zones.solver': 'Physics that is solved in this zone, such as flow, heat or structure.',
    'deformation_combo': 'Whether the structure is computed with small or large deformations.',
})
BOXES.update({
    'History.enabled': 'Shows the evaluations of a second run beside this one.',
    'History.baseline': 'Evaluation against which the others are compared.',
    'History.target': 'Quantity of the history that is compared.',
    'HeatGroup:HEAT_SOURCE': 'Adds a volume of the mesh that gives off heat.',
    'HeatGroup:Enable heat source': 'Adds a volume of the mesh that gives off heat.',
    'ProbeDialog.point': 'Number of the mesh point at which values are read, counted from 0.',
    'ProbeDialog.field': 'Quantity that is read at the point.',
    'ProbeDialog.element': 'Element next to the point whose value is read.',
    'Segment.step': 'Time step of this run, in s.',
    'Segment.restart': 'Time step at which this run continued; empty means it started at its first step.',
    'ZoneTimes.start': 'Time of the first result of this zone, in s.',
    'ZoneTimes.step': 'Time between two results of this zone, in s.',
    'PointsEditor:ExactSpinBox': 'Place along the colour bar, from 0 at its low end to 1 at its high end, or the opacity there.',
    'results.cellSelection.region': 'Zone whose cells are selected.',
    'results.cellSelection.restrict': 'Limits the selection to a cut of the mesh or to a box.',
    'results.cellSelection.box.min.x': 'X coordinate of the lower corner of the box, in m.',
    'results.cellSelection.box.min.y': 'Y coordinate of the lower corner of the box, in m.',
    'results.cellSelection.box.min.z': 'Z coordinate of the lower corner of the box, in m.',
    'results.cellSelection.box.max.x': 'X coordinate of the upper corner of the box, in m.',
    'results.cellSelection.box.max.y': 'Y coordinate of the upper corner of the box, in m.',
    'results.cellSelection.box.max.z': 'Z coordinate of the upper corner of the box, in m.',
    'results.cellSelection.zone': 'Named part of the mesh to which the selection is limited.',
    'results.cellSelection.combine': 'Whether a cell must meet all conditions or any one of them.',
    'results.cellSelection.quick': 'Condition typed as one line, such as a field name, a comparison and a value.',
    'results.cellSelection.pointData': 'What happens when a field is stored at the mesh points instead of in cells.',
    'results.cellSelection.time': 'Time step whose values are used.',
    'results.cellSelection.use.plotQuantity': 'Field that is drawn in a chart for the selected cells.',
    'results.cellSelection.use.allTimes': 'Repeats the selection for every stored time.',
    'results.cellSelection.condition.component': 'Part of a vector field that is compared: its size or one direction.',
    'results.cellSelection.condition.lower': 'Smallest value a cell may have, in the unit of the field.',
    'results.cellSelection.condition.upper': 'Largest value a cell may have, in the unit of the field.',
    'sectionOffset': 'Distance of the cut plane from its origin along its normal, in m.',
    'sectionStepSize': 'Distance by which the cut plane moves in one step, in m.',
    'sectionOriginX': 'X coordinate of a point of the cut plane, in m.',
    'sectionOriginY': 'Y coordinate of a point of the cut plane, in m.',
    'sectionOriginZ': 'Z coordinate of a point of the cut plane, in m.',
    'sectionNormalX': 'X part of the direction square to the cut plane. Only the direction matters.',
    'sectionNormalY': 'Y part of the direction square to the cut plane. Only the direction matters.',
    'sectionNormalZ': 'Z part of the direction square to the cut plane. Only the direction matters.',
    'sectionRescaleOnRelease': 'Fits the colour range to the cut again after the plane was moved.',
    'sectionSweepSteps': 'Number of positions of the moving cut plane.',
    'sectionSweepExport': 'Writes the moving cut as an animation.',
    'NameRows.original': 'Name of a field that is added to the list.',
    'DuplicateDialog.source': 'Entry that is copied.',
    'DuplicateDialog.name': 'Name of the new copy.',
    'SolverEnvironmentDialog.distribution': 'Name of the Linux system inside Windows (WSL) in which SU2 runs.',
    'SolverEnvironmentDialog.folder': 'Folder that holds the SU2 programs; empty looks them up on the search path.',
    'projectPath': 'Folder of the project.',
    'openLightsDialogHead': 'Brightness of the light that shines from the camera.',
    'openLightsDialogAzimuth': 'Direction of the side light around the view, in degrees.',
    'openLightsDialogAmbient': 'Brightness of the light that falls evenly from all sides.',
    'openLightsDialogColoured': 'Applies the lights to surfaces coloured by a field as well.',
    'vec3EditE': 'Point or direction as x, y and z in m.',
    'nx': 'Number of seeds along the first side of the grid.',
    'ny': 'Number of seeds along the second side of the grid.',
    'PathlinesPanel.style': 'Shape in which the lines are drawn.',
    'style': 'Shape in which the lines or arrows are drawn.',
    'ribbonTwist': 'Turns the ribbon with the swirl of the flow.',
    'tubeRadius': 'Radius of the tubes, in m.',
    'tubeSides': 'Number of flat sides of a tube; more look rounder.',
    'tubeRadiusBy': 'Field that widens the tubes where it is large.',
    'colorMode': 'What the colour of a line stands for.',
    'pulseMode': 'Whether a bright pulse runs along the lines, once or again and again.',
    'pulseSpeed': 'Speed of the pulse, in lines per second.',
    'pulseWidth': 'Length of the pulse compared with a whole line.',
    'duration': 'Length of the camera flight, in seconds.',
    'cameraAnimationFps': 'Pictures written for one second of the animation, commonly 30.',
    'screenshotPath': 'File to which the picture is written.',
    'screenshotFormat': 'Kind of picture file.',
    'screenshotQuality': 'Quality of a JPEG file from 1 to 100. Higher keeps more detail in a larger file.',
    'screenshotScale': 'Makes the picture this many times larger than the view.',
    'dpi': 'Dots per inch stored in the file, commonly 300 for print.',
    'samples': 'Samples per dot that smooth jagged edges. 0 switches smoothing off.',
    'transparent': 'Leaves the background clear.',
    'whitePaper': 'Draws on a white background with dark text, for print.',
    'screenshotLegend': 'Includes the colour bar in the picture.',
    'screenshotAnnotations': 'Includes the notes of the scene in the picture.',
    'videoPath': 'File to which the video is written.',
    'videoFormat': 'Kind of video or picture files that are written.',
    'videoQuality': 'Quality of the video from 1 to 100. Higher keeps more detail in a larger file.',
    'bitrate': 'Data of one second of video in kbit/s; automatic suits most cases.',
    'loop': 'Lets the GIF start again after its end.',
    'videoFps': 'Pictures shown in one second of the video, commonly 25 or 30.',
    'start': 'First time step that is written.',
    'end': 'Last time step that is written.',
    'videoScale': 'Makes the video this many times larger than the view.',
    'offscreen': 'Draws the frames in the background, so that the window can be covered.',
    'videoLegend': 'Includes the colour bar in the video.',
    'videoAnnotations': 'Includes the notes of the scene in the video.',
    'colorField': 'Field that colours the arrows.',
    'clampMin': 'Smallest value used for the length of an arrow; smaller ones are drawn as this.',
    'clampMax': 'Largest value used for the length of an arrow; 0 sets no limit.',
    'sampling': 'How the places of the arrows are picked.',
    'stride': 'Draws an arrow at every n-th point; 1 draws all.',
    'inPlane': 'Shows only the part of the vector that lies in the plane.',
    'planeNormal_x': 'X part of the direction square to the plane. Only the direction matters.',
    'planeNormal_y': 'Y part of the direction square to the plane. Only the direction matters.',
    'planeNormal_z': 'Z part of the direction square to the plane. Only the direction matters.',
    'planeNormal': 'Direction square to the plane, as x, y and z.',
    'results.findById.source': 'Surface or zone in which the number is looked up.',
    'results.findById.kind': 'Whether the number is that of a cell or of a mesh point.',
    'results.findById.id': 'Number of the cell or point that is looked for, counted from 0.',
    'results.findById.meshIds': 'Reads the number as that of the whole mesh, not of the extracted surface.',
    'results.findById.centre': 'Moves the view so that the found place is in the middle.',
    'volumeOn': 'Shows the field inside the whole model as a see-through cloud.',
    'volumeField': 'Field that is shown inside the model.',
    'volumeResolution': 'Number of samples along each side; more give a finer picture and use more memory.',
    'volumeOpacityPreset': 'Ready shape of the opacity over the values.',
    'StopRows.mode': 'How the opacity is set: solid, one value or points along the values.',
    'StopRows.constant': 'Opacity used for all values, from 0 for invisible to 1 for solid.',
    'volumeShade': 'Lights the cloud with the lights of the scene.',
    'regionFilter': 'Shows only the zones whose name holds this text.',
    'includeNet': 'Adds a line with the sum over the boundaries, which should be near 0.',
    'pitchAxisX': 'X part of the axis of the pitching moment.',
    'pitchAxisY': 'Y part of the axis of the pitching moment.',
    'pitchAxisZ': 'Z part of the axis of the pitching moment.',
    'direction_x': 'X part of the direction used by this quantity.',
    'direction_y': 'Y part of the direction used by this quantity.',
    'direction_z': 'Z part of the direction used by this quantity.',
    'savedReports': 'Saved report that is opened, or a new one.',
    'functionObject': 'Quantity that is computed from the results.',
    'fieldSelector': 'Field that can be added to the computation.',
    'layers': 'Number of layers into which the zone is divided.',
    'shell.cust.autoSwitch': 'Changes the arrangement of the window with the section of the outline.',
    'shell.cust.autoOpen': 'Opens the output area when a run starts.',
    'shell.cust.pin.top': 'Keeps the top toolbar always visible.',
    'shell.cust.pin.right': 'Keeps the side rail always visible.',
    'shell.cust.pin.bot': 'Keeps the bottom bar always visible.',
    'definition': 'Formula of the function, written with the field names of the results.',
    'description': 'Short note that says what the function is for.',
    'resultType': 'Whether the function gives one number or a vector.',
    'checkDims': 'Checks that the units of the result fit together.',
})
BOXES.update({
    'FunctionDialog.function': 'Mathematical function that is inserted into the formula.',
    'FunctionDialog.fields[]:First value': 'First value that the function takes.',
    'FunctionDialog.fields[]:Second value': 'Second value that the function takes.',
    'BoxFields.dimension': 'Whether the deformation box is flat (2D) or a solid (3D).',
    'ffd.c1_x': 'X coordinate of corner 1 of the deformation box, in the length unit of the mesh.',
    'ffd.c1_y': 'Y coordinate of corner 1 of the deformation box, in the length unit of the mesh.',
    'ffd.c1_z': 'Z coordinate of corner 1 of the deformation box, in the length unit of the mesh.',
    'ffd.c2_x': 'X coordinate of corner 2 of the deformation box, in the length unit of the mesh.',
    'ffd.c2_y': 'Y coordinate of corner 2 of the deformation box, in the length unit of the mesh.',
    'ffd.c2_z': 'Z coordinate of corner 2 of the deformation box, in the length unit of the mesh.',
    'ffd.c3_x': 'X coordinate of corner 3 of the deformation box, in the length unit of the mesh.',
    'ffd.c3_y': 'Y coordinate of corner 3 of the deformation box, in the length unit of the mesh.',
    'ffd.c3_z': 'Z coordinate of corner 3 of the deformation box, in the length unit of the mesh.',
    'ffd.c4_x': 'X coordinate of corner 4 of the deformation box, in the length unit of the mesh.',
    'ffd.c4_y': 'Y coordinate of corner 4 of the deformation box, in the length unit of the mesh.',
    'ffd.c4_z': 'Z coordinate of corner 4 of the deformation box, in the length unit of the mesh.',
    'ffd.c5_x': 'X coordinate of corner 5 of the deformation box, in the length unit of the mesh.',
    'ffd.c5_y': 'Y coordinate of corner 5 of the deformation box, in the length unit of the mesh.',
    'ffd.c5_z': 'Z coordinate of corner 5 of the deformation box, in the length unit of the mesh.',
    'ffd.c6_x': 'X coordinate of corner 6 of the deformation box, in the length unit of the mesh.',
    'ffd.c6_y': 'Y coordinate of corner 6 of the deformation box, in the length unit of the mesh.',
    'ffd.c6_z': 'Z coordinate of corner 6 of the deformation box, in the length unit of the mesh.',
    'ffd.c7_x': 'X coordinate of corner 7 of the deformation box, in the length unit of the mesh.',
    'ffd.c7_y': 'Y coordinate of corner 7 of the deformation box, in the length unit of the mesh.',
    'ffd.c7_z': 'Z coordinate of corner 7 of the deformation box, in the length unit of the mesh.',
    'ffd.c8_x': 'X coordinate of corner 8 of the deformation box, in the length unit of the mesh.',
    'ffd.c8_y': 'Y coordinate of corner 8 of the deformation box, in the length unit of the mesh.',
    'ffd.c8_z': 'Z coordinate of corner 8 of the deformation box, in the length unit of the mesh.',
    'ffd.degree_i': 'Degree of the box along direction I; it has one more control point than this. 2 to 10 is usual.',
    'ffd.degree_j': 'Degree of the box along direction J; it has one more control point than this. 2 to 10 is usual.',
    'ffd.degree_k': 'Degree of the box along direction K; it has one more control point than this. 2 to 10 is usual.',
    'Motion.model': 'Way the zone moves, or keeps the motion that is already set.',
    'Motion.speed': 'Speed of rotation; the sign follows the right-hand rule about the axis.',
    'Motion.unit': 'Unit of the angular speed: radians per second or revolutions per minute.',
    'results.legendPopup.field': 'Field that colours the surfaces.',
    'results.legendPopup.colorScheme': 'Set of colours that stands for the values. Cool to Warm is usual.',
    'results.legendPopup.levels': 'Number of colour steps.',
    'results.legendPopup.autoRange': 'Sets the colour range from the values of the field.',
    'results.legendPopup.rangeMode': 'Where the colour range comes from: this time step, all steps or what is visible.',
    'results.legendPopup.show': 'Shows the colour bar beside the model.',
    'results.legendPopup.reverse': 'Turns the colours around, so that low values get the colour of high ones.',
    'mirrorOn': 'Shows the other half of a symmetric model by mirroring it.',
    'mirrorOrigin.x': 'X coordinate of a point of the mirror plane, in m.',
    'mirrorOrigin.y': 'Y coordinate of a point of the mirror plane, in m.',
    'mirrorOrigin.z': 'Z coordinate of a point of the mirror plane, in m.',
    'mirrorNormal.x': 'X part of the direction square to the mirror plane. Only the direction matters.',
    'mirrorNormal.y': 'Y part of the direction square to the mirror plane. Only the direction matters.',
    'mirrorNormal.z': 'Z part of the direction square to the mirror plane. Only the direction matters.',
    'angle': 'Angle of one sector of the periodic model, in degrees.',
    'axis.x': 'X part of the direction of the axis. Only the direction matters.',
    'axis.y': 'Y part of the direction of the axis. Only the direction matters.',
    'axis.z': 'Z part of the direction of the axis. Only the direction matters.',
    'axisOrigin.x': 'X coordinate of a point of the axis, in m.',
    'axisOrigin.y': 'Y coordinate of a point of the axis, in m.',
    'axisOrigin.z': 'Z coordinate of a point of the axis, in m.',
    'TimeToolbar._slider': 'Time of the results that are shown.',
    'fps': 'Time steps shown in one second while playing.',
    'path': 'File to which the table is written.',
    'format': 'Kind of file that is written.',
    'delimiter': 'Character that separates the columns of a CSV file.',
    'append': 'Adds the rows at the end of an existing file instead of replacing it.',
    'rowScope': 'Which rows of the table are written.',
    'rowStart': 'First row that is written.',
    'rowEnd': 'Last row that is written.',
    'headers': 'Writes a first line with the names of the columns.',
    'units': 'Writes a line with the unit of each column.',
    'precision': 'Number of significant digits of the written values.',
    'datumPickerDatum': 'Point, axis or plane of the model whose values are taken over.',
})
BOXES.update({
    'clipPositionX': 'X coordinate of a point of the cut plane, in m.',
    'clipPositionY': 'Y coordinate of a point of the cut plane, in m.',
    'clipPositionZ': 'Z coordinate of a point of the cut plane, in m.',
    'clipDirectionX': 'X part of the direction square to the cut plane. Only the direction matters.',
    'clipDirectionY': 'Y part of the direction square to the cut plane. Only the direction matters.',
    'clipDirectionZ': 'Z part of the direction square to the cut plane. Only the direction matters.',
    'clipSlider': 'Moves the cut plane through the model.',
    'FanDialog.flow': 'Direction of the flow through the fan relative to the exported normal.',
    'FanDialog.mode': 'Whether the fan jump is given as total ratios or as static differences.',
    'fieldName': 'Name of the scalar.',
    'USER_SOURCE_NAMES_0': 'Name of the column of the lookup table that produces this scalar.',
    'USER_SOURCE_NAMES_1': 'Name of the column of the lookup table that consumes this scalar; NULL gives none.',
    'Settings.rows[]': 'Condition that this boundary of the imported mesh gets.',
    'HistoryFFT.time': 'Column that holds the time in seconds, or the sample rate instead.',
    'HistoryFFT.bounds[time_from]': 'Start of the time window that is analysed, in s; auto takes the whole record.',
    'HistoryFFT.bounds[time_to]': 'End of the time window that is analysed, in s; auto takes the whole record.',
    'HistoryFFT.window_box': 'Weighting that the signal gets before the frequencies are computed. Hann is usual.',
    'HistoryFFT.output': 'Quantity along the horizontal axis: frequency, period or Strouhal number.',
    'HistoryFFT.length': 'Length used for the Strouhal number, in m, such as the diameter of the body.',
    'HistoryFFT.speed': 'Speed used for the Strouhal number, in m/s, usually that of the oncoming flow.',
    'SeriesDialog.side': 'Whether the optimizer, the solver or both use these variables.',
    'SeriesDialog.kind': 'Kind of shape parameter, such as a bump on an airfoil or a point of a deformation box.',
    'SeriesDialog.scale': 'Factor on the step of each variable that the optimizer takes; 1 is usual.',
    'SeriesDialog.boxes[surface]': 'Side of the airfoil on which the bumps are placed: lower, upper or both.',
    'layout': 'Number and arrangement of the views side by side.',
    'linked': 'Turns and zooms all views together.',
    'ruler': 'Shows a bar that gives the size of the model.',
    'logo': 'Picture file, such as a logo, that is shown in the view.',
    'corner': 'Corner of the view in which your picture is placed.',
    'results.camera.position.x': 'X coordinate of the camera, in m.',
    'results.camera.position.y': 'Y coordinate of the camera, in m.',
    'results.camera.position.z': 'Z coordinate of the camera, in m.',
    'results.camera.focalPoint.x': 'X coordinate of the point the camera looks at, in m.',
    'results.camera.focalPoint.y': 'Y coordinate of the point the camera looks at, in m.',
    'results.camera.focalPoint.z': 'Z coordinate of the point the camera looks at, in m.',
    'results.camera.viewUp.x': 'X part of the direction that points upwards on the screen.',
    'results.camera.viewUp.y': 'Y part of the direction that points upwards on the screen.',
    'results.camera.viewUp.z': 'Z part of the direction that points upwards on the screen.',
    'results.camera.parallel': 'Draws without perspective, so that equal lengths look equal.',
    'results.camera.viewAngle': 'Opening angle of the camera in degrees, commonly 30.',
    'results.camera.parallelScale': 'Half of the height of the view in m, used without perspective.',
    'results.camera.roll': 'Turn of the camera about its viewing direction, in degrees; shown only.',
    'featureEdges': 'Draws the sharp edges of the model as lines.',
    'featureAngle': 'Angle between two faces, in degrees, from which their edge counts as sharp.',
    'featureWidth': 'Width of the edge lines, in pixels.',
    'curvature': 'Colours the surface by how strongly it is curved.',
    'normalGlyphs': 'Draws arrows that stand square on the surface.',
    'normalScale': 'Length of these arrows as a share of the diagonal of the model.',
    'normalMax': 'Largest number of arrows that are drawn.',
    'licOn': 'Draws fine streaks on the surface that follow the flow (line integral convolution).',
    'licField': 'Vector field that the streaks follow; empty takes Velocity.',
    'licSteps': 'Number of steps along each streak; more give longer streaks.',
    'licStepSize': 'Length of one step of a streak, relative to a pixel of the picture.',
    'licContrast': 'Which part of the picture gets a stronger contrast.',
    'licEnhanced': 'Passes over the picture twice for sharper streaks.',
    'licIntensity': 'Share of the streaks in the picture: 0 shows only the field colours, 1 only the streaks.',
    'shading': 'How light and shadow are computed on the surface.',
    'ambient': 'Share of light that reaches all sides evenly, from 0 to 1.',
    'diffuse': 'Share of light that depends on the angle to the lamp, from 0 to 1.',
    'specular': 'Strength of the glossy highlight, from 0 for none to 1.',
    'specularPower': 'How small and sharp the glossy highlight is; larger values give a smaller spot.',
    'pointSize': 'Size of the drawn mesh points, in pixels.',
    'lodDisabled': 'Keeps the full detail while you turn the model, which can be slower.',
    'processorColor': 'Colours the surface by the parallel process that computed each part.',
    'warpFactor': 'Factor by which the shape is moved; larger values show small displacements.',
    'contourBands': 'Number of colour steps or contour lines, commonly 10 to 30.',
    'contourLabels': 'Writes the values on the contour lines.',
    'clipShape': 'Shape that cuts away part of the surface: a plane, a box or a sphere.',
    'clipRadius': 'Radius of the cutting sphere, in m.',
    'clipInvert': 'Keeps the other side of the cut.',
    'clipCrinkle': 'Keeps whole cells, so that the edge of the cut follows the mesh.',
    'show3dWidget': 'Shows handles in the view to move the cut.',
    'clipCap': 'Fills the opening that a plane cut leaves in the model.',
    'clipCapMode': 'Whether the cut face is coloured by the field or in one colour.',
    'LimitBoxes.carrier': 'Lower and upper limit of the cut box along each axis, in m.',
    'clipBounds_min_x': 'Lower limit of the cut box along X, in m.',
    'clipBounds_min_y': 'Lower limit of the cut box along Y, in m.',
    'clipBounds_min_z': 'Lower limit of the cut box along Z, in m.',
    'clipBounds_max_x': 'Upper limit of the cut box along X, in m.',
    'clipBounds_max_y': 'Upper limit of the cut box along Y, in m.',
    'clipBounds_max_z': 'Upper limit of the cut box along Z, in m.',
    'clipBounds_min': 'Lower corner of the cut box as x, y and z, in m.',
    'clipBounds_max': 'Upper corner of the cut box as x, y and z, in m.',
    'clipBounds': 'Limits of the cut box along each axis, in m.',
    'threshField': 'Field by whose values cells are hidden; empty switches this off.',
    'threshMin': 'Smallest value of the field that is still shown, in the unit of the field.',
    'threshMax': 'Largest value of the field that is still shown, in the unit of the field.',
})
BOXES.update({
    'FiltersPanel._clipOrigin': 'Point of the cut plane or centre of the cut sphere as x, y and z, in m.',
    'FiltersPanel._clipNormal': 'Direction square to the cut plane as x, y and z; only the direction matters.',
    'FiltersPanel._clipOrigin.x': 'X coordinate of a point of the cut plane or of the centre of the cut sphere, in m.',
    'FiltersPanel._clipNormal.x': 'X part of the direction square to the cut plane; only the direction matters.',
    'FiltersPanel._clipOrigin.y': 'Y coordinate of a point of the cut plane or of the centre of the cut sphere, in m.',
    'FiltersPanel._clipNormal.y': 'Y part of the direction square to the cut plane; only the direction matters.',
    'FiltersPanel._clipOrigin.z': 'Z coordinate of a point of the cut plane or of the centre of the cut sphere, in m.',
    'FiltersPanel._clipNormal.z': 'Z part of the direction square to the cut plane; only the direction matters.',
})
# -- boxes that are made from the names of a case: their names start like this
FAMILIES = {
    'series.': 'Value of this parameter along the series of design variables; its label says which.',
    'results.quantities.point.fields.': 'Writes the value of this field at the point into the table.',
    'results.quantities.functionObject.fields.': 'Includes this field in the quantity that is computed.',
    'results.quantities.flux.patches.': 'Includes the flow through this boundary in the table.',
    'results.quantities.surface.surfaces.': 'Includes this surface in the computed value.',
}


@lru_cache(maxsize=None)
def _tables():
    from .generator_overlay import tables
    return tables()


def help_of(key):
    """The short text of one SU2 key: our own, else the description of the generator. '' for another name."""
    if key in KEYS:
        return KEYS[key]
    schema, nav = _tables()
    if key not in schema:
        return ''
    from .guided_geometry import GUIDANCE
    from .value_names import raised
    return raised(GUIDANCE.get(key) or nav.item(key).help or schema.get(key).description or '')


def is_entry(box):
    """A box in which a person enters or chooses a value."""
    if not isinstance(box, ENTRIES) or isinstance(box.parentWidget(), (QComboBox, QAbstractSpinBox)):
        return False
    return not (isinstance(box, (QLineEdit, QTextEdit, QPlainTextEdit)) and box.isReadOnly())


def identity(box):
    """A box of an x, y, z row is named after its field and axis: 'Class.attribute.x'."""
    row = box.parentWidget()
    carrier = getattr(row, 'carrier', None)
    if carrier is not None and box in getattr(row, 'boxes', ()) and not carrier.objectName():
        return f"{_named(carrier)}.{'xyz'[row.boxes.index(box)]}"
    return _named(box)


def _named(box):
    """The object name of a box, else 'Class.attribute' of the nearest widget that holds it, else ''."""
    name = box.objectName()
    if name and not name.startswith('qt_'):
        return name
    owner = box.parentWidget()
    while owner is not None:
        held_by_row = getattr(owner, 'carrier', None) is box      # the row of x, y, z that stands in for it
        for attribute, held in () if held_by_row else getattr(owner, '__dict__', {}).items():
            found = _holds(held, box)
            if found is None and type(held).__name__.startswith('Ui_'):
                found = next((f'.{a}' for a, value in vars(held).items() if value is box), None)
            if found is not None:
                return f'{type(owner).__name__}.{attribute}{found}'
        owner = owner.parentWidget()
    return ''


def _holds(held, box):
    """Where an attribute holds the box: '' itself, '[name]' under a name in a table, '[]' in a list."""
    if held is box:
        return ''
    if isinstance(held, dict):
        items = held.items()
    elif isinstance(held, (list, tuple)):
        items = ((None, value) for value in held)
    else:
        return None
    for name, value in items:
        if value is box or isinstance(value, (list, tuple)) and any(x is box for x in value):
            return f'[{name}]' if isinstance(name, str) else '[]'
    return None


def key_of(box):
    """The SU2 key of a box or of the editor around it, or ''."""
    node = box
    while node is not None and not node.isWindow():
        name = node.objectName()
        for start in ('su2_', 'su2.', 'general_', ''):
            if name.startswith(start):
                rest = name[len(start):]
                for found in (rest, re.sub(r'_?[XYZ]$', '', rest)):
                    if found in _tables()[0]:
                        return found
        node = node.parentWidget()
    return ''


def _labels(box):
    """The names by which a person knows a box without object name, without the unit."""
    text = box.accessibleName() or (box.text() if isinstance(box, (QCheckBox, QRadioButton)) else '')
    node = box
    while not text and node.parentWidget() is not None and not node.isWindow():
        parent = node.parentWidget()             # the label of its row, else of the row that holds it
        for form in [parent.layout(), *parent.findChildren(QFormLayout)]:
            label = form.labelForField(node) if isinstance(form, QFormLayout) else None
            if isinstance(label, QLabel):
                text = label.text()
                break
        node = parent
    return list(dict.fromkeys(filter(None, (text, _UNIT.sub('', text)))))


def _owners(box):
    """The classes of SU2Flow and FoamFlow around a box, from the nearest one."""
    node = box.parentWidget()
    while node is not None:
        if not type(node).__module__.startswith('PySide6'):
            yield type(node).__name__
        node = node.parentWidget()


def text_of(box):
    """The whole hint of a box, or '' when there is none for it."""
    name, key, labels = identity(box), key_of(box), _labels(box)
    owners = list(_owners(box))
    plain = re.sub(r'\[[^\]]+\]', '[]', name)      # one text for every entry of a table or list
    if name != plain and name in BOXES:
        return BOXES[name]
    name = plain
    for found in [f'{name}:{label}' for label in labels] + [name] + [f'{o}:{label}' for o in owners for label in labels]:
        if found in BOXES:
            return BOXES[found]
    if key:
        return help_of(key) + '\nSU2 name: ' + key
    window = type(box.window()).__name__
    for owner in [*owners, window]:
        if f'{owner}:{type(box).__name__}' in BOXES:
            return BOXES[f'{owner}:{type(box).__name__}']
    return next((text for start, text in FAMILIES.items() if name.startswith(start)), '')


def spoken(text):
    """A hint without its last line when that is the SU2 name."""
    head, _, last = text.rpartition('\n')
    return head if head and last.removeprefix('SU2 name: ') in _tables()[0] else text


def _caption(box):
    """What a tooltip holds that only repeats what the box already shows or is called."""
    said = [box.accessibleName()]
    if isinstance(box, QComboBox):
        said.append(box.currentText())
    elif isinstance(box, (QCheckBox, QRadioButton)):
        said.append(box.text())
    return [s.strip() for s in said if s.strip()]


def lacks(box):
    """True when the box has no explanation yet; a hint that is only the SU2 name explains nothing."""
    lines = box.toolTip().strip().split('\n')
    first = lines[0].strip()
    if len(lines) > 1 and first in _caption(box):
        first = lines[1].strip()                 # the name of the component stands first, the explanation below it
    return len(first) < 10 or first.startswith('SU2 name: ') or first in _caption(box) or first.split()[0] in _tables()[0]


# Older hints that are too long for a box or name settings in their first line. What they say in full
# stands in the guide or in the window.
REPLACED = ('results.graphicEditor.unsteadyMode', 'shell.meshQuality.nonOrthThreshold', 'legendFormatStyle',
            'ListEditor.choose')


def _replaced(box):
    first = box.toolTip().split('\n', 1)[0]
    return identity(box) in REPLACED and (len(first) > 200 or any(w in _tables()[0] for w in re.findall(r'\b[A-Z][A-Z0-9_]{3,}\b', first)))


def _with_name(box, text):
    """One of several boxes keeps the line that tells which one it is, such as X (m/s), and a list its chosen entry."""
    if isinstance(box, QComboBox):
        old = box.toolTip().strip()
        if old and old == box.currentText().strip() and old not in text.split('\n'):
            body = spoken(text)
            return body + '\n' + old + text[len(body):]
        return text
    name = box.toolTip().strip().split('\n', 1)[0].strip()
    return f'{name}\n{text}' if name and name == box.accessibleName().strip() and not text.startswith(name) else text


def _refit(box):
    """The label of a box can change its unit after the first hint. The hint that stands here from give() follows."""
    source, old = box.property('su2_hint_source'), box.property('su2_hint_fitted')
    if not source:
        return
    from .hint_units import fit
    text = fit(box, source)
    if text == old:
        return
    if box.toolTip() == old:
        box.setToolTip(text)
    if box.property('su2_help') == old:
        box.setProperty('su2_help', text)
    if box.accessibleDescription() == spoken(old):
        box.setAccessibleDescription(spoken(text))
    box.setProperty('su2_hint_fitted', text)


def give(box):
    """Set the hint of a box that has none. Returns True when the box has a hint afterwards."""
    if not lacks(box) and not _replaced(box):
        _refit(box)
        return True
    text = text_of(box)
    if not text:
        return False
    from .hint_units import fit
    from .words import hint
    source = _with_name(box, hint(text))
    text = fit(box, source)
    box.setToolTip(text)
    box.setProperty('su2_hint_source', source)
    box.setProperty('su2_hint_fitted', text)
    if not box.property('su2_help'):
        box.setProperty('su2_help', text)       # field_errors sets this again after a correction
    if not box.accessibleDescription():
        box.setAccessibleDescription(spoken(text))
    return True


def row(label, field, key):
    """One row of the setup pages. The explanation comes first and the SU2 name stands in the last line."""
    def moved(text):
        return text[len(key)+1:] + '\nSU2 name: ' + key if text.startswith(key + '\n') else text

    label.setToolTip(moved(label.toolTip()))
    if field.property('su2_help'):
        field.setProperty('su2_help', moved(field.property('su2_help')))
    own = getattr(field, '_help', None)          # a list keeps its hint apart from the shown entry
    if isinstance(own, str):
        field.setToolTip(moved(own))
    else:
        field.setToolTip(moved(field.toolTip()))
    boxes = [field] if isinstance(field, ENTRIES) else field.findChildren(QWidget)
    for box in boxes:
        if is_entry(box):
            if lacks(box):
                text = label.toolTip() if box is field else _with_name(box, label.toolTip())
                box.setToolTip(text)
                box.setProperty('su2_help', box.property('su2_help') or text)
            if not box.property('su2_error') and not box.accessibleDescription():
                box.setAccessibleDescription(spoken(label.toolTip()))


class Hints(QObject):
    def eventFilter(self, box, event):
        kind = event.type()
        if kind in (QEvent.Show, QEvent.ToolTip, QEvent.FocusIn) and isinstance(box, ENTRIES) and is_entry(box):
            give(box)
        return False


_filter = None


def install():
    global _filter
    from su2flow_ui.view.widgets import quiet_events
    if _filter is None:
        _filter = Hints()
    quiet_events.install(_filter)
