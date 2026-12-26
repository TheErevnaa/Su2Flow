"""Whether the chosen SU2 has MLPCpp, which reads fluid data from neural networks.

CDataDrivenFluid.cpp 53 and CFluidFlamelet.cpp 96 stop with a sentence that stands only in a program without MLPCpp."""
import asyncio

TEXT = ('This SU2 was built without MLPCpp, so it cannot read the neural networks of this case. '
        'Choose another SU2 program folder under Settings, Solver Environment.')
KNOWN = {}      # (distribution, program folder): True, False or None


def needed(case, scopes=None):
    return any(case.get('FLUID_MODEL', scope).value in ('DATADRIVEN_FLUID', 'FLUID_FLAMELET')
               and case.get('INTERPOLATION_METHOD', scope).value == 'MLP'
               for scope in scopes or case.zone_scopes() or ('master',))


def _key(env):
    return env['distribution'], env['bin_dir']


def learn(env, mlpcpp):
    KNOWN[_key(env)] = mlpcpp


def lacks_mlp():
    from .original_commands import _environment
    return KNOWN.get(_key(_environment())) is False


async def look():
    """Ask the chosen SU2 once. Without an answer nothing is known, and the start of the run tells why."""
    from .original_commands import _environment, _probe
    env = _environment()
    if KNOWN.get(_key(env)) is None:
        try:
            await asyncio.to_thread(_probe, env)
        except (ValueError, OSError):
            pass


async def require():
    KNOWN.clear()               # another SU2 can lie in the same folder now
    await look()
    if lacks_mlp():
        raise ValueError(TEXT)
