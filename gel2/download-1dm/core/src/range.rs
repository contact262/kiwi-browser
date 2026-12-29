//! Validasi respons Range. Branch 200-bukan-206 adalah jalur utama,
//! bukan edge case: server yang mengabaikan Range tidak boleh ditulis
//! ke offset part.

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum RangeVerdict {
    /// 206 dan Content-Range persis yang diminta: tulis di offset.
    Accept { start: u64, end_inclusive: u64, total: Option<u64> },
    /// 200: server abaikan Range. Truncate, single-stream dari 0,
    /// tandai item range-unsupported (jangan paksa multi-part lagi).
    FallbackSingleStream,
    /// 416: offset di luar ukuran sekarang; file berubah, restart+probe.
    RestartProbe,
    /// Tolak chunk ini; jangan commit apa pun.
    Reject(&'static str),
}

/// Parse `Content-Range: bytes <start>-<end>/<total|*>`.
pub fn parse_content_range(v: &str) -> Option<(u64, u64, Option<u64>)> {
    let v = v.trim().strip_prefix("bytes ")?.trim();
    let (range, total) = v.split_once('/')?;
    let (s, e) = range.split_once('-')?;
    let start: u64 = s.trim().parse().ok()?;
    let end: u64 = e.trim().parse().ok()?;
    if end < start {
        return None;
    }
    let total = if total.trim() == "*" { None } else { Some(total.trim().parse().ok()?) };
    Some((start, end, total))
}

/// ETag lemah `W/"..."` tidak sah untuk If-Range multi-part.
pub fn is_strong_etag(etag: &str) -> bool {
    let e = etag.trim();
    e.starts_with('"') && e.ends_with('"') && e.len() >= 2
}

/// Validator yang boleh dikirim sebagai If-Range: hanya ETag kuat.
/// Last-Modified diterima caller hanya bila tidak ada ETag sama sekali
/// dan server terbukti konsisten (206 Content-Range cocok).
pub fn if_range_value(etag: Option<&str>) -> Option<String> {
    etag.filter(|e| is_strong_etag(e)).map(|e| e.trim().to_string())
}

/// Content-Encoding non-identity membuat byte-range ambigu terhadap
/// representasi asli. Caller wajib kirim `Accept-Encoding: identity`;
/// bila server tetap meng-encode respons 206, tolak.
pub fn encoding_allows_range(content_encoding: Option<&str>) -> bool {
    match content_encoding {
        None => true,
        Some(v) => v.trim().eq_ignore_ascii_case("identity"),
    }
}

/// Putuskan nasib respons untuk permintaan part [want_start, want_end).
pub fn validate_range_response(
    status: u16,
    content_range: Option<&str>,
    content_encoding: Option<&str>,
    want_start: u64,
    want_end_exclusive: u64,
    known_total: Option<u64>,
) -> RangeVerdict {
    match status {
        200 => RangeVerdict::FallbackSingleStream,
        416 => RangeVerdict::RestartProbe,
        206 => {
            if !encoding_allows_range(content_encoding) {
                return RangeVerdict::Reject("content-encoding non-identity pada 206");
            }
            let Some((start, end_inc, total)) = content_range.and_then(parse_content_range)
            else {
                return RangeVerdict::Reject("206 tanpa Content-Range valid");
            };
            if start != want_start {
                return RangeVerdict::Reject("Content-Range start tidak cocok");
            }
            if end_inc >= want_end_exclusive {
                return RangeVerdict::Reject("Content-Range melewati akhir part");
            }
            if let (Some(t), Some(k)) = (total, known_total) {
                if t != k {
                    return RangeVerdict::Reject("total berubah: file berubah, restart");
                }
            }
            RangeVerdict::Accept { start, end_inclusive: end_inc, total }
        }
        _ => RangeVerdict::Reject("status bukan 200/206/416"),
    }
}

/// Redirect: Authorization/Cookie tidak boleh ikut lintas host.
/// Return true bila header sensitif wajib di-strip.
pub fn strip_sensitive_on_redirect(from_host: &str, to_host: &str) -> bool {
    !from_host.eq_ignore_ascii_case(to_host)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn accept_exact_206() {
        let v = validate_range_response(206, Some("bytes 100-199/1000"), None, 100, 200, Some(1000));
        assert_eq!(v, RangeVerdict::Accept { start: 100, end_inclusive: 199, total: Some(1000) });
    }
    #[test]
    fn server_ignores_range_200() {
        assert_eq!(
            validate_range_response(200, None, None, 100, 200, Some(1000)),
            RangeVerdict::FallbackSingleStream
        );
    }
    #[test]
    fn gzip_206_rejected() {
        assert!(matches!(
            validate_range_response(206, Some("bytes 0-9/10"), Some("gzip"), 0, 10, Some(10)),
            RangeVerdict::Reject(_)
        ));
    }
    #[test]
    fn mismatched_start_and_total_rejected() {
        assert!(matches!(
            validate_range_response(206, Some("bytes 0-99/1000"), None, 100, 200, Some(1000)),
            RangeVerdict::Reject(_)
        ));
        assert!(matches!(
            validate_range_response(206, Some("bytes 100-199/2000"), None, 100, 200, Some(1000)),
            RangeVerdict::Reject(_)
        ));
    }
    #[test]
    fn weak_etag_not_for_if_range() {
        assert_eq!(if_range_value(Some("W/\"abc\"")), None);
        assert_eq!(if_range_value(Some("\"abc\"")).as_deref(), Some("\"abc\""));
        assert_eq!(if_range_value(None), None);
    }
    #[test]
    fn redirect_strip_cross_host() {
        assert!(strip_sensitive_on_redirect("a.example", "b.example"));
        assert!(!strip_sensitive_on_redirect("A.example", "a.example"));
    }
    #[test]
    fn parse_star_total() {
        assert_eq!(parse_content_range("bytes 0-0/*"), Some((0, 0, None)));
        assert_eq!(parse_content_range("items 0-0/1"), None);
    }
}
