// Copyright 2026 The Kiwi Browser Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package org.chromium.chrome.browser.toolbar.top;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;

/**
 * Kontrak tampilan standar pola BareBrowser untuk Kiwi 159 (clean-room).
 *
 * Keputusan Nimda 2026-12-29 14:07 "Ok terapin": tampilan standar Kiwi =
 * pola Bare (Material You bersih, address bar bawah, minimal address bar
 * satu baris, bottom bar per tombol bisa diset, swipe ganti tab, tab
 * drawer list/grid, true black). Samsung (patch samsung-full, token
 * {@code kiwi_sf_*}) menjadi tema overlay OPSIONAL, tidak dibuang.
 *
 * Pemisahan penting (dinilai dari konsultasi lumo-max, diterima): pref
 * SKIN ({@link #PREF_SKIN}: {@code bare} default / {@code samsung})
 * terpisah dari pref LAYOUT Bare (posisi address bar, minimal bar,
 * katalog bottom bar, tab drawer). Skin Samsung hanya boleh mengubah
 * warna/dimen/ikon/menu grid; skin tidak boleh membalik flag layout.
 * Bila resource Samsung tidak lengkap, {@link #resolveSkin} jatuh ke
 * {@code bare} utuh, bukan campuran setengah Samsung.
 *
 * Yang TIDAK dilakukan kelas ini: wiring ToolbarPhone/AppMenu/tab
 * drawer (tahap B satu build Java), menyentuh token {@code kiwi_sf_*},
 * menyalin kode/asset/ikon BareBrowser. Swipe ganti tab tidak
 * diduplikasi di sini: mekanisme stock + toggle + guard tepi 24dp sudah
 * patch toolbar gel2, arah swipe sudah di SamsungFullCustomize.
 * Logika murni tanpa Android supaya bisa diuji tanpa device.
 */
public final class BareCustomize {
    /** Skin tampilan: bare (standar) atau samsung (overlay opsional). */
    public static final String PREF_SKIN = "kiwi_appearance_skin";
    public static final String SKIN_BARE = "bare";
    public static final String SKIN_SAMSUNG = "samsung";

    /** Posisi address bar; default bawah (sudah default ON patch gel2). */
    public static final String PREF_ADDRESS_BAR_POSITION =
            "kiwi_address_bar_position";
    public static final String POSITION_BOTTOM = "bottom";
    public static final String POSITION_TOP = "top";

    /** Minimal address bar satu baris (New tab/Tabs/Menu ala pola Bare). */
    public static final String PREF_MINIMAL_ADDRESS_BAR =
            "kiwi_minimal_address_bar";

    /**
     * Bottom bar per tombol: daftar ID terurut dipisah koma. Pref yang
     * sama dengan kontrak gel2/Samsung ({@code toolbar_customize_buttons})
     * supaya satu sumber kebenaran; kelas ini memperluas katalognya
     * dengan tombol khas pola Bare (find/search/tab_drawer). Alias lama
     * {@code tab} dinormalkan ke {@code tabs}.
     */
    public static final String PREF_BOTTOM_BAR_BUTTONS =
            "toolbar_customize_buttons";
    public static final int MAX_BUTTONS = 7;
    /** Default minimal ala Bare: tab baru, tab drawer/tabs, menu. */
    public static final String DEFAULT_ORDER = "new_tab,tabs,menu";
    /** Tombol yang tidak boleh hilang (anti-terkunci). */
    public static final String[] MANDATORY = {"tabs", "menu"};

    /** Katalog tombol bottom bar yang boleh dipilih pengguna. */
    public static final String[] CATALOG = {
        "back", "forward", "home", "bookmarks", "tabs", "menu", "new_tab",
        "find", "search", "tab_drawer", "share", "download", "history",
        "reader", "desktop", "dark", "secret", "shield", "translate",
        "settings", "hand", "optional"
    };

    /**
     * Item menu 3 titik yang boleh disembunyikan pengguna. Item di luar
     * daftar ini tidak pernah disembunyikan oleh pref, terutama
     * settings/extensions/devtools (diferensiasi Kiwi + anti-terkunci:
     * pengguna tidak boleh kehilangan jalan ke pengaturan/ekstensi).
     */
    public static final String PREF_HIDDEN_MENU_ITEMS =
            "kiwi_hidden_menu_items";
    public static final String[] HIDEABLE_MENU_ITEMS = {
        "share", "download", "history", "bookmarks", "reader", "find",
        "desktop", "dark", "secret", "translate", "print", "help"
    };
    public static final String[] NEVER_HIDE_MENU_ITEMS = {
        "settings", "extensions", "devtools"
    };

