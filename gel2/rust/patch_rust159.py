#!/usr/bin/env python3
"""Kiwi 159 gel2 jalur Rust A1+A4 (Chromium 159.0.8154.112).

A1 buang stack XR (20.065.016 B mentah: impress 18.641.032 +
androidx.xr 695.448+559.672 + arcore 100.808+68.056): keluarkan
xr_module_desc dari literal chrome_module_descs di
chrome/android/modules/chrome_feature_modules.gni, masukkan hanya
if (enable_vr || enable_arcore). enable_vr adalah OR turunan
cardboard/arcore/openxr (device/vr/buildflags), jadi openxr ikut
tergerbang. Template non-bundle 159 terverifikasi lokal
(kiwi-swarm-true-audit/kiwi-159/chrome/android/
chrome_public_apk_tmpl.gni:364 _module_descs = chrome_module_descs,
foreach merge java_deps/manifest/loadable_modules_64_bit) --
itulah penarik kelima .so walau arg XR mati. File
chrome_feature_modules.gni sendiri TIDAK ada di overlay/tree lokal
159 (subset rsync; file upstream murni dari fetch CI), jadi anchor
diverifikasi gagal-keras di tree CI: import xr_module.gni tepat 1x,
xr_module_desc tepat 1x di dalam literal chrome_module_descs,
tidak ada kemunculan lain. Beda bentuk = RuntimeError + diagnostik,
tidak ada patch buta/tempel anchor 160.

A4 kunci flag Rust upstream di args.gn: hanya flag yang (a) terbukti
terdeklarasi di build/config/rust.gni tree CI dan (b) default-nya
TIDAK digerbang enable_all_rust_features (menyalakan yang belum
default = jadi penguji pertama; json/mojo/boringssl/fontations
dilewati selama masih tergate). enable_all_rust_features=false
dikunci eksplisit. Flag inti hilang dari rust.gni = gagal keras.

Idempotent: jalan 2x (hop1+hop2) aman, hasil kedua = already.
"""
from __future__ import annotations
import argparse, re, sys
from pathlib import Path

MARK = "# KIWI159-RUST"
MODULES_GNI = Path("chrome/android/modules/chrome_feature_modules.gni")
RUST_GNI = Path("build/config/rust.gni")
XR_IMPORT = 'import("//chrome/android/modules/xr/xr_module.gni")'
XR_ARGS = ("enable_vr", "enable_cardboard", "enable_arcore", "enable_openxr")
# Kandidat kunci A4; yang tergate enable_all_rust_features dilewati.
RUST_LOCK_CANDIDATES = ("enable_rust", "enable_rust_base_conversions",
                        "enable_rust_qr", "enable_rust_png",
                        "enable_rust_json")
# 159 nyata (run 52476512814): rust.gni hanya deklarasi enable_rust,
# api_from_cpp, clippy*, cxx. base_conversions/qr/png/json tidak ada
# di 159 -> skip, bukan gagal. Inti wajib hanya enable_rust.
RUST_CORE = ("enable_rust",)


def _diag(text: str, keys: tuple[str, ...]) -> str:
    hits = [f"  {n}: {line.strip()}" for n, line in
            enumerate(text.splitlines(), 1) if any(k in line for k in keys)]
    return ("diagnostik baris terkait:\n" + "\n".join(hits[:40])
            if hits else "diagnostik: tidak ada baris terkait")


def patch_xr_dfm(src: Path, check_only: bool = False) -> list[str]:
    path = src / MODULES_GNI
    if not path.is_file():
        raise RuntimeError(f"A1: file hilang (tree belum fetch penuh?): {path}")
    text = path.read_text(encoding="utf-8")
    if f"{MARK}-A1" in text:
        if text.count("xr_module_desc") != 1 or \
                "if (enable_vr || enable_arcore)" not in text:
            raise RuntimeError("A1: marker ada tapi bentuk tidak dikenal; "
                               "periksa manual\n" + _diag(text, ("xr_module",)))
        return ["already: A1 xr_module_desc kondisional"]
    if text.count(XR_IMPORT) != 1:
        raise RuntimeError(f"A1: import xr_module.gni {text.count(XR_IMPORT)}x "
                           f"(harap 1x) di {path}\n" + _diag(text, ("xr_module", "chrome_module_descs")))
    if text.count("xr_module_desc") != 1:
        raise RuntimeError(f"A1: xr_module_desc {text.count('xr_module_desc')}x "
                           f"(harap 1x) di {path}\n" + _diag(text, ("xr_module",)))
    # Literal chrome_module_descs = [ ... ] pertama; xr harus di dalamnya.
    m = re.search(r"(?m)^chrome_module_descs = \[\n(.*?)^\]\n", text, re.S)
    if not m:
        raise RuntimeError("A1: literal chrome_module_descs tidak ditemukan\n"
                           + _diag(text, ("chrome_module_descs", "xr_module")))
    body = m.group(1)
    if body.count("xr_module_desc") != 1:
        raise RuntimeError("A1: xr_module_desc bukan di literal "
                           "chrome_module_descs (anchor 159 beda, berhenti)\n"
                           + _diag(text, ("chrome_module_descs", "xr_module")))
    xr_line = re.search(r"(?m)^[ ]*xr_module_desc,\n", body)
    if not xr_line:
        raise RuntimeError("A1: baris xr_module_desc bentuk tak dikenal\n"
                           + _diag(text, ("xr_module",)))
    new_body = body[:xr_line.start()] + body[xr_line.end():]
    replacement = ("chrome_module_descs = [\n" + new_body + "]\n"
                   f"{MARK}-A1: DFM xr hanya bila XR hidup; APK tunggal "
                   "non-bundle me-merge semua DFM (impress/androidx.xr/"
                   "arcore 20.065.016 B) walau arg XR mati.\n"
                   "if (enable_vr || enable_arcore) {\n"
                   "  chrome_module_descs += [ xr_module_desc ]\n}\n")
    if check_only:
        return ["would-apply: A1 xr_module_desc kondisional"]
    path.write_text(text[:m.start()] + replacement + text[m.end():],
                    encoding="utf-8")
    return ["applied: A1 xr_module_desc kondisional"]


