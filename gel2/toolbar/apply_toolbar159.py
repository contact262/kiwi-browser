#!/usr/bin/env python3
"""Kiwi 159 gel2 lane toolbar: address bar bawah default ON + swipe tab +
hand button wired + kontrak customize maks-7.

Audit 159 (overlay kiwi-159 dbc9ecf, Chromium 159.0.8154.112) vs Next 160:
  * 160 overlay: pref enable_bottom_toolbar dibaca 13 titik/8 file, cabang
    R.layout.main_bottombar ada di ChromeActivity — tapi patch gel2 tidak
    pernah masuk APK (CI tanpa rsync overlay; lihat
    kiwi-gel2/toolbar/fix-diagnosis/DIAGNOSIS.md), jadi screenshot tetap atas.
  * 159 overlay: pref hanya dibaca 2 titik (AppMenu animasi, ToolbarPhone
    hand), TIDAK ada cabang layout bawah (MainLayoutSwitcher hanya
    side-panel/vertical-tabs vs R.layout.main), main.xml/main_bottombar.xml
    tidak ada di overlay (stock), mHandButton dipakai 6x tapi tidak pernah
    dideklarasikan/dibuat (fragmen nyasar di onFinishInflate + capture,
    import ContextUtils/LinearLayout juga hilang), AppMenuBridge stub
    no-op (aman: pemanggil meng-guard extensions.isEmpty()).
  * Stock 159 sudah punya AndroidBottomBar (BottomBarConfigUtils dirujuk
    overlay; param Java default_user_enabled/show_settings_toggle di
    ChromeFeatureList, sama seperti 160). Itu bottom NAV bar; address bar
    tetap atas. Jangan gabung dengan mode kiwi (double bottom UI).

Mode kiwi (default): MainLayoutSwitcher memilih R.layout.main_bottombar
bila pref enable_bottom_toolbar (default TRUE — terbukti dari kode ini,
bukan flag server) dan tidak ada side-panel/vertical-tabs; layout
digenerate dari main.xml stock di tree penuh; pembaca pref dibalik ke
true; toggle Accessibility; swipe-tab guard tepi 24dp (anchor 159
isKeyboardObscuring); mHandButton dideklarasikan+dibuat+klik
openOverscroll; ToolbarCustomize maks-7 diterapkan; AppMenuBridge diberi
log sekali + null-safety (bridge native asli di luar lane toolbar).
Mode stock: flip param Java bottom bar saja (nav bawah, address atas).

Pakai di CI pada chromium/src hasil rsync overlay 159, sebelum gn gen:
  python3 apply_toolbar159.py --root chromium/src --mode kiwi
Di overlay sparse saja (tanpa main.xml/ChromeFeatureList stock) tambah
--overlay-only: langkah tree-penuh dilewati dengan WARN keras, sisanya
tetap diterapkan. Tanpa flag itu file stock hilang = FAIL (anti ulangi
bug gel2: missing: yang diam-diam dilewati).
Idempotent; anchor drift = exit 1.
"""
import argparse
import pathlib
import re
import shutil
import sys

SWITCHER = "chrome/android/java/src/org/chromium/chrome/browser/app/MainLayoutSwitcher.java"
APP_MENU = "chrome/browser/ui/android/appmenu/internal/java/src/org/chromium/chrome/browser/ui/appmenu/AppMenu.java"
TOOLBAR_PHONE = "chrome/browser/ui/android/toolbar/java/src/org/chromium/chrome/browser/toolbar/top/ToolbarPhone.java"
CONTROL = "chrome/browser/ui/android/toolbar/java/src/org/chromium/chrome/browser/toolbar/top/ToolbarControlContainer.java"
TOOLBAR_BUILD = "chrome/browser/ui/android/toolbar/BUILD.gn"
CUSTOMIZE_REL = "chrome/browser/ui/android/toolbar/java/src/org/chromium/chrome/browser/toolbar/top/ToolbarCustomize.java"
SETTINGS_XML = "chrome/android/java/res/xml/accessibility_preferences.xml"
SETTINGS_JAVA = "chrome/android/java/src/org/chromium/chrome/browser/accessibility/settings/AccessibilitySettings.java"
STRINGS_XML = "chrome/android/java/res/values/strings.xml"
BRIDGE = "chrome/android/java/src/org/chromium/chrome/browser/AppMenuBridge.java"
FEATURE_JAVA = "chrome/browser/flags/android/java/src/org/chromium/chrome/browser/flags/ChromeFeatureList.java"
FEATURE_CC = "chrome/browser/flags/android/chrome_feature_list.cc"
MAIN_XML = "chrome/android/java/res/layout/main.xml"
MAIN_BOTTOM_XML = "chrome/android/java/res/layout/main_bottombar.xml"

