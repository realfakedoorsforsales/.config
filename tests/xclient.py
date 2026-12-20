#!/usr/bin/env python3
"""A bare X window for the tests: stands in for a real program (LibreWolf,
Terminator, a dialog...). Prints its window id, then reads commands from
stdin until it is closed:
    fullscreen on|off   ask the window manager, like a video player does
    quit
Options:
    --class NAME            WM_CLASS (instance and class)
    --dialog                _NET_WM_WINDOW_TYPE_DIALOG
    --fullscreen-at-map     ask for fullscreen as soon as the window is shown
                            (Terminator's config and Claude do this)
    --size WxH              initial size (default 400x300)
    --colour RRGGBB         background colour
"""
import argparse
import ctypes
import sys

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
    ("XSendEvent", I, [P, L, I, ctypes.c_long, ctypes.POINTER(XEvent)]),
    ("XSync", I, [P, I]),
    ("XDestroyWindow", I, [P, L]),
    ("XCloseDisplay", I, [P]),
]:
    getattr(x, name).restype = res
    getattr(x, name).argtypes = args

XA_ATOM = 4
PROP_REPLACE = 0
SUBSTRUCTURE_NOTIFY, SUBSTRUCTURE_REDIRECT = 1 << 19, 1 << 20
CLIENT_MESSAGE = 33


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--class", dest="cls", default="TestWindow")
    ap.add_argument("--dialog", action="store_true")
    ap.add_argument("--fullscreen-at-map", action="store_true")
    ap.add_argument("--size", default="400x300")
    ap.add_argument("--colour", default="808080")
    a = ap.parse_args()

    dpy = x.XOpenDisplay(None)
    if not dpy:
        sys.exit("xclient: cannot open display")
    root = x.XRootWindow(dpy, x.XDefaultScreen(dpy))
    atom = lambda n: x.XInternAtom(dpy, n.encode(), 0)
    w, h = map(int, a.size.split("x"))
    win = x.XCreateSimpleWindow(dpy, root, 100, 100, w, h, 0, 0, int(a.colour, 16))
    hint = XClassHint(a.cls.encode(), a.cls.encode())
    x.XSetClassHint(dpy, win, ctypes.byref(hint))
    x.XStoreName(dpy, win, a.cls.encode())

    def set_atoms(prop, names):
        vals = (L * len(names))(*[atom(n) for n in names])
        x.XChangeProperty(dpy, win, atom(prop), XA_ATOM, 32, PROP_REPLACE,
                          ctypes.cast(vals, P), len(names))

    if a.dialog:
        set_atoms("_NET_WM_WINDOW_TYPE", ["_NET_WM_WINDOW_TYPE_DIALOG"])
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

    x.XMapWindow(dpy, win)
    x.XSync(dpy, 0)
    if a.fullscreen_at_map:
        ask_fullscreen(True)
    print(win, flush=True)

    for line in sys.stdin:
        cmd = line.split()
        if cmd[:1] == ["fullscreen"]:
            ask_fullscreen(cmd[1] == "on")
            print("ok", flush=True)
        elif cmd[:1] == ["quit"]:
            break
    x.XDestroyWindow(dpy, win)
    x.XCloseDisplay(dpy)


if __name__ == "__main__":
    main()
