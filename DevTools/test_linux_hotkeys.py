"""Linux's global shortcuts (Project/linux/hotkeys.py and the facade's answers-later path), offline,
against a fake desktop portal on a private D-Bus bus of its own.

The fake owns org.freedesktop.portal.Desktop and answers as GNOME's portal does: Registry.Register
first on the connection, CreateSession and BindShortcuts answered through a Request path's Response
signal, stored keys winning over the keys asked for, Activated repeating while a key is held,
Deactivated on release, and ShortcutsChanged when the keys are changed in GNOME Settings.

IT NEVER REACHES THE DESKTOP'S OWN BUS. The session bus address is replaced with the private bus's
before anything connects, and the run stops if it still points into /run/user. GSettings reads come
from a memory backend, so nothing reads or writes the desktop's settings.

Skipped off Linux.

Run:  python DevTools/test_linux_hotkeys.py
"""
from __future__ import annotations

import os
import sys
import threading
import time

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)

if sys.platform != "linux":
    print("Linux only: skipped.")
    sys.exit(0)

# Before Gio is loaded: GSettings from memory, and no address to the desktop's own bus.
os.environ["GSETTINGS_BACKEND"] = "memory"
os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)

import gi  # noqa: E402

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

import _testkit  # noqa: E402
import hotkeys  # noqa: E402
from _testkit import check, check_true  # noqa: E402
from linux import hotkeys as linux_hotkeys  # noqa: E402

PORTAL = "org.freedesktop.portal.Desktop"
PATH = "/org/freedesktop/portal/desktop"

_XML = """<node>
  <interface name="org.freedesktop.host.portal.Registry">
    <method name="Register">
      <arg type="s" direction="in"/><arg type="a{sv}" direction="in"/>
    </method>
  </interface>
  <interface name="org.freedesktop.portal.GlobalShortcuts">
    <method name="CreateSession">
      <arg type="a{sv}" direction="in"/><arg type="o" direction="out"/>
    </method>
    <method name="BindShortcuts">
      <arg type="o" direction="in"/><arg type="a(sa{sv})" direction="in"/>
      <arg type="s" direction="in"/><arg type="a{sv}" direction="in"/>
      <arg type="o" direction="out"/>
    </method>
  </interface>
</node>"""
_SESSION_XML = """<node>
  <interface name="org.freedesktop.portal.Session">
    <method name="Close"/>
  </interface>
</node>"""

_ACCEL_NAMES = {"SHIFT": "<Shift>", "CTRL": "<Control>", "ALT": "<Alt>", "LOGO": "<Super>"}


def accel(trigger):
    """A portal trigger as GNOME writes it back: "CTRL+ALT+SHIFT+e" -> "<Shift><Control><Alt>e"."""
    *mods, key = trigger.split("+")
    return "".join(_ACCEL_NAMES[m] for m in ("SHIFT", "CTRL", "ALT", "LOGO") if m in mods) + key


