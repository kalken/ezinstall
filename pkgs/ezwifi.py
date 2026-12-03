"""Wi-Fi picker: a GTK3 window over iwd's iwctl.

Lists the networks the first wireless device sees, asks for a password when
one is needed, and connects. The Ezmenu's "Wi-Fi" button.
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
        self.set_default_size(480, 400)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_border_width(12)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.add(box)
        self.status = Gtk.Label(xalign=0)
        box.pack_start(self.status, False, False, 0)

        # name, security, signal, connected
        self.store = Gtk.ListStore(str, str, str, str)
        self.view = Gtk.TreeView(model=self.store)
        for i, title in enumerate(["Network", "Security", "Signal",
                                   "Connected"]):
            col = Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=i)
            col.set_expand(i == 0)
            self.view.append_column(col)
        self.view.connect("row-activated", lambda *_: self.on_connect())
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.add(self.view)
        box.pack_start(scroll, True, True, 0)

        buttons = Gtk.Box(spacing=8)
        self.rescan_btn = Gtk.Button(label="Rescan")
        self.rescan_btn.connect("clicked", lambda _: self.rescan())
        close = Gtk.Button(label="Close")
        close.connect("clicked", lambda _: self.destroy())
        self.connect_btn = Gtk.Button(label="Connect")
        self.connect_btn.connect("clicked", lambda _: self.on_connect())
        buttons.pack_start(self.rescan_btn, False, False, 0)
        buttons.pack_end(self.connect_btn, False, False, 0)
        buttons.pack_end(close, False, False, 0)
        box.pack_start(buttons, False, False, 0)

        self.rescan()

    def busy(self, text):
        self.status.set_text(text)
        self.rescan_btn.set_sensitive(not text)
        self.connect_btn.set_sensitive(not text)

    def rescan(self):
        self.busy(f"Scanning with {self.dev}…")
        iwctl("station", self.dev, "scan")
        # A scan takes a few seconds to fill iwd's list.
        GLib.timeout_add_seconds(3, self.refresh)

    def refresh(self):
        self.store.clear()
        _, out = iwctl("station", self.dev, "get-networks")
        for line in out.splitlines():
            m = ROW.match(line)
            if m:
                self.store.append([m[2], m[3], m[4], "yes" if m[1] else ""])
        self.busy("")
        self.status.set_text(f"Networks found by {self.dev}:")
        return False

    def on_connect(self):
        model, it = self.view.get_selection().get_selected()
        if it is None:
            return
        name, sec = model[it][0], model[it][1]
        if sec == "8021x":
            message(self, Gtk.MessageType.ERROR,
                    f'"{name}" uses enterprise (802.1X) login, which this '
                    "picker doesn't set up.")
            return
        passphrase = None
        if sec in ("psk", "wep") and not self.known(name):
            passphrase = ask_password(self, name)
            if passphrase is None:
                return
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

    def known(self, name):
        # A network iwd already knows connects without asking again.
        _, out = iwctl("known-networks", "list")
        return any(line.strip().startswith(name + "  ")
                   or line.strip() == name for line in out.splitlines())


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