results, failures = [], []


def note(s):
    results.append(s)
    print(s)


def fail(s):
    failures.append(s)
    print("FAIL: " + s)


def read(root, rel, required=True):
    p = root / rel
    if not p.is_file():
        if required:
            fail(f"file hilang: {rel}")
        return None, None
    return p, p.read_text(encoding="utf-8")


def write(p, text, check):
    if not check:
        p.write_text(text, encoding="utf-8")


def sub_once(text, old, new, name):
    if new in text:
        note(f"already:{name}")
        return text, False
    if text.count(old) != 1:
        fail(f"{name}: anchor count={text.count(old)} (wajib 1)")
        return text, False
    note(f"applied:{name}")
    return text.replace(old, new, 1), True


# ---------------------------------------------------------------- mode kiwi
def patch_switcher(root, check):
    p, t = read(root, SWITCHER)
    if t is None:
        return
    orig = t
    t, _ = sub_once(
        t, "import android.content.Context;",
        "import android.content.Context;\n\nimport org.chromium.base.ContextUtils;",
        "switcher-import")
    t, _ = sub_once(
        t,
        """        return AndroidSidePanelEnabledFn.isEnabled()
                        || VerticalTabUtils.isVerticalTabsEligible(context)
                ? R.layout.main_forked_with_secondary_ui_container
                : R.layout.main;""",
        """        if (AndroidSidePanelEnabledFn.isEnabled()
                || VerticalTabUtils.isVerticalTabsEligible(context)) {
            return R.layout.main_forked_with_secondary_ui_container;
        }
        // Kiwi 159 gel2: address bar bawah DEFAULT ON. Pref belum tertulis
        // (install baru) -> true; toggle Accessibility menulis false
        // eksplisit dan dihormati di sini + WarmupManager (jalur sama,
        // WarmupManager memakai getMainLayoutRes ini).
        return ContextUtils.getAppSharedPreferences()
                        .getBoolean("enable_bottom_toolbar", true)
                ? R.layout.main_bottombar
                : R.layout.main;""",
        "switcher-bottom-default-true")
    if t != orig:
        write(p, t, check)


def patch_readers(root, check):
    for rel, name in ((APP_MENU, "appmenu-anim"), (TOOLBAR_PHONE, "hand-visibility")):
        p, t = read(root, rel)
        if t is None:
            continue
        old = 'getBoolean("enable_bottom_toolbar", false)'
        new = 'getBoolean("enable_bottom_toolbar", true)'
        if t.count(new) == 1 and old not in t:
            note(f"already:reader-{name}")
        elif t.count(old) == 1:
            write(p, t.replace(old, new, 1), check)
            note(f"applied:reader-{name}")
        elif old not in t and new not in t:
            # Overlay 159 baru (788ff9e): reader ToolbarPhone dibersihkan;
            # setupHandButtonAndCustomize membaca pref default true sendiri.
            note(f"WARN:reader-{name} tidak ada di tree ini, dilewati")
        else:
            fail(f"reader-{name}: false={t.count(old)} true={t.count(new)} wajib 1/0")


