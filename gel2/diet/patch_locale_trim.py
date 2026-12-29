#!/usr/bin/env python3
"""Kiwi 159 gel2 diet: trim locale id/en (keputusan D lumo-max+Muse).

Bukti: diet lib saja 257,7MB > Brave 215.286.523; trim locale pak
estimasi 203,1MB; repack assets/dex 190MB tapi risiko mmap
pak/icudtl/dex belum teruji runtime -> ditolak untuk build ini.
Mekanisme trim BUKAN tebakan: terbukti di Kiwi Next 160
(apply_kiwi_160_patches.py patch_locale_trim, APK diet locale pak
548.570 B / arsc 2.278.652 B): timpa platform_pak_locales di akhir
build/config/locales.gni scope is_android saja + selaraskan
chrome_bundle allowlist, chrome_test_apk_locales, dan <outputs>
locale_settings_linux.grd. aapt_locale_allowlist di
chrome_public_apk_tmpl.gni = platform_pak_locales, jadi arsc ikut
menyusut. Adaptasi 159 adaptif: anchor platform_pak_locales tidak ada
= tidak gagal, lanjut tanpa trim + diagnostik grep ke log CI (APK
tetap jadi ~261MB). Sub-patch bundle/tmpl/grd hanya bila pola persis
ketemu; dilaporkan apa adanya. Gate pasca-build workflow memeriksa
assets/locales/id.pak + en-US.pak ada dan jumlah pak locale.
"""
from __future__ import annotations
import argparse
import re
from pathlib import Path

MARK = "KIWI159-GEL2-LOCALE-TRIM"
DIAG_FILES = ("chrome/android/BUILD.gn",
              "chrome/android/chrome_public_apk_tmpl.gni",
              "build/config/locales.gni")
KEYS = ("aapt_locale_allowlist", "aapt_locale_whitelist", "locale_paks",
        "resource_configs", "platform_pak_locales")
KEEP_PAKS = {"platform_locale_settings_id.pak",
             "platform_locale_settings_en-US.pak",
             "platform_locale_settings_en-GB.pak"}


def diagnostik(src: Path) -> list[str]:
    out = []
    for rel in DIAG_FILES:
        p = src / rel
        if not p.is_file():
            out.append(f"DIAGNOSTIK {rel}: file hilang")
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8",
                                             errors="replace")
                                 .splitlines(), 1):
            if any(k in line for k in KEYS):
                out.append(f"DIAGNOSTIK {rel}:{n}: {line.strip()[:200]}")
    return out[:80]


def _sub(path: Path, pattern: str, repl: str, label: str) -> str:
    if not path.is_file():
        return f"skip:{label} (file hilang)"
    text = path.read_text(encoding="utf-8")
    if MARK in text and label in text:
        return f"already:{label}"
    new, n = re.subn(pattern, repl, text, count=1)
    if n != 1:
        return f"skip:{label} (pola tidak ketemu)"
    path.write_text(new, encoding="utf-8")
    return f"applied:{label}"


def _patch_grd(src: Path) -> str:
    grd = src / "chrome/app/resources/locale_settings_linux.grd"
    if not grd.is_file():
        return "skip:locale_grd (file hilang)"
    content = grd.read_text(encoding="utf-8")
    if MARK in content:
        return "already:locale_grd"
    m = re.search(r"(<outputs>\n)(.*?)(  </outputs>)", content, re.DOTALL)
    if not m:
        return "skip:locale_grd (<outputs> tidak ada)"
    body = re.sub(r'    <if expr="is_android">.*?</if>\n', "",
                  m.group(2), flags=re.DOTALL)
    kept, other = [], []
    for line in body.splitlines(keepends=True):
        om = re.search(r'<output\s+filename="([^"]+)"\s+type="data_package"',
                       line)
        if om:
            (kept if om.group(1) in KEEP_PAKS else other).append(line)
        elif "Pseudolocales" in line:
            other.append(line)
        else:
            kept.append(line)
    if sum(1 for l in kept if 'type="data_package"' in l) != 3:
        return "skip:locale_grd (id/en tidak lengkap)"
    new_body = (f"    <!-- {MARK}: Android hanya id/en-US/en-GB -->\n"
                + "".join(kept) + '    <if expr="not is_android">\n'
                + "".join("  " + l if l.strip() else l for l in other)
                + "    </if>\n")
    grd.write_text(content[:m.start(2)] + new_body + content[m.end(2):],
                   encoding="utf-8")
    return "applied:locale_grd"


def patch_all(src: Path) -> list[str]:
    target = src / "build/config/locales.gni"
    if not target.is_file() or \
            "platform_pak_locales" not in target.read_text(
                encoding="utf-8", errors="replace"):
        return ["locale-trim: TIDAK DITERAPKAN (platform_pak_locales "
                "tidak ada di build/config/locales.gni; lanjut tanpa "
                "trim, diagnostik di atas bukti anchor 159)"]
    content = target.read_text(encoding="utf-8")
    results = []
    if MARK in content:
        results.append("already:locale_trim_locales_gni")
    else:
        content += (
            f"\n# {MARK} locale id/en saja (mekanisme terbukti Next 160)\n"
            "# Hanya scope Android: scope host mengimpor file ini juga;\n"
            "# trim tanpa guard merusak platform_pak_locales -= "
            "extended_locales.\n"
            "if (is_android) {\n"
            "  platform_pak_locales = []\n"
            '  platform_pak_locales = [ "id", "en-US", "en-GB" ]\n'
            "  locales_without_pseudolocales = []\n"
            "  locales_without_pseudolocales = platform_pak_locales\n"
            "  locales_with_pseudolocales = []\n"
            "  locales_with_pseudolocales = platform_pak_locales\n"
            "  android_bundle_locales_as_resources = []\n"
            '  android_bundle_locales_as_resources = [ "in", "en-rGB" ]\n'
            "}\n")
        target.write_text(content, encoding="utf-8")
        results.append("applied:locale_trim_locales_gni")
    results.append(_sub(
        src / "chrome/android/modules/chrome_bundle_tmpl.gni",
        r"system_image_locale_allowlist = platform_pak_locales"
        r" - extended_locales",
        f"system_image_locale_allowlist = platform_pak_locales"
        f"  # {MARK} chrome_bundle_allowlist",
        "chrome_bundle_allowlist"))
    results.append(_sub(
        src / "chrome/android/chrome_public_apk_tmpl.gni",
        r"chrome_test_apk_locales = \[[^\]]+\]\s*"
        r"(?:if \(enable_pseudolocales\) \{\s*"
        r"chrome_test_apk_locales \+= pseudolocales\s*\})?",
        f"chrome_test_apk_locales = platform_pak_locales"
        f"  # {MARK} test_apk_locales\n",
        "test_apk_locales"))
    results.append(_patch_grd(src))
    results.append("locale-trim: APPLIED (gate APK wajib cek id/en-US pak)")
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", type=Path, required=True)
    ns = ap.parse_args(argv)
    for line in diagnostik(ns.src):
        print(line)
    for line in patch_all(ns.src):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
