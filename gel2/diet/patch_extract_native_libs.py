#!/usr/bin/env python3
"""Kiwi 159 gel2 diet: paksa android:extractNativeLibs="true" di
chrome_public agar libchrome.so terkompres bisa diinstall.

Adaptasi dari Kiwi Next 160 (~/workspace/kiwi-gel2/diet/). Akar
masalah terverifikasi ulang 2026-12-29 dari APK Next diet
141.039.624 B (your_files/kiwi-next-gel2-f887cb7-run52406471497.apk,
Test Lab "App failed to install"): manifest hasil
extractNativeLibs=false padahal 6/7 .so Defl (libchrome
219.155.016 -> 93.755.295), hanya trampoline Stored. Penyuntiknya
build system (rules.gni inject_extract_native_libs ->
merge_manifest.py menyetel false bila atribut belum ada).
APK 159 baseline juga extractNativeLibs=false (semua .so Stored,
valid); begitu patch_diet.py mengompres .so tanpa patch ini,
kegagalan install yang sama terulang. JANGAN pisahkan keduanya.

Fix: android:extractNativeLibs="true" +
tools:replace="android:extractNativeLibs" eksplisit di block
extra_application_attributes AndroidManifest.xml (menang atas
suntikan false); monochrome/trichrome_chrome menghapus {{ super() }}
hanya di block itu agar true tidak terwarisi jadi atribut ganda,
tetap false.

Anchor sama persis upstream 160; anchor 159 belum terverifikasi
dari source 159 (overlay rsync bisa menimpa manifest). Idempotent
gagal-keras + diagnostik baris extra_application_attributes/
extractNativeLibs/super() bila anchor hilang. Integrasi 2 hop sama
seperti patch_diet.py: hop1 sebelum gn gen, hop2 sesudah rsync
segar sebelum ninja, touch file dipatch ke SOURCE_EPOCH.
Verifikasi sesudah build: aapt2 extractNativeLibs=true, libchrome
Defl, tanpa crazy.libchrome.so, tanpa
libchromium_android_linker.so, zipalign -P 16, apksigner verify.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

MARK = "KIWI159-GEL2-DIET"

MAIN_MANIFEST = Path("chrome/android/java/AndroidManifest.xml")
MONOCHROME_MANIFEST = Path(
    "chrome/android/java/AndroidManifest_monochrome.xml")
TRICHROME_MANIFEST = Path(
    "chrome/android/java/AndroidManifest_trichrome_chrome.xml")

# AndroidManifest.xml block extra_application_attributes
# (upstream 160; 159 belum terverifikasi, gagal-keras+diagnostik).
MAIN_ANCHOR = (
    "        {% block extra_application_attributes %}{% endblock %}>\n"
)
MAIN_REPLACEMENT = (
    f"        {{# {MARK}: libchrome terkompres wajib diekstrak "
    "PackageManager; tanpa atribut eksplisit merge_manifest.py "
    "menyuntik extractNativeLibs=false. #}}\n"
    "        {% block extra_application_attributes %}"
    'android:extractNativeLibs="true" '
    'tools:replace="android:extractNativeLibs"'
    "{% endblock %}>\n"
)

# Blok identik di monochrome (baris 18-23) dan trichrome_chrome
# (baris 9-14). super() dihapus: block induk kini berisi
# extractNativeLibs=true, mewarisinya = atribut ganda.
CHILD_ANCHOR = (
    "{% block extra_application_attributes %}\n"
    "{{ super() }}\n"
    'android:multiArch="true"\n'
    'android:extractNativeLibs="false"\n'
    "{{use32bitAbi|default('')}}\n"
    "{% endblock %}\n"
)
CHILD_REPLACEMENT = (
    "{% block extra_application_attributes %}\n"
    f"{{# {MARK}: tanpa pewarisan block induk agar "
    "extractNativeLibs=true dari "
    "manifest induk tidak terwarisi (atribut ganda); jalur ini "
    "tetap false. #}}\n"
    'android:multiArch="true"\n'
    'android:extractNativeLibs="false"\n'
    "{{use32bitAbi|default('')}}\n"
    "{% endblock %}\n"
)


_DIAG_KEYS = ("extra_application_attributes", "extractNativeLibs",
              "super()")


def _diagnostik(text: str) -> str:
    """Baris terkait anchor untuk menunjukkan anchor 159 sebenarnya."""
    hits = [f"  {n}: {line.strip()}"
            for n, line in enumerate(text.splitlines(), 1)
            if any(k in line for k in _DIAG_KEYS)]
    return ("diagnostik baris terkait:\n" + "\n".join(hits[:40])
            if hits else "diagnostik: tidak ada baris terkait")


def _patch_exact(path: Path, anchor: str, replacement: str,
                 label: str, check_only: bool) -> str:
    if not path.is_file():
        raise RuntimeError(f"{label}: file hilang: {path}")
    text = path.read_text(encoding="utf-8")
    if replacement in text:
        if text.count(replacement) > 1:
            raise RuntimeError(
                f"{label}: hasil patch ambigu "
                f"({text.count(replacement)}x) di {path}")
        return f"already: {label}"
    count = text.count(anchor)
    if count == 0:
        # Jangan menebak: bila extractNativeLibs sudah disetel dengan
        # cara lain, integrator harus melihatnya, bukan ditimpa buta.
        raise RuntimeError(
            f"{label}: anchor tidak ditemukan di {path}: "
            f"{anchor.strip()!r} "
            f"(extractNativeLibs di file: "
            f"{text.count('extractNativeLibs')}x)\n"
            + _diagnostik(text))
    if count > 1:
        raise RuntimeError(
            f"{label}: anchor ambigu ({count}x) di {path}: "
            f"{anchor.strip()!r}")
    if check_only:
        return f"would-apply: {label}"
    path.write_text(text.replace(anchor, replacement, 1),
                    encoding="utf-8")
    return f"applied: {label}"


def patch_extract_native_libs(chromium_src: Path,
                              check_only: bool = False) -> list[str]:
    """chrome_public extractNativeLibs=true; monochrome/trichrome
    tetap false tanpa super() (lihat docstring modul).

    --check mengumpulkan SEMUA kegagalan anchor sekaligus.
    """
    jobs = [
        (chromium_src / MAIN_MANIFEST, MAIN_ANCHOR, MAIN_REPLACEMENT,
         "AndroidManifest.xml extractNativeLibs=true"),
    ]
    # Varian anak 159 nyata (overlay 788ff9e): monochrome force_32_bit,
    # trichrome tanpa use32bitAbi. Coba semua, gagal keras bila tak ada.
    child_variants = [
        (CHILD_ANCHOR, CHILD_REPLACEMENT),
        ("{% block extra_application_attributes %}\n{{ super() }}\n"
         'android:multiArch="true"\nandroid:extractNativeLibs="false"\n'
         "{% if force_32_bit is defined and force_32_bit == 'true' %}\n"
         'android:use32bitAbi="true"\n{% endif %}\n{% endblock %}\n',
         "{% block extra_application_attributes %}\n"
         f"{{# {MARK}: tanpa super() agar extractNativeLibs=true induk "
         "tidak terwarisi; jalur ini tetap false. #}}\n"
         'android:multiArch="true"\nandroid:extractNativeLibs="false"\n'
         "{% if force_32_bit is defined and force_32_bit == 'true' %}\n"
         'android:use32bitAbi="true"\n{% endif %}\n{% endblock %}\n'),
        ("{% block extra_application_attributes %}\n{{ super() }}\n"
         'android:multiArch="true"\nandroid:extractNativeLibs="false"\n'
         "{% endblock %}\n",
         "{% block extra_application_attributes %}\n"
         f"{{# {MARK}: tanpa super() agar extractNativeLibs=true induk "
         "tidak terwarisi; jalur ini tetap false. #}}\n"
         'android:multiArch="true"\nandroid:extractNativeLibs="false"\n'
         "{% endblock %}\n"),
    ]
    for manifest, label in (
            (MONOCHROME_MANIFEST,
             "AndroidManifest_monochrome.xml tanpa super() tetap false"),
            (TRICHROME_MANIFEST,
             "AndroidManifest_trichrome_chrome.xml tanpa super() "
             "tetap false")):
        path = chromium_src / manifest
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        chosen = next(((a, r) for a, r in child_variants
                       if a in text or r in text), child_variants[0])
        jobs.append((path, chosen[0], chosen[1], label))
    results: list[str] = []
    errors: list[str] = []
    for path, anchor, replacement, label in jobs:
        try:
            results.append(
                _patch_exact(path, anchor, replacement, label,
                             check_only))
        except RuntimeError as exc:
            errors.append(str(exc))
            if not check_only:
                raise
    if errors:
        raise RuntimeError("anchor gagal:\n- " + "\n- ".join(errors))
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", type=Path, required=True,
                    help="root chromium/src")
    ap.add_argument("--check", action="store_true",
                    help="laporkan anchor tanpa menulis")
    ns = ap.parse_args(argv)
    try:
        for line in patch_extract_native_libs(
                ns.src, check_only=ns.check):
            print(line)
    except RuntimeError as exc:
        print(f"GAGAL KERAS: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