def patch_layout(root, check, overlay_only):
    p, main = read(root, MAIN_XML, required=False)
    if main is None:
        # 159: main.xml stock pindah modul; cari di seluruh chrome/
        for cand in sorted((root / "chrome").rglob("layout/main.xml")):
            txt = cand.read_text(encoding="utf-8", errors="replace")
            if "control_container_stub" in txt:
                p, main = cand, txt
                note(f"layout:main.xml ditemukan di {cand.relative_to(root)}")
                break
    if main is None and not overlay_only:
        fail(f"file hilang: {MAIN_XML} (dan tidak ada layout/main.xml "
             "ber-control_container_stub di chrome/)")
    if main is None:
        if overlay_only:
            note("WARN:layout main.xml stock tidak ada (overlay-only); "
                 "main_bottombar.xml WAJIB digenerate di tree penuh sebelum build")
        return
    if "control_container_stub" not in main:
        fail("layout: control_container_stub tidak ada di main.xml stock")
        return
    bottom = main
    for vid in ("control_container_stub", "action_bar_black_background",
                "omnibox_results_container_stub"):
        pat = re.compile(r"(<[\w.]+\b[^>]*?android:id=\"@\+id/" + vid +
                         r"\"[^>]*?)(/?>)", re.DOTALL)
        m = pat.search(bottom)
        if vid == "control_container_stub" and not m:
            fail("layout: elemen control_container_stub tidak terparse")
            return
        if m and "layout_gravity" not in m.group(1):
            bottom = (bottom[:m.start()] + m.group(1) +
                      '\n            android:layout_gravity="bottom"' +
                      m.group(2) + bottom[m.end():])
            note(f"applied:layout-gravity-{vid}")
    if "omnibox_results_container_stub" not in bottom:
        note("WARN:layout tanpa omnibox_results_container_stub; "
             "saran omnibox wajib dicek di HP")
    write(root / MAIN_BOTTOM_XML, bottom, check)
    note("applied:main_bottombar.xml-generated")
    # Run 52451951517: prepare_resources gagal file tidak terdaftar di
    # sources chrome_app_java_resources. Daftarkan di gni (anchor sama
    # samsung/bare, idempotent).
    gp, gt = read(root, "chrome/android/chrome_java_resources.gni", required=False)
    if gt is None and not overlay_only:
        fail("file hilang: chrome/android/chrome_java_resources.gni")
    if gt is not None:
        entry = '"java/res/layout/main_bottombar.xml",'
        if entry in gt:
            note("already:main_bottombar-gni")
        else:
            ganchor = '"java/res/values/colors.xml",'
            gt2, changed = sub_once(gt, ganchor,
                entry + "  # KIWI159-TOOLBAR\n  " + ganchor,
                "main_bottombar-gni")
            if changed:
                write(gp, gt2, check)