def _rust_declarations(src: Path) -> dict[str, str]:
    path = src / RUST_GNI
    if not path.is_file():
        raise RuntimeError(f"A4: file hilang (tree belum fetch penuh?): {path}")
    text = path.read_text(encoding="utf-8")
    decls: dict[str, str] = {}
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"\s*(enable_rust\w*|enable_all_rust_features|"
                     r"use_typeface_fontations)\s*=\s*(.*)$", line)
        if m:
            expr = m.group(2).strip()
            # Ekspresi bisa lanjut baris berikut (default tergate).
            j = i
            while (expr.endswith("&&") or expr == "") and j + 1 < len(lines):
                j += 1
                expr = (expr + " " + lines[j].strip()).strip()
            decls.setdefault(m.group(1), expr)
    return decls


def _set_arg(text: str, name: str, value: str) -> tuple[str, str]:
    hits = re.findall(rf"(?m)^{re.escape(name)}\s*=\s*(true|false)\s*(?:#.*)?$", text)
    if len(hits) > 1:
        raise RuntimeError(f"args.gn: {name} muncul {len(hits)}x, ambigu")
    if hits == [value]:
        return text, f"already: args.gn {name} = {value}"
    if hits:
        return (re.sub(rf"(?m)^{re.escape(name)}\s*=\s*(?:true|false)\s*(?:#.*)?$",
                       f"{name} = {value}  {MARK}", text, count=1),
                f"applied: args.gn {name} {hits[0]} -> {value}")
    if text and not text.endswith("\n"):
        text += "\n"
    return text + f"{name} = {value}  {MARK}\n", f"applied: args.gn tambah {name} = {value}"


def patch_args(src: Path, args_gn: Path,
               check_only: bool = False) -> list[str]:
    if not args_gn.is_file():
        raise RuntimeError(f"args.gn hilang: {args_gn}")
    decls = _rust_declarations(src)
    results: list[str] = []
    lock: list[str] = []
    for name in RUST_LOCK_CANDIDATES:
        if name not in decls:
            if name in RUST_CORE:
                raise RuntimeError(
                    f"A4: flag inti {name} tidak terdeklarasi di {RUST_GNI} "
                    f"(deklarasi ada: {sorted(decls)}); anchor 159 beda, berhenti")
            results.append(f"skip: A4 {name} tidak terdeklarasi di rust.gni 159")
            continue
        # Tergate = enable_all_rust_features wajib (konjungsi), bukan
        # sekadar alternatif iOS: "enable_rust && (!is_ios ||
        # enable_all_rust_features)" default HIDUP di Android.
        expr = re.sub(r"\([^()]*\|\|[^()]*\)", "", decls[name])
        if "enable_all_rust_features" in expr:
            results.append(f"skip: A4 {name} default tergate "
                           f"enable_all_rust_features ({decls[name]}); "
                           "tidak dinyalakan manual")
            continue
        lock.append(name)
    text = args_gn.read_text(encoding="utf-8")
    new = text
    for name in XR_ARGS:
        new, r = _set_arg(new, name, "false"); results.append(r)
    for name in lock:
        new, r = _set_arg(new, name, "true"); results.append(r + " (A4)")
    new, r = _set_arg(new, "enable_all_rust_features", "false")
    results.append(r + " (A4: jangan nyalakan fitur belum default)")
    if check_only:
        return [r.replace("applied:", "would-apply:", 1) for r in results]
    if new != text:
        args_gn.write_text(new, encoding="utf-8")
    return results


def patch_all(src: Path, args_gn: Path,
              check_only: bool = False) -> list[str]:
    results, errors = [], []
    for fn in (lambda: patch_xr_dfm(src, check_only),
               lambda: patch_args(src, args_gn, check_only)):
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
    ap.add_argument("--src", type=Path, required=True)
    ap.add_argument("--args-gn", type=Path, required=True)
    ap.add_argument("--check", action="store_true")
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
