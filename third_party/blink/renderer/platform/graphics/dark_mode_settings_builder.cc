// Copyright 2020 The Chromium Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#include "third_party/blink/renderer/platform/graphics/dark_mode_settings_builder.h"

#include <string>
#include <unordered_map>

#include "base/command_line.h"
#include "base/strings/string_number_conversions.h"
#include "base/strings/string_split.h"
#include "base/strings/string_util.h"
#include "third_party/blink/public/common/features.h"
#include "third_party/blink/renderer/platform/graphics/dark_mode_settings.h"

namespace blink {

namespace {

// Default values for dark mode settings.
const constexpr int kDefaultForegroundBrightnessThreshold = 127;
const constexpr int kDefaultBackgroundBrightnessThreshold = 205;

template <typename T>
T Clamp(T value, T min_value, T max_value) {
  return std::max(min_value, std::min(value, max_value));
}

// Kiwi: night-mode variants (amoled/gray/grayscale/high-contrast) are
// passed from Java as --dark-mode-settings=ContrastPercent=..,IsGrayScale=..
// (WebContentsDarkModeController.updateDarkModeStringSettings). Upstream
// removed this parsing with the settings fields; restore it for the
// re-added Kiwi fields in dark_mode_settings.h.
using SwitchParams = std::unordered_map<std::string, std::string>;

SwitchParams ParseDarkModeSettings() {
  SwitchParams switch_params;
  if (!base::CommandLine::ForCurrentProcess()->HasSwitch(
          "dark-mode-settings")) {
    return switch_params;
  }
  std::vector<std::string> param_values = base::SplitString(
      base::CommandLine::ForCurrentProcess()->GetSwitchValueASCII(
          "dark-mode-settings"),
      ",", base::TRIM_WHITESPACE, base::SPLIT_WANT_NONEMPTY);
  for (auto param_value : param_values) {
    std::vector<std::string> pair = base::SplitString(
        param_value, "=", base::TRIM_WHITESPACE, base::SPLIT_WANT_NONEMPTY);
    if (pair.size() == 2) {
      switch_params[base::ToLowerASCII(pair[0])] =
          base::ToLowerASCII(pair[1]);
    }
  }
  return switch_params;
}

template <typename T>
T GetIntegerSwitchParamValue(const SwitchParams& switch_params,
                             std::string param,
                             T default_value) {
  auto it = switch_params.find(base::ToLowerASCII(param));
  if (it == switch_params.end()) {
    return default_value;
  }
  int result;
  return base::StringToInt(it->second, &result) ? static_cast<T>(result)
                                                : default_value;
}

float GetFloatSwitchParamValue(const SwitchParams& switch_params,
                               std::string param,
                               float default_value) {
  auto it = switch_params.find(base::ToLowerASCII(param));
  if (it == switch_params.end()) {
    return default_value;
  }
  double result;
  return base::StringToDouble(it->second, &result) ? static_cast<float>(result)
                                                   : default_value;
}

DarkModeSettings BuildDarkModeSettings() {
  SwitchParams switch_params = ParseDarkModeSettings();

  DarkModeSettings settings;
  settings.foreground_brightness_threshold =
      Clamp<int>(kDefaultForegroundBrightnessThreshold, 0, 255);
  settings.background_brightness_threshold =
      Clamp<int>(kDefaultBackgroundBrightnessThreshold, 0, 255);
  settings.grayscale = GetIntegerSwitchParamValue<bool>(
      switch_params, "IsGrayScale", false);
  settings.contrast = Clamp<float>(
      GetFloatSwitchParamValue(switch_params, "ContrastPercent", 0.0f),
      -1.0f, 1.0f);
  settings.image_grayscale_percent = Clamp<float>(
      GetFloatSwitchParamValue(switch_params, "ImageGrayScalePercent", 0.0f),
      0.0f, 1.0f);
  settings.is_dark_ui =
      GetIntegerSwitchParamValue<bool>(switch_params, "IsDarkUi", false);
  return settings;
}

}  // namespace

// Always get the dark mode settings using this function.
const DarkModeSettings& GetCurrentDarkModeSettings() {
  static DarkModeSettings settings = BuildDarkModeSettings();
  return settings;
}

}  // namespace blink
