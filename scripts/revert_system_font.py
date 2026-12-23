#!/usr/bin/env python3
"""Revert apply_system_font.py using its backup JSON."""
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
    ap = argparse.ArgumentParser(description="Restore Windows UI fonts from a backup made by apply_system_font.py")
    ap.add_argument("--backup", default=os.path.join(os.environ["LOCALAPPDATA"], "windows-system-font", "backup.json"))
    ap.add_argument("--no-live", action="store_true")
    args = ap.parse_args()
    if not os.path.exists(args.backup):
        raise SystemExit(f"backup not found: {args.backup}")
    with open(args.backup, "r", encoding="utf-8") as fh:
        backup = json.load(fh)

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WM_KEY, 0, winreg.KEY_SET_VALUE) as k:
        for n in ALL_METRICS:
            winreg.SetValueEx(k, n, 0, winreg.REG_BINARY, bytes(backup["windowmetrics"][n]))
    if backup.get("fontsubstitutes_existed"):
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, FS_KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ) as fk:
            # drop values we may have added that were not there before, restore old ones
            for name in SUBSTITUTE_PAIRS:
                if name not in backup.get("fontsubstitutes_old", {}):
                    try:
                        winreg.DeleteValue(fk, name)
                    except FileNotFoundError:
                        pass
            for name, val in backup.get("fontsubstitutes_old", {}).items():
                winreg.SetValueEx(fk, name, 0, winreg.REG_SZ, val)
    else:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, FS_KEY)
        except OSError:
            pass
    print(f"[registry] restored {len(ALL_METRICS)} fonts from {args.backup}")
    if args.no_live:
        return
    expected = bytes(backup['windowmetrics']['MenuFont'])[28:92].decode('utf-16-le').split('\x00')[0]
    menu_face, cap_face = apply_live_metrics(expected_menu=expected)
    print(f"[live] menu='{menu_face}' caption='{cap_face}'")

if __name__ == "__main__":
    main()
