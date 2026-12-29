// Copyright 2026 The Chromium Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package org.chromium.components.external_intents;

import org.chromium.base.ContextUtils;
import org.chromium.build.annotations.NullMarked;
import org.chromium.build.annotations.Nullable;

/**
 * KIWI159-QUETTA tahap A: kontrak "stop app redirection" ala Quetta.
 *
 * <p>Logika murni + satu pembaca pref, supaya bisa diuji cermin di Python
 * (test_quetta159.py) tanpa build. Wiring: ExternalNavigationHandler
 * .shouldOverrideUrlLoading memanggil {@link #shouldStayInBrowser} sebelum
 * logika stock; hasil true = navigasi tetap di tab (app-link http/https
 * tidak dilempar ke aplikasi lain, intent:// dengan browser_fallback_url
 * diarahkan ke fallback-nya).
 *
 * <p>Keamanan perilaku (sengaja sempit, tahap A):
 * <ul>
 *   <li>Pref {@code kiwi_stop_app_redirect} default {@code false} (opt-in).
 *       Toggle Settings + allowlist per situs = tahap B; sampai UI itu ada,
 *       patch ini tidak mengubah perilaku pengguna sama sekali.</li>
 *   <li>Hanya navigasi renderer-initiated di main frame yang bisa diblokir.
 *       Klik yang jelas dari UI browser / intent masuk tidak disentuh.</li>
 *   <li>Hanya http/https (app-link) dan intent:// yang punya fallback
 *       http/https. Skema lain (tel:, mailto:, sms:, geo:, market:,
 *       skema auth/kredensial, intent tanpa fallback) selalu lolos ke
 *       logika stock — memblokirnya hanya menghasilkan halaman error,
 *       dan alur login/pembayaran memang butuh intent itu.</li>
 *   <li>Mode ketat (pref {@code kiwi_stop_app_redirect_strict}, default
 *       false): tanpa mode ketat, klik pengguna (user gesture, bukan
 *       redirect) tetap boleh membuka aplikasi — yang dihentikan hanya
 *       redirect otomatis tanpa gestur. Mode ketat menghentikan juga
 *       klik app-link. Pengguna memilih; default tidak memutus kebiasaan
 *       "tap link YouTube -> aplikasi YouTube".</li>
 * </ul>
 */
@NullMarked
public final class QuettaStopAppRedirect {
    /** Pref opt-in utama. Toggle UI tahap B menulis pref yang sama. */
    public static final String PREF_STOP_APP_REDIRECT = "kiwi_stop_app_redirect";

    /** Pref mode ketat: blokir juga app-link hasil klik pengguna. */
    public static final String PREF_STOP_APP_REDIRECT_STRICT =
            "kiwi_stop_app_redirect_strict";

    private QuettaStopAppRedirect() {}

    public static boolean isEnabled() {
        return ContextUtils.getAppSharedPreferences()
                .getBoolean(PREF_STOP_APP_REDIRECT, false);
    }

    public static boolean isStrict() {
        return ContextUtils.getAppSharedPreferences()
                .getBoolean(PREF_STOP_APP_REDIRECT_STRICT, false);
    }

    /**
     * Keputusan murni (tanpa Android/pref) — cermin persis di
     * test_quetta159.py {@code should_stay_in_browser}.
     *
     * @param scheme skema URL tujuan, huruf kecil (http/https/intent/lain)
     * @param hasHttpFallback intent:// membawa browser_fallback_url http/https
     * @param isRendererInitiated navigasi berasal dari halaman web
     * @param isMainFrame navigasi main frame (bukan subframe/iframe)
     * @param hasUserGesture ada gestur pengguna (klik/tap)
     * @param enabled pref utama
     * @param strict pref mode ketat
     * @return true bila navigasi harus tetap di browser
     */
    public static boolean shouldStayInBrowser(
            @Nullable String scheme,
            boolean hasHttpFallback,
            boolean isRendererInitiated,
            boolean isMainFrame,
            boolean hasUserGesture,
            boolean enabled,
            boolean strict) {
        if (!enabled) return false;
        if (!isRendererInitiated || !isMainFrame) return false;
        boolean isHttp = "http".equals(scheme) || "https".equals(scheme);
        boolean isIntentWithFallback = "intent".equals(scheme) && hasHttpFallback;
        if (!isHttp && !isIntentWithFallback) return false;
        if (strict) return true;
        // Mode normal: hanya navigasi otomatis tanpa gestur yang
        // dihentikan (redirect server, meta refresh, JS location).
        // isRedirect tidak disyaratkan: redirect JS tidak men-set-nya.
        return !hasUserGesture;
    }
}
