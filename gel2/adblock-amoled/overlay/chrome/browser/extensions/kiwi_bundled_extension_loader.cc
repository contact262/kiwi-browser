// Copyright 2026 The Kiwi Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.
// KIWI159-GEL2-ADBLOCK-AMOLED: loader API variant = dictvalue (detected from external_loader.h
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

namespace extensions {

namespace {

constexpr base::FilePath::CharType kBundledDirName[] =
    FILE_PATH_LITERAL("KiwiBundledExtensions");

// Reads the whole bundled CRX out of the APK. The asset must be stored
// uncompressed (android_assets disable_compression = true) or OpenApkAsset
// fails. Returns empty on failure.
std::string ReadBundledCrx() {
#if BUILDFLAG(IS_ANDROID)
  base::MemoryMappedFile::Region region;
  int fd = base::android::OpenApkAsset(
      KiwiBundledExtensionLoader::kAssetPath, &region);
  if (fd < 0) {
    LOG(ERROR) << "Kiwi Shields: bundled CRX asset not found or compressed: "
               << KiwiBundledExtensionLoader::kAssetPath;
    return std::string();
  }
  std::string buffer(region.size, '\0');
  size_t done = 0;
  while (done < region.size) {
    ssize_t n = pread(fd, buffer.data() + done, region.size - done,
                      static_cast<off_t>(region.offset + done));
    if (n <= 0) break;
    done += static_cast<size_t>(n);
  }
  close(fd);
  if (done != region.size) {
    LOG(ERROR) << "Kiwi Shields: short read of bundled CRX asset";
    return std::string();
  }
  return buffer;
#else
  return std::string();
#endif
}

std::string Sha256Hex(const std::string& data) {
  const std::string hash = crypto::SHA256HashString(data);
  return base::HexEncode(std::string_view(hash));
}

}  // namespace

KiwiBundledExtensionLoader::KiwiBundledExtensionLoader(Profile* profile) {
  DCHECK_CURRENTLY_ON(content::BrowserThread::UI);
  if (profile && !profile->IsOffTheRecord() && !profile->IsGuestSession() &&
      !profile->IsSystemProfile()) {
    profile_path_ = profile->GetPath();
  }
}

KiwiBundledExtensionLoader::~KiwiBundledExtensionLoader() = default;

void KiwiBundledExtensionLoader::StartLoading() {
  DCHECK_CURRENTLY_ON(content::BrowserThread::UI);
  if (profile_path_.empty()) {
    LoadFinished(base::DictValue());
    return;
  }
  GetExtensionFileTaskRunner()->PostTask(
      FROM_HERE,
      base::BindOnce(&KiwiBundledExtensionLoader::ExtractAndFinish, this));
}

void KiwiBundledExtensionLoader::ExtractAndFinish() {
  // Runs on the extension file task runner.
  const std::string crx_bytes = ReadBundledCrx();
  base::FilePath crx_path;
  if (!crx_bytes.empty()) {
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
    if (!up_to_date) {
      // Atomic-ish publish: write temp files, then rename over. A crash
      // mid-write must never leave a truncated CRX that the installer
      // would keep failing on every startup.
      base::CreateDirectory(dir);
      const base::FilePath tmp_path =
          crx_path.AddExtension(FILE_PATH_LITERAL(".tmp"));
      bool ok = base::WriteFile(tmp_path, crx_bytes) &&
                base::ReplaceFile(tmp_path, crx_path, nullptr) &&
                base::WriteFile(hash_path, want_hash);
      if (!ok) {
        LOG(ERROR) << "Kiwi Shields: failed to extract bundled CRX to "
                   << crx_path.value();
        crx_path.clear();
      }
    }
  }

  content::GetUIThreadTaskRunner({})->PostTask(
      FROM_HERE, base::BindOnce(&KiwiBundledExtensionLoader::FinishOnUiThread,
                                this, crx_path));
}

void KiwiBundledExtensionLoader::FinishOnUiThread(
    const base::FilePath& crx_path) {
  DCHECK_CURRENTLY_ON(content::BrowserThread::UI);
  base::DictValue prefs;
  if (!crx_path.empty()) {
    // Keys are ExternalProviderImpl::kExternalCrx / kExternalVersion.
    base::DictValue entry;
    entry.Set("external_crx", crx_path.AsUTF8Unsafe());
    entry.Set("external_version", kExtensionVersion);
    prefs.Set(kExtensionId, std::move(entry));
  }
  LoadFinished(std::move(prefs));
}

}  // namespace extensions
