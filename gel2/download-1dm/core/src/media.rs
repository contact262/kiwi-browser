//! Klasifikasi media untuk deteksi halaman (gabung Quetta Q1, tanpa
//! dobel). Tahap A hanya mengenali + memberi label; unduh langsung
//! file media = tahap B via core ini, manifest HLS/DASH = deteksi
//! saja (merge segmen B/C, tanpa FFmpeg). DRM tidak disentuh: manifest
//! ber-ContentProtection wajib diblok caller, bukan dicoba.

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MediaKind {
    Video,
    Audio,
    Subtitle,
    /// HLS manifest: deteksi saja di A.
    HlsManifest,
    /// DASH manifest: deteksi saja di A.
    DashManifest,
    NotMedia,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct MediaClass {
    pub kind: MediaKind,
    /// Boleh diunduh langsung sebagai file byte-range (tahap B).
    pub direct_download: bool,
}

fn ext_of(url: &str) -> String {
    let path = url.split(['?', '#']).next().unwrap_or(url);
    path.rsplit('/').next().unwrap_or("")
        .rsplit_once('.')
        .map(|(_, e)| e.to_ascii_lowercase())
        .unwrap_or_default()
}

/// Klasifikasi dari ekstensi URL dan/atau Content-Type.
/// Content-Type menang bila spesifik (URL bisa tanpa ekstensi).
pub fn classify(url: &str, content_type: Option<&str>) -> MediaClass {
    let ct = content_type.unwrap_or("").split(';').next().unwrap_or("").trim().to_ascii_lowercase();
    let by_ct = match ct.as_str() {
        "application/vnd.apple.mpegurl" | "application/x-mpegurl" => Some(MediaKind::HlsManifest),
        "application/dash+xml" => Some(MediaKind::DashManifest),
        c if c.starts_with("video/") => Some(MediaKind::Video),
        c if c.starts_with("audio/") => Some(MediaKind::Audio),
        "text/vtt" | "application/x-subrip" => Some(MediaKind::Subtitle),
        _ => None,
    };
    let kind = by_ct.unwrap_or_else(|| match ext_of(url).as_str() {
        "mp4" | "webm" | "mkv" | "mov" | "m4v" | "avi" | "flv" | "3gp" => MediaKind::Video,
        "mp3" | "m4a" | "ogg" | "opus" | "wav" | "flac" | "aac" => MediaKind::Audio,
        "srt" | "vtt" | "ass" => MediaKind::Subtitle,
        "m3u8" => MediaKind::HlsManifest,
        "mpd" => MediaKind::DashManifest,
        _ => MediaKind::NotMedia,
    });
    let direct_download = matches!(kind, MediaKind::Video | MediaKind::Audio | MediaKind::Subtitle);
    MediaClass { kind, direct_download }
}

/// Penanda DRM di manifest: caller wajib blok, jangan unduh segmen.
/// (Pemeriksaan string sederhana; parsing manifest penuh tahap B/C.)
pub fn manifest_looks_drm(manifest_text: &str) -> bool {
    let t = manifest_text.to_ascii_lowercase();
    t.contains("contentprotection")
        || t.contains("widevine")
        || t.contains("playready")
        || t.contains("fairplay")
        || t.contains("#ext-x-key") && t.contains("method=sample-aes")
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn classify_by_ext_and_ct() {
        assert_eq!(classify("https://x/v.MP4?tok=1", None).kind, MediaKind::Video);
        assert!(classify("https://x/v.mp4", None).direct_download);
        assert_eq!(classify("https://x/live.m3u8", None).kind, MediaKind::HlsManifest);
        assert!(!classify("https://x/live.m3u8", None).direct_download);
        assert_eq!(classify("https://x/stream", Some("video/webm; codecs=vp9")).kind, MediaKind::Video);
        assert_eq!(classify("https://x/page.html", Some("text/html")).kind, MediaKind::NotMedia);
        assert_eq!(classify("https://x/subs.srt", None).kind, MediaKind::Subtitle);
    }
    #[test]
    fn drm_markers_blocked() {
        assert!(manifest_looks_drm("<ContentProtection schemeIdUri=\"urn:uuid:edef8ba9\"/>"));
        assert!(manifest_looks_drm("#EXT-X-KEY:METHOD=SAMPLE-AES,URI=\"skd://x\""));
        assert!(!manifest_looks_drm("#EXTM3U\n#EXTINF:6,\nseg1.ts"));
    }
}