def patch_hand_and_customize(root, check):
    p, t = read(root, TOOLBAR_PHONE)
    if t is None:
        return
    orig = t
    # Import yang hilang untuk fragmen Kiwi yang sudah ada.
    t, _ = sub_once(t, "import org.chromium.base.MathUtils;",
                    "import org.chromium.base.ContextUtils;\n"
                    "import org.chromium.base.MathUtils;", "hand-import-contextutils")
    t, _ = sub_once(t, "import android.widget.ImageView;",
                    "import android.widget.ImageView;\n"
                    "import android.widget.LinearLayout;", "hand-import-linearlayout")
    # Deklarasi field (sebelumnya dipakai tanpa deklarasi = tidak compile).
    if "ImageView mHandButton;" in t:
        note("already:hand-field (sudah dideklarasikan overlay 159 baru)")
    else:
        t, _ = sub_once(t, "    private View mToolbarBackButton;",
                        "    private View mToolbarBackButton;\n"
                        "    // Kiwi 159 gel2: hand/overscroll button.\n"
                        "    private @Nullable ImageView mHandButton;",
                        "hand-field")
    # Buang fragmen nyasar di akhir onFinishInflate (referensi v tak dikenal),
    # ganti dengan wiring asli di dalam try block sebelum kurung tutupnya.
    stray = """        }

        if (mHandButton != null && mHandButton == v) {
            openOverscroll();
        }
    }"""
    wired = """            setupHandButtonAndCustomize();
        }
    }

    // Kiwi 159 gel2: buat hand button + terapkan urutan customize maks-7.
    private void setupHandButtonAndCustomize() {
        boolean bottom = ContextUtils.getAppSharedPreferences()
                .getBoolean("enable_bottom_toolbar", true);
        boolean handOn = ContextUtils.getAppSharedPreferences()
                .getBoolean("enable_overscroll_button", true);
        mHandButton = new ImageView(getContext());
        mHandButton.setImageResource(R.drawable.btn_toolbar_hand);
        mHandButton.setContentDescription(getResources().getString(
                R.string.accessibility_preferences_enable_overscroll_button_title));
        int w = getResources().getDimensionPixelSize(R.dimen.toolbar_button_width);
        mHandButton.setLayoutParams(new LinearLayout.LayoutParams(
                w, LinearLayout.LayoutParams.MATCH_PARENT));
        mHandButton.setOnClickListener(v -> openOverscroll());
        mHandButton.setVisibility(bottom && handOn ? VISIBLE : GONE);
        if (mToolbarButtonsContainer != null) {
            mToolbarButtonsContainer.addView(mHandButton, 0);
            applyToolbarCustomizeOrder();
        }
    }

    private void applyToolbarCustomizeOrder() {
        java.util.List<String> order = ToolbarCustomize.parse(
                ContextUtils.getAppSharedPreferences().getString(
                        ToolbarCustomize.PREF_KEY, ToolbarCustomize.DEFAULT_ORDER));
        java.util.Map<String, View> byId = new java.util.HashMap<>();
        byId.put("hand", mHandButton);
        byId.put("tab", findViewById(R.id.tab_switcher_button));
        byId.put("menu", findViewById(R.id.menu_button_wrapper));
        byId.put("optional", findViewById(R.id.optional_button_stub));
        for (java.util.Map.Entry<String, View> e : byId.entrySet()) {
            View v = e.getValue();
            if (v != null && v.getParent() == mToolbarButtonsContainer
                    && !order.contains(e.getKey())) {
                v.setVisibility(GONE);
            }
        }
        int index = 0;
        for (String id : order) {
            View v = byId.get(id);
            if (v == null || v.getParent() != mToolbarButtonsContainer) continue;
            mToolbarButtonsContainer.removeView(v);
            mToolbarButtonsContainer.addView(v, index++);
        }
    }"""
    wiring_anchor = """            if (ChromeFeatureList.sToolbarPhoneAnimationRefactor.isEnabled()) {
                mActiveLocationBarBackgroundView.setVisibility(View.VISIBLE);
            }
        }

    }"""
    if "setupHandButtonAndCustomize" in t:
        note("already:hand-wiring")
    elif t.count(stray) == 1:
        t = t.replace(stray, wired, 1)
        note("applied:hand-wiring")
    elif t.count(wiring_anchor) == 1:
        # Overlay 159 baru: stray sudah dibersihkan, sisip setup di akhir try
        t = t.replace(wiring_anchor,
                      wiring_anchor.replace(
                          "        }\n\n    }",
                          "            setupHandButtonAndCustomize();\n"
                          "        }\n    }", 1) + "\n" +
                      wired.split("    // Kiwi 159 gel2: buat hand button", 1)[1].join(
                          ["    // Kiwi 159 gel2: buat hand button", ""]), 1)
        note("applied:hand-wiring-159baru")
    else:
        fail(f"hand-wiring: fragmen nyasar count={t.count(stray)}; "
             "periksa onFinishInflate manual (mungkin sudah diperbaiki upstream)")
    # Fragmen tak-terjangkau sesudah if/else capture: hapus (visibilitas
    # sudah diatur setup + updateUrlExpansionAnimation).
    dead = """        }
        if (mHandButton != null) {
          if (!ContextUtils.getAppSharedPreferences().getBoolean("enable_bottom_toolbar", true) || !ContextUtils.getAppSharedPreferences().getBoolean("enable_overscroll_button", true))
            mHandButton.setVisibility(GONE);
        }
    }"""
    if dead in t:
        t = t.replace(dead, "        }\n    }", 1)
        note("applied:hand-dead-fragment-removed")
    if t != orig:
        write(p, t, check)
    # ToolbarCustomize.java + BUILD.gn
    src = pathlib.Path(__file__).with_name("ToolbarCustomize.java")
    dst = root / CUSTOMIZE_REL
    if dst.is_file() and dst.read_text(encoding="utf-8") == src.read_text(encoding="utf-8"):
        note("already:ToolbarCustomize.java")
    elif not check:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        note("applied:ToolbarCustomize.java")
    else:
        note("would-apply:ToolbarCustomize.java")
    p, t = read(root, TOOLBAR_BUILD)
    if t is not None:
        anchor = '"java/src/org/chromium/chrome/browser/toolbar/top/ToolbarPhone.java",'
        t2, changed = sub_once(
            t, anchor,
            anchor + '\n    "java/src/org/chromium/chrome/browser/toolbar/top/ToolbarCustomize.java",',
            "customize-build-gn")
        if changed:
            write(p, t2, check)


