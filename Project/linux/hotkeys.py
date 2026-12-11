"""Linux's `hotkeys`: the XDG desktop portal's GlobalShortcuts interface, as GNOME serves it.

A Wayland application sees no key it does not have the focus for, so the portal is the only way to
a system-wide shortcut. It differs from Windows and macOS in three ways, and the facade's
answers-later path (`hotkeys.HotkeyManager`) exists for them:

  - THE SYSTEM ANSWERS LATER. A new shortcut is not refused or accepted at once: GNOME shows its
    "Add Keyboard Shortcuts" window, pre-filled with the keys asked for, and answers when the user
    presses Add or Cancel. So `bind` sends every enabled shortcut in one request and returns what it
    knows now; the rest arrives through `answered`.
  - THE KEYS ARE GNOME'S TO KEEP. GNOME stores a binding per shortcut id and the stored keys win
    over the keys asked for. A shortcut's id is its command plus its combination, so a key changed
    in the app is a new id and GNOME asks about it once, while one changed in GNOME Settings keeps
    its id and is reported back here (ShortcutsChanged) as the keys it is really on.
  - A COMBINATION GNOME ALREADY USES IS ACCEPTED AND THEN NEVER FIRES. The portal cannot tell, so
    `gnome_keybindings` reads GNOME's own bindings from GSettings and such a shortcut is reported
    and left out of the request instead of being offered in GNOME's window.

THE CONNECTION is a private session-bus connection, never the shared one: the portal ties the app
id to a connection by its first call, which must be `Registry.Register`, and anything else in the
process may already have used the shared connection. The app id needs a matching `.desktop` file in
an applications folder, or the portal refuses it.

THE PUMP is a thread of its own running a GLib main loop on its own main context, pushed as that
thread's default, so the connection's replies and signals are dispatched there and never wait on
the window's loop or hold it up. It is the same shape as the Windows pump.

A HELD KEY: GNOME sends Activated again on every key repeat and Deactivated once on release. The
first Activated of a press is delivered and the repeats are dropped until Deactivated, or until a
gap longer than the keyboard's repeat delay, in case the release was missed (letting go of a
modifier before the key loses it).

The modifier flags are GDK's modifier masks and the key codes are keysym names, the names
xkbcommon and the portal's triggers use.
"""
from __future__ import annotations

import re
import threading
import time

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

import diagnostics  # noqa: E402
from linux import APP_ID  # noqa: E402

GDK_SHIFT_MASK = 1 << 0
GDK_CONTROL_MASK = 1 << 2
GDK_MOD1_MASK = 1 << 3
GDK_SUPER_MASK = 1 << 26

MODIFIERS = [
    ("ctrl", "Ctrl", GDK_CONTROL_MASK),
    ("alt", "Alt", GDK_MOD1_MASK),
    ("win", "Super", GDK_SUPER_MASK),
    ("shift", "Shift", GDK_SHIFT_MASK),
]

# GNOME's own shortcuts on Ctrl+Alt+Shift are R (screen recording), the arrows (workspaces), Tab
# and Escape, so the shipped keys avoid those (`shortcuts.defaults`).
DEFAULT_MODS = ("ctrl", "alt", "shift")


def _key_codes() -> dict:
    codes = {chr(c): chr(c).lower() for c in range(ord("A"), ord("Z") + 1)}
    codes.update((chr(c), chr(c)) for c in range(ord("0"), ord("9") + 1))
    codes.update({"Dash": "minus", "Equals": "equal"})
    codes.update((f"F{n}", f"F{n}") for n in range(1, 13))
    codes.update({
        "Space": "space", "Enter": "Return", "Backspace": "BackSpace", "Tab": "Tab",
        "Left arrow": "Left", "Up arrow": "Up", "Right arrow": "Right", "Down arrow": "Down",
        "Home": "Home", "End": "End", "Page up": "Prior", "Page down": "Next",
        "Insert": "Insert", "Delete": "Delete",
    })
    codes.update((f"Numpad {n}", f"KP_{n}") for n in range(10))
    codes.update({"Numpad plus": "KP_Add", "Numpad minus": "KP_Subtract",
                  "Numpad star": "KP_Multiply", "Numpad slash": "KP_Divide"})
    return codes


KEY_CODES = _key_codes()

_PORTAL = "org.freedesktop.portal.Desktop"
_PORTAL_PATH = "/org/freedesktop/portal/desktop"
_REGISTRY = "org.freedesktop.host.portal.Registry"
_SHORTCUTS = "org.freedesktop.portal.GlobalShortcuts"
_REQUEST = "org.freedesktop.portal.Request"
_SESSION = "org.freedesktop.portal.Session"
_CALL_TIMEOUT_MS = 5000

