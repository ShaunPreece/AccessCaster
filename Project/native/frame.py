"""The main window: the Categories tree on the left, the selected page on the right.

Keys (on a Mac, Control is the Control key and Command takes Alt's place):
    F6                         move between the tree and the page
    Ctrl+Tab, Ctrl+Shift+Tab   the next or previous page in the same section, or inside a page
                               with tabs, the next or previous tab
    Alt+1 to Alt+9             jump to a section
    F5                         read the current section from the desk again
    F12                        check for a new version of AccessCaster
    Command+W                  close the window, on a Mac
    Command+[, Command+]       the previous or next page or tab, on a Mac, as in Claudio

macOS takes Control+Tab for its own focus movement before any key event reaches the window, so on
a Mac the two page keys are items in a Go menu, whose key equivalents are seen first.

Arrowing the tree shows each page and leaves the focus in the tree. Selecting a section that has
pages shows its first page.

The window belongs to the tray (`tray.TrayApp`), which runs the service. Closing it hides it, and
the tray shows it again with `present`; only Quit destroys it. With
`app_settings_actions.keep_in_tray` off, closing asks the tray to quit (`quit_app`).
"""
import sys

import wx

import app_settings_actions
import app_updates
import device_page
import firmware_auto
import rode_app
import rode_follow
from native import a11y, announce
from native.app_settings_section import AppSettingsSection
from native.backups_section import BackupsSection
from native.callme_section import CallMeSection
from native.calls import call
from native.category_tree import HINT as TREE_HINT, CategoryTree
from native.channels_section import ChannelsSection
from native.desk_state import DeskState
from native.dialogs import modal_dialogs
from native.device_section import DeviceSection
from native.help_section import HelpSection
from native.pads_section import PadsSection
from native.pages import Speaker, dip, gap
from native.recording_section import RecordingSection
from native.routing_section import RoutingSection

# wx reads Command as MOD_CONTROL on macOS, where Command+Tab is the system's app switcher and
# Option+digit types a character, so pages step on the real Control key (MOD_RAW_CONTROL, the same
# key as MOD_CONTROL on Windows) and sections take Command+digit there.
SECTION_MOD = wx.MOD_CONTROL if sys.platform == "darwin" else wx.MOD_ALT
PAGE_MOD = wx.MOD_RAW_CONTROL
# Command+W closes a window in every Mac app; wx only gives it one through a menu.
CLOSE_ON_COMMAND_W = sys.platform == "darwin"
# A GTK tab control moves the focus out of itself on Control+Tab, where Windows' switches tabs. So
# on Linux the window switches them, and puts the focus on the tab, which reads the tab's name.
TABS_ON_CONTROL_TAB = sys.platform == "linux"
# Control+Q quits a GNOME app. With no icon on Linux, the window is the only place to quit from.
QUIT_ON_CONTROL_Q = sys.platform == "linux"

# The sections in tree order, which is also their SECTION_MOD+digit.
SECTIONS = [
    ChannelsSection,
    RoutingSection,
    PadsSection,
    RecordingSection,
    CallMeSection,
    BackupsSection,
    DeviceSection,
    AppSettingsSection,
    HelpSection,
]


APP_TITLE = "AccessCaster"
NO_DESK_TITLE = f"{APP_TITLE}, no desk connected"


def absent_title(audio_only):
    """The title while no desk can be controlled: `audio_only` is the desk's name when its USB 2
    half alone is connected (`rcp_hid.audio_only_name`)."""
    return f"{APP_TITLE}, {audio_only}, audio only" if audio_only else NO_DESK_TITLE


