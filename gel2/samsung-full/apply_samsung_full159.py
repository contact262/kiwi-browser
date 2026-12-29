#!/usr/bin/env python3
"""Kiwi 159 samsung-full: tema overlay opsional clean-room ala Samsung.

Di atas standar Bare (skin != layout; pref primer bersama Bare).
Spec A bedah sungguhan Samsung 31.1.1.8: SPEC-UNTUK-KIWI.md +
REPORT.md di ~/workspace/browser-research/samsung/ (nama resource
terbukti, dimen persis belum terdekode — angka di sini target Kiwi,
jangan diklaim angka Samsung; aset/ikon/string Samsung tidak disalin).
Tahap A (resource + logika murni, risiko rendah) dari spec SPEC-UI.md:
  * token warna kiwi_sf_* di values/colors.xml (light) +
    values-night/colors.xml (dark/AMOLED-leaning; AMOLED murni tetap lewat
    core override + gate dynamic color patch adblock-amoled),
  * dimens kiwi_sf_* di values/dimens.xml,
  * 20 ikon vector clean-room ic_kiwi_sf_* + 3 shape, terdaftar di
    chrome_java_resources.gni (nama unik, TIDAK menimpa drawable stock),
  * layout kiwi_sf_menu_grid_item.xml terdaftar di gni,
  * SamsungFullCustomize.java (customize dua tingkat primer bersama Bare
    maks-7 + sekunder maks-8 + overflow menu grid kolom portrait/landscape,
    drag/drop murni tolak-bukan-evict, swipe paging toggle+guard tepi,
    Secret biometrik opt-in + screenshot default tolak, resolve dark
    sistem/manual/true-black Kiwi) + entri BUILD.gn toolbar,
  * layout tombol bottom bar ikon+label + ripple/latar radius besar,
    token warna Secret, integer kolom menu grid.

Yang TIDAK dilakukan patch ini (tahap B, Java wiring, jangan klaim):
nav row/bottom bar tampil, adapter menu grid menggantikan ListView
AppMenu, layar drag/drop customize, FLAG_SECURE/biometrik Secret
terpasang, wiring tombol katalog baru di ToolbarPhone. Kelompok B spec
(tab manager stroke per mode+search, Video Assistant double-tap,
reader tema, adaptif fold/tablet) menyusul, dicatat di SPEC-UI.md.
Urutan integrasi: diet -> locale -> toolbar gel2 -> adblock-amoled ->
ini -> bare.
Idempotent; anchor hilang = exit 1 (anti bug gel2 missing diam-diam).

Pakai: python3 apply_samsung_full159.py --root chromium/src [--check]
"""
import argparse
import pathlib
import re
import shutil
import sys

HERE = pathlib.Path(__file__).parent
OVERLAY = HERE / "overlay"
MARK = "KIWI159-SAMSUNG-FULL"

