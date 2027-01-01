// Aucune phrase figée : deux conducteurs inventés, très différents, ne doivent pas lire les mêmes chiffres.
// Deux pages ouvertes, puis : node tests/commentaires.js http://127.0.0.1:8301 http://127.0.0.1:8302
//   DASHWATT_DONNEES=/tmp/a python3 demo/fabriquer.py --profil ville   (puis calcul/generer.py) ; idem dans /tmp/b avec --profil route
// Demande puppeteer-core et Chrome (CHROME=/chemin/vers/chrome).
const puppeteer = require('puppeteer-core');
// Les étiquettes courtes (« Pour 100 km ») se répètent, c'est normal. Parmi les phrases, seules constantes permises : des règles de calcul, dites comme telles.
const PERMIS = /trajets requis|estimation depuis|réserve à chaque borne|dernières journées à 100 km|accès hors ligne/i;
async function lire(nav, url) {
  const c = await nav.createBrowserContext(), g = await c.newPage(), textes = new Map();
  g.on('pageerror', e => { console.error('ERREUR', url, e.message); process.exitCode = 1; });
  await g.goto(url, {waitUntil: 'networkidle0'});
  for (const h of await g.evaluate(() => ['resume', ...[...document.querySelectorAll('section[data-court]:not([hidden])')].map(s => s.id)])) {
    await g.evaluate(async x => { location.hash = x; await new Promise(r => setTimeout(r, 250)); }, h);
    for (const t of await g.evaluate(x => [...(x === 'resume' ? document.querySelector('[data-vue=resume]') : document.getElementById(x)).querySelectorAll('.desc,.sous,.note,.depart li')]
      .filter(e => !e.hidden && !e.closest('[hidden],details')).map(e => e.textContent.trim().replace(/\s+/g, ' ')).filter(Boolean), h)) textes.set(`${h} | ${t}`, t);
  }
  await c.close(); return textes;
}
(async () => {
  const nav = await puppeteer.launch({executablePath: process.env.CHROME, args: ['--no-sandbox']}), [a, b] = [await lire(nav, process.argv[2]), await lire(nav, process.argv[3])];
  const figees = [...a].filter(([k, t]) => b.has(k) && t.length > 40 && /\d/.test(t) && !PERMIS.test(t));
  for (const [k] of figees) console.log('FIGÉE ?', k);
  console.log(`${a.size} et ${b.size} textes visibles, ${[...a.values()].reduce((n, t) => n + t.length, 0)} caractères ; ${figees.length} phrase(s) chiffrée(s) identique(s)`);
  if (figees.length) process.exitCode = 1;
  await nav.close();
})();