def patch_swipe(root, check):
    p, t = read(root, CONTROL)
    if t is None:
        return
    orig = t
    t, _ = sub_once(t, "import org.chromium.base.Callback;",
                    "import org.chromium.base.Callback;\n"
                    "import org.chromium.base.ContextUtils;", "swipe-import")
    old = """            if (KeyboardVisibilityDelegate.getInstance()
                    .isKeyboardObscuring(ToolbarControlContainer.this)) {
                return false;
            }
            return true;"""
    new = """            if (KeyboardVisibilityDelegate.getInstance()
                    .isKeyboardObscuring(ToolbarControlContainer.this)) {
                return false;
            }
            // Kiwi 159 gel2: swipe toolbar ganti tab default ON, bisa
            // dimatikan, dan tidak mulai dari tepi 24dp (gestur sistem /
            // predictive back). Mekanisme swipe-nya sendiri stock
            // (ChromeActivity -> layoutManager.getToolbarSwipeHandler()).
            if (!ContextUtils.getAppSharedPreferences()
                            .getBoolean("enable_toolbar_swipe_tab", true)) {
                return false;
            }
            float edgePx = 24f * getResources().getDisplayMetrics().density;
            if (e1 != null && (e1.getX() < edgePx
                    || e1.getX() > getWidth() - edgePx)) {
                return false;
            }
            return true;"""
    t, _ = sub_once(t, old, new, "swipe-guard-159")
    if t != orig:
        write(p, t, check)