# TARGET Kiwi clean-room (dimen Samsung belum terdekode — REPORT.md).
COLORS_LIGHT = {
    "kiwi_sf_bg": "#FFFFFF",
    "kiwi_sf_surface": "#F7F7F7",
    "kiwi_sf_pill_bg": "#F0F0F0",
    "kiwi_sf_text": "#252525",
    "kiwi_sf_text_secondary": "#6B6B6B",
    "kiwi_sf_icon": "#252525",
    "kiwi_sf_icon_disabled": "#B5B5B5",
    "kiwi_sf_accent": "#0B6FE0",
    "kiwi_sf_divider": "#E3E3E3",
    "kiwi_sf_tab_card_bg": "#FFFFFF",
    "kiwi_sf_scrim": "#66000000",
    "kiwi_sf_secret_bg": "#ECEAF4",
    "kiwi_sf_secret_surface": "#FFFFFF",
    "kiwi_sf_secret_text": "#2A2440",
    "kiwi_sf_secret_accent": "#5B4BC4",
}
COLORS_NIGHT = {
    "kiwi_sf_bg": "#101010",
    "kiwi_sf_surface": "#1A1A1A",
    "kiwi_sf_pill_bg": "#262626",
    "kiwi_sf_text": "#F2F2F2",
    "kiwi_sf_text_secondary": "#A8A8A8",
    "kiwi_sf_icon": "#F2F2F2",
    "kiwi_sf_icon_disabled": "#5A5A5A",
    "kiwi_sf_accent": "#4DA3FF",
    "kiwi_sf_divider": "#2E2E2E",
    "kiwi_sf_tab_card_bg": "#1E1E1E",
    "kiwi_sf_scrim": "#99000000",
    "kiwi_sf_secret_bg": "#14121F",
    "kiwi_sf_secret_surface": "#1E1B30",
    "kiwi_sf_secret_text": "#E6E2F5",
    "kiwi_sf_secret_accent": "#A99CFF",
}
DIMENS = {
    "kiwi_sf_nav_row_height": "56dp",
    "kiwi_sf_address_row_height": "52dp",
    "kiwi_sf_address_pill_height": "40dp",
    "kiwi_sf_address_pill_radius": "20dp",
    "kiwi_sf_address_pill_margin_h": "12dp",
    "kiwi_sf_icon_size": "24dp",
    "kiwi_sf_touch_target": "48dp",
    "kiwi_sf_menu_cell_width": "72dp",
    "kiwi_sf_menu_cell_height": "76dp",
    "kiwi_sf_menu_cell_padding_top": "8dp",
    "kiwi_sf_menu_icon_circle": "48dp",
    "kiwi_sf_menu_label_text_size": "12sp",
    "kiwi_sf_sheet_radius": "24dp",
    "kiwi_sf_sheet_padding_h": "16dp",
    "kiwi_sf_tab_card_radius": "16dp",
    "kiwi_sf_tab_grid_spacing": "12dp",
    "kiwi_sf_tab_grid_padding": "16dp",
    "kiwi_sf_customize_slot": "52dp",
    "kiwi_sf_divider_height": "1dp",
    "kiwi_sf_bottom_bar_corner_radius": "28dp",
    "kiwi_sf_bottom_button_height": "56dp",
    "kiwi_sf_bottom_button_ripple_radius": "28dp",
    "kiwi_sf_bottom_label_text_size": "11sp",
}
INTEGERS = {
    "kiwi_sf_menu_grid_columns": "4",
    "kiwi_sf_menu_grid_columns_land": "6",
}

results, failures = [], []


def note(s):
    results.append(s)
    print(s)


def fail(s):
    failures.append(s)
    print("FAIL: " + s)


def merge_values(root, rel, entries, kind, check, create=False):
    """Merge <color>/<dimen> kiwi_sf_* ke file values yang sudah ada.

    Entri lama dengan nama sama diganti nilainya (idempotent), entri lain
    dipertahankan. File hilang = FAIL kecuali create=True (values-night).
    """
    p = root / rel
    if not p.is_file():
        if not create:
            fail(f"file hilang: {rel}")
            return
        text = ('<?xml version="1.0" encoding="utf-8"?>\n'
                f"<!-- {MARK}: token clean-room ala Samsung. -->\n"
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
        if pat.search(text):
            if pat.search(text).group(0) != entry:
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
    """Daftarkan resource baru di chrome_java_resources.gni."""
    rel = "chrome/android/chrome_java_resources.gni"
    p = root / rel
    if not p.is_file():
        fail(f"file hilang: {rel}")
        return
    text = p.read_text(encoding="utf-8")
    # Anchor sisip: entri values/colors.xml (terverifikasi ada di overlay 159).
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
    """Salin drawable/layout/java dari overlay/ ke tree target."""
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
             'SamsungFullCustomize.java",')
    if entry in text:
        note("already:toolbar-build-samsungfull")
        return
    anchor = '"java/src/org/chromium/chrome/browser/toolbar/top/ToolbarPhone.java",'
    if text.count(anchor) != 1:
        fail(f"toolbar BUILD.gn: anchor ToolbarPhone count={text.count(anchor)}")
        return
    text = text.replace(anchor, anchor + f"\n    {entry}  # {MARK}", 1)
    note("applied:toolbar-build-samsungfull")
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
    merge_values(root, "chrome/android/java/res/values/integers.xml",
                 INTEGERS, "integer", args.check, create=True)
    copy_overlay(root, args.check)
    # rel overlay: chrome/android/java/res/... -> gni: java/res/...
    gni_entries = []
    for src in sorted((OVERLAY / "chrome/android/java/res").rglob("*")):
        if src.is_file():
            gni_entries.append("java/res/" + str(
                src.relative_to(OVERLAY / "chrome/android/java/res")))
    register_gni(root, gni_entries, args.check)
    # values-night juga wajib terdaftar (patch adblock-amoled mungkin sudah).
    register_gni(root, ["java/res/values-night/colors.xml",
                        "java/res/values/integers.xml"], args.check)
    patch_toolbar_build(root, args.check)

    if failures:
        print(f"HASIL: FAIL ({len(failures)})")
        return 1
    print("HASIL: OK" + (" (check)" if args.check else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
