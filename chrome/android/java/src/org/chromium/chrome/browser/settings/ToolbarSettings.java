// Copyright 2026 The Kiwi Browser Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package org.chromium.chrome.browser.settings;

import android.app.Activity;

/**
 * Reconstruction stub for the Kiwi 159 port: the original ToolbarSettings
 * page is not in the public Kiwi overlay. Only the relaunch helper used by
 * the ported night-mode/tab-switcher preferences is provided.
 */
public class ToolbarSettings {
    private ToolbarSettings() {}

    public static void AskForRelaunch(Activity activity) {
        if (activity != null) {
            activity.recreate();
        }
    }
}
