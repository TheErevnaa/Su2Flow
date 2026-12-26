"""Static checks only. Nothing in an SU2 expression is executed."""
import ast
import math
import re

KEYS = ('CUSTOM_OUTPUTS','CUSTOM_OBJFUNC','OPT_OBJECTIVE','OPT_CONSTRAINT','DEFINITION_DV')
NUMBER = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?'
NAME = r'[A-Za-z_]\w*'
CONSTRAINT = rf'\(\s*{NAME}\s*(?:=|<|>)\s*{NUMBER}\s*\)'
SCALE = rf'(?:\s*\*\s*{NUMBER})?'
# SU2 v8.6.0 externals/mel/definitions.hpp. Wrapper formulas use thermal_driver.
FUNCTIONS = dict.fromkeys('sqrt cbrt log exp fabs sin cos tan acos asin atan'.split(),1)
FUNCTIONS.update(pow=2,hypot=2,fmin=2,fmax=2,atan2=2)
TYPES = ('AreaAvg','AreaInt','MassFlowAvg','MassFlowInt','Probe','Function','Macro')
LIMIT = 255


class MelError(ValueError):
    """Known native parser mismatch, including silently changed numeric values."""


def function_help():
    return '\n'.join(f"{n} argument{'s' if n>1 else ''} · "+
                      ', '.join(k for k,v in FUNCTIONS.items() if v==n) for n in (1,2))


def uses_custom_objective(case,scope,*,optimizer=False):
    """COutput evaluates only the first solver objective. The driver can replace it."""
    names=case.get('OBJECTIVE_FUNCTION',scope).value
    if names and names[0]=='CUSTOM_OBJFUNC':
        return True
    if optimizer:
        for key in ('OPT_OBJECTIVE','OPT_CONSTRAINT'):
            for item in case.get(key,scope).value or ():
                if getattr(item,'name',None) in ('CUSTOM_OBJFUNC','MULTIPOINT_CUSTOM_OBJFUNC'):
                    return True
    return False


def custom_objective_field(case,scope):
    if uses_custom_objective(case,scope,optimizer=True):
        return True
    # A zone with its own expression cannot consume a master expression.
    return scope=='master' and any(
        'CUSTOM_OBJFUNC' not in case.keys(zone) and uses_custom_objective(case,zone,optimizer=True)
        for zone in case.zone_scopes())


def _expand(text,macros):
    """Mirror ordered textual substitution without unbounded recursive growth."""
    chunks=[]
    grouped=[]
    pos=0
    size=0
    for match in re.finditer(r'\$(' + NAME + ')',text):
        name=match.group(1)
        if name not in macros:
            raise MelError('Undefined macro $'+name)
        if not isinstance(macros,dict):
            expr='macro_'+name
        else:
            first=next(k for k in macros if name.startswith(k))
            if first!=name:
                raise MelError(f'The solver replaces ${first} inside ${name}. Rename one macro or define the longer name first.')
            expr=macros[name]
        prefix=text[pos:match.start()]
        size+=len(prefix)+len(expr)
        if size>8192:
            raise MelError('Expanded formula exceeds the 8192-character review limit. Split it into outputs.')
        chunks.extend((prefix,expr))
        grouped.extend((prefix,'(',expr,')'))
        pos=match.end()
    return ''.join(chunks)+text[pos:],''.join(grouped)+text[pos:]


def formula(text, macros=(), *, wrapper=False, define=None):
    if wrapper:
        from .thermal_driver import expression
        expression(text)
        return []
    if not text.strip() or len(text)>8192:
        raise ValueError('Expected a formula of up to 8192 characters')
    text,grouped=_expand(text,macros)
    text=text.strip()
    if len(text)>8192:
        raise MelError('Expanded formula exceeds the 8192-character review limit. Split it into outputs.')
    compact=text.replace(' ','')
    if '--' in compact or '++' in compact:
        raise MelError('The solver removes adjacent identical signs. Use parentheses such as 2-(-1) or 2+(+1).')
    if '**' in text:
        raise MelError('Use pow(base, exponent) for powers.')
    if '#' in text or '\\' in text:
        raise MelError('Remove Python comments and escapes from the expression.')
    try:
        node = ast.parse(text,mode='eval').body
    except (SyntaxError,RecursionError) as e:
        raise ValueError('Invalid formula or unmatched delimiter') from e
    warnings = []
    # A subscript is a single variable symbol. A sign on a literal is part
    # of the number. Function names and subscript indices are not extra nodes.
    count=0
    for part in ast.walk(node):
        if isinstance(part,ast.Call):
            if not isinstance(part.func,ast.Name) or part.keywords or part.func.id.startswith('_'):
                raise ValueError('Only named mathematical functions are permitted')
            name = part.func.id
            if name not in FUNCTIONS:
                hint={'abs':' Use fabs(x).','log10':' Use log(x)/log(10).'}.get(name,'')
                raise MelError(f'The solver does not support {name}().'+hint)
            elif len(part.args)!=FUNCTIONS[name]:
                raise MelError(f'{name} requires {FUNCTIONS[name]} argument(s)')
        elif isinstance(part,ast.Constant):
            if type(part.value) not in (int,float) or not math.isfinite(part.value):
                raise ValueError('Expected a finite number')
            if not re.fullmatch(NUMBER,ast.get_source_segment(text,part)):
                raise MelError('Use decimal numbers or scientific notation without separators or base prefixes.')
            count+=1
        elif isinstance(part,ast.Name):
            count+=1
            if part.id.startswith('__'):
                raise ValueError(f'Invalid name {part.id}')
        elif isinstance(part,ast.Subscript):
            if (not isinstance(part.value,ast.Name) or
                not isinstance(part.slice,ast.Constant) or type(part.slice.value)!=int or part.slice.value<0):
                raise ValueError('Field components require a nonnegative integer index')
            count-=1
        elif isinstance(part,ast.BinOp):
            count+=1
        elif isinstance(part,ast.UnaryOp) and isinstance(part.op,ast.USub) and not isinstance(part.operand,ast.Constant):
            count+=1
        elif not isinstance(part,(ast.BinOp,ast.UnaryOp,ast.Add,ast.Sub,ast.Mult,ast.Div,ast.UAdd,
                                  ast.USub,ast.Load,ast.Pow)):
            raise ValueError(f'Unsupported formula construct {type(part).__name__}')
    if count>LIMIT:
        raise MelError(f'The solver supports up to {LIMIT} expression nodes. Split this formula into outputs.')
    if grouped.strip()!=text:
        try:
            intended=ast.parse(grouped.strip(),mode='eval').body
            if ast.dump(node)!=ast.dump(intended):
                warnings.append('The solver inserts macro text literally and changes the grouping here. '
                                'Use parentheses around the reference, for example 2*($name).')
        except (SyntaxError,RecursionError) as exc:
            raise MelError('Check grouping around the macro reference.') from exc
    if define is not None:
        macros[define]=text
    return warnings


