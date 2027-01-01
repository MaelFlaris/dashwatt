// Copie de secours pour les zones sans réseau : la page et ses fichiers, gardés sur ce téléphone.
// Le réseau passe toujours d'abord. La copie ne sert que s'il ne répond pas, et s'efface dès que la session a expiré.
// etat.json n'y est jamais : un niveau de batterie ancien ne doit pas passer pour frais.
const NOM = 'secours-1';
let bloque = 0;                                   // dernier fichier resté sans réponse : les suivants n'attendent pas 8 s chacun
const patience = () => Date.now() - bloque < 60000 ? 800 : 8000;
const FICHIERS = /^\/(index\.html|style\.css|app\.js|(donnees|bornes|villes|codes|places|previsions|evenements|routes)\.json|icone\.svg|rues\/\d[\dAB]\d{3}\.json)?$/;
const cle = u => u.pathname === '/index.html' ? '/' : u.pathname;
async function demander(requete, k) {
  const r = await fetch(requete);
  if (r.type === 'opaqueredirect' || r.redirected || r.status === 401 || r.status === 403) await caches.delete(NOM);
  else if (r.ok && r.type === 'basic') { const c = await caches.open(NOM); await c.put(k, r.clone()).catch(() => {}); }      // plus de place : tant pis
  return r.status >= 500 ? await copie(k) || r : r;            // site en panne : comme sans réseau
}
async function copie(k) {
  const r = await (await caches.open(NOM)).match(k); if (!r) return null;
  const h = new Headers(r.headers); h.set('x-secours', '1');
  return new Response(r.body, {status: 200, headers: h});
}
addEventListener('install', e => { skipWaiting(); e.waitUntil(Promise.all(['/', '/style.css', '/app.js', '/donnees.json'].map(k => demander(k, k).catch(() => {})))); });
addEventListener('activate', e => e.waitUntil(caches.keys().then(L => Promise.all(L.filter(n => n !== NOM).map(n => caches.delete(n)))).then(() => clients.claim())));
// L'alerte de recharge, envoyée par le serveur (moteur/alerte.py). La suivante remplace la précédente.
addEventListener('push', e => {
  let m = {}; try { m = e.data.json(); } catch { /* message vide : le titre suffit */ }
  e.waitUntil(registration.showNotification(m.titre || 'Alerte de recharge', {body: m.texte || '', tag: 'recharge', renotify: true, icon: 'icone-180.png', lang: 'fr', timestamp: Date.now()}));
});
addEventListener('notificationclick', e => {
  e.notification.close();
  e.waitUntil(clients.matchAll({type: 'window'}).then(L => { const c = L.find(x => new URL(x.url).pathname === '/'); return c ? c.focus() : clients.openWindow('./'); }));
});
addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || !FICHIERS.test(u.pathname)) return;
  const k = cle(u), reseau = demander(e.request, k);
  e.waitUntil(reseau.catch(() => {}));
  let minuteur;
  const lent = new Promise(ok => { minuteur = setTimeout(() => copie(k).then(r => { if (r) { bloque = Date.now(); ok(r); } }), patience()); });
  e.respondWith(Promise.race([reseau.catch(async x => { const r = await copie(k); if (r) return r; throw x; }), lent]).finally(() => clearTimeout(minuteur)));
});
