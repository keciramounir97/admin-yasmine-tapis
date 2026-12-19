const CACHE='yasmine-admin-v1';
const FILES=['./','./index.html','./admin.js','./shared.js','./config.js','./styles.css','./admin.css','./fonts/cairo.ttf'];
self.addEventListener('install',event=>event.waitUntil(caches.open(CACHE).then(c=>c.addAll(FILES)).then(()=>self.skipWaiting())));
self.addEventListener('activate',event=>event.waitUntil((async()=>{for(const name of await caches.keys())if(name.startsWith('yasmine-admin-')&&name!==CACHE)await caches.delete(name);await self.clients.claim();})()));
self.addEventListener('fetch',event=>{const url=new URL(event.request.url);if(event.request.method!=='GET'||url.origin!==self.location.origin||url.pathname.startsWith('/api')||url.pathname.startsWith('/media'))return;event.respondWith(caches.match(event.request).then(c=>c||fetch(event.request)));});
