"""MPI and thread choices for a local run. The staged runner checks them against the build."""
LAUNCHERS=('mpirun','mpiexec')


# The API contract of run.start, workflow.generate and run.existing_case.
CONTRACT=dict(type='object',nullable=True,schema=dict(additionalProperties=False,properties=dict(
    launcher=dict(type='string',enum=list(LAUNCHERS)),threads=dict(type='integer',minimum=1),
    oversubscribe=dict(type='boolean'))),description=(
    'MPI launcher, OpenMP threads per rank and oversubscribe, as in Run locally. launcher and oversubscribe need '
    'more than one rank. oversubscribe needs Open MPI, several threads need an SU2 build with OpenMP.'))


def validate(options,ranks):
    """Return the manifest record, or {} for the default launch."""
    if options is None:
        return {}
    if not isinstance(options,dict) or set(options)-{'launcher','threads','oversubscribe'}:
        raise ValueError('Launch options are launcher, threads and oversubscribe.')
    launcher=options.get('launcher')
    threads=options.get('threads')
    oversubscribe=options.get('oversubscribe',False)
    if launcher not in (None,*LAUNCHERS):
        raise ValueError('Choose mpirun or mpiexec as the MPI launcher.')
    if threads is not None and (type(threads) is not int or threads<1):
        raise ValueError('Threads per rank must be a positive integer.')
    if type(oversubscribe) is not bool:
        raise ValueError('Oversubscribe must be true or false.')
    if ranks==1 and (launcher or oversubscribe):
        raise ValueError('MPI launcher options need more than one rank.')
    return {k:v for k,v in (('launcher',launcher),('threads',threads),('oversubscribe',oversubscribe)) if v}
