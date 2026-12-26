#!/usr/bin/env python3
"""A bare X window for the tests: stands in for a real program (LibreWolf,
Terminator, a dialog...). Prints its window id, then reads commands from
stdin until it is closed:
    fullscreen on|off   ask the window manager, like a video player does
    close               hide the window, then destroy it: how programs quit
    hide | show         hide the window and show the same one again: how
                        Claude closes to the tray and comes back (Super+C)
    activate            ask the window manager for the focus: what a program
                        does when its pop-up is clicked
    quit                destroy it while shown
Options:
    --class NAME            WM_CLASS (instance and class)
    --dialog                _NET_WM_WINDOW_TYPE_DIALOG
    --type NAME             _NET_WM_WINDOW_TYPE_<NAME>, e.g. popup_menu
    --fullscreen-at-map     ask for fullscreen as soon as the window is shown
                            (Terminator's config and Claude do this)
    --size WxH              initial size (default 400x300)
    --colour RRGGBB         background colour
    --paint-delay MS        paint the window itself, MS after each time it is
                            shown, instead of the X server painting the
                            background at once: like a browser repainting a
                            video after a workspace switch
    --argb                  a 32-bit window with alpha, like LibreWolf and
                            Electron apps: see-through until it is painted
    --strut-bottom PX       reserve PX at the screen's bottom (_NET_WM_STRUT):
                            a bar, with --type dock
    --keep-painting MS      after its first paint, paint again every 50 ms
                            until MS after it was shown: like Telegram, which
                            draws non-stop for over a second while it starts
    --first-paint WxH       paint only that much of the window, from its corner...
    --whole-after MS        ...and all of it MS after it was shown (without
                            this: never), like LibreWolf's first drawing at
                            the size it had last time
    --program-after MS      paint its lower part only (from 26 px down, no title
                            bar), in three goes 180 ms apart, from MS after it
                            was shown: how btop draws in its terminal, which
                            has painted its whole empty window before
    --program-size WxH      how much of it (default: all the rest)
    --page-after MS         paint something like a page (lines of many shades)
                            MS after it was shown: Claude's window, empty at
                            first
    --role NAME             WM_WINDOW_ROLE
    --map-raised            raise itself as it is shown, as some programs do
    --popup                 a pop-up like dunst's: xmonad leaves it alone
    --takes-focus           take the keyboard focus itself, without asking the
                            window manager: Flameshot, with --popup
    --at X,Y                where it opens (default 100,100)
    --grabs-keyboard        take every key, as i3lock does
    --clipboard             own the CLIPBOARD selection, like a program you
                            copied from (for xm-xwatch's restore)
    --closes-after MS       answer a request to close (WM_DELETE_WINDOW, what
                            Alt+Shift+C sends): the window goes MS after it;
                            -1: never. Without this the window has no such
                            answer and xmonad cuts the program off
    --quits-after MS        ...and the program goes on MS longer, as a browser
                            saving its session; -1: until told to (SIGTERM)
    --to-tray               ...or it only hides its window and stays
With --closes-after, what happens goes to XM_TEST_LOG: "NAME window closed",
"NAME quit", "NAME told to quit" (SIGTERM).
"""
import argparse
import ctypes
import os
import select
import signal
import sys
import time

P, L, I, U = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_uint


class XClassHint(ctypes.Structure):
    _fields_ = [("res_name", ctypes.c_char_p), ("res_class", ctypes.c_char_p)]


class XClientMessageEvent(ctypes.Structure):
    _fields_ = [("type", I), ("serial", L), ("send_event", I), ("display", P),
                ("window", L), ("message_type", L), ("format", I), ("l", ctypes.c_long * 5)]


class XEvent(ctypes.Union):
    _fields_ = [("xclient", XClientMessageEvent), ("pad", ctypes.c_long * 24)]


