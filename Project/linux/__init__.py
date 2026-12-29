"""Linux's half of the platform interface in the app's top-level modules. Each module here is
chosen by the top-level module of the same name, which documents the interface it implements.
The window's own half is `native/linux/`.

A module whose docstring opens "A STAND-IN" does nothing yet: it lets the app start on Linux and
reports every feature it stands in for as missing, rather than pretending it worked.
"""

# The app's id on the desktop: its installed `.desktop` file's name, the window's Wayland app id
# (the program name, `linux.tray`), and who the shortcuts portal grants keys to (`linux.hotkeys`).
APP_ID = "io.github.ShaunPreece.AccessCaster"
