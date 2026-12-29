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
 * Kontrak kustomisasi toolbar/menu ala Samsung untuk Kiwi 159 samsung-full.
 *
 * Clean-room: katalog ID dan aturan di sini ditulis untuk Kiwi dari perilaku
 * publik Samsung Internet (toolbar bawah maks 7 fitur, tombol menu tidak bisa
 * dihapus, drag/drop urutan). Tidak ada kode/asset Samsung yang disalin.
 *
 * Pref primer yang sama dengan patch toolbar gel2/Bare:
 * {@code toolbar_customize_buttons} (daftar ID dipisah koma, terurut) —
 * skin Samsung TIDAK membuat pref primer kedua (skin != layout, standar
 * Bare). Customize dua tingkat ala spec bedah Samsung 31.1.1.8
 * (SPEC-UNTUK-KIWI.md A): primer = pref bersama itu, sekunder = pref
 * {@link #PREF_SECONDARY}, sisanya menu grid overflow ikon+label.
 * Nama resource Samsung terbukti di REPORT.md; nilai dimen/batas slot
 * persis TIDAK terdekode — semua angka di sini target Kiwi, bukan
 * angka Samsung. ToolbarPhone belum me-render kontrak ini; jangan
 * klaim tampil sebelum wiring tahap B + screenshot HP.
 *
 * Logika murni tanpa Android supaya bisa diuji tanpa device.
 */
public final class SamsungFullCustomize {
    public static final int MAX_BUTTONS = 7;
    public static final String PREF_KEY = "toolbar_customize_buttons";
    /** Default ala Samsung: back, forward, home, bookmarks, tabs, menu. */
    public static final String DEFAULT_ORDER = "back,forward,home,bookmarks,tabs,menu";
    /** Tombol yang tidak boleh hilang: menu (Samsung) + tabs (anti-terkunci Kiwi). */
    public static final String[] MANDATORY = {"tabs", "menu"};

    /** Katalog fitur yang boleh masuk toolbar (maks {@link #MAX_BUTTONS} dipilih). */
    public static final String[] CATALOG = {
        "back", "forward", "home", "bookmarks", "tabs", "menu", "hand",
        "share", "download", "history", "reader", "find", "desktop", "dark",
        "secret", "shield", "new_tab", "translate", "settings", "optional"
    };

    /** Urutan default menu grid (panel dari tombol menu), 4 kolom. */
    public static final String[] MENU_GRID_DEFAULT = {
        "bookmarks", "history", "download", "share",
        "reader", "find", "desktop", "dark",
        "secret", "shield", "translate", "settings"
    };
    public static final int MENU_GRID_COLUMNS = 4;
    /** Kolom menu grid overflow landscape (target Kiwi, bukan dimen Samsung). */
    public static final int MENU_GRID_COLUMNS_LAND = 6;

    /** Tingkat sekunder customize; primer tetap PREF_KEY bersama Bare. */
    public static final String PREF_SECONDARY = "kiwi_sf_secondary_buttons";
    public static final int MAX_SECONDARY = 8;
    public static final String DEFAULT_SECONDARY = "share,download,history,reader";

    /** Swipe toolbar paging: pref + default ON sudah patch toolbar gel2. */
    public static final String PREF_SWIPE = "enable_toolbar_swipe_tab";
    public static final int SWIPE_EDGE_GUARD_DP = 24;

    /** Secret: biometrik opt-in (stock incognito_lock), screenshot default tolak. */
    public static final String PREF_SECRET_BIOMETRIC = "kiwi_sf_secret_biometric";
    public static final String PREF_SECRET_ALLOW_SCREENSHOTS =
            "kiwi_sf_secret_allow_screenshots";

    /** True black Kiwi lewat pref adblock-amoled yang sudah ada, bukan token Samsung. */
    public static final String PREF_ACTIVE_NIGHTMODE = "active_nightmode";

    private SamsungFullCustomize() {}

    public static boolean isKnown(String id) {
        return Arrays.asList(CATALOG).contains(id);
    }

    /**
     * Parse pref menjadi daftar tombol toolbar yang valid: ID dikenal saja,
     * dedupe, urutan dipertahankan, maks 7, dan tabs+menu selalu ada
     * (ditambahkan di akhir bila belum dipilih, menggeser slot bebas terakhir
     * bila daftar sudah penuh — menu/tabs tidak boleh terkunci keluar).
     */
    public static List<String> parse(String prefValue) {
        LinkedHashSet<String> out = new LinkedHashSet<>();
        if (prefValue != null) {
            for (String raw : prefValue.split(",")) {
                String id = raw.trim().toLowerCase(Locale.ROOT);
                // Alias kontrak gel2 lama.
                if ("tab".equals(id)) id = "tabs";
                if (isKnown(id)) out.add(id);
            }
        }
        if (out.isEmpty()) {
            for (String id : DEFAULT_ORDER.split(",")) out.add(id);
        }
        for (String mandatory : MANDATORY) {
            if (!out.contains(mandatory)) {
                while (out.size() >= MAX_BUTTONS) {
                    // Buang slot bebas terakhir (bukan mandatory lain).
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

    /** Serialisasi kembali ke pref (urutan = urutan tampil kiri-ke-kanan). */
    public static String serialize(List<String> ids) {
        return String.join(",", parse(String.join(",", ids)));
    }

    /** Mode tampilan Tab Manager ala Samsung: grid (default Kiwi), list, stack. */
    public static String parseTabViewMode(String prefValue) {
        if (prefValue == null) return "grid";
        String mode = prefValue.trim().toLowerCase(Locale.ROOT);
        return ("list".equals(mode) || "stack".equals(mode)) ? mode : "grid";
    }

    /**
     * Arah swipe URL bar/bottom toolbar -> tab tujuan.
     * Swipe kiri (dx negatif) = tab berikutnya, kanan = sebelumnya,
     * sesuai perilaku publik Samsung. Di bawah ambang = 0 (bukan swipe tab).
     */
    public static int swipeTabDelta(float dxPx, float thresholdPx) {
        if (Math.abs(dxPx) < thresholdPx) return 0;
        return dxPx < 0 ? 1 : -1;
    }

    public static int menuGridColumns(boolean landscape) {
        return landscape ? MENU_GRID_COLUMNS_LAND : MENU_GRID_COLUMNS;
    }

    /**
     * Parse tingkat sekunder: ID katalog saja, dedupe, tidak boleh dobel
     * dengan primer, mandatory tidak boleh turun ke sekunder, maks 8.
     * Pref kosong = DEFAULT_SECONDARY (disaring terhadap primer).
     */
    public static List<String> parseSecondary(String prefValue,
            List<String> primary) {
        // null = belum pernah diset (default); "" eksplisit = kosong.
        String source = prefValue == null ? DEFAULT_SECONDARY : prefValue;
        LinkedHashSet<String> out = new LinkedHashSet<>();
        for (String raw : source.split(",")) {
            String id = raw.trim().toLowerCase(Locale.ROOT);
            if ("tab".equals(id)) id = "tabs";
            if (isKnown(id) && !primary.contains(id)
                    && !Arrays.asList(MANDATORY).contains(id)
                    && out.size() < MAX_SECONDARY) {
                out.add(id);
            }
        }
        return new ArrayList<>(out);
    }

    public static String serializeSecondary(List<String> ids,
            List<String> primary) {
        return String.join(",", parseSecondary(String.join(",", ids), primary));
    }

    /** Overflow menu grid: sisa katalog, urutan MENU_GRID_DEFAULT dulu. */
    public static List<String> overflow(List<String> primary,
            List<String> secondary) {
        List<String> out = new ArrayList<>();
        for (String id : MENU_GRID_DEFAULT) {
            if (!primary.contains(id) && !secondary.contains(id)) out.add(id);
        }
        for (String id : CATALOG) {
            if (!primary.contains(id) && !secondary.contains(id)
                    && !out.contains(id)) out.add(id);
        }
        return out;
    }

    /**
     * Operasi drag/drop murni antar tingkat. {@code toTier} = "primary",
     * "secondary", atau "overflow" (lepas dari kedua tingkat). Mengembalikan
     * {primerCsv, sekunderCsv} baru, atau null bila ditolak: ID tak dikenal,
     * mandatory keluar primer, atau tingkat tujuan penuh — penolakan, bukan
     * evict diam-diam (saran lumo-max diterima). Indeks di-clamp.
     */
    public static String[] moveButton(String primaryCsv, String secondaryCsv,
            String id, String toTier, int toIndex) {
        if (id == null || !isKnown(id)) return null;
        List<String> primary = parse(primaryCsv);
        List<String> secondary = parseSecondary(secondaryCsv, primary);
        boolean mandatory = Arrays.asList(MANDATORY).contains(id);
        if (mandatory && !"primary".equals(toTier)) return null;
        if ("primary".equals(toTier) && !primary.contains(id)
                && primary.size() >= MAX_BUTTONS) return null;
        if ("secondary".equals(toTier) && !secondary.contains(id)
                && secondary.size() >= MAX_SECONDARY) return null;
        if (!"primary".equals(toTier) && !"secondary".equals(toTier)
                && !"overflow".equals(toTier)) return null;
        primary.remove(id);
        secondary.remove(id);
        if ("primary".equals(toTier)) {
            primary.add(Math.max(0, Math.min(toIndex, primary.size())), id);
        } else if ("secondary".equals(toTier)) {
            secondary.add(Math.max(0, Math.min(toIndex, secondary.size())), id);
        }
        return new String[] {serialize(primary),
                String.join(",", parseSecondary(
                        String.join(",", secondary), primary))};
    }

    /** Toggle swipe: default ON (patch gel2), hanya "false" eksplisit mati. */
    public static boolean parseSwipeEnabled(String prefValue) {
        return prefValue == null
                || !"false".equals(prefValue.trim().toLowerCase(Locale.ROOT));
    }

    /**
     * Swipe paging dengan guard tepi gestur sistem/predictive back:
     * mulai di zona guard kiri/kanan = 0 (bukan swipe tab). Toggle mati = 0.
     */
    public static int swipePagingDelta(boolean enabled, float startXPx,
            float widthPx, float edgeGuardPx, float dxPx, float thresholdPx) {
        if (!enabled || widthPx <= 0) return 0;
        if (startXPx < edgeGuardPx || startXPx > widthPx - edgeGuardPx) return 0;
        return swipeTabDelta(dxPx, thresholdPx);
    }

    /** Biometrik Secret opt-in: default mati, hanya "true" eksplisit nyala. */
    public static boolean parseSecretBiometric(String prefValue) {
        return prefValue != null
                && "true".equals(prefValue.trim().toLowerCase(Locale.ROOT));
    }

    /** Screenshot Secret default DITOLAK; hanya "true" eksplisit mengizinkan. */
    public static boolean parseSecretAllowScreenshots(String prefValue) {
        return prefValue != null
                && "true".equals(prefValue.trim().toLowerCase(Locale.ROOT));
    }

    /** FLAG_SECURE jendela Secret = kebalikan izin screenshot (wiring tahap B). */
    public static boolean secretFlagSecure(boolean allowScreenshots) {
        return !allowScreenshots;
    }

    /**
     * Resolve dark: tema "system"/"light"/"dark" (manual menang atas sistem)
     * + true black Kiwi hanya bila hasil dark DAN active_nightmode amoled.
     * Mengembalikan "light"/"dark"/"amoled". Token AMOLED Samsung tidak ada
     * di arsc 31.1.1.8 — amoled di sini keputusan Kiwi (patch adblock-amoled).
     */
    public static String resolveDarkMode(String themePref,
            String activeNightmode, boolean systemDark) {
        String theme = themePref == null ? "system"
                : themePref.trim().toLowerCase(Locale.ROOT);
        boolean dark = "dark".equals(theme)
                || (!"light".equals(theme) && systemDark);
        if (!dark) return "light";
        String night = activeNightmode == null ? ""
                : activeNightmode.trim().toLowerCase(Locale.ROOT);
        return ("amoled".equals(night) || "amoled_grayscale".equals(night))
                ? "amoled" : "dark";
    }
}
