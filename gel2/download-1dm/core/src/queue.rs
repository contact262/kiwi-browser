//! Keputusan antrian murni: batas part per domain + simultaneous item.
//! Default waras seluler: 3 part/domain, 2 item seluler / 3 Wi-Fi
//! (bukan 30 simultaneous ala 1DM).

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct QueueLimits {
    pub max_parts_per_domain: u32,
    pub max_simultaneous_cellular: u32,
    pub max_simultaneous_wifi: u32,
}

impl Default for QueueLimits {
    fn default() -> Self {
        Self { max_parts_per_domain: 3, max_simultaneous_cellular: 2, max_simultaneous_wifi: 3 }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Admit {
    Run,
    WaitDomainPartLimit,
    WaitSimultaneousLimit,
    /// Domain sedang di-pause throttle (429/503) sampai waktu tertentu.
    WaitDomainThrottled { until_ms: u64 },
}

/// Bolehkan satu part lagi dari domain ini jalan sekarang?
/// `active_parts_domain`/`active_items` = hitungan caller saat ini.
pub fn admit_part(
    limits: QueueLimits,
    active_parts_domain: u32,
    active_items: u32,
    item_already_running: bool,
    on_wifi: bool,
    domain_throttled_until_ms: Option<u64>,
    now_ms: u64,
) -> Admit {
    if let Some(until) = domain_throttled_until_ms {
        if now_ms < until {
            return Admit::WaitDomainThrottled { until_ms: until };
        }
    }
    if active_parts_domain >= limits.max_parts_per_domain.max(1) {
        return Admit::WaitDomainPartLimit;
    }
    if !item_already_running {
        let cap = if on_wifi {
            limits.max_simultaneous_wifi
        } else {
            limits.max_simultaneous_cellular
        }
        .max(1);
        if active_items >= cap {
            return Admit::WaitSimultaneousLimit;
        }
    }
    Admit::Run
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn domain_and_simultaneous_limits() {
        let l = QueueLimits::default();
        assert_eq!(admit_part(l, 3, 0, true, false, None, 0), Admit::WaitDomainPartLimit);
        assert_eq!(admit_part(l, 0, 2, false, false, None, 0), Admit::WaitSimultaneousLimit);
        assert_eq!(admit_part(l, 0, 2, false, true, None, 0), Admit::Run);
        // Item yang sudah jalan boleh menambah part walau simultaneous penuh.
        assert_eq!(admit_part(l, 1, 2, true, false, None, 0), Admit::Run);
    }
    #[test]
    fn throttle_pauses_whole_domain() {
        let l = QueueLimits::default();
        assert_eq!(
            admit_part(l, 0, 0, false, true, Some(10_000), 5_000),
            Admit::WaitDomainThrottled { until_ms: 10_000 }
        );
        assert_eq!(admit_part(l, 0, 0, false, true, Some(10_000), 10_000), Admit::Run);
    }
}