# The portal's trigger names for the modifiers, in the order a trigger is written.
_TRIGGER_MODS = [(GDK_CONTROL_MASK, "CTRL"), (GDK_MOD1_MASK, "ALT"), (GDK_SHIFT_MASK, "SHIFT"),
                 (GDK_SUPER_MASK, "LOGO")]

# A GTK accelerator's modifier names, as GNOME writes them, to the facade's modifier ids.
_ACCEL_MODS = {"control": "ctrl", "ctrl": "ctrl", "primary": "ctrl", "alt": "alt", "mod1": "alt",
               "shift": "shift", "super": "win", "logo": "win", "mod4": "win"}
# Keysyms with two names. The second name of each is the one KEY_CODES uses.
_KEYSYM_ALIASES = {"page_up": "prior", "page_down": "next", "kp_page_up": "kp_prior",
                   "kp_page_down": "kp_next"}
_ACCEL = re.compile(r"((?:<[A-Za-z0-9_]+>)+)([^\s<>]+)")

NO_PORTAL = "This desktop does not offer shortcuts to applications, so AccessCaster cannot use any."
NOT_INSTALLED = ("GNOME will not give AccessCaster any shortcuts, because AccessCaster is not "
                 "installed as an app on this computer.")
FAILED = "GNOME refused AccessCaster's request for shortcuts."
CANCELLED = ("GNOME's shortcut window was cancelled, so no shortcut works until you change one "
             "here or restart AccessCaster.")
NOT_ASSIGNED = ("GNOME has no keys set for it. Choose a different key here, or set one in GNOME "
                "Settings.")
GNOME_HOLDS = "GNOME uses these keys for its own shortcut: {label}."

# The schemas GNOME's own keyboard shortcuts live in.
_GNOME_SCHEMAS = ("org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings",
                  "org.gnome.settings-daemon.plugins.media-keys", "org.gnome.mutter.keybindings",
                  "org.gnome.mutter.wayland.keybindings")
_CUSTOM_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
_KEYBOARD_SCHEMA = "org.gnome.desktop.peripherals.keyboard"
_REPEAT_DELAY_MS = 500
_REPEAT_MARGIN_MS = 250


def _norm_key(keysym: str) -> str:
    """A keysym name in the one spelling used for comparing: a letter's case and a key's second
    name are not differences."""
    low = keysym.lower()
    return _KEYSYM_ALIASES.get(low, low)


_KEY_NAMES = {_norm_key(code): name for name, code in KEY_CODES.items()}


def parse_accelerator(text: str):
    """A GTK accelerator ("<Shift><Control><Alt>a") as (frozenset of modifier ids, normalised
    keysym), or None when it is not one or holds a modifier the facade has no id for."""
    match = _ACCEL.fullmatch(text.strip())
    if match is None:
        return None
    mods = set()
    for name in re.findall(r"<([A-Za-z0-9_]+)>", match.group(1)):
        mod = _ACCEL_MODS.get(name.lower())
        if mod is None:
            return None
        mods.add(mod)
    return frozenset(mods), _norm_key(match.group(2))


def trigger_keys(description: str):
    """The keys in a portal `trigger_description` ("Press <Shift><Control><Alt>a", translated) as
    (modifier ids, key name) for `hotkeys.combo_text`, or None when it names none. The first
    accelerator is taken when it names two. A key the app has no name for keeps its keysym name."""
    for found in _ACCEL.finditer(description or ""):
        parsed = parse_accelerator(found.group(0))
        if parsed is None:
            return [], found.group(0)
        mods, key = parsed
        return ([m for m, _label, _flag in MODIFIERS if m in mods],
                _KEY_NAMES.get(key, found.group(2)))
    return None


def _words(key_name: str) -> str:
    return key_name.replace("-", " ").replace("_", " ")


