#!/usr/bin/env python3
"""Kiwi 159 Brave kelompok A: default privasi ketat (patch pref, tahap A).

Anchor TERVERIFIKASI di overlay Kiwi 159 lokal
(~/workspace/kiwi-swarm-true-audit/kiwi-159, 2026-12-29):
  * chrome/browser/ui/browser_ui_prefs.cc
      kEnableDoNotTrack TETAP false (vonis lumo-max: GPC saja yang aktif,
        DNT+GPC dobel sinyal; Brave pun GPC on / DNT off) — diasertasi.
      kHttpsFirstBalancedMode false -> true  (HTTPS-first seimbang ala Brave;
        BUKAN kHttpsOnlyModeEnabled: strict-only memecah situs http lokal/
        intranet dengan interstitial. kHttpsUpgradesEnabled sudah true,
        kHttpsFirstModeIncognito sudah true — diasertasi, tidak diubah.)
  * chrome/browser/signin/account_consistency_mode_manager.cc
      kSigninAllowedOnNextStartup true -> false
        (matikan sign-in/sync Google default ala Origin, perintah Nimda
        eksplisit. Keberatan lumo-max dicatat di PENILAIAN-LUMO.md: sync
        bookmark Google mati + re-auth; itu memang tujuan Origin, dan
        MV3 Web Store Kiwi tidak butuh sign-in Google. WAJIB tahap B:
        toggle UI untuk menyalakan lagi, verifikasi di HP.)
  * chrome/browser/browser_process_impl.cc
      kMetricsReportingEnabled SUDAH false — diasertasi saja; bila suatu
        hari berubah jadi true, patcher gagal keras agar manusia menilai,
        bukan diam-diam membalik.

Cookie pihak ketiga (kCookieControlsMode): registrasi default TIDAK ada di
overlay subset lokal (kemungkinan chrome/browser/prefs/browser_prefs.cc
atau components/content_settings di tree penuh CI). Patcher mencari file
kandidat; ketemu + header enum sudah ter-include -> ganti default jadi
kBlockThirdParty simbolik (nilai int enum TIDAK ditebak). Tidak ketemu ->
FAIL keras dengan diagnostik: JANGAN wire ke integrasi sebelum anchor ini
dicek di tree penuh, atau jalankan dengan --skip-cookie bila integrasi
memutuskan cookie lewat DNR ekstensi dulu (extension/privacy-brave.js).

Query stripping + debouncing: SUDAH ada di shields 0.2.2
(rust/shields-0.2.2/extension/shared/privacy.js, Strong+ default) —
patcher ini tidak menduplikasi. GPC + De-AMP: extension/privacy-brave.js.

Idempotent; anchor hilang/ambigu = exit 1 (pola gel2 anti missing diam).
Pakai: python3 apply_brave159.py --root chromium/src [--check] [--skip-cookie]
"""
import argparse
import pathlib
import re
import sys

MARK = "KIWI159-BRAVE-A"

# (relpath, pola regex satu grup nilai, nilai baru, label)
EDITS = [
    ("chrome/browser/ui/browser_ui_prefs.cc",
     r"(prefs::kHttpsFirstBalancedMode,\s*)(false|true)", "true",
     "HTTPS-first balanced default on"),
    ("chrome/browser/signin/account_consistency_mode_manager.cc",
     r"(prefs::kSigninAllowedOnNextStartup,\s*)(false|true)", "false",
     "sign-in/sync Google default off"),
]
# Diasertasi sudah benar; berubah = gagal keras untuk dinilai manusia.
ASSERTS = [
    ("chrome/browser/ui/browser_ui_prefs.cc",
     r"prefs::kEnableDoNotTrack,\s*false",
     "DNT tetap off, GPC yang aktif (lumo)"),
    ("chrome/browser/browser_process_impl.cc",
     r"metrics::prefs::kMetricsReportingEnabled,\s*false",
     "metrics reporting default off (sudah)"),
    ("chrome/browser/ui/browser_ui_prefs.cc",
     r"prefs::kHttpsUpgradesEnabled,\s*true",
     "HTTPS upgrades default on (sudah)"),
    ("chrome/browser/ui/browser_ui_prefs.cc",
     r"prefs::kHttpsFirstModeIncognito,\s*true",
     "HTTPS-first incognito on (sudah)"),
]
COOKIE_CANDIDATES = [
    "chrome/browser/prefs/browser_prefs.cc",
    "chrome/browser/ui/browser_ui_prefs.cc",
    "components/content_settings/core/browser/cookie_settings.cc",
    "components/content_settings/core/browser/host_content_settings_map.cc",
]
COOKIE_RE = re.compile(
    r"(RegisterIntegerPref\(\s*prefs::kCookieControlsMode,\s*)"
    r"([^,\)]+(?:\([^)]*\))?)")
