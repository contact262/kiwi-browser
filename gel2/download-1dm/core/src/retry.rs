//! Retry/backoff. 429/503 menghormati Retry-After dan menjeda SEMUA
//! part domain yang sama (keputusan di queue.rs), bukan hanya part kena.

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RetryClass {
    /// 429/503: jeda domain + turunkan part adaptif.
    Throttled,
    /// 5xx lain / jaringan putus: backoff biasa.
    Transient,
    /// 4xx permanen (404/403 non-throttle/410): berhenti, tampilkan error.
    Permanent,
}

pub fn classify(status: Option<u16>) -> RetryClass {
    match status {
        Some(429) | Some(503) => RetryClass::Throttled,
        Some(s) if (500..600).contains(&s) => RetryClass::Transient,
        Some(s) if (400..500).contains(&s) => RetryClass::Permanent,
        _ => RetryClass::Transient, // None = error jaringan
    }
}

/// Parse Retry-After bentuk detik (bentuk HTTP-date ditangani caller B).
pub fn parse_retry_after_secs(v: &str) -> Option<u64> {
    v.trim().parse().ok()
}

/// Backoff eksponensial + jitter deterministik dari `seed`
/// (caller memberi seed acak per item; core tidak punya RNG).
/// base 1s, plafon 60s; Retry-After menang bila lebih besar.
pub fn backoff_ms(attempt: u32, seed: u64, retry_after_secs: Option<u64>) -> u64 {
    let exp = 1000u64.checked_shl(attempt.min(6)).unwrap_or(64_000).min(60_000);
    // xorshift64 untuk jitter 0..=exp/4
    let mut x = seed ^ (attempt as u64).wrapping_mul(0x9E37_79B9_7F4A_7C15);
    if x == 0 {
        x = 0x2545_F491_4F6C_DD1D;
    }
    x ^= x << 13;
    x ^= x >> 7;
    x ^= x << 17;
    let jitter = x % (exp / 4 + 1);
    let delay = exp + jitter;
    match retry_after_secs {
        Some(s) => delay.max(s.saturating_mul(1000)),
        None => delay,
    }
}

/// Sesudah throttle berulang, part domain diturunkan sementara.
pub fn adaptive_parts(current: u32, consecutive_throttles: u32) -> u32 {
    match consecutive_throttles {
        0 => current,
        1 => current.saturating_sub(1).max(1),
        _ => 1,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn classify_statuses() {
        assert_eq!(classify(Some(429)), RetryClass::Throttled);
        assert_eq!(classify(Some(503)), RetryClass::Throttled);
        assert_eq!(classify(Some(404)), RetryClass::Permanent);
        assert_eq!(classify(Some(502)), RetryClass::Transient);
        assert_eq!(classify(None), RetryClass::Transient);
    }
    #[test]
    fn retry_after_wins() {
        assert!(backoff_ms(0, 42, Some(30)) >= 30_000);
        assert!(backoff_ms(0, 42, None) < 2_000);
        assert!(backoff_ms(20, 42, None) <= 75_000);
    }
    #[test]
    fn adaptive_drops_to_one() {
        assert_eq!(adaptive_parts(3, 0), 3);
        assert_eq!(adaptive_parts(3, 1), 2);
        assert_eq!(adaptive_parts(3, 2), 1);
    }
}
