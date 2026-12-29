//! State resume: offset tercommit per part.
//!
//! Protokol caller (lapisan I/O, tahap B) untuk setiap checkpoint:
//! 1. tulis byte ke file part pada posisi committed..baru,
//! 2. fsync file part,
//! 3. `commit()` di sini, lalu tulis+fsync state (rename atomik).
//! Crash di antara 2 dan 3 = ekor belum tercommit dibuang recovery;
//! crash sesudah 3 = offset sah. State saja tidak dipercaya: recovery
//! memotong file part ke `recovery_len()`.

use crate::planner::Part;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PartState {
    pub part: Part,
    /// Byte sah berikutnya yang harus diminta (start..=end).
    pub committed: u64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CommitError {
    /// Offset mundur: dilarang, tanda bug/race.
    Backwards,
    /// Melewati akhir part.
    BeyondPartEnd,
}

impl PartState {
    pub fn new(part: Part) -> Self {
        Self { part, committed: part.start }
    }
    pub fn is_done(&self) -> bool {
        self.committed >= self.part.end
    }
    pub fn remaining(&self) -> u64 {
        self.part.end.saturating_sub(self.committed)
    }
    pub fn done_bytes(&self) -> u64 {
        self.committed.saturating_sub(self.part.start)
    }
    /// Commit sesudah data ter-fsync. Idempotent untuk nilai sama.
    pub fn commit(&mut self, new_offset: u64) -> Result<(), CommitError> {
        if new_offset < self.committed {
            return Err(CommitError::Backwards);
        }
        if new_offset > self.part.end {
            return Err(CommitError::BeyondPartEnd);
        }
        self.committed = new_offset;
        Ok(())
    }
    /// Panjang file part yang sah saat recovery: min(tercommit, file).
    /// File lebih panjang = ekor belum tercommit, potong.
    /// File lebih pendek = data hilang, mundur ke panjang file nyata.
    pub fn recovery_len(&self, file_len: u64) -> u64 {
        self.done_bytes().min(file_len)
    }
    /// Terapkan recovery: committed disesuaikan ke byte yang benar-benar ada.
    pub fn apply_recovery(&mut self, file_len: u64) {
        self.committed = self.part.start + self.recovery_len(file_len);
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ResumeState {
    pub total: u64,
    /// ETag kuat saat probe; berubah = invalidate semua part.
    pub strong_etag: Option<String>,
    /// URL final sesudah redirect; berubah antar-resume = restart.
    pub final_url: String,
    pub range_unsupported: bool,
    pub parts: Vec<PartState>,
}

impl ResumeState {
    pub fn new(total: u64, strong_etag: Option<String>, final_url: String, parts: Vec<Part>) -> Self {
        Self {
            total,
            strong_etag,
            final_url,
            range_unsupported: false,
            parts: parts.into_iter().map(PartState::new).collect(),
        }
    }
    pub fn done_bytes(&self) -> u64 {
        self.parts.iter().map(|p| p.done_bytes()).sum()
    }
    pub fn is_complete(&self) -> bool {
        self.total > 0 && self.parts.iter().all(|p| p.is_done())
    }
    /// Validator berubah -> state lama tidak boleh digabung isi baru.
    pub fn validator_still_valid(&self, etag: Option<&str>, final_url: &str, total: u64) -> bool {
        total == self.total
            && final_url == self.final_url
            && match (&self.strong_etag, etag) {
                (Some(a), Some(b)) => a == b,
                (None, _) => true, // tanpa validator: andalkan Content-Range total
                (Some(_), None) => false,
            }
    }
    /// Serialisasi teks stabil (tanpa serde): satu baris per part.
    /// Format KDL1; caller menulis via temp-file + rename + fsync dir.
    pub fn serialize(&self) -> String {
        let mut s = String::new();
        s.push_str("KDL1\n");
        s.push_str(&format!("total {}\n", self.total));
        s.push_str(&format!("etag {}\n", self.strong_etag.as_deref().unwrap_or("-")));
        s.push_str(&format!("range_unsupported {}\n", self.range_unsupported as u8));
        // URL tidak boleh mengandung newline; caller menolak URL begitu.
        s.push_str(&format!("url {}\n", self.final_url));
        for p in &self.parts {
            s.push_str(&format!(
                "part {} {} {} {}\n",
                p.part.index, p.part.start, p.part.end, p.committed
            ));
        }
        s
    }
    pub fn deserialize(text: &str) -> Option<Self> {
        let mut lines = text.lines();
        if lines.next()? != "KDL1" {
            return None;
        }
        let mut total = None;
        let mut etag = None;
        let mut range_unsupported = false;
        let mut url = None;
        let mut parts = Vec::new();
        for line in lines {
            let mut it = line.splitn(2, ' ');
            match (it.next()?, it.next().unwrap_or("")) {
                ("total", v) => total = v.parse().ok(),
                ("etag", "-") => etag = None,
                ("etag", v) => etag = Some(v.to_string()),
                ("range_unsupported", v) => range_unsupported = v == "1",
                ("url", v) => url = Some(v.to_string()),
                ("part", v) => {
                    let f: Vec<&str> = v.split_whitespace().collect();
                    if f.len() != 4 {
                        return None;
                    }
                    let part = Part {
                        index: f[0].parse().ok()?,
                        start: f[1].parse().ok()?,
                        end: f[2].parse().ok()?,
                    };
                    let committed: u64 = f[3].parse().ok()?;
                    if committed < part.start || committed > part.end {
                        return None; // state korup: tolak, jangan tebak
                    }
                    parts.push(PartState { part, committed });
                }
                _ => return None,
            }
        }
        let total = total?;
        // Part wajib menutup [0,total) tanpa celah.
        parts.sort_by_key(|p| p.part.index);
        let mut expect = 0u64;
        for p in &parts {
            if p.part.start != expect {
                return None;
            }
            expect = p.part.end;
        }
        if expect != total {
            return None;
        }
        Some(Self { total, strong_etag: etag, final_url: url?, range_unsupported, parts })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::planner::{plan_parts, PlanConfig};
    fn state() -> ResumeState {
        let parts = plan_parts(10 * 1024 * 1024, PlanConfig::default());
        ResumeState::new(10 * 1024 * 1024, Some("\"e1\"".into()), "https://x.example/f".into(), parts)
    }
    #[test]
    fn commit_monotonic_and_bounded() {
        let mut s = state();
        let end = s.parts[0].part.end;
        assert!(s.parts[0].commit(end + 1).is_err());
        s.parts[0].commit(100).unwrap();
        assert_eq!(s.parts[0].commit(50), Err(CommitError::Backwards));
        s.parts[0].commit(100).unwrap(); // idempotent
    }
    #[test]
    fn recovery_truncates_uncommitted_tail_and_missing_data() {
        let mut s = state();
        let off = s.parts[0].part.start + 1000;
        s.parts[0].commit(off).unwrap();
        // File 1500: 500 ekor belum tercommit dibuang.
        assert_eq!(s.parts[0].recovery_len(1500), 1000);
        // File 400: data hilang, mundur ke 400.
        s.parts[0].apply_recovery(400);
        assert_eq!(s.parts[0].done_bytes(), 400);
    }
    #[test]
    fn roundtrip_and_corrupt_rejected() {
        let mut s = state();
        let off = s.parts[1].part.start + 42;
        s.parts[1].commit(off).unwrap();
        let back = ResumeState::deserialize(&s.serialize()).unwrap();
        assert_eq!(back, s);
        let corrupt = s.serialize().replace("part 0 0", "part 0 5");
        assert!(ResumeState::deserialize(&corrupt).is_none());
    }
    #[test]
    fn etag_change_invalidates() {
        let s = state();
        assert!(s.validator_still_valid(Some("\"e1\""), "https://x.example/f", s.total));
        assert!(!s.validator_still_valid(Some("\"e2\""), "https://x.example/f", s.total));
        assert!(!s.validator_still_valid(None, "https://x.example/f", s.total));
    }
}
