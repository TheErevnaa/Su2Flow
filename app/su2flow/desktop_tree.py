"""Results object tree commands scoped to the currently visible SU2 workspace."""
from inspect import Parameter, Signature

from su2flow_ui.commands import execute
from su2flow_ui.commands.shell import host
from su2flow_ui.commands.workspace import tree_ops, window_ops
from .desktop_surfaces import message_of

ROUTES = frozenset("""
workspace.page.state workspace.refresh workspace.object.open
workspace.tree.filter.set workspace.tree.eye.click workspace.tree.new
workspace.surface.duplicate workspace.action_bar.state workspace.section.set
""".split())


def _page(window):
    import su2_results
    provider = host.attached('workspace')
    if provider and provider.alive() and su2_results.active(window):
        page = provider._page
        if window.isAncestorOf(page) and page.isVisibleTo(window):
            return page
        raise ValueError('The Results panel is closed or folded. Open it first, for example with the Results '
                         'layout (shell.layout.preset.set, preset results).')
    raise ValueError('Load a mesh and open the Results workspace in this window.')


def _rows(page):
    from su2flow_ui.view.results.workspace.results_tree import rowKey
    tree = page._tree
    rows = []

    def visit(item, parent, hidden):
        hidden = hidden or item.isHidden()
        ref = rowKey(tree, item)
        if ref:
            category, key = ref
            rows.append(dict(category=category, key=key, parent=parent, label=item.text(0),
                             eye=tree.eyeState(item), selected=item.isSelected(), hidden=hidden,
                             expanded=item.isExpanded()))
            parent = key
        for i in range(item.childCount()):
            visit(item.child(i), parent, hidden)

    for i in range(tree.topLevelItemCount()):
        visit(tree.topLevelItem(i), None, False)
    return dict(tree_visible=tree.isVisibleTo(page), rows=rows)


def _select(page, category, key):
    from su2flow_ui.view.results.workspace.results_tree import rowItem
    if category not in ('graphics', 'surfaces') or not isinstance(key, str) or not key:
        raise ValueError('Select a graphic or surface by its object key.')
    tree = page._tree
    item = rowItem(tree, category, key)
    from su2flow_ui.view.results.workspace.results_workspace_page import _windowRefKey
    if item is None or not any(_windowRefKey(ref) == (category, key) for ref in tree.refs()):
        raise ValueError('Unknown object key.')
    tree.setCurrentItem(item)
    return dict(category=category, key=key)


def _route(window, command):
    def invoke(**params):
        _page(window)
        if command.id == 'workspace.object.open' and params.get('category') != 'graphics':
            raise ValueError('Open a local graphic in this workspace.')
        if command.id == 'workspace.tree.new' and (params.get('category'), params.get('key')) != ('graphics', 'mesh'):
            raise ValueError('Specify graphics and mesh for a new mesh display.')
        reply = execute(command.id, params)
        if not reply['ok']:
            raise ValueError(message_of(reply['error']))
        return reply['result']

    invoke._su2_provider_id = command.id
    invoke.__signature__ = Signature([Parameter(p.name, Parameter.KEYWORD_ONLY,
        default=Parameter.empty if p.required else p.default) for p in command.params])
    return invoke


def commands(window):
    operations = [*window_ops.operations(), *window_ops.operations_2b2(), *tree_ops.operations()]
    routes = {op.id: _route(window, op) for op in operations if op.id in ROUTES}
    routes['workspace.tree.list'] = lambda: _rows(_page(window))
    routes['workspace.tree.select'] = lambda category, key: _select(_page(window), category, key)
    return routes
