"""
AccessCaster - the output mixes on the Routing page: each output's mode and Custom sub-mix (each
source muted, linked to its fader with an offset, or unlinked at a level of its own), and mix
schemes, the whole matrix saved under a name. The matrix's layout per desk is devices.py
(MatrixSpec), its writes rcp_transfer.py, and a scheme's format and apply routing_schemes.py; this
module owns the gate, the HID lock and the wording.
"""

from __future__ import annotations

import announcer
import channels
import desk_access
import desk_model
import devices
import rcp_read
import rcp_transfer
import routing_schemes
import wording
from desk_labels import CUSTOM, MAIN_MIX, MIX_MINUS, OUTPUT_MODE_LABEL
from paths import safe_name

# ----------------------------------------------------------------------------
# Output mix matrix (the Routing > Custom cross-points), RODECASTER_PROTOCOL.txt section 5. Each
# output has a mode (OUTPUT_MODE_LABEL); under Custom, each source can be excluded from that
# output. The per-device source/output LABEL maps live in devices.py (MatrixSpec.sources /
# .outputs), so the screen adapts to the connected desk; the confirmed-index write guard lives in
# rcp_transfer.
# ----------------------------------------------------------------------------

# --- Device-aware matrix helpers: the routing screen shows the CONNECTED desk's real
# sources/outputs (source code 2 = "Headset" on the Duo, "Mic 3" on the Pro II). Writes are gated
# on the "matrix_write" cap.
def active_matrix():
    return devices.get_active_device().matrix


def _matrix_output(idx: int):
    return next((o for o in active_matrix().outputs if o["index"] == idx), None)


def _matrix_source(idx: int):
    return next((s for s in active_matrix().named_sources if s["index"] == idx), None)


def write_gate():
    """Cross-point writes. Both the Pro II and the Duo have this cap today; a device whose
    cross-point selector is not verified keeps its matrix read-only rather than writing blind."""
    return desk_access.cap_gate("matrix_write", lambda name:
                     f"Changing output mixes is not enabled on the {name} yet, so the routing "
                     f"matrix is read-only here.")


def matrix_model(vec) -> dict:
    """The layout of the output mix matrix for the UI, for the CONNECTED device and the fader layout
    `vec`: a stereo pair linked there is a source in place of its two mics. A source's `carries`
    are the codes heard through it, a pair's two mics or its own."""
    m = active_matrix()
    outputs = m.outputs
    sources = m.shown_sources(channels.usb_expanded(), vec)
    read_only = write_gate() is not None
    # The read-only variant of this note reaches a desk without the cap, instead of the page
    # promising writes it cannot do.
    # ONE LINE. Do not explain Main Mix, Mix Minus and Custom here, and do not claim the source list
    # shows the unit's real current mix: that list is hidden on anything but Custom, because outside
    # Custom it shows stored cross-points the engine ignores. What each mix means is said per output,
    # about the one selected; the long version lives in Help.
    note = "Each output carries its own mix. Pick an output to see and change it."
    if read_only:
        note = ("This shows each output's live mix on this device. Changing the mix is not "
                "enabled here yet, so these controls are read-only.")
    return {
        "outputs": [{"key": o["key"], "index": o["index"], "label": o["label"],
                     "modes": [[m, OUTPUT_MODE_LABEL[m]] for m in (MAIN_MIX, MIX_MINUS, CUSTOM)
                               if m != MIX_MINUS or o["mixminus"]]}
                    for o in outputs],
        "sources": [{"key": s["key"], "index": s["index"], "label": s["label"],
                     "carries": list(s.get("pair") or (s["index"],))} for s in sources],
        "read_only": read_only,
        "note": note,
    }


def action_set_output_mode(output_index: int, mode: int) -> dict:
    gate = write_gate()
    if gate is not None:
        return gate
    out = _matrix_output(output_index)
    if out is None:
        return {"ok": False, "message": f"Output {output_index} is not valid."}
    if mode not in OUTPUT_MODE_LABEL:
        return {"ok": False, "message": f"Mode {mode} is not valid."}
    with desk_access.hid_lock:
        rcp_transfer.set_output_routing(output_index, mode)
    return {"ok": True, "message": f"{out['label']} set to {OUTPUT_MODE_LABEL[mode]}."}


