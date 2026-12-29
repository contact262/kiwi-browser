#!/usr/bin/env python3
"""Kiwi 159 copy-link tahap A: copy link/sanitized di long-press shields.

Yang dilakukan (sempit + aman, sisi ekstensi shields saja):
  * salin overlay/shared/copy-link.js -> <root>/shared/copy-link.js
    (import TRACKING_PARAMS/sanitizeUrl dari privacy.js, satu sumber),
  * service-worker.js: import copy-link, menu copy raw+sanitized untuk
    contexts link/image/video/audio/page (sebelumnya sanitized link
    saja), handler memakai copyPayload (guard URL signed: sanitized
    mengembalikan raw) + writeClipboardInPage (Clipboard API ->
    execCommand) dengan hasil dicek dan feedback badge; kegagalan
    dilaporkan via badge "!" + console, bukan catch diam.

Yang TIDAK dilakukan (tahap B, lihat CHECKLIST-COPYLINK.md): tombol
copy di dialog unduhan + item antrian download (Java Chromium, anchor
chrome/ tidak ada di overlay sparse lokal — patch buta dilarang),
deteksi media (Quetta Q1/1DM D9), repack CRX + bump versi (lane rust;
manifest version + kExtensionVersion + CRX bertiga bersama).
Anchor hilang/berubah = exit 1 (gagal keras). Idempotent.

Urutan integrasi: sesudah rust (shields 0.2.2), sebelum repack CRX.
Pakai: python3 apply_copy_link159.py --root <dir ekstensi shields> [--check]
"""
import argparse
import pathlib
import shutil
import sys

HERE = pathlib.Path(__file__).parent
OVERLAY_JS = HERE / "overlay" / "shared" / "copy-link.js"
MARK = "KIWI159-COPYLINK"

SW_REL = "background/service-worker.js"
PRIVACY_REL = "shared/privacy.js"
COPYLINK_REL = "shared/copy-link.js"

IMPORT_ANCHOR = ('import { LEVELS, levelFeatures, privacyRules, dataSaverRules, '
                 'sanitizeUrl, idleTabs, PRIVACY_ID_RANGE, DATASAVER_ID_RANGE } '
                 'from "../shared/privacy.js";\n')
IMPORT_ADD = IMPORT_ANCHOR + (
    '// KIWI159-COPYLINK: copy link/sanitized long-press (guard signed).\n'
    'import { COPY_MENU_ITEMS, copyPayload, modeForMenuId, resolveTarget, '
    'isInjectableUrl, writeClipboardInPage } from "../shared/copy-link.js";\n')

MENU_ANCHOR = ('  chrome.contextMenus.create({ id: "copy-sanitized", '
               'title: "Copy Sanitized Link", contexts: ["link"] });\n')
MENU_NEW = (
    '  // KIWI159-COPYLINK: raw (jalur download) + sanitized (shields),\n'
    '  // contexts link/image/video/audio/page.\n'
    '  for (const item of COPY_MENU_ITEMS) chrome.contextMenus.create(item);\n')

HANDLER_ANCHOR = '''  if (info.menuItemId === "copy-sanitized" && info.linkUrl) {
    const clean = sanitizeUrl(info.linkUrl);
    await chrome.scripting.executeScript({ target: { tabId: tab.id },
      func: (t) => navigator.clipboard.writeText(t), args: [clean] }).catch(() => {});
  }
'''
HANDLER_NEW = '''  // KIWI159-COPYLINK: payload sinkron (tanpa await sebelum clipboard),
  // URL signed tidak disanitasi, hasil inject dicek + feedback badge.
  const copyMode = modeForMenuId(info.menuItemId);
  if (copyMode) {
    const target = resolveTarget(info);
    let ok = false;
    if (target && isInjectableUrl(tab.url || info.pageUrl || target)) {
      const payload = copyPayload(target, copyMode);
      try {
        const [res] = await chrome.scripting.executeScript({
          target: { tabId: tab.id }, func: writeClipboardInPage,
          args: [payload.text] });
        ok = !!(res && res.result && res.result.ok);
        if (!ok) console.warn("copy-link gagal:", res && res.result);
      } catch (e) {
        console.warn("copy-link inject gagal:", e);
      }
    } else {
      console.warn("copy-link: halaman tidak bisa di-inject", tab.url);
    }
    await chrome.action.setBadgeText({ text: ok ? "\\u2713" : "!" }).catch(() => {});
    setTimeout(() => chrome.action.setBadgeText({ text: "" }).catch(() => {}), 2000);
  }
'''


def fail(msg):
    print(f"FAIL: {msg}", file=sys.stderr)
    return 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="dir ekstensi shields")
    ap.add_argument("--check", action="store_true",
                    help="hanya laporkan would-apply/already, tanpa menulis")
    args = ap.parse_args()
    root = pathlib.Path(args.root)
    sw = root / SW_REL
    if not sw.is_file():
        return fail(f"{SW_REL} tidak ada di {root}")
    if not (root / PRIVACY_REL).is_file():
        return fail(f"{PRIVACY_REL} tidak ada (satu sumber tracking wajib ada)")
    if not OVERLAY_JS.is_file():
        return fail("overlay/shared/copy-link.js hilang dari lane ini")

    text = sw.read_text()
    already = MARK in text and (root / COPYLINK_REL).is_file()
    if already:
        print("already-applied:copy-link")
        return 0
    for name, anchor in [("import", IMPORT_ANCHOR), ("menu", MENU_ANCHOR),
                         ("handler", HANDLER_ANCHOR)]:
        if text.count(anchor) != 1:
            return fail(f"anchor {name} ditemukan {text.count(anchor)}x (wajib 1x)")
    if args.check:
        print("would-apply:copy-link-js/import/menu/handler")
        return 0

    shutil.copyfile(OVERLAY_JS, root / COPYLINK_REL)
    text = text.replace(IMPORT_ANCHOR, IMPORT_ADD)
    text = text.replace(MENU_ANCHOR, MENU_NEW)
    text = text.replace(HANDLER_ANCHOR, HANDLER_NEW)
    assert text.count(MARK) == 3, "marker tidak lengkap sesudah patch"
    sw.write_text(text)
    print("applied:copy-link-js/import/menu/handler")
    return 0


if __name__ == "__main__":
    sys.exit(main())
