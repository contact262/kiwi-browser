#!/usr/bin/env python3
"""Kiwi 159 cromite tahap A aman (clean-room, perilaku ala Cromite).

Yang BENAR-BENAR diwire patch ini (anchor terverifikasi di overlay
kiwi-159 lokal 2026-12-29, handler sudah ada tapi menu tidak ada):
  * Menu utama: item View source (@id/view_source) + Exit
    (@id/exit_id) di chrome/android/java/res/menu/main_menu.xml.
    Handler nyata di ChromeActivity.onMenuOrKeyboardAction:
    exit_id -> closeAllTabs + ApplicationLifetime.terminate(false);
    view_source -> webContents.getMainFrame().viewSource() dengan
    guard DevToolsWindowAndroid.canViewSource. Patcher GAGAL KERAS
    bila handler itu hilang (anti menu mati).
  * ids.xml: item exit_id (view_source sudah ada baris 79 overlay).
  * strings.xml: menu_view_source (main_menu_exit sudah ada).

Yang TIDAK diklaim patch ini (tahap B/C, lihat CHECKLIST-GABUNGAN.md):
API fingerprinting off+toggle, always-incognito, clear-on-restart,
DoH secure default, de-Google, bookmark import/export handler
(menu XML ada, handler belum terverifikasi di overlay), audio
background, homepage-sebagai-NTP, proxy/PAC/multi-proxy (urutan B).
Tidak port adblock/firewall Cromite; shields adblock-rust tetap.
Tidak menyalin patch Cromite (GPL-2/3) — perilaku saja.

Urutan integrasi: diet -> locale -> toolbar -> adblock-amoled ->
samsung-full -> cromite, sebelum gn gen.
Pakai: python3 apply_cromite159.py --root chromium/src [--check]
Idempotent; anchor hilang/ambigu = exit 1.
"""
import argparse
import pathlib
import sys

MARK = "KIWI159-CROMITE"
MENU = "chrome/android/java/res/menu/main_menu.xml"
IDS = "chrome/android/java/res/values/ids.xml"
STRINGS = "chrome/android/java/res/values/strings.xml"
ACTIVITY = "chrome/android/java/src/org/chromium/chrome/browser/app/ChromeActivity.java"
BOOKMARK_MENU = "chrome/android/java/res/menu/bookmark_action_bar_menu.xml"

MENU_ITEMS = """        <!-- %s: view-source + exit, handler ChromeActivity sudah ada. -->
        <item android:id="@+id/view_source"
            android:title="@string/menu_view_source"
            android:icon="@drawable/ic_devtools" />
        <item android:id="@+id/exit_id"
            android:title="@string/main_menu_exit"
            android:icon="@drawable/ic_exit_to_app_white_24dp" />
""" % MARK

results, failures = [], []


def note(s):
    results.append(s)
    print(s)


def fail(s):
    failures.append(s)
    print("FAIL: " + s)


def read(root, rel):
    p = root / rel
    if not p.is_file():
        fail(f"file hilang: {rel}")
        return None
    return p.read_text(encoding="utf-8")


def write(root, rel, text, check):
    if not check:
        (root / rel).write_text(text, encoding="utf-8")
    note(("check:" if check else "applied:") + rel)


def patch_menu(root, check):
    text = read(root, MENU)
    if text is None:
        return
    if MARK in text:
        if text.count('android:id="@+id/exit_id"') != 1 or \
                text.count('android:id="@+id/view_source"') != 1:
            fail("main_menu.xml: marker ada tapi item exit/view_source != 1")
        else:
            note("already:" + MENU)
        return
    if 'android:id="@+id/exit_id"' in text or \
            'android:id="@+id/view_source"' in text:
        fail("main_menu.xml: exit/view_source sudah ada tanpa marker, "
             "periksa manual (anti dobel)")
        return
    anchor = '        <item android:id="@+id/preferences_id"'
    if text.count(anchor) != 1:
        fail(f"main_menu.xml: anchor preferences_id count={text.count(anchor)}")
        return
    write(root, MENU, text.replace(anchor, MENU_ITEMS + anchor, 1), check)


def patch_ids(root, check):
    text = read(root, IDS)
    if text is None:
        return
    if 'name="exit_id"' in text:
        note("already:" + IDS)
        return
    anchor = '    <item type="id" name="view_source" />'
    if text.count(anchor) != 1:
        fail(f"ids.xml: anchor view_source count={text.count(anchor)}")
        return
    write(root, IDS,
          text.replace(anchor,
                       anchor + f'\n    <!-- {MARK} -->\n'
                                '    <item type="id" name="exit_id" />', 1),
          check)


def patch_strings(root, check):
    text = read(root, STRINGS)
    if text is None:
        return
    if 'name="menu_view_source"' in text:
        note("already:" + STRINGS)
        return
    anchor = '    <string name="main_menu_exit">Exit</string>'
    if text.count(anchor) != 1:
        fail(f"strings.xml: anchor main_menu_exit count={text.count(anchor)}")
        return
    write(root, STRINGS,
          text.replace(anchor,
                       anchor + f'\n    <!-- {MARK} -->\n'
                                '    <string name="menu_view_source">'
                                'View source</string>', 1),
          check)


def verify_handlers(root):
    """Menu tanpa handler = fitur palsu; gagal keras bila handler hilang."""
    text = read(root, ACTIVITY)
    if text is None:
        return
    # Overlay kiwi-159 repo (788ff9e) exit = finishAffinity();
    # salinan lokal lama terminate. Terima salah satu, wajib ada.
    if "ApplicationLifetime.terminate" not in text and \
            "finishAffinity()" not in text:
        fail("ChromeActivity.java: handler hilang: exit terminate/finishAffinity")
    for needle in ("R.id.exit_id",
                   "R.id.view_source", "getMainFrame().viewSource()",
                   "canViewSource"):
        if needle not in text:
            fail(f"ChromeActivity.java: handler hilang: {needle}")
    if not failures:
        note("verified:handler exit+view_source di ChromeActivity.java")


def report_bookmark_menu(root):
    """Lapor saja: menu import/export ada, handler belum terverifikasi."""
    p = root / BOOKMARK_MENU
    if p.is_file():
        t = p.read_text(encoding="utf-8")
        has = ('android:id="@+id/import_bookmarks"' in t and
               'android:id="@+id/export_bookmarks"' in t)
        note("report:bookmark import/export menu "
             + ("ADA (handler BELUM terverifikasi, tahap B)" if has
                else "TIDAK LENGKAP (tahap B)"))
    else:
        note("report:bookmark_action_bar_menu.xml tidak ada (tahap B)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    root = pathlib.Path(args.root)
    verify_handlers(root)
    patch_menu(root, args.check)
    patch_ids(root, args.check)
    patch_strings(root, args.check)
    report_bookmark_menu(root)
    if failures:
        print(f"HASIL cromite159 FAIL ({len(failures)})")
        return 1
    print("HASIL cromite159 OK" + (" (check)" if args.check else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
