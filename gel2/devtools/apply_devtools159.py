#!/usr/bin/env python3
"""Kiwi 159 devtools tahap A aman (Muse, tanpa agy; lumo-max dinilai kritis).

Audit overlay kiwi-159 lokal 2026-12-29: DevTools-as-tab upstream ADA
(menu More tools > Dev tools, gate isDevToolsAllowedFor; handler
ChromeActivity dev_tools/dev_tools_console/dev_tools_inspect/view_source;
ids + ic_devtools ada; DevToolsWindowAndroid dari upstream saat build,
tidak di overlay). Yang KURANG di HP: Console/Inspect tidak punya item
menu (hanya shortcut keyboard fisik) -> harus buka DevTools dulu lalu
cari panel. Patch ini menambah item Console + Inspect di submenu
More tools, DI DALAM gate shouldShowDevToolsItem yang sama (bukan
main_menu statis: item akan selalu tampil walau tidak diizinkan).
Handler sudah ada + berguard isDevToolsAllowedFor; patcher GAGAL KERAS
bila handler/gate hilang (anti menu mati / anti bypass).

TIDAK disentuh: DevToolsServer (remote debugging socket abstrak),
pref DEV_TOOLS_REMOTE_DEBUGGING_ALLOWED, AppMenuBridge.openDevTools
stub kosong (jalur developer_tools_id mati, biarkan), frontend
devtools (tahap B), view-source (menu lane cromite).
CDP TCP tanpa auth TIDAK dihidupkan dalam bentuk apa pun.

Urutan integrasi: ... -> cromite -> devtools, sebelum gn gen.
Pakai: python3 apply_devtools159.py --root chromium/src [--check]
Idempotent; anchor hilang/ambigu = exit 1.
"""
import argparse
import pathlib
import sys

MARK = "KIWI159-DEVTOOLS"
BUILDER = ("chrome/android/java/src/org/chromium/chrome/browser/"
           "tabbed_mode/MoreToolsItemBuilder.java")
DELEGATE = ("chrome/android/java/src/org/chromium/chrome/browser/"
            "tabbed_mode/TabbedAppMenuPropertiesDelegate.java")
ACTIVITY = ("chrome/android/java/src/org/chromium/chrome/browser/"
            "app/ChromeActivity.java")
STRINGS = "chrome/android/java/res/values/strings.xml"
IDS = "chrome/android/java/res/values/ids.xml"

BUILDER_METHODS = '''
    /** %s: Console langsung (handler+guard ChromeActivity sudah ada). */
    public ListItem buildDevToolsConsoleItem() {
        return AppMenuItemUtils.createStandardListItem(
                AppMenuItemUtils.buildModelForStandardMenuItem(
                        mContext,
                        mAppMenuItemTheme,
                        R.id.dev_tools_console,
                        R.string.menu_dev_tools_console,
                        Resources.ID_NULL,
                        mIsMenuIconAtStart),
                /* showIcon= */ false);
    }

    /** %s: Inspect langsung (handler+guard ChromeActivity sudah ada). */
    public ListItem buildDevToolsInspectItem() {
        return AppMenuItemUtils.createStandardListItem(
                AppMenuItemUtils.buildModelForStandardMenuItem(
                        mContext,
                        mAppMenuItemTheme,
                        R.id.dev_tools_inspect,
                        R.string.menu_dev_tools_inspect,
                        Resources.ID_NULL,
                        mIsMenuIconAtStart),
                /* showIcon= */ false);
    }
''' % (MARK, MARK)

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


def verify_handlers(root):
    """Menu tanpa handler/guard = fitur palsu atau bypass; gagal keras."""
    text = read(root, ACTIVITY)
    if text is None:
        return
    for needle in ("R.id.dev_tools", "DevToolsWindowAndroid.openDevTools(",
                   "R.id.dev_tools_console",
                   "DevToolsWindowAndroid.openDevToolsConsole(",
                   "R.id.dev_tools_inspect",
                   "DevToolsWindowAndroid.openDevToolsInspect(",
                   "DevToolsWindowAndroid.isDevToolsAllowedFor("):
        if needle not in text:
            fail(f"ChromeActivity.java: handler/guard hilang: {needle}")
    ids = read(root, IDS)
    if ids is not None:
        for name in ("dev_tools", "dev_tools_console", "dev_tools_inspect"):
            if f'name="{name}"' not in ids:
                fail(f"ids.xml: id hilang: {name}")
    if not failures:
        note("verified:handler+guard dev_tools/console/inspect + ids ada")


