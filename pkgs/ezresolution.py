"""Screen resolution picker: a GTK3 window over xrandr.

"ezresolution WIDTHxHEIGHT" sets that mode directly; with no argument, a
window lists the modes the connected display reports. The Ezmenu's
"Resolution" button.
"""

import re
import subprocess
import sys


def query():
    """The first connected output, and its modes as (mode, is_current)."""
    out = subprocess.run(["xrandr", "--query"], capture_output=True,
                         text=True).stdout
    output, modes, seen = None, [], set()
    for line in out.splitlines():
        if not line.startswith(" "):
            if output is not None:
                break
            if " connected" in line:
                output = line.split()[0]
            continue
        if output is None:
            continue
        m = re.match(r"\s+(\d+x\d+)\S*\s", line)
        if m and m[1] not in seen:
            seen.add(m[1])
            modes.append((m[1], "*" in line))
    return output, modes


def set_mode(output, mode):
    return subprocess.run(["xrandr", "--output", output,
                           "--mode", mode]).returncode


def main():
    if len(sys.argv) > 2:
        print("Usage: ezresolution [WIDTHxHEIGHT]", file=sys.stderr)
        sys.exit(1)
    output, modes = query()
    if len(sys.argv) == 2:
        if output is None:
            print("No connected display output found.", file=sys.stderr)
            sys.exit(1)
        sys.exit(set_mode(output, sys.argv[1]))

    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    if output is None:
        dlg = Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR,
                                buttons=Gtk.ButtonsType.OK,
                                text="No connected display output found.")
        dlg.run()
        return

    win = Gtk.Window(title="Resolution")
    win.set_default_size(360, 460)
    win.set_position(Gtk.WindowPosition.CENTER)
    win.set_border_width(12)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    win.add(box)
    box.pack_start(Gtk.Label(label=f"Modes reported by {output}:", xalign=0),
                   False, False, 0)

    store = Gtk.ListStore(str, str)
    for mode, current in modes:
        store.append([mode, "current" if current else ""])
    view = Gtk.TreeView(model=store, headers_visible=False)
    view.append_column(Gtk.TreeViewColumn("Mode", Gtk.CellRendererText(),
                                          text=0))
    view.append_column(Gtk.TreeViewColumn("", Gtk.CellRendererText(),
                                          text=1))
    scroll = Gtk.ScrolledWindow(vexpand=True)
    scroll.add(view)
    box.pack_start(scroll, True, True, 0)

    def apply(*_):
        model, it = view.get_selection().get_selected()
        if it is None:
            return
        set_mode(output, model[it][0])
        _, now = query()
        for row in store:
            row[1] = "current" if (row[0], True) in now else ""

    view.connect("row-activated", apply)
    buttons = Gtk.Box(spacing=8)
    close = Gtk.Button(label="Close")
    close.connect("clicked", lambda _: win.destroy())
    apply_btn = Gtk.Button(label="Apply")
    apply_btn.connect("clicked", apply)
    ok = Gtk.Button(label="OK")
    ok.connect("clicked", lambda _: (apply(), win.destroy()))
    # Close, Apply, OK from left to right; pack_end fills from the right.
    buttons.pack_end(ok, False, False, 0)
    buttons.pack_end(apply_btn, False, False, 0)
    buttons.pack_end(close, False, False, 0)
    box.pack_start(buttons, False, False, 0)

    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