x = ctypes.CDLL("libX11.so.6")
for name, res, args in [
    ("XOpenDisplay", P, [ctypes.c_char_p]),
    ("XDefaultScreen", I, [P]),
    ("XRootWindow", L, [P, I]),
    ("XCreateSimpleWindow", L, [P, L, I, I, U, U, U, L, L]),
    ("XSetClassHint", I, [P, L, ctypes.POINTER(XClassHint)]),
    ("XStoreName", I, [P, L, ctypes.c_char_p]),
    ("XInternAtom", L, [P, ctypes.c_char_p, I]),
    ("XChangeProperty", I, [P, L, L, L, I, I, P, I]),
    ("XMapWindow", I, [P, L]),
    ("XMapRaised", I, [P, L]),
    ("XSetInputFocus", I, [P, L, I, L]),
    ("XGrabKeyboard", I, [P, L, I, I, I, L]),
    ("XSendEvent", I, [P, L, I, ctypes.c_long, ctypes.POINTER(XEvent)]),
    ("XSync", I, [P, I]),
    ("XDestroyWindow", I, [P, L]),
    ("XUnmapWindow", I, [P, L]),
    ("XCloseDisplay", I, [P]),
    ("XSetWindowBackgroundPixmap", I, [P, L, L]),
    ("XSelectInput", I, [P, L, ctypes.c_long]),
    ("XConnectionNumber", I, [P]),
    ("XPending", I, [P]),
    ("XNextEvent", I, [P, ctypes.POINTER(XEvent)]),
    ("XDefaultGC", P, [P, I]),
    ("XSetForeground", I, [P, P, L]),
    ("XFillRectangle", I, [P, L, P, I, I, U, U]),
    ("XFlush", I, [P]),
    ("XMatchVisualInfo", I, [P, I, I, I, P]),
    ("XCreateColormap", L, [P, L, P, I]),
    ("XCreateWindow", L, [P, L, I, I, U, U, U, I, U, P, ctypes.c_ulong, P]),
    ("XCreateGC", P, [P, L, ctypes.c_ulong, P]),
    ("XChangeWindowAttributes", I, [P, L, L, P]),
    ("XSetSelectionOwner", I, [P, L, L, L]),
]:
    getattr(x, name).restype = res
    getattr(x, name).argtypes = args


class XVisualInfo(ctypes.Structure):
    _fields_ = [("visual", P), ("visualid", L), ("screen", I), ("depth", I), ("c_class", I),
                ("red_mask", L), ("green_mask", L), ("blue_mask", L),
                ("colormap_size", I), ("bits_per_rgb", I)]


class XSetWindowAttributes(ctypes.Structure):
    _fields_ = [("background_pixmap", L), ("background_pixel", L), ("border_pixmap", L),
                ("border_pixel", L), ("bit_gravity", I), ("win_gravity", I), ("backing_store", I),
                ("backing_planes", L), ("backing_pixel", L), ("save_under", I),
                ("event_mask", ctypes.c_long), ("do_not_propagate_mask", ctypes.c_long),
                ("override_redirect", I), ("colormap", L), ("cursor", L)]


TRUE_COLOR, CW_BACK_PIXEL, CW_BORDER_PIXEL, CW_COLORMAP = 4, 1 << 1, 1 << 3, 1 << 13
CW_OVERRIDE_REDIRECT = 1 << 9


def argb_window(dpy, root, w, h, colour, painted_by_server):
    """A 32-bit window with alpha, like browsers and Electron apps: until it
    is painted it is see-through, so picom shows what lies under it."""
    vi = XVisualInfo()
    if not x.XMatchVisualInfo(dpy, x.XDefaultScreen(dpy), 32, TRUE_COLOR, ctypes.byref(vi)):
        sys.exit("xclient: no 32-bit visual")
    at = XSetWindowAttributes()
    at.colormap = x.XCreateColormap(dpy, root, vi.visual, 0)
    at.border_pixel = 0
    mask = CW_BORDER_PIXEL | CW_COLORMAP
    if painted_by_server:
        at.background_pixel = 0xFF000000 | colour
        mask |= CW_BACK_PIXEL
    return x.XCreateWindow(dpy, root, 100, 100, w, h, 0, 32, 1, vi.visual, mask, ctypes.byref(at))

