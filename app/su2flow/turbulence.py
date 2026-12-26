"""Finite-volume turbulence inputs for SU2 v8.6.0."""
import math

NU='FREESTREAM_NU_FACTOR'
INTENSITY='FREESTREAM_TURBULENCEINTENSITY'
RATIO='FREESTREAM_TURB2LAMVISCRATIO'
INPUTS={'SA':{NU:('Freestream viscosity factor',3.)},
        'SST':{INTENSITY:('Turbulence intensity (fraction)',.05),
               RATIO:('Turbulent / laminar viscosity ratio',10.)}}


def check_options(model,values):
    flags=set(values)-{'NONE'}
    if model=='SA':
        if {'NEGATIVE','EDWARDS'}<=flags:
            raise ValueError('Choose only one SA version, Negative or Edwards.')
        if 'EXPERIMENTAL' in flags:
            return
        extra=flags & {'WITHFT2','QCR2000','COMPRESSIBILITY','ROTATION'}
        if 'NEGATIVE' in flags:
            if 'WITHFT2' not in flags or 'BCM' in flags:
                raise ValueError('Standard negative SA requires WITHFT2 and excludes BCM.')
        elif 'EDWARDS' in flags and (extra or 'BCM' in flags):
            raise ValueError('Standard Edwards SA excludes other corrections.')
        elif 'BCM' in flags and extra:
            raise ValueError('Standard SA with BCM excludes other corrections.')
    elif model=='SST':
        if {'V1994m','V2003m'}<=flags:
            raise ValueError('Select only one SST version.')
        if len(flags & {'VORTICITY','KATO-LAUNDER','UQ'})>1:
            raise ValueError('Select only one SST production modifier.')
        if {'COMPRESSIBILITY-WILCOX','COMPRESSIBILITY-SARKAR'}<=flags:       # option_structure.hpp 1220
            raise ValueError('Select only one SST compressibility correction, Wilcox or Sarkar.')


def number(label,text):
    try:
        if isinstance(text,str) and ('_' in text or not text.isascii()):
            raise ValueError
        v=float(text)
    except (ValueError,TypeError,OverflowError):
        raise ValueError(label+' requires one number.') from None
    if not math.isfinite(v) or v<=0:
        raise ValueError(label+' must be positive and finite.')
    return v


def correlations(options):
    return set(options or ())-{'NONE','DEFAULT','LM2015'}


def audit(case,scope='master'):
    model=case.get('KIND_TURB_MODEL',scope).value
    errors,notes=[],[]
    lm=case.get('KIND_TRANS_MODEL',scope).value=='LM'
    if lm:
        if model=='NONE':
            errors.append('KIND_TRANS_MODEL requires a turbulence model. Choose SA or SST, or turn transition off.')
        flags=case.get('LM_OPTIONS',scope).value or ()
        if len(correlations(flags))>1:
            errors.append('LM_OPTIONS permits only one transition correlation.')
        if 'LM2015' in flags:
            notes.append('LM2015 requires a three-dimensional mesh.')
        if model=='SA':
            try:
                number('Transition intensity',case.get(INTENSITY,scope).value)
            except ValueError as exc:
                errors.append(str(exc))
    if model not in INPUTS or case.get('SOLVER',scope).value not in ('RANS','INC_RANS'):
        return errors,notes
    key=model+'_OPTIONS'
    options=case.get(key,scope).value or ()
    try:
        check_options(model,options)
    except ValueError as exc:
        errors.append(key+' / '+str(exc))
    if 'EXPERIMENTAL' in options:
        notes.append('SA_OPTIONS includes EXPERIMENTAL. The solver skips standard correction compatibility checks.')
    lost=set(options or ())&{'VORTICITY','KATO-LAUNDER','UQ'}
    if model=='SST' and lost and set(options)&{'COMPRESSIBILITY-WILCOX','COMPRESSIBILITY-SARKAR'}:
        notes.append(f'{key} / The compressibility correction replaces the production term of {min(lost)}. The solver uses the plain strain '
                     'rate. Choose one of them. (option_structure.hpp 1222-1225)')
    for field,(label,_) in INPUTS[model].items():
        try:
            number(label,case.get(field,scope).value)
        except ValueError as exc:
            notes.append(field+' / '+str(exc))
    return errors,notes

