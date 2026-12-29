// Brave kelompok A sisa yang BELUM ada di shields 0.2.2 shared/privacy.js:
// GPC (Sec-GPC), De-AMP (unwrap AMP cache), strip cookie pihak ketiga.
// Query stripping + debouncing SUDAH ada di privacy.js (Strong+) — file ini
// TIDAK menduplikasinya. Pure data + pure functions, diuji Node tanpa browser.
//
// Syarat repack (lane rust, saat CRX berikutnya): manifest wajib tambah
// permission "declarativeNetRequestWithHostAccess" — modifyHeaders DNR
// tidak jalan hanya dengan declarativeNetRequest + host_permissions.
// Tanpa permission itu rule di bawah ditolak Chrome; jangan klaim aktif.
//
// Pemetaan level (selaras privacy.js levelFeatures):
//   GPC + De-AMP : Light ke atas (default Brave: on; risiko rendah)
//   Cookie 3P    : Strong ke atas (risiko SSO/embed; jalur benar jangka
//                  panjang = pref native kCookieControlsMode, lihat
//                  apply_brave159.py — DNR ini jembatan, bukan pengganti)

export function braveLevelFeatures(level) {
  return {
    gpc: level !== "off",
    deAmp: level !== "off",
    cookieStrip: level === "strong" || level === "aggressive",
  };
}

const BRAVE_ID_BASE = 820000000; // privacy.js pakai 800M, datasaver 810M

// De-AMP: hanya unwrap AMP cache yang targetnya terbaca di URL.
//   https://www-google-com.cdn.ampproject.org/c/s/example.com/artikel
//     -> https://example.com/artikel
//   https://www.google.com/amp/s/example.com/artikel -> https://example.com/artikel
//   .../amp/example.com/artikel (http) -> http://example.com/artikel
// Di luar cache (rel=amphtml, /amp suffix situs sendiri) butuh renderer/
// content-script seperti Brave de_amp — plafon MV3, dinyatakan apa adanya.
// Query string target dipertahankan; fragment cache dibuang.
export function deAmpUrl(raw) {
  let u;
  try { u = new URL(raw); } catch { return raw; }
  const m = u.pathname.match(/^\/(?:c\/)?amp\/(s\/)?(.+)$/) ||
            (u.hostname.endsWith(".cdn.ampproject.org")
              ? u.pathname.match(/^\/(?:c\/|v\/)?(s\/)?(.+)$/)
              : null);
  const isGoogleAmp = /(^|\.)google\.[a-z.]+$/.test(u.hostname) &&
                      u.pathname.startsWith("/amp/");
  const isAmpCache = u.hostname.endsWith(".cdn.ampproject.org");
  if (!m || (!isGoogleAmp && !isAmpCache)) return raw;
  const scheme = m[1] ? "https" : "http";
  const rest = m[2];
  if (!rest.includes(".")) return raw;
  return `${scheme}://${rest}${u.search}`;
}

export function bravePrivacyRules(level) {
  const f = braveLevelFeatures(level);
  const rules = [];
  let id = BRAVE_ID_BASE;
  if (f.gpc) {
    rules.push({
      id: id++,
      priority: 45,
      action: {
        type: "modifyHeaders",
        requestHeaders: [{ header: "Sec-GPC", operation: "set", value: "1" }],
      },
      condition: {
        urlFilter: "*",
        resourceTypes: ["main_frame", "sub_frame", "xmlhttprequest",
                        "script", "image", "stylesheet", "font", "media",
                        "websocket", "ping", "other"],
      },
    });
  }
  if (f.deAmp) {
    // regexSubstitution DNR tidak bisa menyusun host dari path secara
    // umum selain capture group — dua rule (https/http) cukup untuk cache.
    rules.push({
      id: id++,
      priority: 65,
      action: { type: "redirect",
                redirect: { regexSubstitution: "https://\\1" } },
      condition: {
        regexFilter:
          "^https://[^/]+\\.cdn\\.ampproject\\.org/(?:c/|v/)?s/([^#]+)",
        resourceTypes: ["main_frame"],
      },
    }, {
      id: id++,
      priority: 65,
      action: { type: "redirect",
                redirect: { regexSubstitution: "https://\\1" } },
      condition: {
        regexFilter:
          "^https://(?:www\\.)?google\\.[a-z.]+/amp/s/([^#]+)",
        resourceTypes: ["main_frame"],
      },
    }, {
      id: id++,
      priority: 64,
      action: { type: "redirect",
                redirect: { regexSubstitution: "http://\\1" } },
      condition: {
        regexFilter:
          "^https://(?:www\\.)?google\\.[a-z.]+/amp/([^s#][^#]*)",
        resourceTypes: ["main_frame"],
      },
    });
  }
  if (f.cookieStrip) {
    rules.push({
      id: id++,
      priority: 44,
      action: {
        type: "modifyHeaders",
        requestHeaders: [{ header: "Cookie", operation: "remove" }],
        responseHeaders: [{ header: "Set-Cookie", operation: "remove" }],
      },
      condition: { urlFilter: "*", domainType: "thirdParty" },
    });
  }
  return rules;
}

export const BRAVE_ID_RANGE = [BRAVE_ID_BASE, BRAVE_ID_BASE + 99];
