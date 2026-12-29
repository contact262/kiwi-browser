#!/usr/bin/env python3
"""Kiwi 159 bare tahap A aman (clean-room, pola BareBrowser).

Keputusan Nimda 2026-12-29 14:07: tampilan standar Kiwi = pola Bare
(Material You bersih, address bar bawah, minimal address bar, bottom bar
per tombol, swipe ganti tab, tab drawer list/grid, true black); Samsung
(patch samsung-full) jadi tema overlay opsional, tidak dibuang.

Yang BENAR-BENAR dilakukan patch ini (resource + logika murni):
  * token warna kiwi_bare_* di values/colors.xml (light Material You
    bersih) + values-night/colors.xml (true black: bg #000000, sejalan
    override AMOLED patch adblock-amoled, BUKAN mekanisme kedua),
  * dimens kiwi_bare_* di values/dimens.xml,
  * BareCustomize.java (skin bare default/samsung opsional terpisah dari
    layout, posisi address bar default bawah, minimal bar default ON,
    katalog bottom bar maks-7 incl find/search/tab_drawer, item menu
    yang boleh disembunyikan dengan settings/extensions/devtools tidak
    pernah disembunyikan, tab drawer list/grid) + entri BUILD.gn toolbar.

Yang TIDAK dilakukan (tahap B/C, jangan klaim): wiring ToolbarPhone/
AppMenu/tab drawer, layar atur bottom bar/menu, incognito wipe/screenshot
toggle, WebRTC hide local IP, halaman ekstensi HP/Web Store daftar/.crx,
search engine No AI. Lihat CHECKLIST-BARE.md.
Patch ini TIDAK menyentuh token kiwi_sf_* Samsung dan tidak menyalin
kode/asset/ikon BareBrowser (clean-room; BSD-3 pun ikon/logo tidak dipakai).

Urutan integrasi: diet -> locale -> toolbar gel2 -> adblock-amoled ->
samsung-full -> bare, sebelum gn gen. Samsung boleh dilewati bila tema
opsional tidak mau dibundel; BareCustomize.resolveSkin jatuh ke bare.
Pakai: python3 apply_bare159.py --root chromium/src [--check]
Idempotent; anchor hilang = exit 1.
"""
import argparse
import pathlib
import re
import shutil
import sys

HERE = pathlib.Path(__file__).parent
OVERLAY = HERE / "overlay"
MARK = "KIWI159-BARE"

# Material You bersih clean-room (bukan warna/asset Bare). Night = true
# black: latar #000000 persis override AMOLED adblock-amoled; surface
# sedikit di atas hitam supaya kartu/sheet tetap terbaca.
COLORS_LIGHT = {
    "kiwi_bare_bg": "#FFFFFF",
    "kiwi_bare_surface": "#F8F9FA",
    "kiwi_bare_pill_bg": "#F0F1F3",
    "kiwi_bare_text": "#1F1F1F",
    "kiwi_bare_text_secondary": "#5F6368",
    "kiwi_bare_icon": "#1F1F1F",
    "kiwi_bare_icon_disabled": "#BDC1C6",
    "kiwi_bare_accent": "#0B57D0",
    "kiwi_bare_divider": "#E3E5E8",
    "kiwi_bare_tab_card_bg": "#FFFFFF",
    "kiwi_bare_scrim": "#66000000",
}
COLORS_NIGHT = {
    "kiwi_bare_bg": "#000000",
    "kiwi_bare_surface": "#0A0A0A",
    "kiwi_bare_pill_bg": "#1A1A1A",
    "kiwi_bare_text": "#F2F2F2",
    "kiwi_bare_text_secondary": "#A8A8A8",
    "kiwi_bare_icon": "#F2F2F2",
    "kiwi_bare_icon_disabled": "#5A5A5A",
    "kiwi_bare_accent": "#8AB4F8",
    "kiwi_bare_divider": "#2A2A2A",
    "kiwi_bare_tab_card_bg": "#121212",
    "kiwi_bare_scrim": "#99000000",
}
DIMENS = {
    "kiwi_bare_address_row_height": "52dp",
    "kiwi_bare_minimal_address_row_height": "48dp",
    "kiwi_bare_bottom_bar_height": "56dp",
    "kiwi_bare_address_pill_height": "40dp",
    "kiwi_bare_address_pill_radius": "20dp",
    "kiwi_bare_address_pill_margin_h": "12dp",
    "kiwi_bare_icon_size": "24dp",
    "kiwi_bare_touch_target": "48dp",
    "kiwi_bare_tab_card_radius": "16dp",
    "kiwi_bare_tab_grid_spacing": "12dp",
    "kiwi_bare_tab_grid_padding": "16dp",
    "kiwi_bare_tab_drawer_width": "320dp",
    "kiwi_bare_divider_height": "1dp",
}