class MainFrame(Speaker, wx.Frame):
    def __init__(self, quit_app):
        # No window exists yet to scale by, so by the primary display.
        super().__init__(None, title=APP_TITLE,
                         size=wx.Window.FromDIP(wx.Size(980, 680), None))
        self._quit_app = quit_app
        a11y.follow_labels(wx.GetApp())
        root = wx.Panel(self)
        # A static text created just before a control names it, the standard Win32 labelling.
        tree_label = wx.StaticText(root, label="Categories")
        self.tree = CategoryTree(root, self._on_select, self.say)
        a11y.describe(self.tree, TREE_HINT)
        # The pages share one host and are shown and hidden directly. wx.Simplebook would do the
        # same job, but it moves the focus into each page it switches to, which pulls focus out of
        # the tree on every arrow press.
        self.host = wx.Panel(root)
        self.host.SetSizer(wx.BoxSizer(wx.VERTICAL))
        self._shown = None

        # Never shown: the window the screen-reader notifications are raised from.
        sink = wx.StaticText(root, label="", size=(1, 1))
        self._notifier = announce.Notifier(sink, APP_TITLE)

        self.desk = DeskState(self)
        self.desk.subscribe(self._desk_event)
        self.sections = [section(self) for section in SECTIONS]
        for section in self.sections:
            self._place_built(section)
            self.tree.add_branch(section.title, section.pages)

        left = wx.BoxSizer(wx.VERTICAL)
        left.Add(tree_label, 0, wx.BOTTOM, gap(4))
        left.Add(self.tree, 1, wx.EXPAND)
        left.SetMinSize(dip(self, 260))
        outer = wx.BoxSizer(wx.HORIZONTAL)
        outer.Add(left, 0, wx.EXPAND | wx.ALL, gap(8))
        outer.Add(self.host, 1, wx.EXPAND | wx.ALL, gap(8))
        outer.Add(sink, 0)
        root.SetSizer(outer)
        # The desk summary (DeviceSection): a native status bar, which a screen reader reads on
        # demand and does not speak as it changes. Without wx's default ellipsizing, which hands the
        # native control a copy cut to the window's width, and that copy is what SB_GETTEXT, and so
        # the screen reader, returns.
        self.status = self.CreateStatusBar(style=wx.STB_SIZEGRIP | wx.FULL_REPAINT_ON_RESIZE)
        self.status.SetStatusText("Reading the desk.")

        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        if sys.platform == "darwin":
            self._install_go_menu()
        # The control that had the focus when the window last went to the back.
        self._last_focus = None
        self.Bind(wx.EVT_CLOSE, self._on_close)
        self.Bind(wx.EVT_ACTIVATE, self._on_activate)
        self.tree.select(0)
        self._fit_to_screen()

    def _fit_to_screen(self):
        """Keep the whole window on its display. NVDA+End finds the status bar at the window's
        bottom-left corner; on a display shorter than the window that corner is under the taskbar,
        and NVDA falls back to its own copy of the bottom line, which keeps the tail of longer text
        drawn there before."""
        index = wx.Display.GetFromWindow(self)
        area = wx.Display(index if index != wx.NOT_FOUND else 0).GetClientArea()
        width = min(self.GetSize().width, area.width)
        height = min(self.GetSize().height, area.height)
        self.SetSize(area.x + (area.width - width) // 2, area.y + (area.height - height) // 2,
                     width, height)

    # ---- the service -----------------------------------------------------------------------

    def start(self):
        """The service is up: read the device status, then let each section read the desk. The
        device status publishes the desk's hardware id, which every per-desk setting is filed
        under."""
        call(self, device_page.read_status, done=self._started)

    def _started(self, _reply):
        self.desk.start()
        for section in self.sections:
            if hasattr(section, "start"):
                section.start()

    def desk_rewritten(self):
        """A job has put the whole desk back (a restore, a factory reset): the desk state, and every
        section that reads the desk for itself, read it again."""
        self.desk.refresh()
        for section in self.sections:
            if hasattr(section, "read"):
                section.read()

    def go_to(self, route, key):
        """Show the page `key` of the section `route`, and move the focus into it. Nothing names
        the page on the way in, so the control that calls this names it ("Go to Wireless
        connections")."""
        index = next(i for i, s in enumerate(self.sections) if s.route == route)
        self.tree.select(index, key)
        self._focus_page()

    def reread(self, route):
        """Read the section `route` again, after a change made outside the window."""
        next(s for s in self.sections if s.route == route).refresh(False)

    def _on_activate(self, event):
        event.Skip()
        if event.GetActive():
            wx.CallAfter(self._activated)
        else:
            focus = wx.Window.FindFocus()
            if focus is not None and focus is not self and self.IsDescendant(focus):
                self._last_focus = focus

    def _activated(self):
        # Another program forcing this window to the front (SetForegroundWindow) activates it
        # even while a dialog has it disabled, unlike Alt+Tab, and the focus is then nowhere:
        # hand it to the dialog in front.
        shown = modal_dialogs()
        if shown:
            shown[-1].Raise()
            return
        self._restore_focus()
        if rode_app.is_open():
            # Back from RODE's app, most likely: what it changed, which the desk never pushes, is
            # read now (`rode_follow.read_now`).
            call(self, rode_follow.read_now)
        self.ask_waiting()

    def ask_waiting(self):
        """Ask what the start-up checks found and have not asked yet: the app's own update, else the
        desk's firmware. One question at a time and never over another dialog; the window coming
        back to the front when a dialog closes asks the next."""
        if modal_dialogs():
            return
        if app_updates.take_request():
            self.check_updates()
        elif firmware_auto.take_ask():
            self.install_firmware()

    def check_updates(self):
        for section in self.sections:
            if hasattr(section, "check_updates"):
                section.check_updates()

    def install_firmware(self):
        """Device > Hardware, and its install question."""
        self.go_to("status", "hardware")
        for section in self.sections:
            if hasattr(section, "install_firmware"):
                section.install_firmware()

    def say(self, text, recent=False):
        # A closed window says nothing: the user has left it.
        if self.IsShown():
            self._notifier.say(text, recent)

    def _desk_event(self, event, reply):
        """The title names the desk while one is connected, and says when none can be reached: it is
        what the screen reader's read-title command and Alt+Tab give, from anywhere. The status bar
        says why."""
        if event == "read" and reply.get("ok"):
            name = reply.get("device_name")
            title = f"{APP_TITLE}, {name}" if name else APP_TITLE
        elif event == "read":
            title = absent_title(reply.get("audio_only"))
        elif event == "absent":
            title = absent_title(reply)
        elif event == "lost":
            title = NO_DESK_TITLE
        else:
            return
        if self.GetTitle() != title:
            self.SetTitle(title)

    def set_status(self, text):
        if self.status.GetStatusText() != text:
            self.status.SetStatusText(text)

    # ---- the tree --------------------------------------------------------------------------

    def _place_built(self, section):
        for page in section.pages:
            if page.built:
                self._place(page.window)

    def pages_changed(self, section):
        """Rebuild `section`'s branch, keeping the selection on the same page where it survives."""
        self._place_built(section)
        self.tree.set_pages(self.sections.index(section), section.pages)

    def _on_select(self, page):
        # The tree changes selection as its items are deleted on close.
        if not self or self.IsBeingDeleted():
            return
        self._show(page)

    def _place(self, window):
        """Put a page's window in the host, hidden, once."""
        if window.GetContainingSizer() is None:
            window.Hide()
            self.host.GetSizer().Add(window, 1, wx.EXPAND)

    def _show(self, page):
        # On macOS a wx.Notebook takes the focus as its first tab is added and as its tab is
        # changed, even in a hidden page, then loses it altogether as the next tab is hidden. A
        # window with no focused control gets no keys, so the arrows would stop in the tree.
        focus = wx.Window.FindFocus()
        window = page.window
        if window is self._shown:
            return
        self._place(window)
        if hasattr(window, "before_show"):
            window.before_show()
        if focus and wx.Window.FindFocus() is not focus:
            focus.SetFocus()
        self.host.Freeze()
        if self._shown:
            self._shown.Hide()
        # While the window is closed its page stays hidden too; `present` shows it.
        window.Show(self.IsShown())
        self._shown = window
        self.host.Layout()
        self.host.Thaw()

    # ---- keys ------------------------------------------------------------------------------

    def _focus_page(self):
        # NavigateIn does not reach controls that sit inside a group box.
        target = self._first_focusable(self._shown) if self._shown else None
        if target:
            target.SetFocus()

    def _restore_focus(self):
        """Put the focus back where it was when the window went to the back, else on the tree.
        macOS opens and reopens a wx window with the focus on no control at all, so Tab does
        nothing until something is clicked."""
        focus = wx.Window.FindFocus()
        if focus is not None and focus is not self and self.IsDescendant(focus):
            return
        last = self._last_focus
        if last and last.IsShownOnScreen() and last.IsEnabled():
            last.SetFocus()
        else:
            self.tree.SetFocus()

    def _tabs(self):
        """The page tab control holding the focus, where Ctrl+Tab steps its tabs, or None."""
        window = wx.Window.FindFocus()
        while window is not None and window is not self:
            if isinstance(window, wx.Notebook):
                return window
            window = window.GetParent()
        return None

    def _install_go_menu(self):
        go = wx.Menu()
        forward = go.Append(wx.ID_ANY, "Next page or tab\tRawCtrl+Tab")
        back = go.Append(wx.ID_ANY, "Previous page or tab\tRawCtrl+Shift+Tab")
        window = wx.Menu()
        # Handled by the app, as in the menu bar shown while the window is closed.
        window.Append(wx.ID_EXIT, f"Quit {APP_TITLE}\tCtrl+Q")
        bar = wx.MenuBar()
        bar.Append(go, "&Go")
        bar.Append(window, "&Window")
        self.SetMenuBar(bar)
        self.Bind(wx.EVT_MENU, lambda _event: self._page_key(1), forward)
        self.Bind(wx.EVT_MENU, lambda _event: self._page_key(-1), back)

    def _page_key(self, step):
        """Ctrl+Tab (step 1) or Ctrl+Shift+Tab (step -1): the next or previous tab when the focus
        is in a page's tabs, else the next or previous page of the section."""
        tabs = self._tabs()
        if tabs is not None:
            tabs.AdvanceSelection(step > 0)
            return
        in_tree = self.tree.has_focus()
        self._step_page(step)
        if in_tree:
            # Selecting a row from a menu leaves the macOS outline without the focus, and a window
            # with no focused control gets no keys at all, so it is handed back once the page shows.
            wx.CallAfter(self.tree.SetFocus)

    def _first_focusable(self, window):
        for child in window.GetChildren():
            if not child.IsShown() or not child.IsEnabled():
                continue
            if child.AcceptsFocus() and not isinstance(child, wx.Panel):
                return child
            found = self._first_focusable(child)
            if found:
                return found
        return None

    def _step_page(self, step):
        # A selected section stands for its first page, which is also the first one under it.
        branch, page = self.tree.selected()
        siblings = self.tree.pages(branch) if branch is not None else []
        if not siblings:
            return
        index = next(i for i, s in enumerate(siblings) if s is page)
        in_page = not self.tree.has_focus()
        self.tree.select(branch, siblings[(index + step) % len(siblings)].key)
        if in_page:
            self._focus_page()

    def _on_key(self, event):
        key, mods = event.GetKeyCode(), event.GetModifiers()
        if key == wx.WXK_F6 and mods == wx.MOD_NONE:
            if self.tree.has_focus():
                self._focus_page()
            else:
                self.tree.SetFocus()
            return
        if key == wx.WXK_F5 and mods == wx.MOD_NONE:
            section = self.sections[self.tree.selected()[0]]
            if hasattr(section, "refresh"):
                section.refresh(True)
            return
        if key == wx.WXK_F12 and mods == wx.MOD_NONE:
            self.check_updates()
            return
        if key == wx.WXK_TAB and mods in (PAGE_MOD, PAGE_MOD | wx.MOD_SHIFT):
            tabs = self._tabs()
            if tabs is None:
                self._step_page(-1 if mods & wx.MOD_SHIFT else 1)
                return
            if TABS_ON_CONTROL_TAB:
                tabs.AdvanceSelection(not mods & wx.MOD_SHIFT)
                tabs.SetFocus()
                return
            # A page's tabs take Ctrl+Tab themselves on Windows; on a Mac the Go menu has it.
        if (sys.platform == "darwin" and mods == wx.MOD_CONTROL
                and key in (ord("["), ord("]"))):
            self._page_key(1 if key == ord("]") else -1)
            return
        if CLOSE_ON_COMMAND_W and key == ord("W") and mods == wx.MOD_CONTROL:
            self.Close()
            return
        if QUIT_ON_CONTROL_Q and key == ord("Q") and mods == wx.MOD_CONTROL:
            wx.CallAfter(self._quit_app)
            return
        if mods == SECTION_MOD and ord("1") <= key <= ord("9"):
            index = key - ord("1")
            if index < len(self.sections):
                self.tree.select(index)
                self.tree.SetFocus()
                return
        event.Skip()

    # ---- open and closed --------------------------------------------------------------------

    def present(self):
        """Show the window as it was closed. The page goes first, so that activating the window
        puts the focus back on the control it was on."""
        if self._shown and not self._shown.IsShown():
            self._shown.Show()
            self.host.Layout()
        if self.IsIconized():
            self.Iconize(False)
        self.Show()

    def _on_close(self, event):
        if event.CanVeto():
            if not app_settings_actions.keep_in_tray():
                # Quit closes the window with force, which comes back here unvetoable.
                event.Veto()
                wx.CallAfter(self._quit_app)
                return
            # To the tray. The window goes first, so Windows records where the focus was as it
            # deactivates; hiding the page then stops its polls (CallMe, the driver line, the
            # recording clock), which start and stop with their page's EVT_SHOW.
            event.Veto()
            self.Hide()
            if self._shown:
                self._shown.Hide()
            return
        self.desk.stop()
        self._notifier.close()
        event.Skip()
