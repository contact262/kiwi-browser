//! Token bucket speed-limit. Waktu diinjeksikan (ms monotonik) supaya
//! teruji tanpa tidur. Limit 0 = tanpa batas. Global + per-item:
//! caller mengambil min dari keduanya (cascade sederhana tahap A).

#[derive(Clone, Debug)]
pub struct TokenBucket {
    rate_bytes_per_sec: u64,
    burst_bytes: u64,
    tokens: f64,
    last_ms: u64,
}

impl TokenBucket {
    pub fn new(rate_bytes_per_sec: u64, now_ms: u64) -> Self {
        // Burst = 1 detik rate, minimum 64 KiB agar chunk tidak macet.
        let burst = rate_bytes_per_sec.max(64 * 1024);
        Self { rate_bytes_per_sec, burst_bytes: burst, tokens: burst as f64, last_ms: now_ms }
    }
    pub fn unlimited(&self) -> bool {
        self.rate_bytes_per_sec == 0
    }
    fn refill(&mut self, now_ms: u64) {
        if self.unlimited() || now_ms <= self.last_ms {
            self.last_ms = self.last_ms.max(now_ms);
            return;
        }
        let add = (now_ms - self.last_ms) as f64 * self.rate_bytes_per_sec as f64 / 1000.0;
        self.tokens = (self.tokens + add).min(self.burst_bytes as f64);
        self.last_ms = now_ms;
    }
    /// Berapa byte boleh jalan sekarang (maks `want`); mengonsumsi token.
    pub fn take(&mut self, want: u64, now_ms: u64) -> u64 {
        if self.unlimited() {
            return want;
        }
        self.refill(now_ms);
        let allowed = (self.tokens.floor() as u64).min(want);
        self.tokens -= allowed as f64;
        allowed
    }
    /// Ms tunggu sampai `want` byte tersedia (0 bila sudah cukup).
    pub fn wait_ms(&mut self, want: u64, now_ms: u64) -> u64 {
        if self.unlimited() {
            return 0;
        }
        self.refill(now_ms);
        let deficit = want as f64 - self.tokens;
        if deficit <= 0.0 {
            0
        } else {
            (deficit * 1000.0 / self.rate_bytes_per_sec as f64).ceil() as u64
        }
    }
}

/// Cascade: byte yang diizinkan = min(global, per-item).
pub fn cascade_take(global: &mut TokenBucket, item: &mut TokenBucket, want: u64, now_ms: u64) -> u64 {
    // Intip tanpa mengonsumsi dua kali: hitung izin masing-masing lewat
    // wait/take berurutan dengan pengembalian bila item lebih ketat.
    let g = global.take(want, now_ms);
    let i = item.take(g, now_ms);
    if i < g {
        global.tokens = (global.tokens + (g - i) as f64).min(global.burst_bytes as f64);
    }
    i
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn burst_then_throttle() {
        let mut b = TokenBucket::new(1000, 0); // burst min 64KiB
        assert_eq!(b.take(64 * 1024, 0), 64 * 1024);
        assert_eq!(b.take(1000, 0), 0);
        assert_eq!(b.take(1000, 1000), 1000); // 1 detik -> 1000 token
    }
    #[test]
    fn unlimited_passes() {
        let mut b = TokenBucket::new(0, 0);
        assert_eq!(b.take(1 << 30, 0), 1 << 30);
        assert_eq!(b.wait_ms(1 << 30, 0), 0);
    }
    #[test]
    fn cascade_min_wins() {
        let mut g = TokenBucket::new(0, 0);
        let mut i = TokenBucket::new(1000, 0);
        assert_eq!(cascade_take(&mut g, &mut i, 1 << 20, 0), 64 * 1024);
    }
}
