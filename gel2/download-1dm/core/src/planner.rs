//! Perencana part. Konservatif untuk seluler: default 3 part,
//! maks 8 (bukan 32 ala 1DM), file kecil satu part.

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PlanConfig {
    /// Part yang diminta user/UI.
    pub requested_parts: u32,
    /// Plafon keras tahap A.
    pub max_parts: u32,
    /// Part lebih kecil dari ini tidak dibuat (kecuali sisa akhir).
    pub min_part_bytes: u64,
}

impl Default for PlanConfig {
    fn default() -> Self {
        Self { requested_parts: 3, max_parts: 8, min_part_bytes: 1024 * 1024 }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Part {
    pub index: u32,
    /// Inklusif.
    pub start: u64,
    /// Eksklusif.
    pub end: u64,
}

impl Part {
    pub fn len(&self) -> u64 {
        self.end - self.start
    }
    pub fn is_empty(&self) -> bool {
        self.end <= self.start
    }
    /// Header Range untuk sisa part mulai `offset` (inklusif..inklusif).
    pub fn range_header(&self, offset: u64) -> Option<String> {
        if offset < self.start || offset >= self.end {
            return None;
        }
        Some(format!("bytes={}-{}", offset, self.end - 1))
    }
}

/// Bagi `total` byte menjadi part berurutan tanpa celah/tumpang tindih.
/// total=0 -> kosong. Jumlah part dibatasi max_parts dan min_part_bytes.
pub fn plan_parts(total: u64, cfg: PlanConfig) -> Vec<Part> {
    if total == 0 {
        return Vec::new();
    }
    let max_parts = cfg.max_parts.max(1);
    let mut n = cfg.requested_parts.clamp(1, max_parts) as u64;
    if cfg.min_part_bytes > 0 {
        // Jangan buat part di bawah minimum; file < 2*min = 1 part.
        let by_size = (total / cfg.min_part_bytes).max(1);
        n = n.min(by_size);
    }
    let base = total / n;
    let rem = total % n;
    let mut parts = Vec::with_capacity(n as usize);
    let mut start = 0u64;
    for i in 0..n {
        let len = base + if i < rem { 1 } else { 0 };
        parts.push(Part { index: i as u32, start, end: start + len });
        start += len;
    }
    parts
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn small_file_single_part() {
        let p = plan_parts(500_000, PlanConfig::default());
        assert_eq!(p.len(), 1);
        assert_eq!((p[0].start, p[0].end), (0, 500_000));
    }
    #[test]
    fn caps_at_eight_not_32() {
        let cfg = PlanConfig { requested_parts: 32, ..Default::default() };
        assert_eq!(plan_parts(1 << 30, cfg).len(), 8);
    }
    #[test]
    fn no_gaps_or_overlap() {
        for total in [1u64, 7, 1_000_003, 64 * 1024 * 1024 + 13] {
            let parts = plan_parts(total, PlanConfig::default());
            assert_eq!(parts.first().unwrap().start, 0);
            assert_eq!(parts.last().unwrap().end, total);
            for w in parts.windows(2) {
                assert_eq!(w[0].end, w[1].start);
            }
            assert_eq!(parts.iter().map(|p| p.len()).sum::<u64>(), total);
        }
    }
    #[test]
    fn range_header_bounds() {
        let p = Part { index: 0, start: 100, end: 200 };
        assert_eq!(p.range_header(100).as_deref(), Some("bytes=100-199"));
        assert_eq!(p.range_header(199).as_deref(), Some("bytes=199-199"));
        assert_eq!(p.range_header(200), None);
        assert_eq!(p.range_header(99), None);
    }
}
