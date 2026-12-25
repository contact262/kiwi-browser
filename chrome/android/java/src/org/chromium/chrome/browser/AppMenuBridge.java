// Copyright 2026 The Kiwi Browser Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package org.chromium.chrome.browser;

import org.chromium.chrome.browser.profiles.Profile;
import org.chromium.content_public.browser.WebContents;

/**
 * Reconstruction stub for the Kiwi 159 port.
 *
 * The original AppMenuBridge.java (and its native side) is not present in
 * the public Kiwi overlay repository, so the app-menu extension entries
 * cannot be populated yet. These no-op implementations keep the ported
 * call sites compiling; replacing them with a real bridge over the
 * extensions system is follow-up work.
 */
public class AppMenuBridge {
    private AppMenuBridge() {}

    /** Returns running extensions in Kiwi's unit/record-separator format. */
    public static String getRunningExtensions(Profile profile, WebContents webContents) {
        return "";
    }

    public static boolean isProxyEnabled(Profile profile) {
        return false;
    }

    public static void grantExtensionActiveTab(
            Profile profile, WebContents webContents, String extensionId) {}

    public static void callExtension(
            Profile profile, WebContents webContents, String extensionId) {}

    public static void openDevTools(WebContents webContents) {}

    public static void disableProxy(Profile profile) {}
}
