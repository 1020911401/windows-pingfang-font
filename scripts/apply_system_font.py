#!/usr/bin/env python3
"""Apply a font family to the Windows Win32 UI fonts (HKCU WindowMetrics + FontSubstitutes)."""
import argparse
import ctypes
import json
import os
import struct
import sys
from ctypes import wintypes
import winreg

WM_KEY = r"Control Panel\Desktop\WindowMetrics"
FS_KEY = r"Software\Microsoft\Windows NT\CurrentVersion\FontSubstitutes"
LIVE_METRICS = ["CaptionFont", "SmCaptionFont", "MenuFont", "StatusFont", "MessageFont"]
ALL_METRICS = LIVE_METRICS + ["IconFont"]
SUBSTITUTE_PAIRS = ["Microsoft YaHei", "Microsoft YaHei UI"]
FACE_OFFSET, FACE_LEN, LOGFONT_SIZE = 28, 64, 92

def apply_live_metrics(expected_menu=None):
    """Push the WindowMetrics fonts into the current session.

    SPI_SETNONCLIENTMETRICS applies the fonts but then notifies every top-level
    window synchronously; one unresponsive window can block the call for minutes
    (observed: >300s). So the call runs in a daemon thread, we poll the readback
    until the new font is visible (a few seconds), and the script exits without
    waiting for the broadcast to finish.
    """
    import threading
    import time

    class LOGFONTW(ctypes.Structure):
        _fields_ = [("lfHeight", wintypes.LONG), ("lfWidth", wintypes.LONG), ("lfEscapement", wintypes.LONG),
                    ("lfOrientation", wintypes.LONG), ("lfWeight", wintypes.LONG), ("lfItalic", wintypes.BYTE),
                    ("lfUnderline", wintypes.BYTE), ("lfStrikeOut", wintypes.BYTE), ("lfCharSet", wintypes.BYTE),
                    ("lfOutPrecision", wintypes.BYTE), ("lfClipPrecision", wintypes.BYTE), ("lfQuality", wintypes.BYTE),
                    ("lfPitchAndFamily", wintypes.BYTE), ("lfFaceName", wintypes.WCHAR * 32)]

    class NONCLIENTMETRICSW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("iBorderWidth", ctypes.c_int), ("iScrollWidth", ctypes.c_int),
                    ("iScrollHeight", ctypes.c_int), ("iCaptionWidth", ctypes.c_int), ("iCaptionHeight", ctypes.c_int),
                    ("lfCaptionFont", LOGFONTW), ("iSmCaptionWidth", ctypes.c_int), ("iSmCaptionHeight", ctypes.c_int),
                    ("lfSmCaptionFont", LOGFONTW), ("iMenuWidth", ctypes.c_int), ("iMenuHeight", ctypes.c_int),
                    ("lfMenuFont", LOGFONTW), ("lfStatusFont", LOGFONTW), ("lfMessageFont", LOGFONTW),
                    ("iPaddedBorderWidth", ctypes.c_int)]

    SPI_GETNONCLIENTMETRICS, SPI_SETNONCLIENTMETRICS = 0x0029, 0x002A
    SPI_SETICONTITLELOGFONT = 0x0022
    SPIF_UPDATEINIFILE = 0x01
    user32 = ctypes.windll.user32

    def lf_from_bytes(raw):
        lf = LOGFONTW()
        f = struct.unpack("<5i8B", raw[:28])
        lf.lfHeight, lf.lfWidth, lf.lfEscapement, lf.lfOrientation, lf.lfWeight = f[:5]
        (lf.lfItalic, lf.lfUnderline, lf.lfStrikeOut, lf.lfCharSet, lf.lfOutPrecision,
         lf.lfClipPrecision, lf.lfQuality, lf.lfPitchAndFamily) = f[5:13]
        lf.lfFaceName = raw[28:92].decode("utf-16-le").split("\x00")[0]
        return lf

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WM_KEY) as k:
        reg = {n: lf_from_bytes(winreg.QueryValueEx(k, n)[0]) for n in LIVE_METRICS}
        icon = lf_from_bytes(winreg.QueryValueEx(k, "IconFont")[0])

    ncm = NONCLIENTMETRICSW(); ncm.cbSize = ctypes.sizeof(NONCLIENTMETRICSW)
    user32.SystemParametersInfoW(SPI_GETNONCLIENTMETRICS, ncm.cbSize, ctypes.byref(ncm), 0)
    ncm.lfCaptionFont = reg["CaptionFont"]
    ncm.lfSmCaptionFont = reg["SmCaptionFont"]
    ncm.lfMenuFont = reg["MenuFont"]
    ncm.lfStatusFont = reg["StatusFont"]
    ncm.lfMessageFont = reg["MessageFont"]

    def worker():
        user32.SystemParametersInfoW(SPI_SETNONCLIENTMETRICS, ncm.cbSize, ctypes.byref(ncm), SPIF_UPDATEINIFILE)

    th = threading.Thread(target=worker, daemon=True)
    th.start()

    menu_face = cap_face = ""
    deadline = time.time() + 10
    while time.time() < deadline:
        probe = NONCLIENTMETRICSW(); probe.cbSize = ctypes.sizeof(NONCLIENTMETRICSW)
        user32.SystemParametersInfoW(SPI_GETNONCLIENTMETRICS, probe.cbSize, ctypes.byref(probe), 0)
        menu_face, cap_face = probe.lfMenuFont.lfFaceName, probe.lfCaptionFont.lfFaceName
        if expected_menu is None and not th.is_alive():
            break
        if expected_menu is not None and menu_face == expected_menu:
            break
        time.sleep(0.2)

    # icons (does not block on our machine, still bounded by the daemon-thread pattern)
    icon_th = threading.Thread(target=lambda: user32.SystemParametersInfoW(SPI_SETICONTITLELOGFONT, ctypes.sizeof(LOGFONTW), ctypes.byref(icon), SPIF_UPDATEINIFILE), daemon=True)
    icon_th.start()
    icon_th.join(1.0)

    # short non-blocking notification; a hung window only costs the 300ms timeout
    user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                                           wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p)]
    lp = ctypes.cast(ctypes.c_wchar_p("WindowMetrics"), ctypes.c_void_p).value
    res = ctypes.c_void_p()
    user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, lp, 0x0002, 300, ctypes.byref(res))
    return menu_face, cap_face

