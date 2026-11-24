---
name: juno-sidebar-groups
description: Pin a collapsible control group above the places list in Juno's NavigationSidebar, keep it reachable in the phone drawer, and avoid the clear() and offscreen-capture traps. Use when adding a sidebar group such as semantic views, or when a sidebar section does not update or is missing from a narrow capture.
---

# Pinned groups in Juno's sidebar

**Trigger:** add a group that belongs to the sidebar rather than to a place, such as the B3 Views group, or debug a sidebar group that does not refresh or cannot be seen in a screenshot.

## Build it once, replace its contents in place

`NavigationSidebar.append_header(widget)` pins content above the scrolling places list. `NavigationSidebar.clear()` empties only `sidebar.list`; it does not touch the header. Create one `Gtk.Box` host, pass it to `append_header()` during shell construction, and rebuild only its children on render:

```python
self.views_host = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
self.sidebar.append_header(self.views_host)
```

```python
while child := host.get_first_child():
    host.remove(child)
```

Removing the header widget and calling `append_header()` again piles up pinned copies. Hide the host (`set_visible(False)`) when the group does not apply to the active place instead of detaching it.

`PanelRow(label, icon=..., count=n, current=..., on_activate=...)` supplies a kit-styled row with a count and an active chip. Build the body from `column(2)` and pass it to `collapsible_section()`. Keep the open flag on the window or page instance, not in the model.

`collapsible_section()` adds `juno-collapsed` with a `margin-bottom: -10px` aimed at a card's lower inset. A sidebar header has no card inset, so add a scoped override:

```css
.juno-sidebar-views.juno-collapsed { margin-bottom: 0; }
```

## Narrow tier

`SidebarToggle(drawer_below=901)` reparents the whole sidebar into a modal card. A pinned header stays with it, so the group is reachable at the phone tier. `SidebarToggle._open_drawer()` wires `row-activated` only for `Gtk.ListBox` rows; a `PanelRow` button does not close the drawer on activation. The scrim and toggle still close it.

Offscreen `Gtk.WidgetPaintable` captures of the window exclude the modal drawer layer. A 360 px or 500 px PNG therefore shows the island without the sidebar group even while the drawer is open. Verify the group at those widths with `juno-widget-logic-check`: assert the host is visible, the rows and counts are present, activation narrows the query, and the group is in `descendants(window.sidebar)` after `sidebar_toggle.toggle()`. Use a width above 901 px for a PNG that actually shows the group.

## Runtime 44 check

`append_header`, `SidebarFoot` filter counts, `PanelRow(count=...)`, `CountBadge` and `NavigationSidebar` are present in runtime 44. Confirm with the installed kit source under `/usr/lib/python3.14/site-packages/luma_appkit` before relying on a new part. Do not construct widgets in a headless runtime python; see `luma-runtime-api-check`.
