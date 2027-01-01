// Ouvre chaque rubrique d'une page et cherche ce qui cloche : node tests/page.js URL [textes.json] [captures/]
// Demande puppeteer-core et Chrome (CHROME=/chemin/vers/chrome).
const puppeteer = require('puppeteer-core'), fs = require('fs');
const FAUTES = [/NaN|undefined|\bnull\b|Infinity|Invalid Date|\[object/, /(^|\s)-0(?![\d,.])/, /−−|--/, /(^|[^\d,.  ])(0|1) (trajets|recharges|jours|journées|mois \w+s|arrêts|heures|réseaux|semaines)\b/, /\$\{/, /  \d+ {2,}/];
(async () => {
  const [,, url, sortie, images] = process.argv, nav = await puppeteer.launch({executablePath: process.env.CHROME, args: ['--no-sandbox']}), g = await nav.newPage(), textes = {};
  let n = 0; const dire = (...m) => { n++; console.log(...m); };
  g.on('pageerror', e => dire('ERREUR', (e.stack || e.message).split('\n').slice(0, 2).join(' ')));
  await g.setBypassServiceWorker(true); await g.setViewport({width: 390, height: 844});
  await g.goto(url, {waitUntil: 'networkidle0'});
  if (new URL(g.url()).pathname === '/reglages') { textes.reglages = await g.evaluate(() => document.querySelector('#compte').innerText); console.log('page Réglages :', textes.reglages.replace(/\s+/g, ' ').slice(0, 300)); }
  else for (const h of await g.evaluate(() => ['resume', 'trajet', 'recharge', 'conso', 'donnees', ...[...document.querySelectorAll('section[data-court]:not([hidden])')].map(s => s.id)])) {
    await g.evaluate(async x => { location.hash = x; await new Promise(r => setTimeout(r, 200)); }, h);
    if (images) await g.screenshot({path: `${images}/${h}.png`, fullPage: true});
    const o = await g.evaluate(() => {
      const v = document.querySelector('.vue:not([hidden])'), large = document.documentElement.scrollWidth - innerWidth;
      const visible = v.innerText; v.querySelectorAll('details').forEach(d => { d.open = true; });
      const graphes = [...v.querySelectorAll('svg')].filter(s => s.getBoundingClientRect().width && /NaN|undefined|Infinity/.test(s.outerHTML)).map(s => s.id);
      const vides = [...v.querySelectorAll('.carte')].filter(c => c.getBoundingClientRect().height > 0 && !c.innerText.trim() && !c.querySelector('svg,input')).length;
      const coupes = [...v.querySelectorAll('svg text')].filter(t => { const a = t.getBoundingClientRect(), b = t.closest('svg').getBoundingClientRect(); return a.width && (a.left < b.left - 3 || a.right > b.right + 3); }).map(t => t.textContent);
      const tout = v.innerText; v.querySelectorAll('details').forEach(d => { d.open = false; });
      return {visible, tout, large, graphes, vides, coupes};
    });
    textes[h] = o.tout;
    if (o.large > 1) dire(h, 'déborde de', o.large, 'px');
    if (o.graphes.length) dire(h, 'graphique faux :', o.graphes.join());
    if (o.vides) dire(h, o.vides, 'carte vide');
    if (o.coupes.length) dire(h, 'texte coupé au bord :', o.coupes.slice(0, 4).join(' | '));
    for (const f of FAUTES) for (const l of o.tout.split('\n')) if (f.test(l)) dire(h, 'FAUTE', f.source.slice(0, 20), '|', l.slice(0, 160));
  }
  if (sortie) fs.writeFileSync(sortie, JSON.stringify(textes, null, 1));
  console.log(n ? `${n} à reprendre` : 'rien à reprendre', '—', Object.keys(textes).length, 'pages');
  await nav.close(); process.exitCode = n ? 1 : 0;
})();