def gnome_keybindings() -> dict:
    """GNOME's own shortcuts, read from GSettings: {(modifier ids, keysym): what it does}.

    What it does is the schema key's summary, which GNOME translates, or the key's name in words
    when it has none; a custom shortcut is named by its own name. A schema this machine does not
    have is skipped, so on another desktop this is empty."""
    found = {}
    source = Gio.SettingsSchemaSource.get_default()
    if source is None:
        return found

    def add(accels, label):
        for accel in accels:
            parsed = parse_accelerator(accel) if accel else None
            if parsed is not None:
                found.setdefault(parsed, label)

    for schema_id in _GNOME_SCHEMAS:
        schema = source.lookup(schema_id, True)
        if schema is None:
            continue
        settings = Gio.Settings.new_full(schema, None, None)
        for key in schema.list_keys():
            if not schema.get_key(key).get_value_type().equal(GLib.VariantType.new("as")):
                continue
            if key == "custom-keybindings":
                continue
            add(settings.get_strv(key), schema.get_key(key).get_summary() or _words(key))
        if schema.has_key("custom-keybindings"):
            custom = source.lookup(_CUSTOM_SCHEMA, True)
            if custom is None:
                continue
            for path in settings.get_strv("custom-keybindings"):
                entry = Gio.Settings.new_full(custom, None, path)
                add([entry.get_string("binding")], entry.get_string("name") or _words("custom"))
    return found


def _repeat_gap_ms() -> int:
    """How long after the last Activated one more counts as a new press: longer than the keyboard's
    repeat delay, the longest gap between the repeats of a held key."""
    delay = _REPEAT_DELAY_MS
    source = Gio.SettingsSchemaSource.get_default()
    schema = source.lookup(_KEYBOARD_SCHEMA, True) if source is not None else None
    if schema is not None and schema.has_key("delay"):
        delay = Gio.Settings.new_full(schema, None, None).get_uint("delay")
    return delay + _REPEAT_MARGIN_MS


def trigger(flags: int, code: str) -> str:
    """A combination in the portal's trigger format: "CTRL+ALT+SHIFT+e"."""
    return "+".join([name for mask, name in _TRIGGER_MODS if flags & mask] + [code])


def _remote_error(error) -> str:
    """The D-Bus error name of a failed call, or "" when it did not come from the other side."""
    if not Gio.DBusError.is_remote_error(error):
        return ""
    return Gio.DBusError.get_remote_error(error) or ""