def action_set_cross_point(output_index: int, source_index: int, excluded: bool) -> dict:
    """Mute (exclude) or unmute one source in one output's Custom mix, the third state of the
    desk's link button. Unmuting brings the source back linked to its fader with no offset. The
    output should be in Custom mode first (use the mode control)."""
    gate = write_gate()
    if gate is not None:
        return gate
    try:
        with desk_access.hid_lock:
            rcp_transfer.set_cross_point_excluded(output_index, source_index, excluded)
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    src, out = _cross_point_names(output_index, source_index)
    linked = "" if _off_faders(source_index) else ", linked to the main mix"
    return {"ok": True, "message": (f"{src} muted in {out}." if excluded
                                    else f"{src} unmuted in {out}{linked}.")}


def _off_faders(source_index: int) -> bool:
    """Whether the source is on no fader, where the desk ignores a link or unlink request."""
    vec = desk_model.strip_vector()
    return vec is not None and source_index not in vec


def _cross_point_names(output_index: int, source_index: int) -> tuple[str, str]:
    out = _matrix_output(output_index)
    src = _matrix_source(source_index)
    return (src["label"] if src else "source"), (out["label"] if out else "output")


def action_set_cross_point_link(output_index: int, source_index: int, linked: bool) -> dict:
    """Link one source in one Custom output to its main mix fader, or unlink it so its level there
    is its own. Linking clears any offset, as on the desk's own screen."""
    gate = write_gate()
    if gate is not None:
        return gate
    if _off_faders(source_index):
        src, _out = _cross_point_names(output_index, source_index)
        return {"ok": False, "message": (f"{src} is not on a fader, and the desk can only link or "
                                         "unlink a source that is on one.")}
    try:
        with desk_access.hid_lock:
            rcp_transfer.set_cross_point_linked(output_index, source_index, bool(linked))
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    src, out = _cross_point_names(output_index, source_index)
    return {"ok": True, "message": (f"{src} in {out} linked to the main mix." if linked
                                    else f"{src} in {out} unlinked: its level there is its own.")}


def action_set_linked_level(output_index: int, source_index: int, pct: int, anchor: float) -> dict:
    """A linked source's level in one Custom output, in percent, as RODE's own screen sets it: the
    difference from its fader's position `anchor` (0..1) becomes its offset, which it keeps as the
    fader moves."""
    gate = write_gate()
    if gate is not None:
        return gate
    offset = int(pct) / 100 - float(anchor)
    try:
        with desk_access.hid_lock:
            rcp_transfer.set_cross_point_offset(output_index, source_index, offset, float(anchor))
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    announcer.mark_self_write(("fader", int(source_index)))
    src, out = _cross_point_names(output_index, source_index)
    return {"ok": True, "message": (f"{src} level in {out} set to {int(pct)} percent, "
                                    f"{offset_words(round(offset * 100))}.")}


def action_set_cross_point_level(output_index: int, source_index: int, pct: int) -> dict:
    """An unlinked source's own level in one Custom output, in percent, 0 to 100."""
    gate = write_gate()
    if gate is not None:
        return gate
    try:
        with desk_access.hid_lock:
            rcp_transfer.set_cross_point_level(output_index, source_index, int(pct) / 100)
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    announcer.mark_self_write(("fader", int(source_index)))
    src, out = _cross_point_names(output_index, source_index)
    return {"ok": True, "message": f"{src} level in {out} set to {int(pct)} percent."}


def offset_words(pct: int) -> str:
    """A linked source's offset from its fader, as spoken: "10 percent below its fader", "at its
    fader"."""
    pct = int(pct)
    if pct == 0:
        return "at its fader"
    return f"{abs(pct)} percent {'above' if pct > 0 else 'below'} its fader"


# ----------------------------------------------------------------------------
# MIX SCHEMES: the output-mix matrix saved under a name. The format, the capture, the built-ins and
# the writes all live in routing_schemes.py; these wrappers own the HID lock and the wording.
#
# The two Chat presets are BUILT-IN SCHEMES rather than buttons of their own, so there is one apply
# path, and "Chat back to normal" writes Chat's real normal state (mix minus) rather than a Main Mix
# that only looks like it.
# ----------------------------------------------------------------------------