    /** Mode tab drawer: list atau grid (grid stock sudah ada). */
    public static final String PREF_TAB_DRAWER_MODE = "kiwi_tab_drawer_mode";

    private BareCustomize() {}

    /**
     * Skin efektif. Samsung hanya aktif bila dipilih DAN resource
     * overlay-nya lengkap; selain itu bare utuh (bukan campuran).
     */
    public static String resolveSkin(String prefValue,
            boolean samsungResourcesPresent) {
        if (prefValue != null
                && SKIN_SAMSUNG.equals(prefValue.trim().toLowerCase(Locale.ROOT))
                && samsungResourcesPresent) {
            return SKIN_SAMSUNG;
        }
        return SKIN_BARE;
    }

    /** Posisi address bar efektif; nilai tak dikenal = bawah (standar). */
    public static String parseAddressBarPosition(String prefValue) {
        if (prefValue != null
                && POSITION_TOP.equals(prefValue.trim().toLowerCase(Locale.ROOT))) {
            return POSITION_TOP;
        }
        return POSITION_BOTTOM;
    }

    /** Minimal address bar: default ON, hanya "false" eksplisit mematikan. */
    public static boolean parseMinimalAddressBar(String prefValue) {
        return prefValue == null
                || !"false".equals(prefValue.trim().toLowerCase(Locale.ROOT));
    }

    public static boolean isKnownButton(String id) {
        return Arrays.asList(CATALOG).contains(id);
    }

    /**
     * Parse pref bottom bar: ID dikenal saja, dedupe, urutan
     * dipertahankan, maks 7, tabs+menu selalu ada (menggeser slot bebas
     * terakhir bila penuh).
     */
    public static List<String> parseBottomBar(String prefValue) {
        LinkedHashSet<String> out = new LinkedHashSet<>();
        if (prefValue != null) {
            for (String raw : prefValue.split(",")) {
                String id = raw.trim().toLowerCase(Locale.ROOT);
                if ("tab".equals(id)) id = "tabs";
                if (isKnownButton(id)) out.add(id);
            }
        }
        if (out.isEmpty()) {
            for (String id : DEFAULT_ORDER.split(",")) out.add(id);
        }
        for (String mandatory : MANDATORY) {
            if (!out.contains(mandatory)) {
                while (out.size() >= MAX_BUTTONS) {
                    String lastFree = null;
                    for (String id : out) {
                        if (!Arrays.asList(MANDATORY).contains(id)) lastFree = id;
                    }
                    if (lastFree == null) break;
                    out.remove(lastFree);
                }
                out.add(mandatory);
            }
        }
        List<String> result = new ArrayList<>(out);
        return result.size() > MAX_BUTTONS ? result.subList(0, MAX_BUTTONS) : result;
    }

    /** Serialisasi kembali ke pref (urutan = urutan tampil). */
    public static String serializeBottomBar(List<String> ids) {
        return String.join(",", parseBottomBar(String.join(",", ids)));
    }

    /**
     * Item menu yang benar-benar disembunyikan: hanya yang ada di
     * {@link #HIDEABLE_MENU_ITEMS}; settings/extensions/devtools dan ID
     * tak dikenal selalu dibuang dari daftar sembunyi.
     */
    public static List<String> parseHiddenMenuItems(String prefValue) {
        LinkedHashSet<String> out = new LinkedHashSet<>();
        if (prefValue != null) {
            for (String raw : prefValue.split(",")) {
                String id = raw.trim().toLowerCase(Locale.ROOT);
                if (Arrays.asList(HIDEABLE_MENU_ITEMS).contains(id)
                        && !Arrays.asList(NEVER_HIDE_MENU_ITEMS).contains(id)) {
                    out.add(id);
                }
            }
        }
        return new ArrayList<>(out);
    }

    /** Mode tab drawer efektif; default grid (stock), list bila dipilih. */
    public static String parseTabDrawerMode(String prefValue) {
        if (prefValue != null
                && "list".equals(prefValue.trim().toLowerCase(Locale.ROOT))) {
            return "list";
        }
        return "grid";
    }
}