def patch_builder(root, check):
    text = read(root, BUILDER)
    if text is None:
        return
    if MARK in text:
        if text.count("buildDevToolsConsoleItem") != 1 or \
                text.count("buildDevToolsInspectItem") != 1:
            fail("MoreToolsItemBuilder.java: marker ada tapi method != 1")
        else:
            note("already:" + BUILDER)
        return
    if "buildDevToolsConsoleItem" in text or \
            "buildDevToolsInspectItem" in text:
        fail("MoreToolsItemBuilder.java: method sudah ada tanpa marker, "
             "periksa manual (anti dobel)")
        return
    # Sisip sebelum kurung tutup terakhir kelas, sesudah buildDevToolsItem.
    anchor = "                        R.string.menu_dev_tools,"
    if text.count(anchor) != 1:
        fail(f"MoreToolsItemBuilder.java: anchor menu_dev_tools "
             f"count={text.count(anchor)}")
        return
    tail = "                /* showIcon= */ false);\n    }\n}"
    if not text.rstrip().endswith(tail):
        fail("MoreToolsItemBuilder.java: ekor kelas tidak dikenal, "
             "periksa manual")
        return
    stripped = text.rstrip()
    new = stripped[: -len("}")] + BUILDER_METHODS + "}\n"
    write(root, BUILDER, new, check)


def patch_delegate(root, check):
    text = read(root, DELEGATE)
    if text is None:
        return
    if MARK in text:
        if text.count("buildDevToolsConsoleItem()") != 1 or \
                text.count("buildDevToolsInspectItem()") != 1:
            fail("TabbedAppMenuPropertiesDelegate.java: marker ada tapi "
                 "panggilan != 1")
        else:
            note("already:" + DELEGATE)
        return
    anchor = ("                    if (mMoreToolsItemBuilder"
              ".shouldShowDevToolsItem(currentTab)) {\n"
              "                        submenuItems.add(mMoreToolsItemBuilder"
              ".buildDevToolsItem());\n"
              "                    }")
    if text.count(anchor) != 1:
        fail(f"TabbedAppMenuPropertiesDelegate.java: anchor gate "
             f"shouldShowDevToolsItem count={text.count(anchor)}")
        return
    new_anchor = (
        "                    if (mMoreToolsItemBuilder"
        ".shouldShowDevToolsItem(currentTab)) {\n"
        "                        submenuItems.add(mMoreToolsItemBuilder"
        ".buildDevToolsItem());\n"
        f"                        // {MARK}: Console/Inspect di gate sama.\n"
        "                        submenuItems.add(mMoreToolsItemBuilder"
        ".buildDevToolsConsoleItem());\n"
        "                        submenuItems.add(mMoreToolsItemBuilder"
        ".buildDevToolsInspectItem());\n"
        "                    }")
    write(root, DELEGATE, text.replace(anchor, new_anchor, 1), check)


def patch_strings(root, check):
    text = read(root, STRINGS)
    if text is None:
        return
    if 'name="menu_dev_tools_console"' in text and \
            'name="menu_dev_tools_inspect"' in text:
        note("already:" + STRINGS)
        return
    if 'name="menu_dev_tools_console"' in text or \
            'name="menu_dev_tools_inspect"' in text:
        fail("strings.xml: satu string devtools ada, satu hilang, "
             "periksa manual")
        return
    anchor = ('    <string name="main_menu_developer_tools">'
              'Developer tools</string>')
    if text.count(anchor) != 1:
        fail(f"strings.xml: anchor main_menu_developer_tools "
             f"count={text.count(anchor)}")
        return
    add = (anchor + f'\n    <!-- {MARK} -->'
           '\n    <string name="menu_dev_tools_console">'
           'Dev tools console</string>'
           '\n    <string name="menu_dev_tools_inspect">'
           'Dev tools inspect</string>')
    write(root, STRINGS, text.replace(anchor, add, 1), check)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    root = pathlib.Path(args.root)
    verify_handlers(root)
    patch_builder(root, args.check)
    patch_delegate(root, args.check)
    patch_strings(root, args.check)
    if failures:
        print(f"HASIL devtools159 FAIL ({len(failures)})")
        return 1
    print("HASIL devtools159 OK" + (" (check)" if args.check else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
