// Copyright 2026 The Kiwi Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#ifndef CHROME_BROWSER_EXTENSIONS_KIWI_BUNDLED_EXTENSION_LOADER_H_
#define CHROME_BROWSER_EXTENSIONS_KIWI_BUNDLED_EXTENSION_LOADER_H_

#include "base/files/file_path.h"
#include "chrome/browser/extensions/external_loader.h"

class Profile;

namespace extensions {

// Kiwi 159 gel2: feeds the APK-bundled Kiwi Shields (adblock-rust WASM)
// extension to the standard external-extension machinery, so it is
// installed automatically on first run with no manual step and no prompt:
//
//   assets/kiwi_shields/kiwi-shields.crx  (signed CRX3, uncompressed asset)
//     -> extracted to <profile>/KiwiBundledExtensions/kiwi-shields-<v>.crx
//     -> LoadFinished({id: {external_crx, external_version}})
//     -> ExternalProviderImpl (kExternalPref, auto-acknowledge,
//        WAS_INSTALLED_BY_DEFAULT)
//     -> ExtensionService::OnExternalExtensionFileFound
//        (silent CrxInstaller, version-compare upgrade, and the
//         IsExternalExtensionUninstalled tombstone, so a user uninstall
//         is respected and never silently reinstalled)
//
// Component extensions were rejected for this: AddComponentExtension passes
// empty declarativeNetRequest ruleset install prefs (crbug.com/696822), so
// the static DNR ruleset may never install, and component files would have
// to ship as GRIT pak resources instead of one asset file.
class KiwiBundledExtensionLoader : public ExternalLoader {
 public:
  // Identity of the bundled extension. The ID is derived from the signing
  // key (tools/pack-crx3.py); changing the key changes the ID and orphans
  // the old install + its storage (custom lists / presets / site levels).
  static constexpr char kExtensionId[] = "anomahfkcikagdhjepnobjigllpcajao";
  // Must match manifest.json "version" inside the CRX. Bump both together;
  // OnExternalExtensionFileFound only upgrades when this increases.
  static constexpr char kExtensionVersion[] = "0.2.2";
  static constexpr char kAssetPath[] =
      "assets/kiwi_shields/kiwi-shields.crx";

  explicit KiwiBundledExtensionLoader(Profile* profile);

  KiwiBundledExtensionLoader(const KiwiBundledExtensionLoader&) = delete;
  KiwiBundledExtensionLoader& operator=(const KiwiBundledExtensionLoader&) =
      delete;

  // ExternalLoader:
  void StartLoading() override;

 private:
  ~KiwiBundledExtensionLoader() override;

  void ExtractAndFinish();
  void FinishOnUiThread(const base::FilePath& crx_path);

  // Captured on the UI thread; empty means "do not install" (off-the-record,
  // guest or system profile). The regular profile owns the install, other
  // profiles must not race to extract/install their own copy.
  base::FilePath profile_path_;
};

}  // namespace extensions

#endif  // CHROME_BROWSER_EXTENSIONS_KIWI_BUNDLED_EXTENSION_LOADER_H_
