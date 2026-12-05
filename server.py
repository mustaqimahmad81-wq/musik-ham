#!/usr/bin/env python3
"""Aplikasi Musik Ham — backend Flask.

Satu layanan menyajikan:
- Frontend PWA (folder public/) di /
- API lagu di /api/...
- File MP3 di /songs/<file> dengan dukungan HTTP Range (seek + background play iOS)

Konversi YouTube -> MP3 memakai yt-dlp + ffmpeg.
Hanya untuk konten milik sendiri / bebas lisensi.
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory, abort

BASE = Path(__file__).resolve().parent
PUBLIC_DIR = BASE / "public"
DATA_DIR = BASE / "data"
SONGS_DIR = DATA_DIR / "songs"
LIBRARY_FILE = DATA_DIR / "library.json"
import shutil
# yt-dlp butuh PATH/DIR ffmpeg+ffprobe, bukan sekadar nama "ffmpeg"
# (memberi nama saja membuat postprocessing gagal: "ffprobe and ffmpeg not found").
_ffmpeg_bin = os.environ.get("FFMPEG_PATH") or shutil.which("ffmpeg") or "/usr/bin/ffmpeg"
FFMPEG = str(Path(_ffmpeg_bin).parent) if Path(_ffmpeg_bin).name == "ffmpeg" else _ffmpeg_bin

SONGS_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)
if not LIBRARY_FILE.exists():
    LIBRARY_FILE.write_text("[]", encoding="utf-8")

_lock = threading.Lock()

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 200 * 1024 * 1024  # 200 MB upload


# ---------- library helpers ----------
def load_library():
    try:
        return json.loads(LIBRARY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_library(lib):
    LIBRARY_FILE.write_text(json.dumps(lib, ensure_ascii=False, indent=2), encoding="utf-8")


def public_song(entry):
    return {
        "id": entry["id"],
        "video_id": entry.get("video_id"),
        "title": entry.get("title") or "Tanpa judul",
        "artist": entry.get("artist") or "",
        "duration": entry.get("duration"),  # detik, boleh None
        "thumbnail": entry.get("thumbnail") or "",
        "file": f"/songs/{entry['filename']}",
        "source_url": entry.get("source_url") or "",
        "added_at": entry.get("added_at") or "",
    }


# ---------- YouTube helpers ----------
YT_ID_RE = re.compile(r"(?:youtube\.com/(?:watch\?[^#]*v=|shorts/|live/|embed/|v/)|youtu\.be/|music\.youtube\.com/watch\?[^#]*v=)([A-Za-z0-9_-]{11})")
BARE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def extract_video_id(url):
    if not url:
        return None
    url = url.strip()
    if BARE_ID_RE.match(url):
        return url
    m = YT_ID_RE.search(url)
    return m.group(1) if m else None


def run_ytdlp(args, timeout=600):
    """Jalankan yt-dlp sebagai modul Python dari interpreter yang sama."""
    cmd = [sys.executable, "-m", "yt_dlp"] + args
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


# YouTube sering menolak "pintu" (player client) bawaan dari alamat IP pusat
# data ("Failed to extract any player response" / cek bot). Pintu lain sering
# tetap terbuka dari IP yang sama, jadi konversi mencoba beberapa pintu
# bergantian sampai ada yang berhasil.
PLAYER_CLIENTS = ["android_vr", "tv", "ios", "web_safari", "mweb", "android", "web"]


def client_args(client):
    return ["--extractor-args", f"youtube:player_client={client}"] if client else []


def friendly_ytdlp_error(stderr):
    s = (stderr or "").lower()
    if "sign in to confirm" in s or "bot" in s or "failed to extract any player response" in s:
        return ("YouTube memblokir unduhan dari alamat IP server ini (cek bot) — "
                "semua pintu akses sudah dicoba dan tetap ditolak. "
                "Coba lagi nanti, pakai server/IP lain, atau pakai Upload MP3 sebagai cadangan.")
    if "private video" in s or "video unavailable" in s or "removed" in s:
        return "Video tidak tersedia (privat, dihapus, atau dibatasi wilayah)."
    if "age" in s and "sign in" in s:
        return "Video dibatasi umur dan butuh login — tidak bisa diunduh dari server ini."
    if "timed out" in s or "timeout" in s:
        return "Koneksi ke YouTube kehabisan waktu. Coba lagi."
    tail = (stderr or "").strip().splitlines()
    detail = tail[-1][:300] if tail else "tidak ada rincian"
    return f"Gagal mengunduh dari YouTube: {detail}"


# ---------- API ----------
@app.get("/api/songs")
def api_songs():
    with _lock:
        lib = load_library()
    return jsonify({"songs": [public_song(e) for e in lib]})


@app.post("/api/add")
def api_add():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    if not url:
        return jsonify({"error": "Tempel dulu link YouTube-nya."}), 400
    video_id = extract_video_id(url)
    if not video_id:
        return jsonify({"error": "Link itu bukan link YouTube yang valid. Contoh: https://www.youtube.com/watch?v=xxxxxxxxxxx"}), 400

    with _lock:
        lib = load_library()
        for e in lib:
            if e.get("video_id") == video_id:
                return jsonify({"song": public_song(e), "duplicate": True,
                                "message": "Lagu ini sudah ada di perpustakaan."})

    canonical = f"https://www.youtube.com/watch?v={video_id}"

    # 1) Ambil metadata dulu — coba tiap pintu (player client) sampai berhasil
    info = None
    chosen_client = None
    last_info_error = ""
    for client in PLAYER_CLIENTS:
        try:
            info_proc = run_ytdlp(["--dump-single-json", "--no-playlist", "--no-warnings",
                                    *client_args(client), canonical], timeout=120)
        except subprocess.TimeoutExpired:
            last_info_error = "timeout"
            continue
        if info_proc.returncode != 0:
            last_info_error = info_proc.stderr or ""
            continue
        try:
            info = json.loads(info_proc.stdout)
            chosen_client = client
            break
        except Exception:
            last_info_error = "Info video dari YouTube tidak bisa dibaca."
            continue
    if info is None:
        if last_info_error == "timeout":
            return jsonify({"error": "Koneksi ke YouTube kehabisan waktu saat membaca info video. Coba lagi."}), 504
        return jsonify({"error": friendly_ytdlp_error(last_info_error)}), 502

    title = info.get("title") or video_id
    artist = info.get("uploader") or info.get("channel") or ""
    duration = info.get("duration")
    thumbnail = info.get("thumbnail") or ""

    # 2) Unduh audio terbaik -> MP3 192 kbps via ffmpeg.
    #    Pintu yang berhasil di langkah info dicoba pertama, lalu pintu lain.
    out_template = str(SONGS_DIR / f"{video_id}.%(ext)s")
    dl_clients = [chosen_client] + [c for c in PLAYER_CLIENTS if c != chosen_client]
    dl_proc = None
    last_dl_error = ""
    for client in dl_clients:
        try:
            dl_proc = run_ytdlp([
                "-f", "bestaudio/best",
                "--extract-audio", "--audio-format", "mp3", "--audio-quality", "192K",
                "--ffmpeg-location", FFMPEG,
                "--no-playlist", "--no-warnings",
                *client_args(client),
                "-o", out_template,
                canonical,
            ], timeout=900)
        except subprocess.TimeoutExpired:
            return jsonify({"error": "Proses unduh/ubah terlalu lama (batas 15 menit). Coba video yang lebih pendek."}), 504
        if dl_proc.returncode == 0:
            break
        last_dl_error = dl_proc.stderr or ""
    if dl_proc is None or dl_proc.returncode != 0:
        return jsonify({"error": friendly_ytdlp_error(last_dl_error)}), 502

    mp3_path = SONGS_DIR / f"{video_id}.mp3"
    if not mp3_path.exists():
        return jsonify({"error": "Unduhan selesai tapi file MP3 tidak terbentuk. Coba lagi."}), 502

    entry = {
        "id": uuid.uuid4().hex[:12],
        "video_id": video_id,
        "title": title,
        "artist": artist,
        "duration": duration,
        "thumbnail": thumbnail,
        "filename": mp3_path.name,
        "source_url": canonical,
        "added_at": datetime.now(timezone.utc).isoformat(),
    }
    with _lock:
        lib = load_library()
        lib = [e for e in lib if e.get("video_id") != video_id]
        lib.insert(0, entry)
        save_library(lib)
    return jsonify({"song": public_song(entry), "duplicate": False, "message": "Berhasil ditambahkan."}), 201


ALLOWED_UPLOAD = {".mp3", ".m4a"}


@app.post("/api/upload")
def api_upload():
    f = request.files.get("file")
    if f is None or not f.filename:
        return jsonify({"error": "Pilih dulu file MP3/M4A-nya."}), 400
    ext = Path(f.filename).suffix.lower()
    if ext not in ALLOWED_UPLOAD:
        return jsonify({"error": "Format file harus .mp3 atau .m4a."}), 400

    stem = re.sub(r"[^A-Za-z0-9 _\-]", "", Path(f.filename).stem).strip() or "lagu"
    filename = f"upload-{int(time.time())}-{stem.replace(' ', '_')}{ext}"
    dest = SONGS_DIR / filename
    f.save(dest)
    if dest.stat().st_size == 0:
        dest.unlink(missing_ok=True)
        return jsonify({"error": "File yang diunggah kosong."}), 400

    # Durasi via ffprobe bila ada; gagal pun tidak apa-apa.
    duration = None
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "json", str(dest)],
            capture_output=True, text=True, timeout=30)
        duration = round(float(json.loads(probe.stdout)["format"]["duration"]))
    except Exception:
        duration = None

    entry = {
        "id": uuid.uuid4().hex[:12],
        "video_id": None,
        "title": stem,
        "artist": "Upload sendiri",
        "duration": duration,
        "thumbnail": "",
        "filename": filename,
        "source_url": "",
        "added_at": datetime.now(timezone.utc).isoformat(),
    }
    with _lock:
        lib = load_library()
        lib.insert(0, entry)
        save_library(lib)
    return jsonify({"song": public_song(entry), "message": "File berhasil diunggah."}), 201


@app.delete("/api/songs/<song_id>")
def api_delete(song_id):
    with _lock:
        lib = load_library()
        target = next((e for e in lib if e["id"] == song_id), None)
        if target is None:
            return jsonify({"error": "Lagu tidak ditemukan."}), 404
        lib = [e for e in lib if e["id"] != song_id]
        save_library(lib)
    (SONGS_DIR / target["filename"]).unlink(missing_ok=True)
    return jsonify({"ok": True, "message": "Lagu dihapus."})


# ---------- static + media ----------
@app.get("/songs/<path:filename>")
def serve_song(filename):
    # send_from_directory + conditional=True -> dukungan HTTP Range (206)
    return send_from_directory(SONGS_DIR, filename, conditional=True, mimetype="audio/mpeg")


@app.get("/")
def index():
    return send_from_directory(PUBLIC_DIR, "index.html")


@app.get("/<path:path>")
def static_files(path):
    candidate = PUBLIC_DIR / path
    if candidate.is_file():
        return send_from_directory(PUBLIC_DIR, path)
    abort(404)


@app.get("/api/health")
def health():
    return jsonify({"ok": True})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    app.run(host="0.0.0.0", port=port, threaded=True)
