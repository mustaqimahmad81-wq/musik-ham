// Service worker Musik Ham.
// - Shell aplikasi: cache 'musik-ham-v1', network-first jatuh ke cache.
// - Lagu offline: cache 'songs-v1' (diisi HANYA saat pengguna menekan
//   "Unduh untuk offline"). Untuk /songs/<file>: CACHE-FIRST bila salinan
//   offline ada -> lagu tetap bisa diputar tanpa internet. Bila belum ada
//   salinan, request diteruskan ke jaringan apa adanya (termasuk Range)
//   dan TIDAK otomatis di-cache (menghemat penyimpanan).
// - API (/api/) tidak pernah di-cache.
const SHELL_CACHE = 'musik-ham-v1';
const SONGS_CACHE = 'songs-v1';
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
        keys.filter(k => k !== SHELL_CACHE && k !== SONGS_CACHE).map(k => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET') return;
  if (url.pathname.startsWith('/api/')) return; // API selalu jaringan

  // Lagu: cache-first dari salinan offline.
  if (url.pathname.startsWith('/songs/')) {
    e.respondWith(
      caches.open(SONGS_CACHE)
        .then(cache => cache.match(url.pathname, { ignoreSearch: true }))
        .then(hit => hit || fetch(e.request)) // belum offline -> jaringan (Range tetap jalan)
        .catch(() => fetch(e.request))
    );
    return;
  }

  // Shell & aset lain: network-first, jatuh ke cache bila offline.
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
