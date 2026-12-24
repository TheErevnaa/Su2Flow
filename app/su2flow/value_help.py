"""One line for each entry of the solver and scheme lists, shown as the tooltip of the entry.

The words follow the comments of SU2 8.6.0 in option_structure.hpp: solvers 310-343, centred schemes 946-954, upwind schemes
970-991, limiters 1054-1064, time integration 1761-1767, gradients 1831-1836, linear solvers 2626-2635, preconditioners 2711-2726.
The saved value stays the SU2 name.
"""
SOLVER={
    'EULER':'Compressible flow without viscosity.',
    'NAVIER_STOKES':'Compressible viscous flow, laminar.',
    'RANS':'Compressible viscous flow with a turbulence model.',
    'INC_EULER':'Incompressible flow without viscosity.',
    'INC_NAVIER_STOKES':'Incompressible viscous flow, laminar.',
    'INC_RANS':'Incompressible viscous flow with a turbulence model.',
    'HEAT_EQUATION':'Heat conduction in a solid.',
    'ELASTICITY':'Structural mechanics: deformation and stress of a solid.',
    'FEM_EULER':'Compressible flow without viscosity, finite element (DG) solver.',
    'FEM_NAVIER_STOKES':'Compressible viscous flow, finite element (DG) solver.',
    'FEM_LES':'Large eddy simulation, finite element (DG) solver.',
    'NEMO_EULER':'High-temperature gas in thermochemical nonequilibrium, without viscosity.',
    'NEMO_NAVIER_STOKES':'High-temperature gas in thermochemical nonequilibrium, viscous.',
    'MULTIPHYSICS':'Several zones. Each zone has its own configuration file and solver.'}
SCHEME={
    'JST':'Jameson-Schmidt-Turkel, centred.',
    'JST_KE':'Jameson-Schmidt-Turkel, centred, without fourth-order dissipation.',              # centered.hpp 403
    'JST_MAT':'Jameson-Schmidt-Turkel, centred, with matrix dissipation.',
    'LAX-FRIEDRICH':'Lax-Friedrich, centred, first order in space.',                            # CConfig.cpp 7474
    'LD2':'Low-dissipation low-dispersion, centred. For incompressible flow with constant density.',    # CConfig.cpp 7480-7483
    'CDS':'Central differences of the pressure-based solver.',
    'ROE':'Roe, upwind.',
    'L2ROE':'L2Roe, a Roe variant, upwind.',
    'LMROE':'Low Mach Roe of Rieper, upwind.',
    'TURKEL_PREC':'Roe-Turkel, upwind.',
    'AUSM':'AUSM, upwind.',
    'AUSMPLUSUP':'AUSM+-up for all speeds, upwind.',
    'AUSMPLUSUP2':'AUSM+-up2 for all speeds, upwind.',
    'AUSMPLUSM':'AUSM+M, upwind, for the NEMO solvers.',
    'SLAU':'Simple low-dissipation AUSM, upwind.',
    'SLAU2':'Simple low-dissipation AUSM 2, upwind.',
    'HLLC':'HLLC, upwind.',
    'SW':'Steger-Warming, upwind.',
    'MSW':'Modified Steger-Warming, upwind.',
    'FDS':'Flux difference splitting for incompressible flow, upwind.',
    'UDS':'Upwind differences of the pressure-based solver.',
    'SCALAR_UPWIND':'Upwind scheme for scalars.',
    'BOUNDED_SCALAR':'Upwind scheme for scalars in bounded form.'}
LIMITER={
    'NONE':'No limiter.',
    'VENKATAKRISHNAN':'Venkatakrishnan limiter.',
    'VENKATAKRISHNAN_WANG':'Venkatakrishnan limiter with a threshold taken from the solution.',
    'NISHIKAWA_R3':'Nishikawa R3 limiter.',
    'NISHIKAWA_R4':'Nishikawa R4 limiter.',
    'NISHIKAWA_R5':'Nishikawa R5 limiter.',
    'BARTH_JESPERSEN':'Barth-Jespersen limiter.',
    'VAN_ALBADA_EDGE':'Van Albada limiter, computed on the edges.',
    'SHARP_EDGES':'Limiter that acts near sharp edges.',
    'WALL_DISTANCE':'Limiter that depends on the wall distance.'}
