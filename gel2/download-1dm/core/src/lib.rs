//! Kiwi 159 download core — graft A (perilaku 1DM sebagai referensi,
//! implementasi clean-room, tanpa kode/asset 1DM, tanpa torrent/FFmpeg).
//!
//! Core ini murni logika + state: tidak membuka socket, tidak menyentuh
//! Android/Chromium. Lapisan B (JNI .so + service paralel) yang melakukan
//! I/O nyata dan wajib mengikuti protokol di sini:
//!   tulis data part -> fsync file part -> commit offset -> fsync state.
//! Offset tercommit tidak pernah mundur dan tidak melewati akhir part;
//! ekor file part di atas offset tercommit dibuang saat recovery.

pub mod media;
pub mod planner;
pub mod queue;
pub mod range;
pub mod ratelimit;
pub mod retry;
pub mod scheduler;
pub mod sha256;
pub mod state;

pub use planner::{plan_parts, Part, PlanConfig};
pub use state::{CommitError, PartState, ResumeState};
