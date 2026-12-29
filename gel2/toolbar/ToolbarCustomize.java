// Copyright 2026 The Kiwi Browser Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package org.chromium.chrome.browser.toolbar.top;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;

/**
 * Kontrak kustomisasi toolbar ala Samsung untuk Kiwi 159 gel2.
 *
 * Pref {@code toolbar_customize_buttons}: daftar terurut ID tombol dipisah
 * koma, maks {@link #MAX_BUTTONS}. ID dikenal: {@code hand}, {@code tab},
 * {@code menu}, {@code optional}. ID tak dikenal/duplikat dibuang, urutan
 * dipertahankan. {@code tab} dan {@code menu} selalu ditambahkan di akhir
 * bila tidak dipilih, supaya pengguna tidak terkunci dari tab switcher/menu.
 *
 * Layar drag/drop Samsung belum ada; pref ini kontraknya. UI susun nanti
 * cukup menulis pref yang sama, ToolbarPhone sudah menerapkannya saat
 * inflation. Logika murni tanpa Android supaya bisa diuji javac biasa.
 */
public final class ToolbarCustomize {
    public static final int MAX_BUTTONS = 7;
    public static final String PREF_KEY = "toolbar_customize_buttons";
    public static final String DEFAULT_ORDER = "hand,tab,menu";

    private ToolbarCustomize() {}

    public static List<String> parse(String prefValue) {
        LinkedHashSet<String> out = new LinkedHashSet<>();
        if (prefValue != null) {
            for (String raw : prefValue.split(",")) {
                String id = raw.trim().toLowerCase(java.util.Locale.ROOT);
                if (isKnown(id) && out.size() < MAX_BUTTONS) out.add(id);
            }
        }
        if (out.isEmpty()) {
            for (String id : DEFAULT_ORDER.split(",")) out.add(id);
        }
        // Anti-terkunci: tab + menu tidak boleh hilang.
        if (out.size() < MAX_BUTTONS) out.add("tab");
        if (out.size() < MAX_BUTTONS) out.add("menu");
        return new ArrayList<>(out);
    }

    public static boolean isKnown(String id) {
        return "hand".equals(id) || "tab".equals(id) || "menu".equals(id)
                || "optional".equals(id);
    }
}
