"""Retain the current split tabs when QtAds reopens a floating Output host."""


def install():
    from su2flow_ui.view.shell.output_host import OutputHostImpl

    pin = OutputHostImpl._pinFloating
    if getattr(pin, "_su2_split", False):
        return
    set_panes = OutputHostImpl.setPanes

    def pin_floating(host, con):
        floating = (host.lastBuilt() or {}).get("floating")
        if (host.arrangement() != "split" or floating is None
                or getattr(floating, "_pinnedInside", False)):
            return pin(host, con)
        # The original pinning step reparents the window and reopens all its
        # visible docks. QtAds activates the last reopened tab of each area.
        selected = []
        for dock in floating.dockWidgets():
            area = dock.dockAreaWidget()
            if area is not None and not dock.isClosed() and area.currentDockWidget() is dock:
                selected.append(dock)
        result = pin(host, con)
        for dock in selected:
            area = dock.dockAreaWidget()
            if area is not None and not dock.isClosed() and area.currentDockWidget() is not dock:
                dock.setAsCurrentTab()
        return result

    def set_split(host, paneA, paneB):
        result = set_panes(host, paneA, paneB)
        # The pane picker recreates the container after the layout event.
        # Keep the last computed viewport rectangle until the next event.
        regions = getattr(host, "_floatRegions", None)
        if (host.arrangement() == "split" and host.placement() == "float"
                and not host.isMinimised() and regions is not None
                and not regions.con.isEmpty() and not getattr(host, "_pinned", None)):
            host._pinFloating(regions.con)
        return result

    pin_floating._su2_split = True
    OutputHostImpl._pinFloating = pin_floating
    OutputHostImpl.setPanes = set_split

    from su2flow_ui.view.shell.output_panes import PaneHeaders
    picker = PaneHeaders._picker

    def split_picker(headers, pane, area):
        # The original strip follows Console, including into the second area.
        # Route its picker by physical dock area instead of strip identity.
        host = headers._host()
        if host is not None and host.arrangement() == "split":
            layout = host.lastBuilt() or {}
            for side in ("A", "B"):
                if area is layout.get("area" + side):
                    pane = side
                    break
        return picker(headers, pane, area)

    PaneHeaders._picker = split_picker