def main():
    ap = argparse.ArgumentParser(description="Change Windows Win32 UI fonts (title bar, menu, dialogs) to a font family")
    ap.add_argument("--face", default="PingFang SC")
    ap.add_argument("--weight", type=int, default=400, help="400 Regular / 500 Medium / 600 Semibold")
    ap.add_argument("--backup", default=os.path.join(os.environ["LOCALAPPDATA"], "windows-system-font", "backup.json"))
    ap.add_argument("--no-live", action="store_true", help="only write registry; fonts apply after sign-out/in")
    args = ap.parse_args()

    os.makedirs(os.path.dirname(args.backup), exist_ok=True)
    if os.path.exists(args.backup):
        print(f"[backup] keeping existing backup: {args.backup}")
    else:
        backup = {"windowmetrics": {}, "fontsubstitutes_existed": False, "fontsubstitutes_old": {}}
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WM_KEY) as k:
            for n in ALL_METRICS:
                backup["windowmetrics"][n] = list(winreg.QueryValueEx(k, n)[0])
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, FS_KEY) as fk:
                backup["fontsubstitutes_existed"] = True
                i = 0
                while True:
                    try:
                        nm, val, _ = winreg.EnumValue(fk, i); i += 1
                        backup["fontsubstitutes_old"][nm] = val
                    except OSError:
                        break
        except FileNotFoundError:
            pass
        with open(args.backup, "w", encoding="utf-8") as fh:
            json.dump(backup, fh, ensure_ascii=False, indent=1)
        print(f"[backup] saved original settings: {args.backup}")

    face = args.face.encode("utf-16-le").ljust(FACE_LEN, b"\x00")
    if len(args.face.encode("utf-16-le")) > FACE_LEN - 2:
        raise SystemExit("font family name too long for LOGFONT (max 31 UTF-16 units)")

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, WM_KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
        for n in ALL_METRICS:
            raw = bytearray(winreg.QueryValueEx(k, n)[0])
            if len(raw) != LOGFONT_SIZE:
                raise SystemExit(f"{n}: unexpected LOGFONT size {len(raw)}")
            struct.pack_into("<i", raw, 16, args.weight)   # lfWeight
            raw[FACE_OFFSET:FACE_OFFSET + FACE_LEN] = face  # lfFaceName
            winreg.SetValueEx(k, n, 0, winreg.REG_BINARY, bytes(raw))

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, FS_KEY, 0, winreg.KEY_SET_VALUE) as fk:
        for name in SUBSTITUTE_PAIRS:
            winreg.SetValueEx(fk, name, 0, winreg.REG_SZ, args.face)

    print(f"[registry] {len(ALL_METRICS)} WindowMetrics fonts -> {args.face} (weight {args.weight})")
    print(f"[registry] FontSubstitutes: {', '.join(SUBSTITUTE_PAIRS)} -> {args.face}")

    if args.no_live:
        print("[live] skipped (--no-live); sign out and back in to apply")
        return
    menu_face, cap_face = apply_live_metrics(expected_menu=args.face)
    print(f"[live] menu='{menu_face}' caption='{cap_face}'")
    if menu_face != args.face:
        print('[live] WARNING: session readback did not change; sign out/in or rerun', file=sys.stderr)
    print("Already-open windows need to be reopened; Start menu / taskbar / Settings stay on Segoe UI on Win10/11.")

if __name__ == "__main__":
    main()