GRADIENT={
    'GREEN_GAUSS':'Gradients from the Green-Gauss theorem.',
    'LEAST_SQUARES':'Unweighted least squares.',
    'WEIGHTED_LEAST_SQUARES':'Least squares weighted with the inverse distance.'}
TIME={
    'RUNGE-KUTTA_EXPLICIT':'Explicit Runge-Kutta steps.',
    'EULER_EXPLICIT':'Explicit Euler steps.',
    'EULER_IMPLICIT':'Implicit Euler steps. Each one solves a linear system.',
    'CLASSICAL_RK4_EXPLICIT':'Classical fourth-order Runge-Kutta steps, explicit.',
    'ADER_DG':'ADER-DG time integration.'}
LINEAR={
    'CONJUGATE_GRADIENT':'Preconditioned conjugate gradients.',
    'BCGSTAB':'Stabilized biconjugate gradients.',
    'FGMRES':'Flexible GMRES.',
    'RESTARTED_FGMRES':'Flexible GMRES with restart.',
    'FGCRODR':'Flexible GCRO with deflated restarting.',
    'SMOOTHER':'Iterative smoother only.',
    'PASTIX_LDLT':'PaStiX direct solver, LDLT factorization.',
    'PASTIX_LU':'PaStiX direct solver, LU factorization.'}
PRECONDITIONER={
    'NONE':'No preconditioner.',
    'IDENTITY':'No preconditioner.',
    'JACOBI':'Jacobi.',
    'LU_SGS':'LU-SGS.',
    'LINELET':'Implicit along mesh lines.',
    'ILU':'Incomplete LU factorization.',
    'Q_LU_SGS':'LU-SGS with 8-bit off-diagonal storage.',
    'Q_JACOBI':'Jacobi with 8-bit off-diagonal storage.',
    'Q_IDENTITY':'No preconditioner, with 8-bit off-diagonal storage of the matrix.',
    'PASTIX_ILU':'PaStiX incomplete LU factorization.',
    'PASTIX_LU':'PaStiX LU factorization.',
    'PASTIX_LDLT':'PaStiX LDLT factorization.'}

VALUES={'SOLVER':SOLVER,'NUM_METHOD_GRAD':GRADIENT,
        'NUM_METHOD_GRAD_RECON':{**GRADIENT,'NONE':'Uses the method of NUM_METHOD_GRAD.'},      # option_structure.hpp 1832
        'LINEAR_SOLVER':LINEAR,'DISCADJ_LIN_SOLVER':LINEAR,'DEFORM_LINEAR_SOLVER':LINEAR,
        'LINEAR_SOLVER_PREC':PRECONDITIONER,'DISCADJ_LIN_PREC':PRECONDITIONER,'DEFORM_LINEAR_SOLVER_PREC':PRECONDITIONER,
        'KIND_INCOMP_SYSTEM':{'DENSITY_BASED':'Solves pressure, velocity and temperature together.',
                              'PRESSURE_BASED':'Solves the momentum equations and a pressure correction in turn.'}}


def table(key):
    for start,texts in (('CONV_NUM_METHOD_',SCHEME),('SLOPE_LIMITER_',LIMITER),('TIME_DISCRE_',TIME)):
        if key.startswith(start):
            return texts
    return VALUES.get(key,{})


def explain(combo,key):
    """Give the entries of a list their words. The reason of an unavailable entry stays."""
    from PySide6.QtCore import Qt
    texts=table(key)
    for row in range(combo.count()) if texts else ():
        text=texts.get(combo.itemData(row) or combo.itemText(row),'')
        if text and not combo.itemData(row,Qt.ToolTipRole):
            combo.setItemData(row,text,Qt.ToolTipRole)
