# Musik Ham — Aplikasi Musik PWA + Konversi YouTube → MP3

Satu paket utuh (same-origin): backend Python Flask + frontend PWA.
Frontend dan backend **sengaja satu layanan** — yt-dlp butuh proses server
yang hidup lama + ffmpeg, jadi **tidak cocok** untuk serverless
Vercel/Netlify (timeout pendek, tidak ada ffmpeg persisten).

## Fitur
- Tempel link YouTube → audio diunduh (yt-dlp) → diubah ke MP3 192 kbps (ffmpeg) → masuk perpustakaan, lengkap dengan judul, uploader, durasi, thumbnail. Link yang sama dua kali = dikenali sebagai duplikat.
- Upload MP3/M4A langsung (cadangan bila YouTube memblokir).
- Pemutar ala Spotify: play/pause, next/prev, seek, shuffle, repeat (off/all/one), volume.
- **Media Session API** → kontrol di layar kunci iPhone & AirPods (judul, artis, artwork, next/prev/seek).
- File MP3 disajikan dengan **HTTP Range** → seek jalan & putar latar belakang stabil di Safari iOS.
- Favorit & playlist sederhana (tersimpan di localStorage HP).
- **Putar offline**: tombol ⬇️ di tiap lagu menyimpan MP3 ke Cache Storage perangkat (`songs-v1`); service worker menyajikan `/songs/<file>` secara cache-first bila salinan ada. Metadata perpustakaan juga di-snapshot ke localStorage, jadi saat offline daftar lagu offline tetap tampil (filter "📥 Offline"). Dipilih Cache Storage (bukan IndexedDB-blob) karena service worker bisa menyajikan file cache langsung sebagai respons audio — putar & Media Session jalan apa adanya.
  ⚠️ Batas iOS: penyimpanan PWA **bisa dibersihkan Safari** bila aplikasi lama tidak dibuka atau penyimpanan HP penuh. Salinan offline tidak dijamin permanen seperti aplikasi App Store — unduh ulang bila hilang.
- PWA: bisa "Tambahkan ke Layar Utama" di iPhone, ikon sendiri, buka layar penuh. Service worker hanya men-cache shell aplikasi — **file MP3 tidak di-cache**.

## Jalan lokal
```bash
cd app
python3 -m venv .venv && source .venv/bin/activate   # atau pakai venv proyek yang sudah ada
pip install -r requirements.txt
# ffmpeg harus terpasang di sistem (apt install ffmpeg / brew install ffmpeg)
python server.py            # PORT default 8000
```
Buka `http://localhost:8000`. Di iPhone satu Wi-Fi: buka `http://<IP-komputer>:8000`.

Struktur data: `data/library.json` (daftar lagu) + `data/songs/` (file MP3).

## API
| Metode | Rute | Fungsi |
|---|---|---|
| GET | `/api/songs` | Daftar semua lagu |
| POST | `/api/add` `{url}` | Tambah dari link YouTube |
| POST | `/api/upload` (multipart `file`) | Upload MP3/M4A |
| DELETE | `/api/songs/<id>` | Hapus lagu + filenya |
| GET | `/songs/<file>` | File audio (dukungan Range/206) |
| GET | `/api/health` | Cek server hidup |

## Deploy (satu layanan, frontend+backend bersama)
Paket deploy sudah disiapkan: `Dockerfile`, `Procfile`, `render.yaml`.

- **Render / Railway / Fly.io**: buat Web Service dari repo ini memakai Dockerfile. Port mengikuti variabel `PORT`. Gunicorn timeout diset 900 detik karena konversi lagu panjang bisa lama.
- **VPS** (paling stabil): `docker build -t musik-ham . && docker run -p 8000:10000 -v musik-data:/app/data musik-ham`, taruh di belakang HTTPS (Caddy/Nginx). HTTPS **wajib** agar PWA + Media Session berfungsi penuh di iPhone.

### ⚠️ Batas jujur soal penyimpanan
Disk di tier gratis Render/Railway/Fly bersifat **ephemeral**: folder `data/`
(library.json + semua MP3) **hilang saat layanan restart atau redeploy**.
Solusinya salah satu: Persistent Disk (Render, berbayar), volume Fly.io,
atau VPS dengan volume seperti contoh di atas.

## ⚠️ Batas jujur soal YouTube
- YouTube sering **memblokir IP pusat data/server** dengan cek bot
  ("Sign in to confirm you're not a bot"). Bila itu terjadi, `/api/add`
  mengembalikan pesan error yang jelas — ini batas dari YouTube, bukan bug aplikasi.
  Solusi cadangan yang selalu jalan: **Upload MP3** dari HP.
  Solusi lain: jalankan backend di rumah/VPS dengan IP residensial, atau perbarui yt-dlp (`pip install -U yt-dlp`) karena blokir YouTube berubah-ubah.
- Aplikasi ini hanya untuk konten **milik sendiri / bebas lisensi / domain publik**.
  Mengunduh lagu komersial berhak cipta dari YouTube melanggar ketentuan YouTube & hak cipta.

## Pasang di iPhone
1. Buka alamat aplikasi di Safari.
2. Tombol Bagikan → **Tambahkan ke Layar Utama**.
3. Buka dari ikon "Musik Ham" → putar lagu → kunci layar: kontrol muncul di layar kunci.