def patch_settings(root, check):
    p, t = read(root, SETTINGS_XML, required=False)
    if t is None:
        for cand in sorted((root / "chrome").rglob(
                "accessibility_preferences.xml")):
            p, t = cand, cand.read_text(encoding="utf-8")
            note(f"settings-xml:ditemukan di {cand.relative_to(root)}")
            break
    if t is None:
        # 159: accessibility_preferences.xml tidak ada di chrome/ sama
        # sekali (run 52443243973). Toggle UI dilewati, default-on tetap
        # jalan, settings-java null-guarded. Catat, jangan gagalkan build.
        note("WARN:settings-xml tidak ketemu di chrome/, toggle UI dilewati")
    if t is not None:
        entries = [
            ("enable_bottom_toolbar",
             "@string/accessibility_preferences_enable_bottom_toolbar_title",
             "@string/accessibility_preferences_enable_bottom_toolbar_summary"),
            ("enable_overscroll_button",
             "@string/accessibility_preferences_enable_overscroll_button_title",
             "@string/accessibility_preferences_enable_overscroll_button_summary"),
            ("enable_toolbar_swipe_tab",
             "@string/accessibility_preferences_enable_toolbar_swipe_tab_title",
             "@string/accessibility_preferences_enable_toolbar_swipe_tab_summary"),
        ]
        missing = [e for e in entries if f'android:key="{e[0]}"' not in t]
        if not missing:
            note("already:settings-xml")
        elif "</PreferenceScreen>" in t:
            block = "".join(
                "\n    <org.chromium.components.browser_ui.settings."
                "ChromeBaseCheckBoxPreference\n"
                f'        android:key="{k}"\n'
                '        android:defaultValue="true"\n'
                f'        android:summary="{s}"\n'
                f'        android:title="{ti}" />\n'
                for k, ti, s in missing)
            write(p, t.replace("</PreferenceScreen>",
                               block + "\n</PreferenceScreen>", 1), check)
            note("applied:settings-xml:" + ",".join(k for k, _, _ in missing))
        else:
            fail("settings-xml: </PreferenceScreen> tidak ada")
    p, t = read(root, STRINGS_XML)
    if t is not None:
        if "accessibility_preferences_enable_toolbar_swipe_tab_title" in t:
            note("already:strings-swipe")
        else:
            anchor = ('<string name="accessibility_preferences_enable_overscroll_'
                      'button_summary">Add a hand button to reach the top of the '
                      'screen</string>')
            t2, changed = sub_once(
                t, anchor,
                anchor + '\n\n    <string name="accessibility_preferences_enable_toolbar_'
                'swipe_tab_title">Swipe toolbar to switch tabs</string>'
                '\n    <string name="accessibility_preferences_enable_toolbar_'
                'swipe_tab_summary">Swipe left or right on the toolbar, away from '
                'the screen edges, to switch tabs</string>',
                "strings-swipe")
            if changed:
                write(p, t2, check)
    p, t = read(root, SETTINGS_JAVA)
    if t is not None:
        orig = t
        # 159: tidak ada handler overscroll sama sekali (beda 160).
        anchor = ('        ((ChromeBaseCheckBoxPreference) findPreference('
                  '"show_extensions_first")).setOnPreferenceChangeListener(this);')
        t, _ = sub_once(t, anchor, anchor + """
        // Kiwi 159 gel2: toggle toolbar bawah + hand + swipe tab, default true.
        for (String key : new String[] {
                     "enable_bottom_toolbar", "enable_overscroll_button",
                     "enable_toolbar_swipe_tab"}) {
            ChromeBaseCheckBoxPreference pref =
                    (ChromeBaseCheckBoxPreference) findPreference(key);
            if (pref != null) {
                pref.setChecked(ContextUtils.getAppSharedPreferences()
                                        .getBoolean(key, true));
                pref.setOnPreferenceChangeListener(this);
            }
        }""", "settings-java-setup")
        t, _ = sub_once(
            t,
            '        } else if (OmniboxFeatures.KEY_JUMP_START_OMNIBOX.equals(preference.getKey())) {',
            '        } else if ("enable_bottom_toolbar".equals(preference.getKey())) {\n'
            '            // Posisi toolbar ditentukan saat layout inflation.\n'
            '            AskForRelaunch(getActivity());\n'
            '        } else if (OmniboxFeatures.KEY_JUMP_START_OMNIBOX.equals(preference.getKey())) {',
            "settings-java-relaunch")
        if t != orig:
            write(p, t, check)


def patch_bridge(root, check):
    """AppMenuBridge: jangan palsukan ekstensi. Bridge native asli di luar
    lane toolbar; yang masuk akal: stub tidak diam (log sekali) dan
    null-safety, format kosong tetap aman untuk pemanggil."""
    p, t = read(root, BRIDGE)
    if t is None:
        return
    orig = t
    t, _ = sub_once(t, "import org.chromium.chrome.browser.profiles.Profile;",
                    "import org.chromium.base.Log;\n"
                    "import org.chromium.chrome.browser.profiles.Profile;",
                    "bridge-import-log")
    t, _ = sub_once(t, "public class AppMenuBridge {\n    private AppMenuBridge() {}",
                    "public class AppMenuBridge {\n"
                    "    private static boolean sLoggedStub;\n\n"
                    "    private AppMenuBridge() {}\n\n"
                    "    private static void logStubOnce(String what) {\n"
                    "        if (!sLoggedStub) {\n"
                    "            sLoggedStub = true;\n"
                    "            Log.w(\"Kiwi\", \"AppMenuBridge stub: \" + what\n"
                    "                    + \" belum terhubung ke sistem ekstensi\");\n"
                    "        }\n"
                    "    }",
                    "bridge-log-once")
    t, _ = sub_once(t, """    public static String getRunningExtensions(Profile profile, WebContents webContents) {
        return "";
    }""",
                    """    public static String getRunningExtensions(Profile profile, WebContents webContents) {
        if (profile == null || webContents == null) return "";
        logStubOnce("getRunningExtensions");
        return "";
    }""", "bridge-null-safety")
    if t != orig:
        write(p, t, check)


