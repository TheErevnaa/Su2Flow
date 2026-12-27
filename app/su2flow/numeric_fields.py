"""Component-level edits to numeric arrays in the active 8.6.0 generator."""
from dataclasses import dataclass
import math
import re
from core.su2model.codecs import decode,encode,codec_for
from core.su2model.navigation import evaluate_condition
from .value_names import name,unit_text


def components(raw):
    text=(raw or '').strip()
    if text.startswith('(') and text.endswith(')'):
        text=text[1:-1].strip()
    if text.upper()=='NONE' or not text:
        return ()
    return tuple(s.strip() for s in text.split(',')) if ',' in text else tuple(text.split())


def moving(session,key,scope):
    """The moving boundaries when ``key`` holds one group of values for each of them, else ()."""
    repeat=session.nav.item(key).repeat
    if not (isinstance(repeat,dict) and repeat.get('per')=='MARKER_MOVING'):
        return ()
    marks=session.case.get('MARKER_MOVING',scope).value or ()
    return tuple(str(m) for m in marks if str(m).upper()!='NONE')


def caption(session,key,scope,index,boxes=None):
    from .ffd_planes import FIELDS
    if key in FIELDS:
        from .ffd_planes import limit
        return f'{key[-1]} plane {index+1} (0 to {limit(session.case,key,scope)})'
    item=session.nav.item(key)
    parts=item.parts or ()
    spec=session.schema.get(key)
    part=parts[index%len(parts)] if parts and (item.repeat or index<len(parts)) else None
    label=part.label if part else name(session.case,key,scope,index,boxes)
    if part and item.repeat:
        marks=moving(session,key,scope)
        row=index//len(parts)
        label=f'{marks[row] if row<len(marks) else row+1} · {label}'
    if key in ('SPECIES_INIT','SPECIES_CLIPPING_MIN','SPECIES_CLIPPING_MAX') and (
            session.case.get('KIND_SCALAR_MODEL',scope).value=='FLAMELET'):
        from .flame_labels import scalar
        role={'SPECIES_INIT':'initial value','SPECIES_CLIPPING_MIN':'lower bound',
              'SPECIES_CLIPPING_MAX':'upper bound'}[key]
        label=scalar(session.case,scope,index)+' · '+role+(' (J/kg)' if index==1 else '')      # I_ENTH, CSpeciesFlameletSolver.cpp 217
    unit=part.unit if part else spec.unit
    if key=='SPARK_REACTION_RATES' and session.case.get('KIND_SCALAR_MODEL',scope).value=='FLAMELET':
        from .flame_labels import scalar
        label=scalar(session.case,scope,index)+' · spark source'
        if index==1:                                        # added to the enthalpy source, CSpeciesFlameletSolver.cpp 138
            unit={'si':'J/(m^3*s)'}
    if part and part.unit_when:
        for rule in part.unit_when:
            if evaluate_condition(rule['when'],session.case,scope,session.nav.definitions):
                unit=rule['unit']
                break
    if isinstance(unit,dict):
        units='us' if session.case.get('SYSTEM_MEASUREMENTS',scope).value=='US' else 'si'
        if unit.get(units):
            label+=f' ({unit_text(unit[units])})'
    from .value_ranges import limit_text
    limit=limit_text(session.case,key,scope,index)
    if limit:
        label+=f' {limit}' if limit[0] in '≥≤<>' else f' ({limit})'
    return label


# Rows with a fixed number of boxes although the list itself has no fixed size.
FIXED=('CFL_ADAPT_PARAM','MESH_BOX_SIZE')


@dataclass(frozen=True)
class NumericDraft:
    entries: tuple

    @property
    def blank(self):
        return not any(text.strip() for text in self.entries)

    def filled(self,session,key,scope):
        """The entries with the grey number of each empty box. An example is no value, so its box stays empty."""
        if self.blank:
            return self.entries
        from .generator_overlay import grey
        return tuple(text if text.strip() else grey(session.case,scope,key,i,'') for i,text in enumerate(self.entries))

    def serialize(self,session,key,scope):
        spec=session.case.table.get(key)
        item=session.nav.item(key)
        parts=item.parts or ()
        values=list(self.entries)
        if spec.allow_fewer or (not spec.arity and parts and not item.repeat):
            while values and not values[-1].strip():
                values.pop()
        if values:
            values=list(NumericDraft(tuple(values)).filled(session,key,scope))
        if self.entries and not values:
            clears=not spec.arity and spec.value_type in ('int_list','double_list') and key not in FIXED
            from .heat_guidance import single
            clears=clears and not (parts and not item.repeat) and not single(session.case,scope,key)     # no button there
            raise ValueError(f'{key} needs a number. '+('Use Remove last for an empty list.' if clears else
                             'Enter the values, or revert the edit to keep the old ones.'))
        if key=='CFL_ADAPT_PARAM' and not 1<=len(values)<=6:
            # SU2 fills missing values from its defaults (CConfig.cpp 5138-5147).
            raise ValueError('CFL_ADAPT_PARAM needs one to six values.')
        if isinstance(item.repeat,dict) and parts and len(values)%len(parts):
            raise ValueError(f'{key} needs complete groups of {len(parts)} values.')
        for i,entry in enumerate(values):
            text=entry.strip()
            part=parts[i%len(parts)] if parts and (item.repeat or i<len(parts)) else None
            label=caption(session,key,scope,i)
            if not text:
                raise ValueError(f'{key} / {label} needs a value.')
            if not re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?',text) or not math.isfinite(float(text)):
                raise ValueError(f'{key} / {label} needs '+('a whole number.' if spec.value_type in ('int_array','int_list')
                                 else 'one finite number. Use a decimal point.'))
            value=float(text)
            if spec.value_type in ('int_array','int_list') and not re.fullmatch(r'[+-]?[0-9]+(?:\.0+)?',text):
                raise ValueError(f'{key} / {label} needs a whole number.')
            if key=='MESH_BOX_SIZE' and value<1:
                raise ValueError(f'{key} / {label} must be a positive node count.')
            if spec.value_type in ('int_array','int_list'):
                values[i]=text.split('.')[0]
            if part:
                if part.integer and not value.is_integer():
                    raise ValueError(f'{key} / {label} needs a whole number.')
        if not values:
            return encode(spec,())
        typed=decode(spec,', '.join(t.strip() for t in values))
        for issue in codec_for(spec).check(typed,spec):
            if issue.severity=='error':
                raise ValueError(issue.message)
        return encode(spec,typed)

