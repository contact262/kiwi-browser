#!/usr/bin/env python3
"""Kiwi 159 quetta tahap A: stop app redirection (opt-in, default mati).

Yang dilakukan (sempit + aman, satu build Java):
  * salin QuettaStopAppRedirect.java ke components/external_intents,
  * daftarkan di BUILD.gn android_library("java") sources,
  * hook di ExternalNavigationHandler.shouldOverrideUrlLoading sesudah
    browserFallbackUrl dihitung: bila pref kiwi_stop_app_redirect ON dan
    navigasi renderer-initiated main-frame http/https (atau intent://
    ber-fallback) tanpa gestur (atau mode strict), navigasi tetap di tab
    (NO_OVERRIDE) / diarahkan ke fallback (NAVIGATE_TAB). Pref default
    false = perilaku stock persis sampai toggle Settings tahap B ada.

Yang TIDAK dilakukan (tahap B/C, lihat CHECKLIST-QUETTA.md): toggle UI +
allowlist per situs, GPC default-on, cookie 3P default, kontrol script
per situs di shields, fingerprint, Data Vault, video downloader/player.
Anchor hilang/berubah = exit 1 (gagal keras, anti bug gel2 diam-diam).
Idempotent: apply kedua = 0 perubahan.

Urutan integrasi: diet -> locale -> toolbar gel2 -> adblock-amoled ->
samsung-full -> quetta, sebelum gn gen.
Pakai: python3 apply_quetta159.py --root chromium/src [--check]
"""
import argparse
import pathlib
import shutil
import sys

HERE = pathlib.Path(__file__).parent
OVERLAY = HERE / "overlay"
MARK = "KIWI159-QUETTA"

JAVA_REL = ("components/external_intents/android/java/src/org/chromium/"
            "components/external_intents/QuettaStopAppRedirect.java")
HANDLER_REL = ("components/external_intents/android/java/src/org/chromium/"
               "components/external_intents/ExternalNavigationHandler.java")
BUILD_REL = "components/external_intents/android/BUILD.gn"
BUILD_ANCHOR = ('    "java/src/org/chromium/components/external_intents/'
                'ExternalNavigationParams.java",\n')
BUILD_ENTRY = ('    "java/src/org/chromium/components/external_intents/'
               'QuettaStopAppRedirect.java",\n')
HOOK_ANCHOR = "        targetIntent.removeExtra(EXTRA_BROWSER_FALLBACK_URL);\n"
HOOK = HOOK_ANCHOR + """
        // KIWI159-QUETTA: stop app redirection (opt-in, default mati;
        // lihat QuettaStopAppRedirect untuk aturan + batas tahap A).
        if (QuettaStopAppRedirect.shouldStayInBrowser(
                params.getUrl().getScheme(),
                browserFallbackUrl.isValid(),
                params.isRendererInitiated(),
                params.isMainFrame(),
                params.hasUserGesture(),
                QuettaStopAppRedirect.isEnabled(),
                QuettaStopAppRedirect.isStrict())) {
            if (isIntentUrl) {
                return OverrideUrlLoadingResult.forNavigateTab(
                        browserFallbackUrl, params);
            }
            return OverrideUrlLoadingResult.forNoOverride();
        }
"""

results, failures = [], []


def note(s):
    results.append(s)
    print(s)


def fail(s):
    failures.append(s)
    print("FAIL: " + s)


def patch_text(root, rel, anchor, replacement, label, check):
    """Sisip replacement menggantikan anchor sekali; idempotent via MARK."""
    p = root / rel
    if not p.is_file():
        fail(f"file hilang: {rel}")
        return
    text = p.read_text(encoding="utf-8")
    if MARK in text and label == "hook":
        note(f"already:{label}")
        return
    if replacement.strip() in text:
        note(f"already:{label}")
        return
    if text.count(anchor) != 1:
        fail(f"anchor {label} ketemu {text.count(anchor)}x (wajib 1x) di {rel}")
        return
    if check:
        note(f"would-apply:{label}")
        return
    p.write_text(text.replace(anchor, replacement, 1), encoding="utf-8")
    note(f"applied:{label}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="root chromium/src")
    ap.add_argument("--check", action="store_true",
                    help="cek anchor saja, tidak menulis")
    args = ap.parse_args()
    root = pathlib.Path(args.root)

    # 1. File Java overlay.
    src = OVERLAY / JAVA_REL
    dst = root / JAVA_REL
    if not src.is_file():
        fail(f"overlay hilang: {src}")
    elif dst.is_file() and dst.read_bytes() == src.read_bytes():
        note("already:java")
    elif args.check:
        note("would-apply:java")
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        note("applied:java")

    # 2. BUILD.gn sources.
    patch_text(root, BUILD_REL, BUILD_ANCHOR, BUILD_ANCHOR + BUILD_ENTRY,
               "build-gn", args.check)

    # 3. Hook handler.
    patch_text(root, HANDLER_REL, HOOK_ANCHOR, HOOK, "hook", args.check)

    if failures:
        print(f"HASIL: GAGAL ({len(failures)}): " + "; ".join(failures))
        return 1
    print("HASIL: OK " + " ".join(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
