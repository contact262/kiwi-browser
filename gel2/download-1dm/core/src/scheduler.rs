//! Keputusan scheduler murni. Penegakan di Android (tahap B):
//! WorkManager Constraints (UNMETERED/charging) + FGS, bukan core ini
//! dan bukan SCHEDULE_EXACT_ALARM ala 1DM. Jendela waktu best-effort,
//! OS boleh menggeser; jangan janji presisi ke user.

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Schedule {
    /// Menit dari tengah malam lokal 0..1440; None = tanpa jendela.
    pub window_start_min: Option<u16>,
    pub window_end_min: Option<u16>,
    pub wifi_only: bool,
    pub charging_only: bool,
}

impl Default for Schedule {
    fn default() -> Self {
        Self { window_start_min: None, window_end_min: None, wifi_only: false, charging_only: false }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ScheduleDecision {
    Run,
    WaitWindow,
    WaitWifi,
    WaitCharging,
}

/// Jendela boleh melewati tengah malam (mis. 01:00-05:00 biasa,
/// 23:00-05:00 wrap). start==end = sepanjang hari.
pub fn in_window(now_min: u16, start: u16, end: u16) -> bool {
    let (now, start, end) = (now_min % 1440, start % 1440, end % 1440);
    if start == end {
        true
    } else if start < end {
        now >= start && now < end
    } else {
        now >= start || now < end
    }
}

pub fn decide(s: Schedule, now_min: u16, on_wifi: bool, charging: bool) -> ScheduleDecision {
    if let (Some(start), Some(end)) = (s.window_start_min, s.window_end_min) {
        if !in_window(now_min, start, end) {
            return ScheduleDecision::WaitWindow;
        }
    }
    if s.wifi_only && !on_wifi {
        return ScheduleDecision::WaitWifi;
    }
    if s.charging_only && !charging {
        return ScheduleDecision::WaitCharging;
    }
    ScheduleDecision::Run
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn window_wrap_midnight() {
        assert!(in_window(23 * 60 + 30, 23 * 60, 5 * 60));
        assert!(in_window(4 * 60, 23 * 60, 5 * 60));
        assert!(!in_window(12 * 60, 23 * 60, 5 * 60));
        assert!(in_window(12 * 60, 60, 60));
    }
    #[test]
    fn wifi_and_charging_gates() {
        let s = Schedule { wifi_only: true, charging_only: true, ..Default::default() };
        assert_eq!(decide(s, 0, false, true), ScheduleDecision::WaitWifi);
        assert_eq!(decide(s, 0, true, false), ScheduleDecision::WaitCharging);
        assert_eq!(decide(s, 0, true, true), ScheduleDecision::Run);
    }
}
