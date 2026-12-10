"""ATK, reached from a wx window: the accessible object GTK serves for it to AT-SPI.

wx implements wx.Accessible on Windows only, so on GTK a control's accessibility is changed on
GTK's own object. `wx.Window.GetGtkWidget()` is the window's outer GtkWidget; GetHandle is an X
window id there, never a widget, and GTK given one crashes. A wx control that scrolls (a tree, a
multi-line text) is a GtkScrolledWindow around the widget that takes the focus, and the screen
reader reads that inner widget, so `accessible` answers for it.

Everything here runs on the wx thread: GTK is not thread-safe.
"""
import ctypes

_gtk = ctypes.CDLL("libgtk-3.so.0")
_atk = ctypes.CDLL("libatk-1.0.so.0")
_gobject = ctypes.CDLL("libgobject-2.0.so.0")

_gtk.gtk_widget_get_accessible.argtypes = [ctypes.c_void_p]
_gtk.gtk_widget_get_accessible.restype = ctypes.c_void_p
_gtk.gtk_bin_get_child.argtypes = [ctypes.c_void_p]
_gtk.gtk_bin_get_child.restype = ctypes.c_void_p
_gtk.gtk_scrolled_window_get_type.restype = ctypes.c_size_t
_gobject.g_type_check_instance_is_a.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
_gobject.g_type_check_instance_is_a.restype = ctypes.c_int
_gobject.g_signal_emit_by_name.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
_atk.atk_object_set_name.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
_atk.atk_object_set_description.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
_atk.atk_object_set_role.argtypes = [ctypes.c_void_p, ctypes.c_int]
_atk.atk_role_for_name.argtypes = [ctypes.c_char_p]
_atk.atk_role_for_name.restype = ctypes.c_int
_atk.atk_get_root.restype = ctypes.c_void_p

_SCROLLED_WINDOW = _gtk.gtk_scrolled_window_get_type()


def _widget(window):
    """The GtkWidget a screen reader reads for `window`."""
    widget = int(window.GetGtkWidget())
    if _gobject.g_type_check_instance_is_a(widget, _SCROLLED_WINDOW):
        widget = _gtk.gtk_bin_get_child(widget) or widget
    return widget


def accessible(window):
    """`window`'s AtkObject, as a pointer."""
    return _gtk.gtk_widget_get_accessible(_widget(window))


def set_name(window, name):
    _atk.atk_object_set_name(accessible(window), name.encode())


def set_description(window, description):
    _atk.atk_object_set_description(accessible(window), description.encode())


def set_role(window, role_name):
    """`role_name` as ATK spells it, such as "slider"."""
    role = _atk.atk_role_for_name(role_name.encode())
    if role:
        _atk.atk_object_set_role(accessible(window), role)


def announce(text, window=None):
    """Ask the screen reader to speak `text`: ATK's announcement signal, AT-SPI's
    object:announcement. Raised on `window`'s object, or on the application's own when there is no
    window, which needs none to be open."""
    source = accessible(window) if window is not None else _atk.atk_get_root()
    if source:
        _gobject.g_signal_emit_by_name(source, b"announcement", text.encode())