def _apply_scheme(scheme: dict, label: str) -> dict:
    """Gate, lock, write, and say what happened in one sentence. Shared by every entry point: the
    dropdown, the built-ins and the "Reset all output mixes" button."""
    gate = write_gate()
    if gate is not None:
        return gate
    try:
        with desk_access.hid_lock:
            # Our own writes come back on the push stream as mixLevelWithAnchor on the SOURCE, which
            # the announcer speaks as a fader move - a full-desk scheme would otherwise narrate a
            # hundred of them over the top of the page's own reply. Marked per write because the
            # suppression window is 1.5s and this can run for ten.
            res = routing_schemes.apply(
                scheme, on_source_write=lambda si: announcer.mark_self_write(("fader", int(si))))
    except Exception as exc:
        return {"ok": False, "message": f"Could not apply the mix preset: {exc}"}
    outs = res["outputs"]
    if not outs:
        return {"ok": False,
                "message": (f"{label} names no output this device has, so nothing was changed."
                            + (f" Not on this device: {wording.join_and(res['skipped'])}."
                               if res["skipped"] else ""))}
    msg = f"Applied {label} to {wording.count(len(outs), 'output')}"
    msg += ": " + wording.join_and(outs) + "."
    if res["skipped"]:
        msg += (f" Skipped {wording.count(len(res['skipped']), 'part')} this device does not have: "
                f"{wording.join_and(res['skipped'])}.")
    if res["unset"]:
        msg += (f" {wording.join_and(res['unset'])} "
                f"{wording.plural(len(res['unset']), 'is', 'are')} not on a fader, so the desk "
                f"would not take the level this preset sets.")
    if res["failed"]:
        msg += (f" {wording.count(res['failed'], 'write')} failed, so check the mix before you go "
                f"on air.")
    return {"ok": res["ok"], "message": msg, "outputs": outs, "skipped": res["skipped"],
            "failed": res["failed"]}


def read_routing_schemes() -> dict:
    """What the Output mixes page's Mix preset list offers on this desk: the built-ins, then the
    saved schemes.

    Each entry carries its own DESCRIPTION so the page can say what a scheme would do before it is
    applied, without a second read. A saved scheme's description is worked out from the file
    (routing_schemes.describe) rather than stored in it, so it can never describe a desk it no
    longer matches."""
    read_only = write_gate() is not None
    # Read once for the whole list: the source count in every description is against the rows the
    # grid is showing right now, and the mode cannot change mid-loop in any way that matters.
    expanded = channels.usb_expanded()
    saved = []
    for name in routing_schemes.list_names():
        loaded = routing_schemes.load(name)
        if not loaded.get("ok"):
            continue
        s = loaded["scheme"]
        saved.append({"name": name,
                      "description": routing_schemes.describe(s, expanded=expanded),
                      "scope": routing_schemes.scope_text(s),
                      "device_name": s.get("device_name"),
                      "saved_at": s.get("saved_at")})
    note = ("The output mixes saved under a name: which sources each output carries, and at what "
            "level. Pick one and choose Apply. Not a profile: it never touches your channels, "
            "processing or pads.")
    if read_only:
        note = ("Changing output mixes is not enabled on this device yet, so mix presets cannot be "
                "saved or applied here.")
    return {"ok": True, "read_only": read_only, "note": note,
            "builtins": [{"id": b["id"], "name": b["name"], "description": b["description"],
                          "scope": routing_schemes.scope_text(b["scheme"]),
                          "destructive": b["destructive"]}
                         for b in routing_schemes.builtins(vec=desk_model.strip_vector())],
            "saved": saved}


def action_apply_routing_scheme(name: str, builtin: bool = False) -> dict:
    """Apply a built-in (by id) or a saved scheme (by name). Built-ins are addressed by ID and never
    by name, so a saved scheme called "Everything normal" cannot shadow the real one."""
    if builtin:
        b = routing_schemes.builtin(name)
        if b is None:
            return {"ok": False, "message": f"There is no built-in mix preset {name}."}
        return _apply_scheme(b["scheme"], b["name"])
    loaded = routing_schemes.load(name)
    if not loaded.get("ok"):
        return loaded
    return _apply_scheme(loaded["scheme"], loaded["safe"])