class Pump:
    """The thread the portal is spoken to on. `bind(entries)` replaces the facade's per-hotkey
    `register`, and `answered(answers)`, set by the facade, takes what GNOME says later."""

    def __init__(self, apply, press):
        self._apply = apply
        self._press = press
        self.answered = lambda answers: None
        self._thread = None
        self._context = None
        self._loop = None
        self._alive = False
        self._ready = threading.Event()
        self._conn = None
        self._problem = ""            # why the portal cannot be used at all, for every shortcut
        self._gen = 0                 # counts binds, so an answer to an earlier one is dropped
        self._session = ""            # the open session's object path
        self._waiting = {}            # request path -> signal subscription id
        self._entries = {}            # portal id -> hotkey id, of the current bind
        self._last = {}               # portal id -> its last answer, kept across binds
        self._held = {}               # portal id -> when its last Activated came, in ms
        self._gap_ms = _REPEAT_DELAY_MS + _REPEAT_MARGIN_MS
        self._token = 0

    # -- the facade's interface ------------------------------------------------------------------
    def start(self) -> None:
        if self.running():
            return
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, name="hotkeys", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=10.0)

    def running(self) -> bool:
        return bool(self._alive and self._thread and self._thread.is_alive())

    def on_pump(self) -> bool:
        return self._thread is not None and threading.get_ident() == self._thread.ident

    def request_apply(self) -> None:
        self._later(self._apply)

    def stop(self) -> None:
        if not self.running():
            return
        self._later(self._finish)
        if not self.on_pump():
            self._thread.join(timeout=2.0)

    def unregister_all(self) -> None:
        """Close the session, which releases every key it holds, and forget its shortcuts."""
        self._gen += 1
        for sub in self._waiting.values():
            self._conn.signal_unsubscribe(sub)
        self._waiting.clear()
        self._entries.clear()
        self._held.clear()
        if self._session and self._conn is not None:
            self._close(self._session)
        self._session = ""

    def bind(self, entries) -> dict:
        """Ask for `entries`, [(hotkey id, command, description, flags, code)], in one session, and
        return {hotkey id: (problem, keys)} for what is known now. `keys` is (modifier ids, key
        name) as GNOME holds them, or None when that is not known. A shortcut whose answer has not
        come yet gives its last answer, which is right unless something changed meanwhile."""
        if self._problem:
            return {hk: (self._problem, None) for hk, *_rest in entries}
        if not entries:
            return {}
        out = {}
        holds = self._gnome_bindings()
        shortcuts = []
        for hk, command, description, flags, code in entries:
            mods = frozenset(m for m, _label, mask in MODIFIERS if flags & mask)
            held_by = holds.get((mods, _norm_key(code)))
            if held_by:
                out[hk] = (GNOME_HOLDS.format(label=held_by), None)
                continue
            trig = trigger(flags, code)
            portal_id = f"{command}|{trig}"
            self._entries[portal_id] = hk
            out[hk] = self._last.get(portal_id, ("", None))
            shortcuts.append((portal_id, {"description": GLib.Variant("s", description),
                                          "preferred_trigger": GLib.Variant("s", trig)}))
        if shortcuts:
            self._create_session(self._gen, shortcuts)
        return out

    # -- the thread ------------------------------------------------------------------------------
    def _run(self) -> None:
        self._context = GLib.MainContext.new()
        self._context.push_thread_default()
        self._loop = GLib.MainLoop.new(self._context, False)
        try:
            self._gap_ms = _repeat_gap_ms()
        except Exception as exc:
            diagnostics.event("hotkeys.repeat_delay_unread", str(exc))
        self._connect()
        self._alive = True
        try:
            self._apply()
        finally:
            self._ready.set()
        self._loop.run()
        self._alive = False
        if self._conn is not None:
            self._conn.close_sync(None)
            self._conn = None
        self._context.pop_thread_default()

    def _later(self, fn) -> None:
        """Run `fn` on the pump, after whatever it is doing now."""
        if not self.running():
            return
        def once(_data):
            try:
                fn()
            except Exception as exc:
                diagnostics.event("hotkeys.pump.failed", str(exc))
            return False

        source = GLib.idle_source_new()
        source.set_callback(once, None)
        source.attach(self._context)

    def _finish(self) -> None:
        self.unregister_all()
        self._loop.quit()

    def _connect(self) -> None:
        """Open the private connection and register the app id on it, or set `_problem`."""
        self._problem = ""
        try:
            address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
            self._conn = Gio.DBusConnection.new_for_address_sync(
                address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
                | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
        except GLib.Error as exc:
            diagnostics.event("hotkeys.portal.no_bus", exc.message)
            self._problem = NO_PORTAL
            return
        try:
            self._call(_PORTAL_PATH, _REGISTRY, "Register",
                       GLib.Variant("(sa{sv})", (APP_ID, {})))
        except GLib.Error as exc:
            remote = _remote_error(exc)
            diagnostics.event("hotkeys.portal.register_failed", exc.message, error=remote)
            if remote in ("org.freedesktop.DBus.Error.ServiceUnknown",
                          "org.freedesktop.DBus.Error.NameHasNoOwner"):
                self._problem = NO_PORTAL
                return
            # A portal older than the Registry identifies the app without it.
            if remote not in ("org.freedesktop.DBus.Error.UnknownMethod",
                              "org.freedesktop.DBus.Error.UnknownInterface",
                              "org.freedesktop.DBus.Error.UnknownObject"):
                self._problem = NOT_INSTALLED
                return
        for member, handler in (("Activated", self._on_activated),
                                ("Deactivated", self._on_deactivated),
                                ("ShortcutsChanged", self._on_changed)):
            self._conn.signal_subscribe(_PORTAL, _SHORTCUTS, member, _PORTAL_PATH, None,
                                        Gio.DBusSignalFlags.NONE, handler)

    def _call(self, path, interface, method, args):
        return self._conn.call_sync(_PORTAL, path, interface, method, args, None,
                                    Gio.DBusCallFlags.NONE, _CALL_TIMEOUT_MS, None)

    def _close(self, session: str) -> None:
        try:
            self._call(session, _SESSION, "Close", None)
        except GLib.Error as exc:
            diagnostics.event("hotkeys.portal.close_failed", exc.message)

    def _request(self, method, args_for, on_response, gen):
        """Call a portal method that answers through a Request object's Response signal, listening
        on the request's path BEFORE the call so the answer cannot come first."""
        self._token += 1
        token = f"accesscaster{self._token}"
        sender = self._conn.get_unique_name()[1:].replace(".", "_")
        path = f"{_PORTAL_PATH}/request/{sender}/{token}"

        def response(_conn, _sender, _path, _iface, _member, params):
            sub = self._waiting.pop(path, None)
            if sub is not None:
                self._conn.signal_unsubscribe(sub)
            code, results = params.unpack()
            on_response(gen, code, results)

        self._waiting[path] = self._conn.signal_subscribe(
            _PORTAL, _REQUEST, "Response", path, None, Gio.DBusSignalFlags.NONE, response)
        try:
            self._call(_PORTAL_PATH, _SHORTCUTS, method, args_for(token))
            return True
        except GLib.Error as exc:
            sub = self._waiting.pop(path, None)
            if sub is not None:
                self._conn.signal_unsubscribe(sub)
            remote = _remote_error(exc)
            diagnostics.event(f"hotkeys.portal.{method}_failed", exc.message, error=remote)
            if remote in ("org.freedesktop.DBus.Error.ServiceUnknown",
                          "org.freedesktop.DBus.Error.UnknownMethod",
                          "org.freedesktop.DBus.Error.UnknownInterface",
                          "org.freedesktop.DBus.Error.UnknownObject"):
                self._tell_all(NO_PORTAL)
            elif remote == "org.freedesktop.portal.Error.NotAllowed":
                self._tell_all(NOT_INSTALLED)
            else:
                self._tell_all(FAILED)
            return False

    def _create_session(self, gen, shortcuts) -> None:
        def args(token):
            return GLib.Variant("(a{sv})", ({
                "handle_token": GLib.Variant("s", token),
                "session_handle_token": GLib.Variant("s", f"{token}s")},))

        def created(gen, code, results):
            session = str(results.get("session_handle") or "")
            if gen != self._gen:
                if code == 0 and session:
                    self._close(session)
                return
            if code != 0 or not session:
                diagnostics.event("hotkeys.portal.session_refused", str(code))
                self._tell_all(FAILED)
                return
            self._session = session
            self._bind(gen, session, shortcuts)

        self._request("CreateSession", args, created, gen)

    def _bind(self, gen, session, shortcuts) -> None:
        def args(token):
            return GLib.Variant("(oa(sa{sv})sa{sv})", (
                session, shortcuts, "", {"handle_token": GLib.Variant("s", token)}))

        def bound(gen, code, results):
            if gen != self._gen:
                return
            if code != 0:
                # 1 is the user cancelling GNOME's window and 2 GNOME refusing; neither binds any.
                diagnostics.event("hotkeys.portal.bind_refused", str(code))
                self._tell_all(CANCELLED)
                return
            self._report(results.get("shortcuts") or [])

        self._request("BindShortcuts", args, bound, gen)

    # -- what GNOME says -------------------------------------------------------------------------
    def _gnome_bindings(self) -> dict:
        try:
            return gnome_keybindings()
        except Exception as exc:
            diagnostics.event("hotkeys.gnome_bindings_unread", str(exc))
            return {}

    def _tell_all(self, problem: str) -> None:
        answers = {hk: (problem, None) for hk in self._entries.values()}
        for portal_id in self._entries:
            self._last[portal_id] = (problem, None)
        self._deliver(answers)

    def _report(self, shortcuts) -> None:
        """Each shortcut of the current bind with the keys GNOME holds it on, from a Response or a
        ShortcutsChanged. A shortcut missing, or with no trigger, has no keys."""
        given = {sid: (data or {}).get("trigger_description") or "" for sid, data in shortcuts}
        holds = self._gnome_bindings()
        answers = {}
        for portal_id, hk in self._entries.items():
            keys = trigger_keys(given.get(portal_id, ""))
            if keys is None:
                answer = (NOT_ASSIGNED, None)
            else:
                mods, key = keys
                held_by = holds.get((frozenset(mods), _norm_key(KEY_CODES.get(key, key))))
                answer = (GNOME_HOLDS.format(label=held_by) if held_by else "", keys)
            self._last[portal_id] = answer
            answers[hk] = answer
        self._deliver(answers)

    def _deliver(self, answers) -> None:
        if not answers:
            return
        try:
            self.answered(answers)
        except Exception as exc:
            diagnostics.event("hotkeys.answer.failed", str(exc))

    def _on_changed(self, _conn, _sender, _path, _iface, _member, params):
        session, shortcuts = params.unpack()
        if session == self._session:
            self._report(shortcuts)

    def _on_activated(self, _conn, _sender, _path, _iface, _member, params):
        session, portal_id, stamp, _options = params.unpack()
        hk = self._entries.get(portal_id)
        if session != self._session or hk is None:
            return
        now = int(stamp) or int(time.monotonic() * 1000)
        last = self._held.get(portal_id)
        self._held[portal_id] = now
        if last is not None and 0 <= now - last <= self._gap_ms:
            return                            # a key repeat of the press already delivered
        try:
            self._press(hk)
        except Exception as exc:
            diagnostics.event("hotkeys.press.failed", portal_id, error=str(exc))

    def _on_deactivated(self, _conn, _sender, _path, _iface, _member, params):
        session, portal_id, _stamp, _options = params.unpack()
        if session == self._session:
            self._held.pop(portal_id, None)
