//! Probe lokal: GET Range ke server uji, validasi lewat core.
//! Pakai: range_probe <host> <port> <path> <start> <end_exclusive> <total>
//! Exit 0 hanya bila verdict Accept dan byte diterima = panjang range.
use std::io::{Read, Write};
use std::net::TcpStream;

use kiwi_download_core::range::{validate_range_response, RangeVerdict};

fn main() {
    let a: Vec<String> = std::env::args().collect();
    let (host, port, path) = (&a[1], &a[2], &a[3]);
    let start: u64 = a[4].parse().unwrap();
    let end: u64 = a[5].parse().unwrap();
    let total: u64 = a[6].parse().unwrap();
    let mut s = TcpStream::connect(format!("{host}:{port}")).unwrap();
    let req = format!(
        "GET {path} HTTP/1.1\r\nHost: {host}\r\nRange: bytes={}-{}\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n",
        start,
        end - 1
    );
    s.write_all(req.as_bytes()).unwrap();
    let mut raw = Vec::new();
    s.read_to_end(&mut raw).unwrap();
    let split = raw.windows(4).position(|w| w == b"\r\n\r\n").unwrap();
    let head = String::from_utf8_lossy(&raw[..split]).to_string();
    let body = &raw[split + 4..];
    let status: u16 = head.split_whitespace().nth(1).unwrap().parse().unwrap();
    let header = |name: &str| {
        head.lines().skip(1).find_map(|l| {
            let (k, v) = l.split_once(':')?;
            k.trim().eq_ignore_ascii_case(name).then(|| v.trim().to_string())
        })
    };
    let verdict = validate_range_response(
        status,
        header("content-range").as_deref(),
        header("content-encoding").as_deref(),
        start,
        end,
        Some(total),
    );
    println!("status={status} verdict={verdict:?} body={}", body.len());
    match verdict {
        RangeVerdict::Accept { .. } if body.len() as u64 == end - start => {}
        _ => std::process::exit(1),
    }
}