def action_save_routing_scheme(name: str, output: str = "") -> dict:
    """Save the desk's CURRENT output mixes under a name. One model read under the lock, no writes.

    `output` is an output KEY and makes a ONE-OUTPUT preset, the shape the built-in Chat presets
    have: applying it later writes that output and leaves every other mix alone. Empty means every
    output, the default.

    Overwriting an existing scheme is allowed and deliberate (unlike the as-found baseline, a scheme
    is cheap to re-take), but the page asks first so it is never a surprise."""
    safe = safe_name(name)
    if not safe:
        return {"ok": False, "message": "A mix preset name must be 1 to 40 letters, digits, "
                                        "spaces, dashes or underscores."}
    try:
        with desk_access.hid_lock:
            blob = rcp_read.read_model_stable()
    except Exception as exc:
        return {"ok": False, "message": f"Could not read the output mixes: {exc}"}
    cap = routing_schemes.capture(safe, blob, only=output)
    if not cap.get("ok"):
        return cap
    res = routing_schemes.save(safe, cap["scheme"])
    if not res.get("ok"):
        return res
    return {"ok": True, "name": safe,
            "message": (f"Saved the mix preset {safe}. "
                        f"{routing_schemes.describe(cap['scheme'], expanded=channels.usb_expanded())}")}


def action_delete_routing_scheme(name: str) -> dict:
    """Delete a saved scheme. Pure file work: no device access and no lock."""
    return routing_schemes.delete(name)


def action_reset_all_outputs() -> dict:
    """Reset EVERY output mix on the desk: put each output back to its default mode (devices.py,
    MatrixSpec.outputs default_mode), then re-include and re-link every source on it.

    A wider sweep than setting one output back to Main Mix. It exists because a hand-set level
    silently breaks channel Mute: a mute only reaches cross-points that follow the fader, so an
    output with that source unlinked keeps carrying it and you still hear a muted mic in your own
    cans.

    The default modes match a factory-reset desk (the comment on devices.PRO2_MATRIX_OUTPUTS).
    Every write is reversible and read-back verifiable, and the UI asks first, naming a saved
    profile as the way back.

    THIS IS THE "Everything normal" BUILT-IN MIX SCHEME, applied through the one scheme path
    (routing_schemes.apply). The button stays because it is where people look for it and it carries
    its own confirmation, but there is no second copy of the sweep to drift."""
    b = routing_schemes.builtin(routing_schemes.BUILTIN_NORMAL)
    assert b is not None                # `builtins` lists it for every desk
    return _apply_scheme(b["scheme"], b["name"])


def apply_matrix(routing: dict) -> dict:
    """Re-apply a profile's output mix matrix. CALLER HOLDS THE HID LOCK. Returns
    {applied, failed, skipped}. Skips cleanly for one saved while the matrix was unreadable (a
    phone caller).

    `mix_scheme` is the WHOLE matrix, keyed by name, applied through routing_schemes.apply - the
    same proven path the Mix preset list uses. Every output's cross-point levels come back, not
    just the monitor ones, and an output the connected desk does not have is skipped by name rather
    than written by index.
    """
    # A desk without the matrix_write cap must not have cross-points written to it, so the matrix
    # re-apply is skipped there.
    if write_gate() is not None:
        return {"applied": 0, "failed": 0, "skipped": True}
    scheme = routing.get("mix_scheme")
    if scheme and scheme.get("outputs"):
        # Same announcer suppression as _apply_scheme: our own cross-point writes come back on the
        # push stream as mixLevelWithAnchor on the SOURCE, which the announcer would otherwise
        # narrate as a hundred fader moves over the top of the restore's own progress.
        res = routing_schemes.apply(
            scheme, on_source_write=lambda si: announcer.mark_self_write(("fader", int(si))))
        return {"applied": res["applied"], "failed": res["failed"], "skipped": False}
    return {"applied": 0, "failed": 0, "skipped": True}
