// Service worker Musik Ham — ONLINE-ONLY.
// - Shell aplikasi: cache 'musik-ham-v2', network-first jatuh ke cache.
// - Audio TIDAK di-cache sama sekali: semua lagu streaming murni dari
//   jaringan, jadi tidak ada MP3 yang tersimpan di HP.
// - Katalog songs.json dan audio (raw.githubusercontent.com /
//   cdn.jsdelivr.net) selalu ke jaringan: tidak diintercept di sini.
// - Aktivasi menghapus semua cache lama, termasuk 'musik-ham-v1'
//   dan 'songs-v1' (bekas fitur offline).
const SHELL_CACHE = 'musik-ham-v2';
const SHELL = [
  '/',
  '/manifest.webmanifest',
  '/icons/icon-192.png',
  '/icons/icon-512.png',
  '/icons/apple-touch-icon.png'
];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(SHELL_CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(keys => Promise.all(
        keys.filter(k => k !== SHELL_CACHE).map(k => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET') return;

  // Katalog & audio selalu jaringan (streaming murni, tidak di-cache):
  // - beda origin (GitHub raw / jsDelivr) -> jangan intercept
  // - songs.json atau file audio apa pun -> jangan intercept
  if (url.origin !== self.location.origin) return;
  if (url.pathname.endsWith('songs.json')) return;
  if (url.pathname.startsWith('/songs/')) return;
  if (url.pathname.startsWith('/api/')) return;

  // Shell & aset se-origin lain: network-first, jatuh ke cache bila offline.
  e.respondWith(
    fetch(e.request)
      .then(res => {
        const copy = res.clone();
        caches.open(SHELL_CACHE).then(c => c.put(e.request, copy)).catch(() => {});
        return res;
      })
      .catch(() => caches.match(e.request, { ignoreSearch: true }))
  );
});
