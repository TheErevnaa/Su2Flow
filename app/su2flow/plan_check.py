"""plan.apply with check true: every step is tried on a copy of the case, and the case stays as it is.

A later step sees what the earlier steps set. A step that fails is left out of the copy, and the
steps after it are still tried, so the answer names every step that would fail.
"""
from copy import copy,deepcopy

from . import design_plan
from .argument_types import check_steps


def copy_case(case):
    return deepcopy(case,{id(case.table):case.table})


def private(session):
    """The session with its own case and history. What it does reaches nobody."""
    view=copy(session)
    view.case=copy_case(session.case)
    view.undo_stack,view.redo_stack,view.events=[],[],[]
    view.active={scope:set(keys) for scope,keys in session.active.items()}
    return view


def try_steps(case,steps):
    """(error or None) of every step, each tried on what the steps before it left."""
    from .model import add_variables,apply_step,clearer
    errors,i=[],0
    while i<len(steps):
        count=design_plan.run_length(steps,i) if isinstance(steps[i],dict) else 0
        if count>=design_plan.FEWEST:
            try:
                check_steps(steps[i:i+count],i+1)
                trial=copy_case(case)
                if add_variables(trial,steps[i:i+count]):      # as apply does a long run of them
                    case,i=trial,i+count
                    errors+=[None]*count
                    continue
            except Exception:
                pass                                            # one by one, to name the steps
        try:
            check_steps(steps[i:i+1],i+1)
            trial=copy_case(case)
            apply_step(trial,steps[i])
            case=trial
            errors.append(None)
        except Exception as exc:
            errors.append(str(clearer(exc)))
        i+=1
    return errors


def check_plan(session,steps):
    if not isinstance(steps,(list,tuple)):
        check_steps(steps)
    errors=try_steps(copy_case(session.case),steps)
    rows=[dict(step=i,do=step.get('do') if isinstance(step,dict) else None,ok=error is None,error=error)
          for i,(step,error) in enumerate(zip(steps,errors),1)]
    failed=[row['step'] for row in rows if not row['ok']]
    # Rules that look at the plan as a whole (lists that belong together, ranges) are met by a real
    # apply of the steps that passed, on a private copy.
    error=None
    try:
        private(session).apply_plan([step for step,found in zip(steps,errors) if found is None])
    except Exception as exc:
        if not failed:
            error=str(exc)
    return dict(check=True,ok=not failed and error is None,steps=rows,failed=failed,error=error)