def audit(key, value, markers=None, dimension=None, *, blocking=None):
    result = dict(key=key,errors=[],warnings=[],outputs=[])
    errors,warnings = result['errors'],result['warnings']
    if key not in KEYS:
        raise KeyError(key)
    if not isinstance(value,str):
        errors.append('Expected a string in solver syntax')
        return result
    text = value.strip()
    if text.startswith(("'",'"')):
        if len(text)<2 or text[-1]!=text[0]:
            errors.append("Unclosed expression quote")
            return result
        text = text[1:-1].strip()
    if not text or text=='NONE':
        if key not in ('CUSTOM_OUTPUTS','OPT_CONSTRAINT'):
            errors.append('Expected an expression')
        return result
    if key=='CUSTOM_OBJFUNC':
        try:
            warnings.extend(formula(text))
        except (ValueError,OverflowError) as e:
            errors.append(str(e))
            if blocking is not None and isinstance(e,MelError):
                blocking.append(str(e))
        return result
    probes=set(re.findall(rf'(?:^|;)\s*({NAME})\s*:\s*Probe\s*\{{',text)) if key=='CUSTOM_OUTPUTS' else set()
    macros={}
    names=set()
    for i,part in enumerate(text.removesuffix(';').split(';'),1):
        part=part.strip()
        try:
            if key=='CUSTOM_OUTPUTS':
                m=re.fullmatch(rf'({NAME})\s*:\s*({NAME})\s*\{{([^{{}}]+)\}}\s*(?:\[([^\]]*)\])?',part)
                if not m:
                    raise ValueError('Expected name : Type{formula}[targets]')
                name,kind,expr,targets=m.groups()
                if name in names:
                    raise ValueError(f'Duplicate output name {name}')
                if kind not in TYPES:
                    warnings.append(f'{kind} requires build verification')
                if kind in ('Function','Macro') and targets is not None:
                    raise ValueError(f'{kind} does not take targets')
                if kind in TYPES[:5]:
                    values=[s.strip() for s in (targets or '').split(',')]
                    if not all(values):
                        raise ValueError(f'{kind} requires nonempty targets')
                    if kind=='Probe':
                        if len(values) not in ((dimension,) if dimension else (2,3)) or not all(
                                re.fullmatch(NUMBER,x) and math.isfinite(float(x)) for x in values):
                            raise ValueError('Probe needs one finite coordinate per spatial dimension')
                    elif markers is not None:
                        missing=sorted(set(values)-set(markers))
                        if missing:
                            errors.append('Boundaries absent from mesh: '+', '.join(missing))
                warnings.extend(formula(expr,macros,define=name if kind=='Macro' else None))
                if kind=='Function' and probes.intersection(re.findall(NAME,expr)):
                    warnings.append(f'{name} uses probe values. A transient case used the previous inner iteration. For synchronized data, combine direct probe columns after export.')
                names.add(name)
                if kind!='Macro':
                    result['outputs'].append(name)
            elif key=='DEFINITION_DV':
                if not re.fullmatch(rf'\(\s*\d+\s*,\s*{NUMBER}\s*\|[^|()]+\|[^|()]*\)',part):
                    raise ValueError('Expected ( numeric_kind, scale | boundaries | parameters )')
            else:
                base = CONSTRAINT if key=='OPT_CONSTRAINT' else f'(?:{NAME}|{CONSTRAINT})'
                if not re.fullmatch(base+SCALE,part):
                    raise ValueError('Expected a scaled objective or ( FIELD < target ) * scale')
        except (ValueError,OverflowError) as exc:
            errors.append(f'Item {i}: {exc}')
            if blocking is not None and isinstance(exc,MelError):
                blocking.append(errors[-1])
    return result