class FakePortal:
    """The portal, on its own thread and main context. `installed` False refuses Register as a
    missing .desktop file does; `cancel` True answers BindShortcuts as the user pressing Cancel."""

    def __init__(self):
        self.installed = True
        self.cancel = False
        self.calls = []               # (sender, method), in order
        self.registered = {}          # sender -> app id
        self.store = {}               # shortcut id -> accelerator, or "" for no keys
        self.binds = []               # each BindShortcuts' [(id, preferred trigger, description)]
        self.dialogs = 0              # binds that held a new id, so GNOME would ask
        self.closed = []              # session paths closed
        self.session = ""             # the open session
        self.client = ""              # its owner's unique name
        self.errors = []              # exceptions in the fake itself, which fail the run
        self._ready = threading.Event()
        self._context = GLib.MainContext.new()
        self._loop = GLib.MainLoop.new(self._context, False)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def _run(self):
        self._context.push_thread_default()
        address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
        self.conn = Gio.DBusConnection.new_for_address_sync(
            address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
            | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
        node = Gio.DBusNodeInfo.new_for_xml(_XML)
        for iface in node.interfaces:
            self.conn.register_object(PATH, iface, self._method, None, None)
        self._session_iface = Gio.DBusNodeInfo.new_for_xml(_SESSION_XML).interfaces[0]
        self.conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus",
                            "org.freedesktop.DBus", "RequestName",
                            GLib.Variant("(su)", (PORTAL, 4)), None, Gio.DBusCallFlags.NONE,
                            2000, None)
        self._ready.set()
        self._loop.run()
        self.conn.close_sync(None)
        self._context.pop_thread_default()

    def stop(self):
        source = GLib.idle_source_new()
        source.set_callback(lambda _d: (self._loop.quit(), False)[1], None)
        source.attach(self._context)
        self._thread.join(3)

    def _later(self, fn):
        def once(_data):
            try:
                fn()
            except Exception as exc:
                self.errors.append(repr(exc))
            return False

        source = GLib.idle_source_new()
        source.set_callback(once, None)
        source.attach(self._context)

    def _emit(self, path, iface, member, args):
        self.conn.emit_signal(self.client, path, iface, member, args)

    def _request(self, sender, token):
        return f"{PATH}/request/{sender[1:].replace('.', '_')}/{token}"

    def _method(self, _conn, sender, path, iface, method, params, invocation):
        self.calls.append((sender, method))
        if method == "Register":
            if len([c for c in self.calls if c[0] == sender]) != 1:
                invocation.return_dbus_error("org.freedesktop.portal.Error.Failed",
                                             "Connection already associated with an application ID")
                return
            if not self.installed:
                invocation.return_dbus_error("org.freedesktop.portal.Error.Failed",
                                             "App info not found")
                return
            self.registered[sender] = params.unpack()[0]
            invocation.return_value(None)
            return
        if method == "Close":
            self.closed.append(path)
            if path == self.session:
                self.session = ""
            invocation.return_value(None)
            return
        if sender not in self.registered:
            invocation.return_dbus_error("org.freedesktop.portal.Error.NotAllowed",
                                         "An app id is required")
            return
        if method == "CreateSession":
            options = params.unpack()[0]
            request = self._request(sender, options["handle_token"])
            session = (f"{PATH}/session/{sender[1:].replace('.', '_')}/"
                       f"{options['session_handle_token']}")
            self.conn.register_object(session, self._session_iface, self._method, None, None)
            self.session, self.client = session, sender
            invocation.return_value(GLib.Variant("(o)", (request,)))
            self._later(lambda: self._emit(request, "org.freedesktop.portal.Request", "Response",
                                           GLib.Variant("(ua{sv})", (0, {
                                               "session_handle": GLib.Variant("s", session)}))))
            return
        if method == "BindShortcuts":
            session, shortcuts, _parent, options = params.unpack()
            request = self._request(sender, options["handle_token"])
            invocation.return_value(GLib.Variant("(o)", (request,)))
            asked = [(sid, data["preferred_trigger"], data["description"])
                     for sid, data in shortcuts]
            self.binds.append(asked)
            if self.cancel:
                self._later(lambda: self._emit(request, "org.freedesktop.portal.Request",
                                               "Response", GLib.Variant("(ua{sv})", (1, {}))))
                return
            if any(sid not in self.store for sid, _t, _d in asked):
                self.dialogs += 1
            self.store = {sid: self.store.get(sid, accel(trig)) for sid, trig, _d in asked}
            self._later(lambda: self._emit(request, "org.freedesktop.portal.Request", "Response",
                                           GLib.Variant("(ua{sv})", (0, {
                                               "shortcuts": GLib.Variant("a(sa{sv})",
                                                                         self._shortcuts())}))))
            return
        invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)

    def _shortcuts(self):
        out = []
        for sid, keys in self.store.items():
            data = {"description": GLib.Variant("s", sid)}
            if keys:
                data["trigger_description"] = GLib.Variant("s", f"Press {keys}")
            out.append((sid, data))
        return out

    def changed(self, sid, keys):
        """The user setting `keys` ("" for none) for a shortcut in GNOME Settings."""
        def go():
            self.store[sid] = keys
            self._emit(PATH, "org.freedesktop.portal.GlobalShortcuts", "ShortcutsChanged",
                       GLib.Variant("(oa(sa{sv}))", (self.session, self._shortcuts())))
        self._later(go)

    def press(self, member, sid, stamp, session=None):
        self._later(lambda: self._emit(
            PATH, "org.freedesktop.portal.GlobalShortcuts", member,
            GLib.Variant("(osta{sv})", (session or self.session, sid, stamp, {}))))


