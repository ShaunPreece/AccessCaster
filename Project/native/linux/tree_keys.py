"""A wx.dataview tree's GtkTreeView, moved by GTK itself.

Right and Left are GTK's own keybinding signals here: GTK binds the bare keys to moving between
columns, and expands only on Shift and Right. A row is selected by GTK's cursor (`set_cursor`):
selecting it from wx leaves GTK's cursor behind, and the next arrow key moves from where the cursor
was, not from the row the screen reader just read."""
import ctypes

_gtk = ctypes.CDLL("libgtk-3.so.0")
_gobject = ctypes.CDLL("libgobject-2.0.so.0")
_gtk.gtk_bin_get_child.argtypes = [ctypes.c_void_p]
_gtk.gtk_bin_get_child.restype = ctypes.c_void_p
_gtk.gtk_tree_path_new_from_string.argtypes = [ctypes.c_char_p]
_gtk.gtk_tree_path_new_from_string.restype = ctypes.c_void_p
_gtk.gtk_tree_path_free.argtypes = [ctypes.c_void_p]
_gtk.gtk_tree_view_set_cursor.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                          ctypes.c_int]
_emit = _gobject.g_signal_emit_by_name


def _tree_view(window):
    """A wx.dataview control's GtkTreeView, inside its GtkScrolledWindow."""
    return _gtk.gtk_bin_get_child(int(window.GetGtkWidget()))


def expand(window, open_row: bool) -> bool:
    """Open, or close, the row at the cursor."""
    done = ctypes.c_int(0)
    _emit.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                      ctypes.POINTER(ctypes.c_int)]
    _emit(_tree_view(window), b"expand-collapse-cursor-row", 1, int(open_row), 0,
          ctypes.byref(done))
    return bool(done.value)


def to_parent(window) -> bool:
    """Move the cursor, and the selection, to the row's parent."""
    done = ctypes.c_int(0)
    _emit.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_int)]
    _emit(_tree_view(window), b"select-cursor-parent", ctypes.byref(done))
    return bool(done.value)


def set_cursor(window, indices) -> None:
    """Put GTK's cursor, and so the selection, on the row at `indices`: its position under each
    parent from the top, such as (1, 0) for the second branch's first page."""
    path = _gtk.gtk_tree_path_new_from_string(":".join(str(i) for i in indices).encode())
    try:
        _gtk.gtk_tree_view_set_cursor(_tree_view(window), path, None, 0)
    finally:
        _gtk.gtk_tree_path_free(path)
