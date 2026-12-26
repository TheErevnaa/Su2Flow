"""Names and boundary roles for transported flamelet variables in SU2 8.6."""


INACTIVE=' · inactive'
REASON='The solver uses the temperature or the heat flux of this wall. It does not use the grey values.'


def scalar(case, scope, index):
    """Keep the input slot tied to the table's controlling variable order."""
    controls=case.get('CONTROLLING_VARIABLE_NAMES',scope).value or ()
    users=case.get('USER_SCALAR_NAMES',scope).value or ()
    names=tuple(controls)+(tuple(users) if len(controls) in (2,3) else ())
    name=names[index] if index<len(names) else f'Scalar {index+1}'
    return f'{index+1} · {name}'


def boundary(case,scope,key,index,row):
    name=scalar(case,scope,index)
    mode=case.get('FLAME_ENTHALPY_BC',scope).value
    if key=='MARKER_INLET_SPECIES':
        if index==1:
            if mode=='FLOW_MARKERS':
                return name+' · enthalpy guess'
            if mode=='SPECIES_MARKERS':
                return name+' · inlet enthalpy'
        return name
    if mode=='FLOW_MARKERS' and row and any(
            row[0].strip()==record.marker
            for setting in ('MARKER_HEATFLUX','MARKER_ISOTHERMAL')
            for record in case.get(setting,scope).value or ()):
        return name+INACTIVE
    return name


def guidance(case,scope,key):
    if case.get('KIND_SCALAR_MODEL',scope).value!='FLAMELET':
        return ''
    mode=case.get('FLAME_ENTHALPY_BC',scope).value
    if key=='MARKER_INLET_SPECIES':
        if mode=='FLOW_MARKERS':
            return ('FLOW_MARKERS uses the inlet temperature from MARKER_INLET. '
                    'The second scalar is the starting guess for the enthalpy lookup.')
        if mode=='SPECIES_MARKERS':
            return ('SPECIES_MARKERS uses the second scalar as inlet enthalpy. '
                    'Check that it agrees with the inlet temperature.')
    if key=='MARKER_WALL_SPECIES' and mode=='FLOW_MARKERS':
        return ('FLOW_MARKERS uses wall temperature or heat flux on isothermal and heat-flux '
                'walls. The solver bypasses the scalar conditions here for those walls. '
                'Review FLAME_ENTHALPY_BC before using species boundary values.')
    return ''
