#!/usr/bin/env python3
"""Kiwi 159 gel2 jalur diet ukuran (Chromium 159.0.8154.112).

Adaptasi patch diet Kiwi Next 160 (~/workspace/kiwi-gel2/diet/) ke
build 159. Baseline APK 420.698.586 B, libchrome.so 274.862.040 B
Stored, extractNativeLibs=false, package org.chromium.chrome.
Target: kalahkan Brave 215.286.523 B (perlu hemat > 205.412.063 B).

PENTING hitungan (README.md): kompresi .so saja TIDAK cukup di 159
(estimasi terkalibrasi aapt2 257.664.505 B, masih 42.377.982 B di
atas Brave) karena libchrome 159 lebih besar (274.862.040 vs
219.155.016 Next) dan locale pak 55.092.997 B + resources.arsc
35.268.156 B belum tertrim (Next: locale 548.570 B, arsc
2.278.652 B). Diet ini + trim locale pak ke setara Next
(hemat 54.544.427 B) = 203.120.078 B terkalibrasi, 12.166.445 B
di bawah Brave, belum menghitung penyusutan arsc.

Dua diet, patcher idempotent gagal-keras (anchor hilang/ambigu =
RuntimeError + diagnostik baris terkait, tidak ada patch buta):

1. Kompresi libchrome.so di APK: BUILD.gn template
   chrome_public_apk_or_module_tmpl load_library_from_apk=false +
   uncompress_shared_libraries=false + use_chromium_linker=false;
   tmpl common default load_library_from_apk=false; tmpl monochrome
   default uncompress_shared_libraries=false. use_chromium_linker
   wajib mati agar tidak ada rename crazy.libchrome.so dan
   libchromium_android_linker.so (20.152 B di APK 159) hilang.
   WAJIB dipasangkan patch_extract_native_libs.py
   (extractNativeLibs=true): tanpa itu kombinasi .so Defl +
   extractNativeLibs=false = akar Test Lab Next diet
   "App failed to install" (terverifikasi ulang dari APK diet
   141.039.624 B: extractNativeLibs=false, 6/7 .so Defl).

2. Exclude stack XR lewat args.gn: enable_vr/cardboard/arcore/
   openxr=false. Di workflow 159 keempatnya BELUM diset sama sekali
   (args.gn ramping ditulis inline build-kiwi-159.yml), jadi
   keempatnya ditambahkan. Stack XR 159 persis sama byte-nya dengan
   Next: impress 18.641.032 + androidx.xr 695.448+559.672 + arcore
   100.808+68.056 = 20.065.016 B. Bukti Next: enable_vr=false TIDAK
   membuang impress/androidx.xr (rantai deps tidak digerbang arg
   itu); jangan klaim XR hilang sebelum unzip -l APK hasil.

Anchor: sama persis dengan anchor terbukti upstream 160; anchor
159 BELUM terverifikasi dari source 159 (tidak ada checkout 159
lokal; overlay 159 diterapkan rsync subset ke chromium/src, jadi
file anchor bisa saja tertimpa overlay). Karena itu gagal-keras +
diagnostik: bila anchor hilang, error mencetak semua baris file
yang mengandung kata kunci terkait + nomor baris, supaya satu run
CI --check menunjukkan anchor 159 sebenarnya. Jalankan --check
SEBELUM gn gen di hop1; anchor gagal = berhenti sebelum compile.

Integrasi build 159 (2 hop, rsync overlay, bukan patcher overlay):
  hop1: sesudah rsync overlay + normalisasi mtime + args.gn ditulis,
        sebelum gn gen: patch_diet + patch_extract_native_libs,
        lalu touch -d @$SOURCE_EPOCH file yang dipatch.
  hop2: checkout + rsync segar, out/Release dipulihkan dari
        checkpoint (args.gn sudah terpatch dari hop1), ninja tanpa
        gn gen. Patch yang sama WAJIB dijalankan lagi sesudah rsync
        (source segar belum terpatch) dan file dipatch di-touch ke
        SOURCE_EPOCH, agar isi source identik hop1 dan ninja tidak
        menganggap input lebih baru dari objek checkpoint.
  args.gn tidak ditulis ulang bila tidak berubah (mtime stabil).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

MARK = "# KIWI159-GEL2-DIET"

# --- anchor upstream 160.0.8157.3; 159 belum terverifikasi,
# --- gagal-keras + diagnostik bila beda (lihat docstring) ---

BUILD_GN = Path("chrome/android/BUILD.gn")
TMPL_GNI = Path("chrome/android/chrome_public_apk_tmpl.gni")

# chrome/android/BUILD.gn, template chrome_public_apk_or_module_tmpl.
# Baris load_library_from_apk ini satu-satunya di file (grep -c = 1).
BUILD_ANCHOR = "    load_library_from_apk = chromium_linker_supported\n"
BUILD_REPLACEMENT = (
    # load_library_from_apk TIDAK ada di 159 (gn gen run 52445654535:
    # Assignment had no effect) — kompresi diatur uncompress saja.
    f"    uncompress_shared_libraries = false  {MARK}\n"
    f"    use_chromium_linker = false  {MARK}: tanpa crazy. rename, "
    "tanpa mmap dari APK\n"
)

# chrome_public_apk_tmpl.gni common tmpl, satu-satunya kemunculan.
TMPL_LOAD_ANCHOR = "        load_library_from_apk = chromium_linker_supported\n"
TMPL_LOAD_REPLACEMENT = (
    f"        load_library_from_apk = false  {MARK}\n"
)

# chrome_public_apk_tmpl.gni monochrome tmpl, satu-satunya kemunculan.
TMPL_UNCOMPRESS_ANCHOR = "        uncompress_shared_libraries = true\n"
TMPL_UNCOMPRESS_REPLACEMENT = (
    f"        uncompress_shared_libraries = false  {MARK}\n"
)

# Arg XR yang dimatikan. enable_vr = master switch yang belum diset
# overlay; tiga lainnya sudah false di overlay, dipastikan tetap false.
XR_ARGS = ("enable_vr", "enable_cardboard", "enable_arcore", "enable_openxr")


_DIAG_KEYS = ("load_library_from_apk", "uncompress_shared_libraries",
              "use_chromium_linker", "chrome_public_apk_or_module_tmpl")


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
        return f"already: {label}"
    count = text.count(anchor)
    if count == 0:
        raise RuntimeError(
            f"{label}: anchor tidak ditemukan di {path}: "
            f"{anchor.strip()!r}\n" + _diagnostik(text))
    if count > 1:
        raise RuntimeError(
            f"{label}: anchor ambigu ({count}x) di {path}: {anchor.strip()!r}")
    if check_only:
        return f"would-apply: {label}"
    path.write_text(text.replace(anchor, replacement, 1), encoding="utf-8")
    return f"applied: {label}"


# Anchor 159 nyata (run 52434896931 gagal + overlay kiwi-159@788ff9e):
# BUILD.gn tidak punya load_library_from_apk sama sekali; tmpl overlay
# hanya `use_chromium_linker = chromium_linker_supported && !_is_test`
# sebelum forward_variables_from(invoker, "*"). Patch di titik itu.
TMPL159_ANCHOR = ("    use_chromium_linker = chromium_linker_supported"
                  " && !_is_test\n")
TMPL159_REPLACEMENT = (
    f"    use_chromium_linker = false  {MARK}: tanpa mmap dari APK\n")
# load_library_from_apk + uncompress_shared_libraries di scope tmpl =
# Assignment had no effect (gn gen 52445654535/52447549996): keduanya
# harus dari invoker BUILD.gn, diteruskan forward_variables_from("*").
BUILD159_ANCHOR = '    apk_name = "ChromePublic"\n'
BUILD159_REPLACEMENT = (
    '    apk_name = "ChromePublic"\n'
    f'    library_always_compress = [ "libchrome.so" ]  {MARK}\n')


def patch_apk_compression(chromium_src: Path,
                          check_only: bool = False) -> list[str]:
    """Kompres libchrome.so di chrome_public_apk (lihat docstring modul)."""
    build = chromium_src / BUILD_GN
    tmpl = chromium_src / TMPL_GNI
    build_text = build.read_text(encoding="utf-8") if build.is_file() else ""
    tmpl_text = tmpl.read_text(encoding="utf-8") if tmpl.is_file() else ""
    if BUILD_ANCHOR in build_text or BUILD_REPLACEMENT in build_text:
        return [
            _patch_exact(build, BUILD_ANCHOR, BUILD_REPLACEMENT,
                         "BUILD.gn chrome_public load/uncompress/linker",
                         check_only),
            _patch_exact(tmpl, TMPL_LOAD_ANCHOR, TMPL_LOAD_REPLACEMENT,
                         "tmpl common default load_library_from_apk",
                         check_only),
            _patch_exact(tmpl, TMPL_UNCOMPRESS_ANCHOR,
                         TMPL_UNCOMPRESS_REPLACEMENT,
                         "tmpl monochrome default "
                         "uncompress_shared_libraries", check_only),
        ]
    # Jalur 159: linker di tmpl + library_always_compress invoker.
    # Bukti run 52480027581: APK 313892346 B, libchrome Stored
    # 273485784 B walau linker=false+extractNativeLibs=true;
    # uncompress tidak dikonsumsi 159. Mekanisme nyata 159 =
    # library_always_compress (tmpl: [] lalu override invoker).
    # Lumo-max: invoker terlokalisasi, bukan += tmpl semua varian.
    return [
        _patch_exact(tmpl, TMPL159_ANCHOR, TMPL159_REPLACEMENT,
                     "tmpl 159 use_chromium_linker=false", check_only),
        _patch_exact(build, BUILD159_ANCHOR, BUILD159_REPLACEMENT,
                     "BUILD.gn invoker library_always_compress libchrome",
                     check_only),
    ]


def patch_args_xr(args_gn: Path, check_only: bool = False) -> list[str]:
    """Pastikan enable_vr/cardboard/arcore/openxr = false di args.gn.

    Arg yang sudah false = already; arg = true ditimpa jadi false;
    arg yang belum ada ditambahkan di akhir file. Duplikat arg yang
    bertentangan = gagal keras (jangan menebak mana yang menang di GN).
    """
    if not args_gn.is_file():
        raise RuntimeError(f"args.gn hilang: {args_gn}")
    text = args_gn.read_text(encoding="utf-8")
    results: list[str] = []
    appends: list[str] = []
    for name in XR_ARGS:
        hits = re.findall(
            rf"(?m)^{re.escape(name)}\s*=\s*(true|false)\s*(?:#.*)?$", text)
        if len(hits) > 1:
            raise RuntimeError(
                f"args.gn: {name} muncul {len(hits)}x, ambigu: {args_gn}")
        if hits == ["false"]:
            results.append(f"already: args.gn {name} = false")
        elif hits == ["true"]:
            if not check_only:
                text = re.sub(
                    rf"(?m)^{re.escape(name)}\s*=\s*true\s*(?:#.*)?$",
                    f"{name} = false  {MARK}", text, count=1)
            results.append(f"applied: args.gn {name} true -> false")
        else:
            appends.append(f"{name} = false  {MARK}: exclude stack XR\n")
            results.append(f"applied: args.gn tambah {name} = false")
    if appends and not check_only:
        if text and not text.endswith("\n"):
            text += "\n"
        text += "".join(appends)
    # Tulis hanya bila berubah: hop2 memulihkan args.gn terpatch dari
    # checkpoint; menulis ulang menggeser mtime tanpa guna.
    if not check_only and text != args_gn.read_text(encoding="utf-8"):
        args_gn.write_text(text, encoding="utf-8")
    elif appends:
        results = [r.replace("applied:", "would-apply:", 1)
                   if "tambah" in r else r for r in results]
    return results


def patch_all(chromium_src: Path, args_gn: Path,
              check_only: bool = False) -> list[str]:
    """Semua diet. --check mengumpulkan SEMUA kegagalan anchor sekaligus."""
    results: list[str] = []
    errors: list[str] = []
    for fn in (lambda: patch_apk_compression(chromium_src, check_only),
               lambda: patch_args_xr(args_gn, check_only)):
        try:
            results += fn()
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
    ap.add_argument("--args-gn", type=Path, required=True,
                    help="path args.gn yang dipakai gn gen")
    ap.add_argument("--check", action="store_true",
                    help="laporkan anchor tanpa menulis")
    ns = ap.parse_args(argv)
    try:
        for line in patch_all(ns.src, ns.args_gn, check_only=ns.check):
            print(line)
    except RuntimeError as exc:
        print(f"GAGAL KERAS: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