def wait_for(predicate, timeout=4.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return bool(predicate())


def settle():
    """Long enough for any signal already sent to have been handled."""
    time.sleep(0.3)


def main():
    Gio.TestDBus.unset()
    bus = Gio.TestDBus.new(Gio.TestDBusFlags.NONE)
    bus.up()
    address = bus.get_bus_address()
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = address
    if "/run/user/" in address or Gio.dbus_address_get_for_bus_sync(
            Gio.BusType.SESSION, None) != address:
        print(f"REFUSED: the test bus is not private ({address}).")
        bus.down()
        return 1
    try:
        run()
    finally:
        bus.down()
    return _testkit.finish()


def run():
    # ---- the pieces ---------------------------------------------------------------------------
    check("a trigger is in the portal's format",
          linux_hotkeys.trigger(linux_hotkeys.GDK_CONTROL_MASK | linux_hotkeys.GDK_MOD1_MASK
                                | linux_hotkeys.GDK_SHIFT_MASK, "e"), "CTRL+ALT+SHIFT+e")
    check("GNOME's description gives the keys",
          linux_hotkeys.trigger_keys("Press <Shift><Control><Alt>e"),
          (["ctrl", "alt", "shift"], "E"))
    check("a key's second keysym name is the same key",
          linux_hotkeys.trigger_keys("Press <Control><Alt>Page_Up"), (["ctrl", "alt"], "Page up"))
    check("a key the app has no name for keeps its keysym",
          linux_hotkeys.trigger_keys("Press <Super>bracketleft"), (["win"], "bracketleft"))
    check("the first of two is taken",
          linux_hotkeys.trigger_keys("Press <Control><Alt>a or <Control><Alt>b"),
          (["ctrl", "alt"], "A"))
    check("no keys is None", linux_hotkeys.trigger_keys(""), None)
    check("GNOME's own accelerators compare by letter whatever the case",
          linux_hotkeys.parse_accelerator("<Ctrl><Shift><Alt>R"),
          (frozenset({"ctrl", "alt", "shift"}), "r"))
    if Gio.SettingsSchemaSource.get_default().lookup("org.gnome.shell.keybindings", True):
        held = linux_hotkeys.gnome_keybindings()
        check_true("GNOME's defaults hold Ctrl, Alt, Shift and R",
                   bool(held.get((frozenset({"ctrl", "alt", "shift"}), "r"))), str(len(held)))
    else:
        print("GNOME's keybinding schemas are not installed: their reading is not checked.")

    # The rest decides GNOME's bindings itself: R and Up are GNOME's, as they are by default.
    linux_hotkeys.gnome_keybindings = lambda: {
        (frozenset({"ctrl", "alt", "shift"}), "r"): "Record a screencast interactively",
        (frozenset({"ctrl", "alt", "shift"}), "up"): "Move window one workspace up"}

    fired = []
    labels = {"one": "Test one", "two": "Test two", "three": "Test three"}

    def runner(command):
        fired.append(command)
        return {"ok": True, "message": ""}

    def manager():
        mgr = hotkeys.HotkeyManager(runner=runner, labeller=lambda c: labels.get(c, c))
        mgr.load({}, defaults=[("one", hotkeys.DEFAULT_MODS, "A", True),
                               ("two", hotkeys.DEFAULT_MODS, "E", True),
                               ("three", hotkeys.DEFAULT_MODS, "R", True)])
        return mgr

    def problems(mgr):
        return [row["problem"] for row in mgr.state()["shortcuts"]]

    # ---- no portal at all ------------------------------------------------------------------------
    mgr = manager()
    mgr.start()
    check("with no portal every shortcut says so",
          problems(mgr), [linux_hotkeys.NO_PORTAL] * 3)
    mgr.stop()

    # ---- no .desktop file ------------------------------------------------------------------------
    fake = FakePortal()
    fake.installed = False
    mgr = manager()
    mgr.start()
    check("without the app installed every shortcut says so",
          problems(mgr), [linux_hotkeys.NOT_INSTALLED] * 3)
    check("and nothing was asked for", fake.binds, [])
    mgr.stop()
    fake.stop()

    # ---- binding ---------------------------------------------------------------------------------
    fake = FakePortal()
    # Moved in GNOME Settings on an earlier run, so GNOME holds it on its own keys.
    fake.store["one|CTRL+ALT+SHIFT+a"] = "<Control><Alt>j"
    mgr = manager()
    mgr.start()
    check_true("the pump is running", mgr.state()["running"])
    held = linux_hotkeys.GNOME_HOLDS.format(label="Record a screencast interactively")
    check("GNOME's own keys are flagged at once", problems(mgr)[2], held)
    check_true("GNOME was asked once", wait_for(lambda: len(fake.binds) == 1), str(fake.binds))
    first = list(fake.calls)
    check("Register is the connection's first call, with the app id",
          (first[0][1], fake.registered.get(first[0][0])), ("Register", linux_hotkeys.APP_ID))
    check("each shortcut's id is its command and keys, its trigger the portal's, its name ours",
          fake.binds[0], [("one|CTRL+ALT+SHIFT+a", "CTRL+ALT+SHIFT+a", "Test one"),
                          ("two|CTRL+ALT+SHIFT+e", "CTRL+ALT+SHIFT+e", "Test two")])
    check_true("once GNOME answers, each is shown on the keys GNOME holds it on",
               wait_for(lambda: [row["combo"] for row in mgr.state()["shortcuts"]][:2]
                        == ["Ctrl, Alt and J", "Ctrl, Alt, Shift and E"]),
               str([row["combo"] for row in mgr.state()["shortcuts"]]))
    check("and the two it holds work", problems(mgr), ["", "", held])
    check("GNOME's window opened for the new one only", fake.dialogs, 1)

    # ---- a held key ------------------------------------------------------------------------------
    sid = "one|CTRL+ALT+SHIFT+a"
    for stamp in (10_000, 10_500, 10_530, 10_560, 10_590):
        fake.press("Activated", sid, stamp)
    settle()
    check("a held key fires once", fired, ["one"])
    fake.press("Deactivated", sid, 10_600)
    fake.press("Activated", sid, 10_700)
    settle()
    check("a release and a press fires again", fired, ["one", "one"])
    fake.press("Activated", sid, 13_000)
    settle()
    check("a press long after the last, with the release missed, fires again", fired,
          ["one", "one", "one"])
    fake.press("Activated", sid, 20_000, session=PATH + "/session/other/x")
    fake.press("Activated", "three|CTRL+ALT+SHIFT+r", 20_000)
    settle()
    check("another session's press and an id never asked for do nothing", len(fired), 3)

    # ---- keys changed in GNOME Settings ----------------------------------------------------------
    fake.changed(sid, "<Control><Alt>k")
    check_true("a change in GNOME Settings is shown",
               wait_for(lambda: mgr.state()["shortcuts"][0]["combo"] == "Ctrl, Alt and K"),
               mgr.state()["shortcuts"][0]["combo"])
    check("and the saved key is left alone", mgr.saveable()["shortcuts"][0]["key"], "A")
    fake.changed(sid, "<Control><Shift><Alt>r")
    check_true("moved onto GNOME's own keys, it is flagged",
               wait_for(lambda: problems(mgr)[0] == held), problems(mgr)[0])
    fake.changed(sid, "")
    check_true("with its keys taken away in GNOME Settings, it says so",
               wait_for(lambda: problems(mgr)[0] == linux_hotkeys.NOT_ASSIGNED),
               problems(mgr)[0])
    fake.changed(sid, "<Control><Alt>k")
    wait_for(lambda: not problems(mgr)[0])

    # ---- a key changed here ----------------------------------------------------------------------
    old_session = fake.session
    dialogs = fake.dialogs
    reply = mgr.set_binding(mgr.state()["shortcuts"][1]["id"], "T", True)
    check_true("a change here is accepted", reply["ok"], reply["message"])
    check_true("and asks GNOME again", wait_for(lambda: len(fake.binds) == 2), str(fake.binds))
    check("the old session is closed first", old_session in fake.closed, True)
    check("the changed shortcut is a new id; the others keep theirs",
          [s for s, _t, _d in fake.binds[1]], ["one|CTRL+ALT+SHIFT+a", "two|CTRL+ALT+SHIFT+t"])
    check("so GNOME's window opens for it", fake.dialogs, dialogs + 1)
    check_true("GNOME's stored keys still win for the one unchanged",
               wait_for(lambda: mgr.state()["shortcuts"][0]["combo"] == "Ctrl, Alt and K"),
               mgr.state()["shortcuts"][0]["combo"])
    reply = mgr.set_binding(mgr.state()["shortcuts"][1]["id"], "Up arrow", True)
    check("a change onto GNOME's own keys is refused with why", (reply["ok"], reply["message"]),
          (False, linux_hotkeys.GNOME_HOLDS.format(label="Move window one workspace up")))

    # ---- GNOME's window cancelled ----------------------------------------------------------------
    fake.cancel = True
    mgr.set_binding(mgr.state()["shortcuts"][1]["id"], "K", True)
    check_true("a cancelled window leaves every shortcut saying so",
               wait_for(lambda: problems(mgr)[:2] == [linux_hotkeys.CANCELLED] * 2),
               str(problems(mgr)))
    fake.cancel = False

    # ---- the master switch -----------------------------------------------------------------------
    binds = len(fake.binds)
    session = fake.session
    mgr.set_enabled(False)
    settle()
    check("off closes the session", session in fake.closed, True)
    check("and asks GNOME for nothing, so its stored keys are kept", len(fake.binds), binds)
    mgr.set_enabled(True)
    check_true("on asks again", wait_for(lambda: len(fake.binds) == binds + 1))

    check("the fake portal itself raised nothing", fake.errors, [])

    # ---- stopping --------------------------------------------------------------------------------
    session = fake.session
    mgr.stop()
    check("stopping closes the session", session in fake.closed, True)
    check("and ends the pump", mgr.state()["running"], False)
    fake.stop()

    # ---- the shipped keys ------------------------------------------------------------------------
    import shortcuts  # noqa: PLC0415
    keys = {command: key for command, _mods, key, _speak in shortcuts.defaults()}
    check("on Linux recording is on E, clear of GNOME's screen recording", keys["rec.toggle"], "E")
    check("and no two shipped shortcuts share a key",
          len(set(keys.values())), len(shortcuts.defaults()))


if __name__ == "__main__":
    sys.exit(main())
