# Kiwi Browser → Chromium 159 — status porting

Tanggal: 25 Desember 2026 (WITA). Target Nimda: Chromium 159 terbaru, MV2 dilepas (MV3 saja).

## Selesai tahap ini

- Repo privat `contact262/kiwi-browser` dibuat (fork GitHub dari repo publik tidak bisa privat,
  jadi isinya mirror-import branch upstream via workflow `import-upstream` di branch `main`;
  file `.github/workflows` upstream dibuang saat import karena GITHUB_TOKEN tidak boleh
  menulis workflow — workflow asli tetap ada di clone lokal/upstream).
- Branch: `kiwi` (default), `chromium` (subset murni 132), `chromium_132.0.6834.83`, `main`
  (workflow import/update), dan **`chromium-159`** baru.
- `chromium-159` ditarik via workflow `update-chromium-subset` (run 51639001074, success):
  subset file branch `chromium` diperbarui ke tag Chromium **159.0.8154.112**
  (Android stabil terbaru per 24 Des 2026) dengan sparse-checkout + rsync, meniru
  `update_chromium_files.yml` asli. `CHROMIUM_VERSION` = 159.0.8154.112.
- Atribusi Kiwi/Chromium dipertahankan (README/LICENSE upstream utuh di branch `kiwi`).

## Inventaris konflik (terukur, bukan dugaan)

Perbandingan tree 3-way (base `chromium` 132 vs `kiwi` vs `chromium-159`):

| Kategori | File |
|---|---:|
| Berubah di Kiwi dan di 159 (kandidat konflik) | 4.653 |
| Hanya Kiwi | 3.097 |
| Hanya upstream 159 | 1.862 |
| Kiwi menghapus, upstream mengubah | 1.008 |
| Tidak berubah | 987 |
| Sama di kedua sisi | 6 |

Kandidat konflik per direktori: chrome 1.561, third_party 1.446, extensions 403,
net 385, content 310, base 306, components 196, services 20, ui 18, remoting 7.

Merge percobaan langsung `kiwi` ← `chromium-159` (workflow `merge-inventory-159`,
run 51639396194) menghasilkan **7.032 file konflik** (chrome 2.483, third_party 2.077,
net 567, extensions 564, content 474, base 460, components 270, remoting 58, ui 45,
services 30) karena merge-base historisnya jauh lebih tua dari 132. Jadi porting
**tidak** dilakukan dengan merge/rebase buta dan **tidak** dengan strategy `ours`.

## Strategi porting berikutnya

1. Porting per direktori dengan 3-way file-level (base 132 subset sebagai acuan),
   mulai dari yang paling kecil/terisolasi: services, ui, remoting, components,
   lalu base, content, net, extensions (MV2 dibuang di sini), chrome, third_party.
2. File yang hanya berubah di upstream 159 diambil apa adanya; file hanya-Kiwi
   dipertahankan; kandidat konflik diselesaikan manual per file dengan melihat
   maksud patch Kiwi, bukan memenangkan satu sisi.
3. Hasil porting masuk branch `kiwi-159` di repo privat yang sama, per direktori
   per commit agar bisa diaudit/dibatalkan.

## Jalur build (riset: BUILD-ROUTES.md)

- Fleet Nimda + VM Muse gugur untuk build penuh (disk/RAM).
- Rekomendasi utama: VPS persisten 8 vCPU/≥16 GB/≥250 GB (±€14–23/bln) —
  incremental 2–20 menit, cocok untuk puluhan iterasi porting.
- Cadangan $0: GitHub Actions publik rantai 2 hop + sccache R2, build pertama
  ±9–11 jam wall-clock, incremental ±45–90 menit. Repo harus publik untuk itu,
  dan itu keputusan Nimda (dua akun sebelumnya suspend setelah repo publik).
- Kaggle ditolak (AUP non-ML). Larger runner GitHub hanya org Team/Enterprise.

Belum ada APK, belum ada klaim jalan. Gerbang akhir: build + tes HP Nimda.