XA_ATOM = 4
XA_CARDINAL = 6
XA_STRING = 31
PROP_REPLACE = 0
SUBSTRUCTURE_NOTIFY, SUBSTRUCTURE_REDIRECT = 1 << 19, 1 << 20
CLIENT_MESSAGE = 33
REVERT_TO_PARENT = 2
EXPOSE = 12
EXPOSURE_MASK = 1 << 15


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--class", dest="cls", default="TestWindow")
    ap.add_argument("--dialog", action="store_true")
    ap.add_argument("--type", default=None)
    ap.add_argument("--fullscreen-at-map", action="store_true")
    ap.add_argument("--fullscreen-before-map", action="store_true")   # the state set, then mapped
    ap.add_argument("--size", default="400x300")
    ap.add_argument("--colour", default="808080")
    ap.add_argument("--paint-delay", type=float, default=None)
    ap.add_argument("--argb", action="store_true")
    ap.add_argument("--keep-painting", type=float, default=0)
    ap.add_argument("--strut-bottom", type=int, default=0)
    ap.add_argument("--first-paint", default="10000x10000")
    ap.add_argument("--whole-after", type=float, default=None)
    ap.add_argument("--program-after", type=float, default=None)
    ap.add_argument("--program-size", default="10000x10000")
    ap.add_argument("--page-after", type=float, default=None)
    ap.add_argument("--role", default=None)
    ap.add_argument("--popup", action="store_true")
    ap.add_argument("--takes-focus", action="store_true")
    ap.add_argument("--at", default="100,100")
    ap.add_argument("--grabs-keyboard", action="store_true")
    ap.add_argument("--map-raised", action="store_true")
    ap.add_argument("--clipboard", action="store_true")
    ap.add_argument("--closes-after", type=float, default=None)
    ap.add_argument("--quits-after", type=float, default=0)
    ap.add_argument("--to-tray", action="store_true")
    a = ap.parse_args()

    dpy = x.XOpenDisplay(None)
    if not dpy:
        sys.exit("xclient: cannot open display")
    root = x.XRootWindow(dpy, x.XDefaultScreen(dpy))
    atom = lambda n: x.XInternAtom(dpy, n.encode(), 0)
    w, h = map(int, a.size.split("x"))
    colour = int(a.colour, 16)
    if a.argb:
        win = argb_window(dpy, root, w, h, colour, painted_by_server=a.paint_delay is None)
        gc = x.XCreateGC(dpy, win, 0, None)
        colour |= 0xFF000000   # opaque
    else:
        win = x.XCreateSimpleWindow(dpy, root, *map(int, a.at.split(",")), w, h, 0, 0, colour)
        gc = x.XDefaultGC(dpy, x.XDefaultScreen(dpy))
    hint = XClassHint(a.cls.encode(), a.cls.encode())
    x.XSetClassHint(dpy, win, ctypes.byref(hint))
    x.XStoreName(dpy, win, a.cls.encode())
    if a.role:
        x.XChangeProperty(dpy, win, atom("WM_WINDOW_ROLE"), XA_STRING, 8, PROP_REPLACE, a.role.encode(), len(a.role))
    if a.popup:
        at = XSetWindowAttributes()
        at.override_redirect = 1
        x.XChangeWindowAttributes(dpy, win, CW_OVERRIDE_REDIRECT, ctypes.byref(at))
    if a.paint_delay is not None:
        x.XSetWindowBackgroundPixmap(dpy, win, 0)   # None: nothing until we paint
        x.XSelectInput(dpy, win, EXPOSURE_MASK)

    def set_atoms(prop, names):
        vals = (L * len(names))(*[atom(n) for n in names])
        x.XChangeProperty(dpy, win, atom(prop), XA_ATOM, 32, PROP_REPLACE,
                          ctypes.cast(vals, P), len(names))

    if a.dialog:
        set_atoms("_NET_WM_WINDOW_TYPE", ["_NET_WM_WINDOW_TYPE_DIALOG"])
    elif a.type:
        set_atoms("_NET_WM_WINDOW_TYPE", ["_NET_WM_WINDOW_TYPE_" + a.type.upper()])
    if a.strut_bottom:
        vals = (L * 4)(0, 0, 0, a.strut_bottom)   # left, right, top, bottom
        x.XChangeProperty(dpy, win, atom("_NET_WM_STRUT"), XA_CARDINAL, 32, PROP_REPLACE,
                          ctypes.cast(vals, P), 4)

    def ask_fullscreen(on):
        ev = XEvent()
        ev.xclient.type = CLIENT_MESSAGE
        ev.xclient.window = win
        ev.xclient.message_type = atom("_NET_WM_STATE")
        ev.xclient.format = 32
        ev.xclient.l[0] = 1 if on else 0   # _NET_WM_STATE_ADD / REMOVE
        ev.xclient.l[1] = atom("_NET_WM_STATE_FULLSCREEN")
        ev.xclient.l[3] = 1                # from a normal application
        x.XSendEvent(dpy, root, 0, SUBSTRUCTURE_NOTIFY | SUBSTRUCTURE_REDIRECT, ctypes.byref(ev))
        x.XSync(dpy, 0)

    def activate():
        ev = XEvent()
        ev.xclient.type = CLIENT_MESSAGE
        ev.xclient.window = win
        ev.xclient.message_type = atom("_NET_ACTIVE_WINDOW")
        ev.xclient.format = 32
        ev.xclient.l[0] = 1   # from a normal application
        x.XSendEvent(dpy, root, 0, SUBSTRUCTURE_NOTIFY | SUBSTRUCTURE_REDIRECT, ctypes.byref(ev))
        x.XSync(dpy, 0)

    def log(what):
        with open(os.environ["XM_TEST_LOG"], "a") as f:
            f.write(f"{a.cls} {what}\n")

    if a.closes_after is not None:
        set_atoms("WM_PROTOCOLS", ["WM_DELETE_WINDOW"])
        x.XChangeProperty(dpy, win, atom("_NET_WM_PID"), XA_CARDINAL, 32, PROP_REPLACE,
                          ctypes.cast((L * 1)(os.getpid()), P), 1)

        def told(*_):
            log("told to quit")
            os._exit(0)
        signal.signal(signal.SIGTERM, told)

    if a.fullscreen_before_map:
        set_atoms("_NET_WM_STATE", ["_NET_WM_STATE_FULLSCREEN"])
    (x.XMapRaised if a.map_raised else x.XMapWindow)(dpy, win)
    x.XSync(dpy, 0)
    if a.takes_focus:   # as Qt does: once it is gone the focus is the root's
        x.XSetInputFocus(dpy, win, REVERT_TO_PARENT, 0)
        x.XSync(dpy, 0)
    if a.grabs_keyboard and x.XGrabKeyboard(dpy, win, 1, 1, 1, 0) != 0:
        sys.exit("xclient: the keyboard is another's")
    if a.fullscreen_at_map:
        ask_fullscreen(True)
    if a.clipboard:
        x.XSetSelectionOwner(dpy, atom("CLIPBOARD"), win, 0)   # CurrentTime
        x.XSync(dpy, 0)
    print(win, flush=True)

    paint_at = None   # when the next self-paint is due
    keep_until = None   # --keep-painting: repaint until then
    whole_at = None     # --whole-after: paint all of it then
    part = tuple(map(int, a.first_paint.split("x")))
    program = []        # --program-after: when it paints
    shown = time.monotonic()
    xfd, pending, ev = x.XConnectionNumber(dpy), b"", XEvent()
    if a.program_after is not None:
        program = [shown + a.program_after / 1000 + 0.18 * i for i in range(3)]
    page_at = None if a.page_after is None else shown + a.page_after / 1000
    while True:
        nexts = program[:1] + [t for t in (paint_at, page_at) if t is not None]
        wait = max(0.0, min(nexts) - time.monotonic()) if nexts else None
        ready, _, _ = select.select([0, xfd], [], [], wait)
        while x.XPending(dpy):
            x.XNextEvent(dpy, ctypes.byref(ev))
            if (ev.xclient.type == CLIENT_MESSAGE and ev.xclient.l[0] == atom("WM_DELETE_WINDOW")
                    and a.closes_after is not None and a.closes_after >= 0):
                time.sleep(a.closes_after / 1000)
                x.XUnmapWindow(dpy, win)
                x.XSync(dpy, 0)
                log("window closed")
                if a.to_tray:
                    continue
                x.XDestroyWindow(dpy, win)
                x.XSync(dpy, 0)
                time.sleep(a.quits_after / 1000 if a.quits_after >= 0 else 60)
                log("quit")
                return
            if ev.xclient.type == EXPOSE and paint_at is None:
                paint_at = time.monotonic() + a.paint_delay / 1000
                keep_until = time.monotonic() + a.keep_painting / 1000
                if a.whole_after is not None:
                    whole_at = time.monotonic() + a.whole_after / 1000
        if paint_at is not None and time.monotonic() >= paint_at:
            x.XSetForeground(dpy, gc, colour)
            if whole_at is not None and time.monotonic() >= whole_at:
                part, whole_at = (10000, 10000), None
            x.XFillRectangle(dpy, win, gc, 0, 0, *part)
            x.XFlush(dpy)
            paint_at = time.monotonic() + 0.05 if time.monotonic() < keep_until else whole_at
        if program and time.monotonic() >= program[0]:
            program.pop(0)
            x.XSetForeground(dpy, gc, 0xFF202020)
            x.XFillRectangle(dpy, win, gc, 0, 26, *map(int, a.program_size.split("x")))
            x.XFlush(dpy)
        if page_at is not None and time.monotonic() >= page_at:
            page_at = None
            for i in range(100, 1000, 7):   # upright lines, 16 shades
                x.XSetForeground(dpy, gc, 0xFF000000 | (i // 7 % 16) * 0x0F0F0F)
                x.XFillRectangle(dpy, win, gc, i, 100, 5, 600)
            x.XFlush(dpy)
        if 0 not in ready:
            continue
        chunk = os.read(0, 4096)
        if not chunk:
            break
        pending += chunk
        *lines, pending = pending.split(b"\n")
        for line in lines:
            cmd = line.decode().split()
            if cmd[:1] == ["fullscreen"]:
                ask_fullscreen(cmd[1] == "on")
                print("ok", flush=True)
            elif cmd[:1] == ["activate"]:
                activate()
                print("ok", flush=True)
            elif cmd[:1] in (["hide"], ["show"]):   # to the tray and back: the same window
                (x.XUnmapWindow if cmd[0] == "hide" else x.XMapWindow)(dpy, win)
                x.XSync(dpy, 0)
                print("ok", flush=True)
            elif cmd[:1] == ["close"]:   # like a program quitting: hide, then destroy
                x.XUnmapWindow(dpy, win)
                x.XSync(dpy, 0)
                x.XDestroyWindow(dpy, win)
                x.XCloseDisplay(dpy)
                return
            elif cmd[:1] == ["quit"]:
                x.XDestroyWindow(dpy, win)
                x.XCloseDisplay(dpy)
                return
    x.XDestroyWindow(dpy, win)
    x.XCloseDisplay(dpy)


if __name__ == "__main__":
    main()
