#!/usr/bin/env python3
"""Kiwi 159 gel2: Kiwi Shields (adblock-rust) nempel bawaan APK + AMOLED.

Adaptasi patch Kiwi Next 160 (~/workspace/kiwi-gel2/{adblock,amoled} +
integrasi gel2_patches.py) ke Chromium 159.0.8154.112 MV3.

Prinsip adaptasi: JANGAN asumsikan anchor/API 159 == 160. Patcher ini
membaca pohon target saat apply dan memilih varian yang cocok:

  external_loader.h LoadFinished signature
    - base::DictValue                       (160 terintegrasi; diharapkan 159)
    - base::Value::Dict                     (bentuk antara, mis. tag 144)
    - std::unique_ptr<base::DictionaryValue> (legacy overlay lama)
  Bentuk lain = gagal keras dengan konteks, bukan tebakan.

Mekanisme shields TIDAK berubah dari 160 dan alasannya tetap berlaku di 159:
external extension bawaan (bukan component). AddComponentExtension masih
meneruskan ruleset_install_prefs kosong (TODO crbug.com/696822), jadi
ruleset DNR statis berisiko tidak terpasang. Jalur external memberi
install senyap (CrxInstaller::CreateSilent), auto_acknowledge (tidak kena
DISABLE_EXTERNAL_EXTENSION), WAS_INSTALLED_BY_DEFAULT (auto-grant
permission manifest incl. <all_urls> + DNR), tombstone uninstall user
(IsExternalExtensionUninstalled), dan upgrade in-place per external_version.

AMOLED: values-night #000000 (8 nama terverifikasi di values/colors.xml
overlay + default_bg_color_dark dari ui/android) PLUS gate dynamic color
yang DIPERSEMPIT ke pref Kiwi active_nightmode=amoled/amoled_grayscale
(review lumo-max + Muse 2026-12-29: gate global semua night mematikan
Material You pengguna dark biasa = regresi). Dynamic color mati hanya
bila night mode DAN pref amoled*; dark biasa tetap dynamic color.
Anchor 159 nyata (overlay kiwi-159@788ff9e): shouldApplyDynamicColors()
base `return true;`, tabbed `return !isIncognitoWindow();` — bukan
supportsDynamicColors() bentuk 160 (tetap didukung sebagai fallback).
Bukti gel2: values-night saja ter-compile tapi toolbar #111217 /
omnibox #32323a (token surface Material You runtime).

Pakai (di atas Chromium 159 murni / pohon Kiwi 159, BUKAN rsync overlay
legacy utuh):
  python3 apply_kiwi159_adblock_amoled.py --chromium-src chromium/src
  python3 apply_kiwi159_adblock_amoled.py --chromium-src chromium/src --check

Idempotent. Gagal keras bila anchor hilang/ambigu. Tidak dispatch build.
Signing key TIDAK dibaca/diakses patcher ini; CRX 0.2.1 yang sudah signed
disalin apa adanya dan diverifikasi hash+manifest+ID-nya.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import shutil
import struct
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CRX_REL = "chrome/android/assets/kiwi_shields/kiwi-shields.crx"
LOADER_H_REL = "chrome/browser/extensions/kiwi_bundled_extension_loader.h"
LOADER_CC_REL = "chrome/browser/extensions/kiwi_bundled_extension_loader.cc"
EXT_ID = "anomahfkcikagdhjepnobjigllpcajao"
EXT_VERSION = "0.2.2"
# CRX terintegrasi gel2 (popup level per situs + badge + AMOLED popup sudah
# di dalamnya; lane adblock lama 0.2.0 basi, jangan dipakai).
# 0.2.2 rust DAT + copy-link, repack 1964889 B
CRX_SHA256 = "1443c2af3e07b3eac9e12b7e7cd1bdfd0a6d07ecc9b23b70a0dd14fc883b9749"
MARK = "KIWI159-GEL2-ADBLOCK-AMOLED"

AMOLED_OVERRIDES = {
    "dark_status_bar_color": "#000000",
    "dark_action_bar_color": "#000000",
    "tab_switcher_background": "#000000",
    "accessibility_tab_switcher_list_item": "#000000",
    "default_bg_color_dark": "#000000",
    "ntp_bg_incognito": "#000000",
    # Terverifikasi ada di values/colors.xml overlay (=@color/
    # default_bg_color_baseline); tanpa override ini window/nav bar
    # tetap abu baseline saat night.
    "window_background_color": "#000000",
    "navigation_bar_color": "#000000",
}

TOUCHED: list[str] = []


def _touch(path: Path) -> None:
    TOUCHED.append(str(path))


def _fail(label: str, path: Path, token: str) -> RuntimeError:
    ctx: list[str] = []
    if path.is_file():
        text = path.read_text(encoding="utf-8", errors="replace")
        ctx = [ln.strip() for ln in text.splitlines()
               if token.lower() in ln.lower()][:10]
    return RuntimeError(
        f"Failed {label} in {path}: anchor tidak ditemukan/ambigu; "
        f"konteks '{token}': {ctx}")


def _patch_regex(path: Path, marker: str, pattern: str, replacement: str,
                 label: str, token: str) -> str:
    if not path.is_file():
        raise _fail(label, path, token)
    content = path.read_text(encoding="utf-8")
    if marker in content:
        return f"already:{label}"
    updated, count = re.subn(pattern, replacement, content, count=1,
                             flags=re.MULTILINE)
    if count != 1:
        raise _fail(label, path, token)
    path.write_text(updated, encoding="utf-8")
    _touch(path)
    return f"applied:{label}"


# --------------------------------------------------------------- CRX ------
def verify_crx(crx_path: Path) -> dict:
    data = crx_path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != CRX_SHA256:
        raise RuntimeError(
            f"CRX hash mismatch {crx_path}: {digest} != {CRX_SHA256} "
            "(jangan pakai CRX lane lama 0.2.0; bump versi = manifest + "
            "kExtensionVersion + pack ulang, bertiga bersama)")
    if data[:4] != b"Cr24":
        raise RuntimeError(f"bad CRX magic: {crx_path}")
    version, header_len = struct.unpack_from("<II", data, 4)
    if version != 3:
        raise RuntimeError(f"CRX version {version} != 3")
    z = zipfile.ZipFile(io.BytesIO(data[12 + header_len:]))
    names = set(z.namelist())
    for required in ("manifest.json", "background/service-worker.js",
                     "content/content.js", "wasm/kiwi_adblock_wasm_bg.wasm",
                     "rules/static.json", "options/options.html",
                     "popup/popup.html", "popup/popup.js"):
        if required not in names:
            raise RuntimeError(f"CRX missing {required}")
    manifest = json.loads(z.read("manifest.json"))
    if manifest.get("manifest_version") != 3:
        raise RuntimeError("manifest_version != 3 (Kiwi 159 MV3 saja)")
    if manifest.get("version") != EXT_VERSION:
        raise RuntimeError(
            f"manifest version {manifest.get('version')} != {EXT_VERSION}")
    popup = z.read("popup/popup.html").decode("utf-8", "replace")
    sw = z.read("background/service-worker.js").decode("utf-8", "replace")
    if "#000000" not in popup or "setBadgeText" not in sw:
        raise RuntimeError(
            "CRX belum memuat popup AMOLED/level + badge (bukan 0.2.1 "
            "terintegrasi)")
    return {"id": EXT_ID, "version": EXT_VERSION, "bytes": len(data),
            "sha256": digest, "files": len(names)}


# ------------------------------------------------------------- loader -----
def detect_loader_api(src: Path) -> str:
    """'dictvalue' | 'valuedict' | 'dictionaryvalue' dari external_loader.h."""
    path = src / "chrome/browser/extensions/external_loader.h"
    if not path.is_file():
        raise _fail("detect_loader_api", path, "LoadFinished")
    text = path.read_text(encoding="utf-8")
    if re.search(r"LoadFinished\s*\(\s*base::DictValue\b", text):
        return "dictvalue"
    if re.search(r"LoadFinished\s*\(\s*base::Value::Dict\b", text):
        return "valuedict"
    if re.search(r"LoadFinished\s*\(\s*std::unique_ptr<base::DictionaryValue>",
                 text):
        return "dictionaryvalue"
    raise _fail("detect_loader_api", path, "LoadFinished")


_PAYLOAD = {
    "dictvalue": (
        "    LoadFinished(base::DictValue());",
        """  base::DictValue prefs;
  if (!crx_path.empty()) {
    // Keys are ExternalProviderImpl::kExternalCrx / kExternalVersion.
    base::DictValue entry;
    entry.Set("external_crx", crx_path.AsUTF8Unsafe());
    entry.Set("external_version", kExtensionVersion);
    prefs.Set(kExtensionId, std::move(entry));
  }
  LoadFinished(std::move(prefs));"""),
    "valuedict": (
        "    LoadFinished(base::Value::Dict());",
        """  base::Value::Dict prefs;
  if (!crx_path.empty()) {
    base::Value::Dict entry;
    entry.Set("external_crx", crx_path.AsUTF8Unsafe());
    entry.Set("external_version", kExtensionVersion);
    prefs.Set(kExtensionId, std::move(entry));
  }
  LoadFinished(std::move(prefs));"""),
    "dictionaryvalue": (
        "    LoadFinished(std::make_unique<base::DictionaryValue>());",
        """  auto prefs = std::make_unique<base::DictionaryValue>();
  if (!crx_path.empty()) {
    auto entry = std::make_unique<base::DictionaryValue>();
    entry->SetString("external_crx", crx_path.AsUTF8Unsafe());
    entry->SetString("external_version", kExtensionVersion);
    prefs->SetDictionary(kExtensionId, std::move(entry));
  }
  LoadFinished(std::move(prefs));"""),
}


def render_loader_cc(api: str) -> str:
    empty, finish = _PAYLOAD[api]
    return f"""// Copyright 2026 The Kiwi Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.
