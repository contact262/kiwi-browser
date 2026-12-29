// KIWI159-COPYLINK tahap A: copy link sebelum download (long-press
// link/image/video/audio/page) + copy sanitized konsisten shields.
// Satu sumber daftar tracking: import dari privacy.js, JANGAN salin
// TRACKING_PARAMS ke sini (drift = sanitized copy beda dari query
// stripping DNR). Modul murni, Node-testable tanpa browser.
//
// Aturan keselamatan (lumo-max + penilaian Muse, PENILAIAN-LUMO.md):
// URL bertanda tangan (S3/GCS/CDN signed) TIDAK disanitasi sama
// sekali — signature memvalidasi query persis, menghapus param
// tracking pun bisa 403. Mode sanitized pada URL signed mengembalikan
// raw apa adanya + flag signed, bukan URL rusak diam-diam.
// Debounce unwrap juga dilewati untuk URL signed (redirector bisa
// jadi jalur unduhan). Semua sinkron: tidak ada await sebelum
// clipboard ditulis, jadi tidak ada race URL basi.

import { sanitizeUrl, TRACKING_PARAMS, TRACKING_PARAM_PREFIXES } from "./privacy.js";

// Indikator signature/expiry. Pencocokan nama param case-insensitive;
// prefix x-amz-/x-goog- menangkap keluarga SigV4/GCS sekaligus.
export const SIGNATURE_PARAMS = [
  "sig", "signature", "token", "expires", "expiry", "policy",
  "key-pair-id", "awsaccesskeyid", "hdnea", "hdnts", "auth_key",
  "x-amz-signature", "x-amz-expires", "x-amz-credential",
  "x-goog-signature", "x-goog-expires", "x-goog-credential",
];
export const SIGNATURE_PARAM_PREFIXES = ["x-amz-", "x-goog-"];

export function hasSignatureParams(raw) {
  let u;
  try { u = new URL(raw); } catch { return false; }
  for (const key of u.searchParams.keys()) {
    const k = key.toLowerCase();
    if (SIGNATURE_PARAMS.includes(k) ||
        SIGNATURE_PARAM_PREFIXES.some((p) => k.startsWith(p))) return true;
  }
  return false;
}

// Payload clipboard untuk satu aksi copy.
// mode "raw"       -> URL persis (jalur download/resume/antrian).
// mode "sanitized" -> sanitizeUrl shields (strip tracking + debounce),
//                     kecuali URL signed: raw + sanitizedApplied=false.
// stripped: nama param tracking yang benar-benar terbuang (untuk
// feedback/log; kosong bila tidak ada yang berubah selain unwrap).
export function copyPayload(raw, mode) {
  const signed = hasSignatureParams(raw);
  if (mode !== "sanitized") {
    return { text: raw, mode: "raw", signed, sanitizedApplied: false, stripped: [] };
  }
  if (signed) {
    return { text: raw, mode: "sanitized", signed, sanitizedApplied: false, stripped: [] };
  }
  let stripped = [];
  try {
    const before = new URL(raw);
    stripped = [...before.searchParams.keys()].filter((key) =>
      TRACKING_PARAMS.includes(key) ||
      TRACKING_PARAM_PREFIXES.some((p) => key.startsWith(p)));
  } catch { /* URL tak valid: sanitizeUrl mengembalikan raw */ }
  return {
    text: sanitizeUrl(raw), mode: "sanitized", signed,
    sanitizedApplied: true, stripped: [...new Set(stripped)],
  };
}

// Rencana menu long-press tahap A. id "copy-sanitized" dipertahankan
// dari shields 0.2.2 (kompatibilitas), contexts diperluas dari
// ["link"] ke media+page; "copy-link-raw" baru untuk jalur download.
// Bila gate HP membuktikan menu stock Chromium sudah menyediakan
// copy raw setara untuk link, item raw ekstensi dicabut di tahap B
// agar tidak dobel (lihat CHECKLIST-COPYLINK.md C1).
export const COPY_MENU_ITEMS = [
  { id: "copy-link-raw", title: "Copy Link",
    contexts: ["link", "image", "video", "audio", "page"] },
  { id: "copy-sanitized", title: "Copy Sanitized Link",
    contexts: ["link", "image", "video", "audio", "page"] },
];

// Target URL dari OnClickData contextMenus: link menang, lalu media
// src, lalu halaman. null = tidak ada yang bisa disalin.
export function resolveTarget(info) {
  if (!info) return null;
  return info.linkUrl || info.srcUrl || info.pageUrl || null;
}

export function modeForMenuId(menuItemId) {
  if (menuItemId === "copy-sanitized") return "sanitized";
  if (menuItemId === "copy-link-raw") return "raw";
  return null;
}

// scripting.executeScript hanya bisa inject ke http(s). chrome://,
// about:, data:, blob:, file:, view-source:, PDF viewer internal =
// clipboard lewat jalur ini mustahil; caller wajib melaporkan gagal,
// bukan catch diam seperti shields 0.2.2.
export function isInjectableUrl(raw) {
  try {
    const u = new URL(raw);
    return u.protocol === "http:" || u.protocol === "https:";
  } catch { return false; }
}

// Label media cermin klasifikasi Rust download-1dm core/src/media.rs
// (paritas diuji test_copy_link159.py terhadap sumber Rust-nya).
// Ini hanya label untuk aksi copy pada media terdeteksi; detektornya
// sendiri tetap Quetta Q1 / 1DM D9 tahap B, tidak didobel di sini.
// Manifest HLS/DASH = deteksi saja, directDownload=false.
const MEDIA_EXT = {
  mp4: "video", webm: "video", mkv: "video", mov: "video",
  m4v: "video", avi: "video", flv: "video", "3gp": "video",
  mp3: "audio", m4a: "audio", ogg: "audio", opus: "audio",
  wav: "audio", flac: "audio", aac: "audio",
  srt: "subtitle", vtt: "subtitle", ass: "subtitle",
  m3u8: "hls", mpd: "dash",
};
export function classifyMediaUrl(raw) {
  const path = String(raw || "").split(/[?#]/)[0];
  const last = path.split("/").pop() || "";
  const dot = last.lastIndexOf(".");
  const ext = dot >= 0 ? last.slice(dot + 1).toLowerCase() : "";
  const kind = MEDIA_EXT[ext] || "not-media";
  return {
    kind,
    directDownload: kind === "video" || kind === "audio" || kind === "subtitle",
  };
}

// Fungsi yang di-inject ke halaman. WAJIB mandiri (executeScript
// menserialisasi fungsi; closure/import tidak ikut). Urutan:
// Clipboard API -> textarea+execCommand. Mengembalikan hasil
// eksplisit {ok, via|error} agar caller bisa memberi feedback;
// jangan pernah menelan kegagalan.
export async function writeClipboardInPage(text) {
  try {
    await navigator.clipboard.writeText(text);
    return { ok: true, via: "clipboard-api" };
  } catch (e1) {
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      if (ok) return { ok: true, via: "exec-command" };
      return { ok: false, error: "execCommand copy ditolak" };
    } catch (e2) {
      return { ok: false, error: String((e2 && e2.message) || e1) };
    }
  }
}
