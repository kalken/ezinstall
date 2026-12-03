"""Keyboard layout picker: a GTK3 window over setxkbmap.

Every layout in xkeyboard-config's list (type in the box to search), and a
variant for the one picked. The Ezmenu's "Keyboard layout" button. XKB_RULES
(the rules list, base.lst) is set by packages.nix.
"""

import os
import subprocess

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402


def read_rules(path):
    """Layouts as {code: description}, variants as {layout: [(code, desc)]}."""
    layouts, variants, section = {}, {}, None
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("! "):
                section = line[2:].strip()
                continue
            parts = line.split(None, 1)
            if len(parts) < 2:
                continue
            code, desc = parts[0], parts[1].strip()
            if section == "layout":
                layouts[code] = desc
            elif section == "variant" and ": " in desc:
                # "code  layout: description"
                layout, desc = desc.split(": ", 1)
                variants.setdefault(layout, []).append((code, desc))
    return layouts, variants


def current_layout():
    try:
        out = subprocess.run(["setxkbmap", "-query"], capture_output=True,
                             text=True).stdout
    except OSError:
        return "", ""
    info = dict(line.split(":", 1) for line in out.splitlines()
                if ":" in line)
    return info.get("layout", "").strip(), info.get("variant", "").strip()


class KeyboardWindow(Gtk.Window):
    def __init__(self, layouts, variants):
        super().__init__(title="Keyboard layout")
        self.variants = variants
        self.set_default_size(480, 520)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_border_width(12)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.add(box)
        self.status = Gtk.Label(xalign=0)
        box.pack_start(self.status, False, False, 0)

        self.search = Gtk.SearchEntry(placeholder_text="Search layouts")
        self.search.connect("search-changed", lambda _: self.filter.refilter())
        box.pack_start(self.search, False, False, 0)

        # description, code
        store = Gtk.ListStore(str, str)
        for code, desc in sorted(layouts.items(), key=lambda kv: kv[1]):
            store.append([desc, code])
        self.filter = store.filter_new()
        self.filter.set_visible_func(self.matches)
        self.view = Gtk.TreeView(model=self.filter, headers_visible=False)
        self.view.append_column(
            Gtk.TreeViewColumn("Layout", Gtk.CellRendererText(), text=0))
        self.view.get_selection().connect("changed",
                                          lambda _: self.fill_variants())
        self.view.connect("row-activated", lambda *_: self.apply())
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.add(self.view)
        box.pack_start(scroll, True, True, 0)

        row = Gtk.Box(spacing=8)
        row.pack_start(Gtk.Label(label="Variant:"), False, False, 0)
        self.variant = Gtk.ComboBoxText(hexpand=True)
        row.pack_start(self.variant, True, True, 0)
        box.pack_start(row, False, False, 0)

        buttons = Gtk.Box(spacing=8)
        close = Gtk.Button(label="Close")
        close.connect("clicked", lambda _: self.destroy())
        apply = Gtk.Button(label="Apply")
        apply.connect("clicked", lambda _: self.apply())
        ok = Gtk.Button(label="OK")
        ok.connect("clicked", lambda _: (self.apply(), self.destroy()))
        # Close, Apply, OK from left to right; pack_end fills from the right.
        buttons.pack_end(ok, False, False, 0)
        buttons.pack_end(apply, False, False, 0)
        buttons.pack_end(close, False, False, 0)
        box.pack_start(buttons, False, False, 0)

        self.show_current()

    def matches(self, model, it, _data):
        text = self.search.get_text().strip().lower()
        return not text or text in model[it][0].lower() \
            or text == model[it][1].lower()

    def selected(self):
        model, it = self.view.get_selection().get_selected()
        return None if it is None else model[it][1]

    def fill_variants(self):
        self.variant.remove_all()
        self.variant.append("", "Default")
        for code, desc in self.variants.get(self.selected() or "", []):
            self.variant.append(code, desc)
        self.variant.set_active_id("")

    def show_current(self):
        layout, variant = current_layout()
        shown = layout + (f" ({variant})" if variant else "")
        self.status.set_text(f"Current layout: {shown or 'unknown'}")

    def apply(self):
        layout = self.selected()
        if layout is None:
            return
        cmd = ["setxkbmap", layout]
        if self.variant.get_active_id():
            cmd += ["-variant", self.variant.get_active_id()]
        subprocess.run(cmd)
        self.show_current()


def main():
    layouts, variants = read_rules(os.environ["XKB_RULES"])
    win = KeyboardWindow(layouts, variants)
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    win.search.grab_focus()
    Gtk.main()


if __name__ == "__main__":
    main()
