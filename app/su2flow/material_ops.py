"""Structured operations for fluid constants, mixtures, compatibility, wrapper formulas and objectives."""

from . import solution_ops

READ_ONLY = ('materials.fluid.list', 'materials.fluid.preview', 'materials.fluid.review', 'materials.mixture.preview',
             'materials.mixture.review', 'materials.compatibility', 'wrapper.formulas', 'wrapper.preview',
             'expressions.objective', *solution_ops.READ_ONLY)


def operations(session):
    from . import fluid_models, material_compatibility, mixture_properties, objective_context, wrapper

    def fluid_apply(material, phase, pressure, model, minimum, maximum, tolerance, scope='master', confirm=False):
        return fluid_models.apply(session, material, phase, pressure, model, minimum, maximum, tolerance, scope, confirm)

    def fluid_review(scope='master'):
        reviews, note = fluid_models.saved(session.case, scope)
        return dict(reviews=reviews, note=note, model=fluid_models.model_for(session.case, scope))

    def mixture_preview(species, minimum, maximum, turbulent_prandtl=None, lewis=None, scope='master'):
        return mixture_properties.preview(session, species, minimum, maximum, turbulent_prandtl, lewis, scope)

    def mixture_apply(species, minimum, maximum, tolerance, turbulent_prandtl=None, lewis=None, scope='master', confirm=False):
        return mixture_properties.apply(session, species, minimum, maximum, tolerance, turbulent_prandtl, lewis, scope, confirm)

    def mixture_review(scope='master'):
        review, note = mixture_properties.saved(session.case, scope)
        return dict(review=review, note=note)

    def wrapper_formulas():
        return wrapper.describe(session.case)

    def wrapper_preview(rows, x=0, y=0, z=0, t=0, dimension=2):
        return wrapper.preview(session.case, rows, x, y, z, t, dimension)

    def wrapper_apply(rows):
        session.edit('wrapper formulas', lambda case: wrapper.updated(case, rows))
        return wrapper.describe(session.case)

    def objective(scope='master'):
        return objective_context.describe(session.case, scope)

    return {
        'materials.fluid.list': fluid_models.catalogue, 'materials.fluid.preview': fluid_models.preview,
        'materials.fluid.apply': fluid_apply, 'materials.fluid.review': fluid_review,
        'materials.mixture.preview': mixture_preview, 'materials.mixture.apply': mixture_apply,
        'materials.mixture.review': mixture_review, 'materials.compatibility': material_compatibility.report,
        'wrapper.formulas': wrapper_formulas, 'wrapper.preview': wrapper_preview, 'wrapper.apply': wrapper_apply,
        'expressions.objective': objective, **solution_ops.operations(session),
    }


def commands(window):
    return operations(window.su2_document.session)