// {MARK}: loader API variant = {api} (detected from external_loader.h
// of the target tree by apply_kiwi159_adblock_amoled.py; do not hand-edit
// the payload type without re-checking that header).

#include "chrome/browser/extensions/kiwi_bundled_extension_loader.h"

#include <unistd.h>

#include <memory>
#include <string>
#include <utility>

#include "base/android/apk_assets.h"
#include "base/files/file_path.h"
#include "base/files/file_util.h"
#include "base/files/memory_mapped_file.h"
#include "base/functional/bind.h"
#include "base/logging.h"
#include "base/strings/string_number_conversions.h"
#include "base/task/sequenced_task_runner.h"
#include "base/values.h"
#include "build/build_config.h"
#include "chrome/browser/profiles/profile.h"
#include "content/public/browser/browser_task_traits.h"
#include "content/public/browser/browser_thread.h"
#include "crypto/sha2.h"
#include "extensions/browser/extension_file_task_runner.h"

namespace extensions {{

namespace {{

constexpr base::FilePath::CharType kBundledDirName[] =
    FILE_PATH_LITERAL("KiwiBundledExtensions");

// Reads the whole bundled CRX out of the APK. The asset must be stored
// uncompressed (android_assets disable_compression = true) or OpenApkAsset
// fails. Returns empty on failure.
std::string ReadBundledCrx() {{
#if BUILDFLAG(IS_ANDROID)
  base::MemoryMappedFile::Region region;
  int fd = base::android::OpenApkAsset(
      KiwiBundledExtensionLoader::kAssetPath, &region);
  if (fd < 0) {{
    LOG(ERROR) << "Kiwi Shields: bundled CRX asset not found or compressed: "
               << KiwiBundledExtensionLoader::kAssetPath;
    return std::string();
  }}
  std::string buffer(region.size, '\\0');
  size_t done = 0;
  while (done < region.size) {{
    ssize_t n = pread(fd, buffer.data() + done, region.size - done,
                      static_cast<off_t>(region.offset + done));
    if (n <= 0) break;
    done += static_cast<size_t>(n);
  }}
  close(fd);
  if (done != region.size) {{
    LOG(ERROR) << "Kiwi Shields: short read of bundled CRX asset";
    return std::string();
  }}
  return buffer;
#else
  return std::string();
#endif
}}

std::string Sha256Hex(const std::string& data) {{
  const std::string hash = crypto::SHA256HashString(data);
  return base::HexEncode(std::string_view(hash));
}}

}}  // namespace

KiwiBundledExtensionLoader::KiwiBundledExtensionLoader(Profile* profile) {{
  DCHECK_CURRENTLY_ON(content::BrowserThread::UI);
  if (profile && !profile->IsOffTheRecord() && !profile->IsGuestSession() &&
      !profile->IsSystemProfile()) {{
    profile_path_ = profile->GetPath();
  }}
}}

KiwiBundledExtensionLoader::~KiwiBundledExtensionLoader() = default;

void KiwiBundledExtensionLoader::StartLoading() {{
  DCHECK_CURRENTLY_ON(content::BrowserThread::UI);
  if (profile_path_.empty()) {{
{empty}
    return;
  }}
  GetExtensionFileTaskRunner()->PostTask(
      FROM_HERE,
      base::BindOnce(&KiwiBundledExtensionLoader::ExtractAndFinish, this));
}}

void KiwiBundledExtensionLoader::ExtractAndFinish() {{
  // Runs on the extension file task runner.
  const std::string crx_bytes = ReadBundledCrx();
  base::FilePath crx_path;
  if (!crx_bytes.empty()) {{
    const base::FilePath dir = profile_path_.Append(kBundledDirName);
    crx_path = dir.AppendASCII(std::string("kiwi-shields-") +
                               kExtensionVersion + ".crx");
    const base::FilePath hash_path =
        crx_path.AddExtension(FILE_PATH_LITERAL(".sha256"));
    const std::string want_hash = Sha256Hex(crx_bytes);

    std::string have_hash;
    const bool up_to_date =
        base::PathExists(crx_path) &&
        base::ReadFileToString(hash_path, &have_hash) &&
        have_hash == want_hash;
    if (!up_to_date) {{
      // Atomic-ish publish: write temp files, then rename over. A crash
      // mid-write must never leave a truncated CRX that the installer
      // would keep failing on every startup.
      base::CreateDirectory(dir);
      const base::FilePath tmp_path =
          crx_path.AddExtension(FILE_PATH_LITERAL(".tmp"));
      bool ok = base::WriteFile(tmp_path, crx_bytes) &&
                base::ReplaceFile(tmp_path, crx_path, nullptr) &&
                base::WriteFile(hash_path, want_hash);
      if (!ok) {{
        LOG(ERROR) << "Kiwi Shields: failed to extract bundled CRX to "
                   << crx_path.value();
        crx_path.clear();
      }}
    }}
  }}

  content::GetUIThreadTaskRunner({{}})->PostTask(
      FROM_HERE, base::BindOnce(&KiwiBundledExtensionLoader::FinishOnUiThread,
                                this, crx_path));
}}

void KiwiBundledExtensionLoader::FinishOnUiThread(
    const base::FilePath& crx_path) {{
  DCHECK_CURRENTLY_ON(content::BrowserThread::UI);
{finish}
}}

}}  // namespace extensions
"""


def _copy_if_changed(src_file: Path, dst: Path, label: str) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_file() and dst.read_bytes() == src_file.read_bytes():
        return f"already:{label}"
    shutil.copy2(src_file, dst)
    _touch(dst)
    return f"applied:{label}"


def _write_if_changed(dst: Path, text: str, label: str) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_file() and dst.read_text(encoding="utf-8") == text:
        return f"already:{label}"
    dst.write_text(text, encoding="utf-8")
    _touch(dst)
    return f"applied:{label}"


# ------------------------------------------------------------ adblock -----
def patch_adblock(src: Path) -> list[str]:
    results: list[str] = []
    api = detect_loader_api(src)
    results.append(f"loader_api:{api}")
    results.append(_copy_if_changed(ROOT / "overlay" / LOADER_H_REL,
                                    src / LOADER_H_REL, "loader_h"))
    results.append(_write_if_changed(src / LOADER_CC_REL,
                                     render_loader_cc(api), "loader_cc"))
    results.append(_copy_if_changed(ROOT / "overlay" / CRX_REL,
                                    src / CRX_REL, "crx_asset"))
    results.append(f"crx_verified:{verify_crx(src / CRX_REL)['version']}")

    provider = src / "chrome/browser/extensions/external_provider_impl.cc"
    if not provider.is_file():
        raise _fail("adblock_provider", provider, "CreateExternalProviders")
    text = provider.read_text(encoding="utf-8")
    # Urutan gate wajib: kDisableDefaultApps (test tidak install shields)
    # SEBELUM registrasi kita, kBlockExternalExtensions SESUDAHNYA (pref
    # sideload pihak ketiga tidak boleh membunuh ekstensi bawaan first-party).
    # Kalau urutan 159 beda, berhenti — jangan asal sisip.
    i_disable = text.find("kDisableDefaultApps")
    i_block = text.find("kBlockExternalExtensions")
    if i_disable < 0 or i_block < 0 or i_disable > i_block:
        raise _fail("adblock_gate_order", provider, "kBlockExternalExtensions")
    results.append(_patch_regex(
        provider, "kiwi_bundled_extension_loader.h",
        r'#include "chrome/browser/extensions/external_pref_loader\.h"\n',
        '#include "chrome/browser/extensions/external_pref_loader.h"\n'
        '#include "chrome/browser/extensions/kiwi_bundled_extension_loader.h"'
        f'  // {MARK}\n',
        "adblock_loader_include", "external_pref_loader"))
    results.append(_patch_regex(
        provider, "KiwiBundledExtensionLoader",
        r"(?m)^(\s*)if \(!profile->GetPrefs\(\)->GetBoolean\("
        r"pref_names::kBlockExternalExtensions\)\) \{",
        "#if BUILDFLAG(IS_ANDROID)\n"
        f"  // {MARK}: APK-bundled Kiwi Shields (adblock-rust WASM), "
        "installed\n"
        "  // automatically on first run via the external-extension "
        "machinery.\n"
        "  // See kiwi_bundled_extension_loader.h. Registered after the\n"
        "  // kDisableDefaultApps early-return and before the\n"
        "  // kBlockExternalExtensions gate on purpose.\n"
        "  auto kiwi_bundled_provider = std::make_unique<ExternalProviderImpl>(\n"
        "      service, base::MakeRefCounted<KiwiBundledExtensionLoader>(profile),\n"
        "      profile, ManifestLocation::kExternalPref,\n"
        "      ManifestLocation::kInvalidLocation,\n"
        "      Extension::WAS_INSTALLED_BY_DEFAULT);\n"
        "  kiwi_bundled_provider->set_auto_acknowledge(true);\n"
        "  kiwi_bundled_provider->set_install_immediately(true);\n"
        "  provider_list->push_back(std::move(kiwi_bundled_provider));\n"
        "#endif  // BUILDFLAG(IS_ANDROID)\n\n"
        r"\1if (!profile->GetPrefs()->GetBoolean("
        "pref_names::kBlockExternalExtensions)) {",
        "adblock_provider_register", "kBlockExternalExtensions"))

    results.append(_patch_regex(
        src / "chrome/browser/extensions/BUILD.gn",
        "kiwi_bundled_extension_loader.cc",
        r'(?m)^(\s*)"external_provider_impl\.h",\n',
        r'\1"external_provider_impl.h",' + "\n"
        r'\1"kiwi_bundled_extension_loader.cc",' + "\n"
        r'\1"kiwi_bundled_extension_loader.h",' + "\n",
        "adblock_loader_sources", "external_provider_impl"))
    # Bentuk deps java_group beda overlay vs Chromium murni (pelajaran gel2
    # run 52264343543): sisipkan dep ke daftar yang ada, format apa pun.
    results.append(_patch_regex(
        src / "chrome/android/BUILD.gn", "kiwi_shields_assets",
        r'(java_group\("chrome_public_non_pak_assets"\) \{\s*deps\s*=\s*\[)',
        'android_assets("kiwi_shields_assets") {\n'
        f"  # {MARK}: bundled Kiwi Shields extension (signed CRX3). Stored\n"
        "  # uncompressed so base::android::OpenApkAsset can read it.\n"
        "  disable_compression = true\n"
        '  renaming_sources = [ "assets/kiwi_shields/kiwi-shields.crx" ]\n'
        '  renaming_destinations = [ "kiwi_shields/kiwi-shields.crx" ]\n'
        "}\n\n"
        r"\1" + '\n    ":kiwi_shields_assets",',
        "adblock_android_assets", "chrome_public_non_pak_assets"))
    return results


# ------------------------------------------------------------- amoled -----
def _render_values_night(existing: str | None) -> str:
    kept: list[str] = []
    if existing:
        for line in existing.splitlines():
            m = re.search(r'<color name="([^"]+)">', line)
            if m and m.group(1) in AMOLED_OVERRIDES:
                continue
            if line.strip() in ("<resources>", "</resources>") or \
                    line.startswith("<?xml") or MARK in line or \
                    "AMOLED true black" in line or \
                    "Override values-night" in line:
                continue
            if line.strip():
                kept.append(line)
    body = kept + [f'    <color name="{n}">{v}</color>'
                   for n, v in AMOLED_OVERRIDES.items()]
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            f"<!-- {MARK}: AMOLED true black. Override values-night saja; "
            "mode terang tidak tersentuh. -->\n"
            "<resources>\n" + "\n".join(body) + "\n</resources>\n")


def _patch_dynamic_gate(path: Path, label: str, gate: str,
                        variants: list) -> str:
    """Sisip gate pref-amoled; coba anchor 159 lalu fallback 160.

    variants: (regex, ekspresi_asli|None untuk `return true;`).
    Gagal keras + konteks bila tidak ada anchor yang cocok persis 1x.
    """
    if not path.is_file():
        raise _fail(label, path, "shouldApplyDynamicColors")
    content = path.read_text(encoding="utf-8")
    if 'getString("active_nightmode"' in content:
        return f"already:{label}"
    for pattern, orig in variants:
        m = re.search(pattern, content, flags=re.MULTILINE)
        if not m or len(re.findall(pattern, content,
                                   flags=re.MULTILINE)) != 1:
            continue
        indent = m.group(1)
        if orig is None:  # base 159: shouldApplyDynamicColors() { return true;
            repl = (f"{indent}protected boolean "
                    "shouldApplyDynamicColors() {\n"
                    f"{indent}    // {MARK}: AMOLED pref-only gate; "
                    "dark biasa tetap dynamic color.\n"
                    f"{indent}    return {gate};")
        elif "shouldApplyDynamicColors" in pattern:
            repl = (f"{indent}protected boolean "
                    "shouldApplyDynamicColors() {\n"
                    f"{indent}    // {MARK}: AMOLED pref-only gate.\n"
                    f"{indent}    return {gate} && {orig};")
        else:
            repl = (f"{indent}// {MARK}: AMOLED pref-only gate.\n"
                    f"{indent}return {gate} &&\n"
                    f"{indent}       {orig};")
        updated = content[:m.start()] + repl + content[m.end():]
        if "import org.chromium.base.ContextUtils;" not in updated:
            updated = re.sub(r"(?m)^(package [^;]+;\n)",
                             r"\1\nimport org.chromium.base.ContextUtils;\n",
                             updated, count=1)
            if "import org.chromium.base.ContextUtils;" not in updated:
                updated = ("import org.chromium.base.ContextUtils;\n"
                           + updated)
        path.write_text(updated, encoding="utf-8")
        _touch(path)
        return f"applied:{label}"
    raise _fail(label, path, "shouldApplyDynamicColors")



def patch_amoled(src: Path) -> list[str]:
    results: list[str] = []
    anchor = src / "chrome/android/java/res/values/colors.xml"
    if not anchor.is_file():
        raise _fail("amoled_anchor", anchor, "dark_status_bar_color")
    anchor_text = anchor.read_text(encoding="utf-8")
    # 159 nyata: tab_switcher_background tidak ada di values/colors.xml
    # (run 52439497992). Wajib hanya nama inti; override values-night
    # untuk nama lain tetap ditulis (menimpa definisi modul library).
    for name in ("dark_status_bar_color", "window_background_color"):
        if f'name="{name}"' not in anchor_text:
            raise _fail(f"amoled_anchor_{name}", anchor, name)
    target = src / "chrome/android/java/res/values-night/colors.xml"
    existing = target.read_text(encoding="utf-8") if target.is_file() else None
    results.append(_write_if_changed(target, _render_values_night(existing),
                                     "amoled_values_night"))
    # values-night/colors.xml harus terdaftar di chrome_java_resources.gni
    # (overlay 160 baris 815 sudah; pohon 159 dicek, ditambah bila belum).
    gni = src / "chrome/android/chrome_java_resources.gni"
    if gni.is_file():
        if '"java/res/values-night/colors.xml"' in \
                gni.read_text(encoding="utf-8"):
            results.append("already:amoled_gni_values_night")
        else:
            results.append(_patch_regex(
                gni, "values-night/colors.xml",
                r'(?m)^(\s*)"java/res/values/colors\.xml",\n',
                r'\1"java/res/values/colors.xml",' + "\n"
                r'\1"java/res/values-night/colors.xml",  # ' + MARK + "\n",
                "amoled_gni_values_night", "values/colors.xml"))
    else:
        results.append("missing:amoled_gni (chrome_java_resources.gni "
                       "tidak ada; verifikasi registrasi values-night "
                       "manual sebelum build)")
    # Gate dynamic color dipersempit ke pref amoled (bukan semua night):
    # mati hanya bila night DAN active_nightmode=amoled/amoled_grayscale.
    gate = ("!(getNightModeStateProvider().isInNightMode() && "
            "ContextUtils.getAppSharedPreferences()"
            '.getString("active_nightmode", "default")'
            '.startsWith("amoled"))')
    base_java = (src / "chrome/android/java/src/org/chromium/chrome/"
                 "browser/ChromeBaseAppCompatActivity.java")
    results.append(_patch_dynamic_gate(
        base_java, "amoled_dynamic_gate_base", gate, [
            # 159 nyata (overlay 788ff9e)
            (r"(?m)^(\s*)protected boolean shouldApplyDynamicColors\(\)"
             r" \{\n\s*return true;",
             None),
            # fallback bentuk 160
            (r"(?m)^(\s*)return ThemeUtils\.ENABLE_FULL_DYNAMIC_COLORS"
             r"\.getValue\(\);",
             "ThemeUtils.ENABLE_FULL_DYNAMIC_COLORS.getValue()"),
        ]))
    tabbed_java = (src / "chrome/android/java/src/org/chromium/chrome/"
                   "browser/ChromeTabbedActivity.java")
    results.append(_patch_dynamic_gate(
        tabbed_java, "amoled_dynamic_gate_tabbed", gate, [
            (r"(?m)^(\s*)protected boolean shouldApplyDynamicColors\(\)"
             r" \{\n\s*return !isIncognitoWindow\(\);",
             "!isIncognitoWindow()"),
            (r"(?m)^(\s*)return ChromeFeatureList\.sDynamicColorAndroid"
             r"\.isEnabled\(\);",
             "ChromeFeatureList.sDynamicColorAndroid.isEnabled()"),
        ]))
    return results


# -------------------------------------------------------------- check -----
def check(src: Path) -> list[str]:
    problems: list[str] = []
    api = detect_loader_api(src)
    loader_cc = src / LOADER_CC_REL
    if not loader_cc.is_file() or \
            loader_cc.read_text(encoding="utf-8") != render_loader_cc(api):
        problems.append(f"loader_cc != varian {api}")
    if not (src / LOADER_H_REL).is_file():
        problems.append("loader_h hilang")
    else:
        h = (src / LOADER_H_REL).read_text(encoding="utf-8")
        if f'kExtensionVersion[] = "{EXT_VERSION}"' not in h or \
                f'kExtensionId[] = "{EXT_ID}"' not in h:
            problems.append("loader_h id/version tidak sinkron CRX")
    try:
        verify_crx(src / CRX_REL)
    except Exception as e:  # noqa: BLE001 - dilaporkan sebagai problem
        problems.append(str(e))
    needles = {
        "chrome/browser/extensions/external_provider_impl.cc":
            ["kiwi_bundled_extension_loader.h", "KiwiBundledExtensionLoader",
             "set_auto_acknowledge(true)", "WAS_INSTALLED_BY_DEFAULT"],
        "chrome/browser/extensions/BUILD.gn":
            ["kiwi_bundled_extension_loader.cc"],
        "chrome/android/BUILD.gn":
            ["kiwi_shields_assets", "disable_compression = true"],
        "chrome/android/java/res/values-night/colors.xml":
            [f'<color name="{n}">{v}</color>'
             for n, v in AMOLED_OVERRIDES.items()],
        "chrome/android/java/src/org/chromium/chrome/browser/"
        "ChromeBaseAppCompatActivity.java":
            [MARK, 'getString("active_nightmode"'],
        "chrome/android/java/src/org/chromium/chrome/browser/"
        "ChromeTabbedActivity.java":
            [MARK, 'getString("active_nightmode"'],
    }
    for rel, wanted in needles.items():
        p = src / rel
        text = p.read_text(encoding="utf-8") if p.is_file() else ""
        for needle in wanted:
            if needle not in text:
                problems.append(f"{rel}: hilang {needle!r}")
    return problems


def apply_all(src: Path) -> list[str]:
    if not (src / "chrome/browser/extensions").is_dir():
        raise RuntimeError(f"bukan pohon Chromium: {src}")
    results = patch_adblock(src)
    results.extend(patch_amoled(src))
    problems = check(src)
    if problems:
        raise RuntimeError("post-apply check gagal: " + "; ".join(problems))
    results.append("check:OK")
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Kiwi 159 gel2 adblock bawaan + AMOLED true black")
    parser.add_argument("--chromium-src", required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.check:
        problems = check(args.chromium_src)
        if problems:
            print("CHECK-GAGAL:")
            for p in problems:
                print(" -", p)
            return 1
        print("CHECK-OK")
        return 0
    for item in apply_all(args.chromium_src):
        print(item)
    print("touched:")
    for t in TOUCHED:
        print(" ", t)
    return 0


if __name__ == "__main__":
    sys.exit(main())
