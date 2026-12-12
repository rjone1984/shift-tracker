const prefix = "pw-shift-tracker-";
const version = "26";
const cacheName = prefix + "standalone-v" + version;
const scope = new URL(self.registration.scope);
const shell = new URL("./index.html", scope);
const script = "./app.js?v=" + version;
const assets = [script, "./manifest.webmanifest", "./icon.svg"].map(path => new URL(path, scope).href);

self.addEventListener("install", event => {
  event.waitUntil((async () => {
    const cache = await caches.open(cacheName);
    await cache.addAll([shell.href, ...assets].map(url => new Request(url, {cache:"reload"})));
    const installed = await cache.match(shell.href);
    // Don't activate during a deploy if the server gave us a newer or older shell.
    if (!installed || !(await installed.text()).includes('src="' + script + '"')) {
      throw new Error("Shift Tracker offline files are from different releases");
    }
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter(name => name.startsWith(prefix) && name !== cacheName).map(name => caches.delete(name)));
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== scope.origin) return;
  if (request.mode === "navigate" && (url.pathname === shell.pathname || url.pathname === scope.pathname)) {
    event.respondWith((async () => {
      // Serve fresh HTML online, but keep the matching shell and script together offline.
      try {
        return await fetch(new Request(request, {cache:"no-cache"}));
      } catch {
        const cache = await caches.open(cacheName);
        return (await cache.match(shell.href)) || Response.error();
      }
    })());
  } else if (assets.includes(url.href)) {
    event.respondWith((async () => {
      const cache = await caches.open(cacheName);
      return (await cache.match(request)) || fetch(request);
    })());
  }
});
