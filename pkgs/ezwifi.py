"""Wi-Fi picker: a GTK3 window over iwd's iwctl.

Lists the networks the first wireless device sees, asks for a password when
one is needed, and connects; a saved network can be forgotten or given a new
password. The Ezmenu's "Wi-Fi" button.
"""

import re
import subprocess
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

ANSI = re.compile(r"\x1b\[[0-9;]*m")
# One network row of "iwctl station DEV get-networks": an optional ">" for
# the connected one, the name (which may hold spaces), security, signal.
ROW = re.compile(r"^\s*(>)?\s*(.*\S)\s+(open|psk|8021x|wep)\s+(\*+)\s*$")
# One row of "iwctl known-networks list": name, then security.
SAVED = re.compile(r"^\s*(.*\S)\s{2,}(open|psk|8021x|wep)\b")


def iwctl(*args, passphrase=None):
    cmd = ["iwctl"]
    if passphrase is not None:
        cmd += ["--passphrase", passphrase]
    cmd += list(args)
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return res.returncode, ANSI.sub("", res.stdout)


def wireless_device():
    for d in sorted(Path("/sys/class/net").iterdir()):
        if (d / "wireless").exists():
            return d.name
    return None


def message(parent, kind, text):
    dlg = Gtk.MessageDialog(
        transient_for=parent,
        modal=True,
        message_type=kind,
        buttons=Gtk.ButtonsType.OK,
        text=text,
    )
    dlg.run()
    dlg.destroy()


def ask_password(parent, name):
    dlg = Gtk.Dialog(title="Wi-Fi password", transient_for=parent, modal=True)
    dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL,
                    "Connect", Gtk.ResponseType.OK)
    dlg.set_default_response(Gtk.ResponseType.OK)
    box = dlg.get_content_area()
    box.set_spacing(8)
    box.set_border_width(12)
    box.add(Gtk.Label(label=f'Password for "{name}":', xalign=0))
    entry = Gtk.Entry(visibility=False, activates_default=True)
    box.add(entry)
    show = Gtk.CheckButton(label="Show password")
    show.connect("toggled", lambda b: entry.set_visibility(b.get_active()))
    box.add(show)
    dlg.show_all()
    ok = dlg.run() == Gtk.ResponseType.OK
    text = entry.get_text()
    dlg.destroy()
    return text if ok else None


class WifiWindow(Gtk.Window):
    def __init__(self, dev):
        super().__init__(title="Wi-Fi")
        self.dev = dev
        self.set_default_size(560, 420)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_border_width(12)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.add(box)
        self.status = Gtk.Label(xalign=0)
        box.pack_start(self.status, False, False, 0)

        # name, security, signal, connected, saved
        self.store = Gtk.ListStore(str, str, str, str, str)
        self.view = Gtk.TreeView(model=self.store)
        for i, title in enumerate(["Network", "Security", "Signal",
                                   "Connected", "Saved"]):
            col = Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=i)
            col.set_expand(i == 0)
            self.view.append_column(col)
        self.view.connect("row-activated", lambda *_: self.on_connect())
        self.view.get_selection().connect("changed",
                                          lambda _: self.update_buttons())
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.add(self.view)
        box.pack_start(scroll, True, True, 0)

        buttons = Gtk.Box(spacing=8)
        self.rescan_btn = Gtk.Button(label="Rescan")
        self.rescan_btn.connect("clicked", lambda _: self.rescan())
        self.forget_btn = Gtk.Button(label="Forget")
        self.forget_btn.set_tooltip_text(
            "Remove the saved password; the next connect asks again")
        self.forget_btn.connect("clicked", lambda _: self.on_forget())
        self.edit_btn = Gtk.Button(label="Change password…")
        self.edit_btn.connect("clicked",
                              lambda _: self.on_connect(new_password=True))
        close = Gtk.Button(label="Close")
        close.connect("clicked", lambda _: self.destroy())
        self.connect_btn = Gtk.Button(label="Connect")
        self.connect_btn.connect("clicked", lambda _: self.on_connect())
        buttons.pack_start(self.rescan_btn, False, False, 0)
        buttons.pack_start(self.forget_btn, False, False, 0)
        buttons.pack_start(self.edit_btn, False, False, 0)
        buttons.pack_end(self.connect_btn, False, False, 0)
        buttons.pack_end(close, False, False, 0)
        box.pack_start(buttons, False, False, 0)

        self.working = False
        self.rescan()

    def selected(self):
        model, it = self.view.get_selection().get_selected()
        return None if it is None else list(model[it])

    def update_buttons(self):
        row = self.selected()
        free = not self.working
        self.rescan_btn.set_sensitive(free)
        self.connect_btn.set_sensitive(free and row is not None)
        self.forget_btn.set_sensitive(free and row is not None
                                      and row[4] == "yes")
        self.edit_btn.set_sensitive(free and row is not None
                                    and row[1] in ("psk", "wep"))

    def busy(self, text):
        self.working = bool(text)
        self.status.set_text(text)
        self.update_buttons()

    def rescan(self):
        self.busy(f"Scanning with {self.dev}…")
        iwctl("station", self.dev, "scan")
        # A scan takes a few seconds to fill iwd's list.
        GLib.timeout_add_seconds(3, self.refresh)

    def refresh(self):
        saved = self.saved()
        self.store.clear()
        _, out = iwctl("station", self.dev, "get-networks")
        for line in out.splitlines():
            m = ROW.match(line)
            if m:
                self.store.append([m[2], m[3], m[4], "yes" if m[1] else "",
                                   "yes" if m[2] in saved else ""])
        self.busy("")
        self.status.set_text(f"Networks found by {self.dev}:")
        return False

    def on_forget(self):
        row = self.selected()
        if row is None:
            return
        iwctl("known-networks", row[0], "forget")
        self.refresh()

    def on_connect(self, new_password=False):
        row = self.selected()
        if row is None:
            return
        name, sec, saved = row[0], row[1], row[4] == "yes"
        if sec == "8021x":
            message(self, Gtk.MessageType.ERROR,
                    f'"{name}" uses enterprise (802.1X) login, which this '
                    "picker doesn't set up.")
            return
        # A saved network connects without asking again, unless a new
        # password was asked for.
        passphrase = None
        if sec in ("psk", "wep") and (new_password or not saved):
            passphrase = ask_password(self, name)
            if passphrase is None:
                return
            if saved:
                # iwd uses the saved password over a new one; drop it first.
                iwctl("known-networks", name, "forget")
        self.busy(f'Connecting to "{name}"…')

        def work():
            rc, _ = iwctl("station", self.dev, "connect", name,
                          passphrase=passphrase)
            _, show = iwctl("station", self.dev, "show")
            ok = rc == 0 and re.search(r"State\s+connected\b", show)
            GLib.idle_add(self.connected, name, bool(ok))

        threading.Thread(target=work, daemon=True).start()

    def connected(self, name, ok):
        self.refresh()
        if ok:
            message(self, Gtk.MessageType.INFO, f'Connected to "{name}".')
        else:
            message(self, Gtk.MessageType.ERROR,
                    f'Could not connect to "{name}".\n\n'
                    "Check the password and try again.")
        return False

    def saved(self):
        """Names of the networks iwd has saved (known networks)."""
        _, out = iwctl("known-networks", "list")
        return {m[1] for m in map(SAVED.match, out.splitlines()) if m}


def main():
    dev = wireless_device()
    if dev is None:
        message(None, Gtk.MessageType.ERROR,
                "No Wi-Fi device found.\n\nThe card may need a driver or "
                "firmware the ISO doesn't have.")
        return
    win = WifiWindow(dev)
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
