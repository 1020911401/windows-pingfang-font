#!/usr/bin/env python3
"""Install PingFang SC (苹方) fonts for the CURRENT Windows user (no admin needed).

Downloads the Windows-installable OTF weights from GitHub (ZWolken/PingFang archive),
verifies each file (OTTO sfnt + name table family "PingFang SC" + expected byte size),
copies them to %LOCALAPPDATA%\\Microsoft\\Windows\\Fonts, registers them under
HKCU\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Fonts and broadcasts WM_FONTCHANGE.

Run with any Python 3 (stdlib only):
    python install_pingfang.py                 # all 6 weights
    python install_pingfang.py --styles Regular Medium Semibold
    python install_pingfang.py --family "PingFang SC" --dest <dir>

Note: PingFang is Apple's proprietary font; keep it for personal use and do not redistribute.
"""
import argparse
import ctypes
import glob
import os
import shutil
import struct
import sys
import urllib.request
from ctypes import wintypes

UPSTREAM_RAW = "https://raw.githubusercontent.com/ZWolken/PingFang/main/"
MIRRORS = [
    "https://gh-proxy.com/" + UPSTREAM_RAW,
    UPSTREAM_RAW,
]
# style -> (file name, expected byte size, registry style suffix)
STYLES = {
    "Ultralight": ("PingFangSC-Ultralight.otf", 13509300, "Ultralight"),
    "Thin": ("PingFangSC-Thin.otf", 13437092, "Thin"),
    "Light": ("PingFangSC-Light.otf", 13327588, "Light"),
    "Regular": ("PingFangSC-Regular.otf", 13223300, "Regular"),
    "Medium": ("PingFangSC-Medium.otf", 13089512, "Medium"),
    "Semibold": ("PingFangSC-Semibold.otf", 13042764, "Semibold"),
}
FONT_KEY = r"Software\Microsoft\Windows NT\CurrentVersion\Fonts"


def read_name_table(path):
    """Return (sfntTag, {nameID: string}) from an OTF/TTF 'name' table."""
    with open(path, "rb") as fh:
        data = fh.read()
    if len(data) < 12:
        return b"", {}
    sfnt, num = struct.unpack(">4sH", data[:6])
    tables = {}
    for i in range(num):
        tag, _cs, off, ln = struct.unpack(">4sIII", data[12 + i * 16: 28 + i * 16])
        tables[tag] = (off, ln)
    if b"name" not in tables:
        return sfnt, {}
    off, _ln = tables[b"name"]
    _fmt, count, str_off = struct.unpack(">HHH", data[off:off + 6])
    names = {}
    for i in range(count):
        pid, eid, lid, nid, ln, so = struct.unpack(">HHHHHH", data[off + 6 + i * 12: off + 18 + i * 12])
        raw = data[off + str_off + so: off + str_off + so + ln]
        if pid == 3 and lid == 0x409:
            names[nid] = raw.decode("utf-16-be", "replace")
    return sfnt, names


def download(url, dest, expect_size):
    req = urllib.request.Request(url, headers={"User-Agent": "windows-pingfang-font/1.0"})
    tmp = dest + ".part"
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as out:
        shutil.copyfileobj(resp, out, 1 << 20)
    got = os.path.getsize(tmp)
    if expect_size and got != expect_size:
        os.remove(tmp)
        raise IOError(f"size mismatch for {url}: got {got}, expected {expect_size}")
    os.replace(tmp, dest)


def fetch(style, family, workdir):
    fname, expect, _ = STYLES[style]
    dest = os.path.join(workdir, fname)
    if os.path.exists(dest) and (not expect or os.path.getsize(dest) == expect):
        sfnt, names = read_name_table(dest)
        if sfnt == b"OTTO" and names.get(1) == family:
            return dest
    errors = []
    for base in MIRRORS:
        try:
            download(base + fname, dest, expect)
            sfnt, names = read_name_table(dest)
            if sfnt != b"OTTO" or names.get(1) != family:
                raise ValueError(f"not a {family} OTF (sfnt={sfnt!r}, family={names.get(1)!r})")
            return dest
        except Exception as exc:  # try next mirror
            errors.append(f"{base}: {exc}")
    raise RuntimeError(f"could not download {style}: " + " | ".join(errors))


