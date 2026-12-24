// Copyright 2025 The Chromium Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#ifndef BASE_ANDROID_SYS_UTILS_H_
#define BASE_ANDROID_SYS_UTILS_H_

#include <string>

#include "base/base_export.h"

namespace base::android {

// Kiwi additions. Upstream removed the SysUtils class after Chromium 105;
// this shim keeps the Kiwi call sites (SysUtils::FirstInstallDateFromJni()
// etc.) working on Chromium 159.
class BASE_EXPORT SysUtils {
 public:
  static long FirstInstallDateFromJni();
  static std::string ReferrerStringFromJni();
  static std::string NightModeSettingsFromJni();
};

// Returns the RAM thresholds below which a device is considered low-RAM,
// obtained from a feature param
BASE_EXPORT int GetCachedLowMemoryDeviceThresholdMb();

// Queries ActivityManager and checks if the process importance is Cached or
// below.
BASE_EXPORT bool IsProcessInBackground();

}  // namespace base::android

#endif  // BASE_ANDROID_SYS_UTILS_H_