results, failures = [], []


def note(s):
    results.append(s)
    print(s)


def fail(s):
    failures.append(s)
    print("FAIL: " + s)


def merge_values(root, rel, entries, kind, check, create=False):
    """Merge <color>/<dimen> kiwi_bare_*; entri lain dipertahankan.

    Hanya nama kiwi_bare_* yang ditulis: token kiwi_sf_* Samsung dan
    warna stock tidak pernah disentuh patch ini.
    """
    p = root / rel
    if not p.is_file():
        if not create:
            fail(f"file hilang: {rel}")
            return
        text = ('<?xml version="1.0" encoding="utf-8"?>\n'
                f"<!-- {MARK}: token clean-room pola Bare, true black. -->\n"
                "<resources>\n</resources>\n")
        note(f"created:{rel}")
    else:
        text = p.read_text(encoding="utf-8")
    if "</resources>" not in text:
        fail(f"{rel}: </resources> tidak ada")
        return
    changed = False
    for name, value in entries.items():
        entry = f'    <{kind} name="{name}">{value}</{kind}>'
        pat = re.compile(rf'^[ \t]*<{kind} name="{re.escape(name)}">[^<]*</{kind}>',
                         re.MULTILINE)
        m = pat.search(text)
        if m:
            if m.group(0) != entry:
                text = pat.sub(entry, text, count=1)
                changed = True
        else:
            text = text.replace("</resources>", entry + "\n</resources>", 1)
            changed = True
    if changed:
        note(f"applied:merge-{rel} ({len(entries)} {kind})")
        if not check:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
    else:
        note(f"already:merge-{rel}")


def register_gni(root, entries, check):
    rel = "chrome/android/chrome_java_resources.gni"
    p = root / rel
    if not p.is_file():
        fail(f"file hilang: {rel}")
        return
    text = p.read_text(encoding="utf-8")
    anchor = '"java/res/values/colors.xml",'
    if anchor not in text:
        fail("gni: anchor values/colors.xml tidak ada")
        return
    missing = [e for e in entries if f'"{e}"' not in text]
    if not missing:
        note("already:gni-registrations")
        return
    insert = "".join(f'  "{e}",  # {MARK}\n' for e in missing)
    text = text.replace(anchor, insert + "  " + anchor, 1)
    note(f"applied:gni-registrations ({len(missing)} file)")
    if not check:
        p.write_text(text, encoding="utf-8")


def copy_overlay(root, check):
    copied, same = 0, 0
    for src in sorted(OVERLAY.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(OVERLAY)
        dst = root / rel
        if dst.is_file() and dst.read_bytes() == src.read_bytes():
            same += 1
            continue
        copied += 1
        if not check:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    note(f"overlay: copied={copied} already={same}")


def patch_toolbar_build(root, check):
    rel = "chrome/browser/ui/android/toolbar/BUILD.gn"
    p = root / rel
    if not p.is_file():
        fail(f"file hilang: {rel}")
        return
    text = p.read_text(encoding="utf-8")
    entry = ('"java/src/org/chromium/chrome/browser/toolbar/top/'
             'BareCustomize.java",')
    if entry in text:
        note("already:toolbar-build-barecustomize")
        return
    anchor = '"java/src/org/chromium/chrome/browser/toolbar/top/ToolbarPhone.java",'
    if text.count(anchor) != 1:
        fail(f"toolbar BUILD.gn: anchor ToolbarPhone count={text.count(anchor)}")
        return
    text = text.replace(anchor, anchor + f"\n    {entry}  # {MARK}", 1)
    note("applied:toolbar-build-barecustomize")
    if not check:
        p.write_text(text, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--check", action="store_true",
                    help="laporkan saja, jangan tulis")
    args = ap.parse_args()
    root = pathlib.Path(args.root).expanduser()
    if not root.is_dir():
        print(f"FAIL: root tidak ada: {root}")
        return 1
    if not OVERLAY.is_dir():
        print(f"FAIL: overlay tidak ada: {OVERLAY}")
        return 1

    merge_values(root, "chrome/android/java/res/values/colors.xml",
                 COLORS_LIGHT, "color", args.check)
    merge_values(root, "chrome/android/java/res/values-night/colors.xml",
                 COLORS_NIGHT, "color", args.check, create=True)
    merge_values(root, "chrome/android/java/res/values/dimens.xml",
                 DIMENS, "dimen", args.check)
    copy_overlay(root, args.check)
    register_gni(root, ["java/res/values-night/colors.xml"], args.check)
    patch_toolbar_build(root, args.check)

    if failures:
        print(f"HASIL: FAIL ({len(failures)})")
        return 1
    print("HASIL: OK" + (" (check)" if args.check else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