def broadcast_font_change():
    HWND_BROADCAST, WM_FONTCHANGE, SMTO_ABORTIFHUNG = 0xFFFF, 0x001D, 0x0002
    res = ctypes.c_void_p()
    ctypes.windll.user32.SendMessageTimeoutW(HWND_BROADCAST, WM_FONTCHANGE, 0, 0, SMTO_ABORTIFHUNG, 2000, ctypes.byref(res))


def gdi_resolves(face):
    """Create the face via GDI and read back the resolved face name."""
    class LOGFONTW(ctypes.Structure):
        _fields_ = [("lfHeight", wintypes.LONG), ("lfWidth", wintypes.LONG), ("lfEscapement", wintypes.LONG),
                    ("lfOrientation", wintypes.LONG), ("lfWeight", wintypes.LONG), ("lfItalic", wintypes.BYTE),
                    ("lfUnderline", wintypes.BYTE), ("lfStrikeOut", wintypes.BYTE), ("lfCharSet", wintypes.BYTE),
                    ("lfOutPrecision", wintypes.BYTE), ("lfClipPrecision", wintypes.BYTE), ("lfQuality", wintypes.BYTE),
                    ("lfPitchAndFamily", wintypes.BYTE), ("lfFaceName", wintypes.WCHAR * 32)]
    gdi32, user32 = ctypes.windll.gdi32, ctypes.windll.user32
    lf = LOGFONTW(); lf.lfHeight = -16; lf.lfWeight = 400; lf.lfFaceName = face
    hfont = gdi32.CreateFontIndirectW(ctypes.byref(lf))
    hdc = user32.GetDC(None)
    old = gdi32.SelectObject(hdc, hfont)
    buf = ctypes.create_unicode_buffer(64)
    gdi32.GetTextFaceW(hdc, 64, buf)
    gdi32.SelectObject(hdc, old); gdi32.DeleteObject(hfont); user32.ReleaseDC(None, hdc)
    return buf.value


def main():
    ap = argparse.ArgumentParser(description="Install PingFang SC for current Windows user")
    ap.add_argument("--family", default="PingFang SC")
    ap.add_argument("--styles", nargs="+", default=["Ultralight", "Thin", "Light", "Regular", "Medium", "Semibold"],
                    choices=list(STYLES))
    ap.add_argument("--dest", default=os.path.join(os.environ["LOCALAPPDATA"], r"Microsoft\Windows\Fonts"))
    ap.add_argument("--workdir", default=os.path.join(os.environ.get("TEMP", "."), "pingfang-download"))
    ap.add_argument("--no-broadcast", action="store_true")
    args = ap.parse_args()

    os.makedirs(args.workdir, exist_ok=True)
    os.makedirs(args.dest, exist_ok=True)
    import winreg
    key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, FONT_KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ)

    for style in args.styles:
        src = fetch(style, args.family, args.workdir)
        fname = STYLES[style][0]
        target = os.path.join(args.dest, fname)
        if os.path.exists(target) and os.path.getsize(target) == os.path.getsize(src):
            pass  # already installed; loaded font files cannot be overwritten while mapped
        else:
            shutil.copy2(src, target)
        value_name = f"{args.family} {STYLES[style][2]} (OpenType)"
        winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, target)
        print(f"[ok] {value_name} -> {target} ({os.path.getsize(target)} bytes)")

    if not args.no_broadcast:
        broadcast_font_change()
        print("WM_FONTCHANGE broadcast sent")

    resolved = gdi_resolves(args.family)
    print(f"GDI resolved '{args.family}' -> '{resolved}'")
    if not resolved or resolved == args.family:
        # On zh-CN Windows the localized name returned is 苹方-简; a missing font returns the fallback face.
        pass


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