COOKIE_NEW = ("static_cast<int>("
              "content_settings::CookieControlsMode::kBlockThirdParty)")

results, failures = [], []


def note(s):
    results.append(s)
    print(s)


def fail(s):
    failures.append(s)
    print("FAIL: " + s)


def patch_file(root, rel, pattern, new_value, label, check):
    p = root / rel
    if not p.is_file():
        fail(f"{label}: file hilang {rel}")
        return
    text = p.read_text(encoding="utf-8")
    hits = list(re.finditer(pattern, text))
    if len(hits) != 1:
        fail(f"{label}: anchor {len(hits)}x di {rel} (wajib tepat 1)")
        return
    m = hits[0]
    if m.group(2) == new_value:
        note(f"already:{label}")
        return
    if check:
        note(f"would-apply:{label} {m.group(2)} -> {new_value}")
        return
    text = text[:m.start(2)] + new_value + text[m.end(2):]
    p.write_text(text, encoding="utf-8")
    note(f"applied:{label} {m.group(2)} -> {new_value}")


def assert_file(root, rel, pattern, label):
    p = root / rel
    if not p.is_file():
        fail(f"{label}: file hilang {rel}")
        return
    if re.search(pattern, p.read_text(encoding="utf-8")):
        note(f"assert-ok:{label}")
    else:
        fail(f"{label}: pola tidak ditemukan di {rel} — nilai manusia dulu")


def patch_cookie(root, check):
    for rel in COOKIE_CANDIDATES:
        p = root / rel
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8")
        hits = list(COOKIE_RE.finditer(text))
        if not hits:
            continue
        if len(hits) != 1:
            fail(f"cookie 3P: registrasi {len(hits)}x di {rel}, ambigu")
            return
        m = hits[0]
        if "kBlockThirdParty" in m.group(2):
            note("already:cookie 3P block default")
            return
        if "cookie_controls_mode" not in text and \
           "CookieControlsMode" not in text:
            fail(f"cookie 3P: {rel} tidak meng-include enum "
                 "CookieControlsMode; tambah include manual dulu, "
                 "patcher tidak menebak")
            return
        if check:
            note(f"would-apply:cookie 3P {m.group(2).strip()} -> "
                 "kBlockThirdParty")
            return
        text = text[:m.start(2)] + COOKIE_NEW + text[m.end(2):]
        p.write_text(text, encoding="utf-8")
        note(f"applied:cookie 3P block default di {rel}")
        return
    fail("cookie 3P: registrasi kCookieControlsMode tidak ketemu di "
         f"kandidat {COOKIE_CANDIDATES} — cek tree penuh CI dulu atau "
         "--skip-cookie (jalur DNR ekstensi)")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=pathlib.Path, required=True)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--skip-cookie", action="store_true")
    ns = ap.parse_args(argv)
    if not ns.root.is_dir():
        print(f"FAIL: root tidak ada: {ns.root}")
        return 1
    for rel, pattern, value, label in EDITS:
        patch_file(ns.root, rel, pattern, value, label, ns.check)
    for rel, pattern, label in ASSERTS:
        assert_file(ns.root, rel, pattern, label)
    if ns.skip_cookie:
        note("skip:cookie 3P native (--skip-cookie; jalur DNR ekstensi)")
    else:
        patch_cookie(ns.root, ns.check)
    print(f"{MARK}: {len(results)} ok, {len(failures)} fail")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