# ---------------------------------------------------------------- mode stock
def flip_java_param(text, field, param, want):
    cur = "true" if want else "false"
    if re.search(field + r"\b[^;]*?\"" + param + r"\"\s*,\s*" + cur + r"\s*\)",
                 text, re.DOTALL):
        note(f"already:param-{field}={cur}")
        return text
    pat = re.compile(r"(" + field + r"\b[^;]*?\"" + param + r"\"\s*,\s*)"
                     r"(?:true|false)(\s*\))", re.DOTALL)
    new, n = pat.subn(r"\g<1>" + cur + r"\g<2>", text, count=1)
    if n != 1:
        fail(f"param {field} ({param}) tidak ketemu di ChromeFeatureList.java "
             "(jangan cari di C++: itu akar bug gel2)")
        return text
    note(f"applied:param-{field}={cur}")
    return new


def patch_stock_params(root, check, overlay_only, enable):
    p, t = read(root, FEATURE_JAVA, required=not overlay_only)
    if t is None:
        if overlay_only:
            note("WARN:ChromeFeatureList.java stock tidak ada (overlay-only); "
                 "param bottom bar WAJIB diverifikasi di tree penuh")
        return
    orig = t
    t = flip_java_param(t, "sAndroidBottomBarDefaultUserEnabled",
                        "default_user_enabled", enable)
    t = flip_java_param(t, "sAndroidBottomBarShowSettingsToggle",
                        "show_settings_toggle", enable)
    if t != orig:
        write(p, t, check)
    if enable:
        p, t = read(root, FEATURE_CC, required=not overlay_only)
        if t is not None:
            if re.search(r"BASE_FEATURE\(\s*kAndroidBottomBar\b[^;]*?"
                         r"FEATURE_ENABLED_BY_DEFAULT", t, re.DOTALL):
                note("already:feature-kAndroidBottomBar")
            else:
                t2, n = re.subn(r"(BASE_FEATURE\(\s*kAndroidBottomBar\b[^;]*?)"
                                r"FEATURE_DISABLED_BY_DEFAULT",
                                r"\g<1>FEATURE_ENABLED_BY_DEFAULT", t, count=1,
                                flags=re.DOTALL)
                if n != 1:
                    fail("kAndroidBottomBar tidak ada di chrome_feature_list.cc")
                else:
                    write(p, t2, check)
                    note("applied:feature-kAndroidBottomBar")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", required=True)
    ap.add_argument("--mode", choices=["kiwi", "stock"], default="kiwi")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--overlay-only", action="store_true",
                    help="tree overlay sparse: lewati file stock dengan WARN")
    a = ap.parse_args()
    root = pathlib.Path(a.root).expanduser()
    if not root.is_dir():
        print(f"FAIL: root tidak ada: {root}")
        return 1
    if a.mode == "kiwi":
        patch_switcher(root, a.check)
        patch_layout(root, a.check, a.overlay_only)
        patch_readers(root, a.check)
        patch_hand_and_customize(root, a.check)
        patch_swipe(root, a.check)
        patch_settings(root, a.check)
        patch_bridge(root, a.check)
        # Anti double-bottom: stock bottom NAV default harus mati di mode kiwi.
        patch_stock_params(root, a.check, a.overlay_only, enable=False)
    else:
        patch_stock_params(root, a.check, a.overlay_only, enable=True)
        note("WARN:mode stock = bottom NAV bar saja, address bar tetap atas")
    if failures:
        print(f"HASIL: GAGAL ({len(failures)})")
        return 1
    print("HASIL: OK mode=" + a.mode + (" (check)" if a.check else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
