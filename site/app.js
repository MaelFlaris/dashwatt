'use strict';
const $ = s => document.querySelector(s);
// Fabriquer un format coûte cent fois plus que s'en servir : chacun est gardé. Un tiers du temps de dessin partait là-dedans.
const formats = [], f = (n, d = 0) => typeof n === 'number' ? (formats[d] ??= new Intl.NumberFormat('fr-FR', {minimumFractionDigits: d, maximumFractionDigits: d})).format(n) : n.toLocaleString('fr-FR');
const formatsDate = {}, dateFr = (d, o) => isNaN(d) ? 'Invalid Date' : (formatsDate[JSON.stringify(o)] ??= new Intl.DateTimeFormat('fr-FR', o)).format(d).replace(/(^|\s)1(?=\s\p{L})/u, (_, a) => `${a}1er`);
// Tout texte venu des données passe par ici avant d'entrer dans du HTML.
const esc = x => String(x).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const duree = m => `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')}`;
const el = (p, t, a = {}, txt) => {
  const e = document.createElementNS('http://www.w3.org/2000/svg', t);
  for (const k in a) e.setAttribute(k, a[k]);
  if (txt !== undefined) e.textContent = txt;
  p.appendChild(e); return e;
};
const table = (tetes, lignes) => `<table><thead><tr>${tetes.map(t => `<th scope="col">${t}</th>`).join('')}</tr></thead><tbody>` +
  lignes.map(l => `<tr>${l.map(x => `<td>${x}</td>`).join('')}</tr>`).join('') + '</tbody></table>';
// La bulle reste dans l'écran, au-dessus du doigt sur téléphone.
const placer = (ev, txt) => { const b = $('#bulle'); b.textContent = txt; b.style.display = 'block';
  const r = b.getBoundingClientRect(), dessous = ev.clientY + 14;
  b.style.left = Math.max(6, Math.min(ev.clientX + 12, innerWidth - r.width - 6)) + 'px';
  b.style.top = (ev.pointerType === 'touch' || dessous + r.height > innerHeight ? Math.max(6, ev.clientY - r.height - 18) : dessous) + 'px'; };
const bulle = (e, txt) => {
  e.addEventListener('pointermove', ev => placer(ev, txt)); e.addEventListener('pointerdown', ev => placer(ev, txt));
  e.addEventListener('pointerleave', () => { $('#bulle').style.display = 'none'; });
};
function axes(s, X, Y, xs, ys, g, bas) {
  ys.forEach(y => { el(s, 'line', {x1: g[0], x2: g[1], y1: Y(y), y2: Y(y), class: 'grille-l'});
    el(s, 'text', {x: g[0] - 8, y: Y(y) + 4, 'text-anchor': 'end'}, y.toLocaleString('fr-FR')); });
  xs.forEach(x => el(s, 'text', {x: X(x), y: bas, 'text-anchor': 'middle'}, x));
}

// Les graphiques sont dessinés à la largeur de l'écran : jamais de défilement de côté.
const etroit = () => matchMedia('(max-width:640px)').matches;
const cadre = () => etroit() ? [34, 350] : [42, 706];
const sous = (v, m) => `${v}<br><span class="sous">${m}</span>`;
const marge = ([a, b], d = 0) => f(a, d) === f(b, d) ? f(a, d) : `${f(a, d)} à ${f(b, d)}`;       // jamais « 2 à 2 »
let distance = 400, saison = null;      // saison : celle du moment, puis celle qu'on choisit
const enHiver = D => D.voyage.hiver && [11, 0, 1].includes(new Date(D.genere_le).getMonth());

window.reportError ??= e => console.error(e);             // absente des navigateurs d'avant 2022
let aDessiner = {};
const vueOuverte = () => document.querySelector('.vue:not([hidden])').dataset.vue;
function dessiner(vue) {
  const f = aDessiner[vue];
  if (!f) return;
  delete aDessiner[vue];
  const v = $(`.vue[data-vue="${vue}"]`); v.querySelector('.rate')?.remove();
  // une erreur de dessin n'est pas une panne de réseau : le dire sur la rubrique, garder le reste, et la laisser visible aux contrôles
  try { f(); } catch (e) { reportError(e); v.insertAdjacentHTML('afterbegin', '<p class="carte alerte rate">Une partie de cette rubrique n\'a pas pu s\'afficher. Les autres ne sont pas touchées.</p>'); }
  insecables($(`.vue[data-vue="${vue}"]`));
}
// Chaque rubrique ouvre sur son sous-menu ; chaque sujet a sa page. Tout vient des attributs de <section> : groupe, nom court, description.
// Une page sans données (hidden) n'est pas proposée.
const ANCIENS = {autonomie: 's-annonce'};                     // adresses d'avant
const visee = () => location.hash.slice(1);
const ancreVisee = () => ANCIENS[visee()] || visee();
// Position déjà autorisée et rien de tapé : les bornes proches s'affichent seules. Sinon rien n'est demandé avant un appui sur le bouton.
let dejaIci = false;
function bornesDici() {
  if (dejaIci || $('#i-ville').value || !navigator.permissions) return;
  navigator.permissions.query({name: 'geolocation'}).then(p => { if (p.state !== 'granted' || $('#i-ville').value || visee() !== 's-bornes') return; dejaIci = true; $('#i-ville').value = ICI; chercherBornes(); }).catch(() => {});
}
// La tuile de chaque page, dans le sous-menu : [chiffre, unité, phrase, dessin]. Une comparaison n'y est que si elle est établie ; sinon la description fixe reste.
function reperes(D) {
  const R = {}; if (!D) return R;
  const dire = (id, g) => { try { const x = g(); if (x && !/NaN|undefined|null|Infinity/.test(x.join(' '))) R[id] = x; } catch { /* donnée absente : description fixe */ } };
  const date = m => new Date(2000, +m.slice(0, 2) - 1, 15), mois = m => dateFr(date(m), {month: 'long'}), en = m => `en ${mois(m)}`, der = L => L[L.length - 1], J = D.journal || [], C = D.calendrier;
  const court = j => `${+j.slice(8)}/${+j.slice(5, 7)}`;         // 2026-12-31 : 31/12
  const B = (L, axe) => barres(L, 150, 74) + (axe ? `<span class="axe">${axe}</span>` : ''), parMois = (L, v, dit, axe) => B(L.map((m, i) => [L.length > 4 ? dateFr(date(m.mois), {month: 'narrow'}) : dateFr(date(m.mois), {month: 'short'}), v(m), `${mois(m.mois)} : ${dit(m)}`, i === L.length - 1]), axe);
  // la batterie de maintenant, tant que la voiture n'est pas en charge : ce qu'il en resterait, et jusqu'où elle mène
  dire('s-calcul', () => { const E = D.etat, c = E.conso[0], L = (E.niveau > 60 ? [40, 80, 120, 160] : E.niveau > 30 ? [20, 40, 60, 80] : [10, 20, 30, 40]).map(k => [k, Math.max(0, E.niveau - k * c / 100)]), [k, r] = L[1]; return [f(r), '%', `Après ${k} km, départ à ${E.niveau} %`, B(L.map((x, i) => [x[0], x[1], `après ${x[0]} km : ${f(x[1])} %`, i === 1]), '% restants selon les km')]; });
  dire('s-portee', () => { const E = D.etat, r = D.calcul.recent, [km, x, y] = r ? r.map(c => 100 * E.niveau / c) : E.km; return [f(km), 'km', `Sans recharge, à ${E.niveau} % de batterie`, B([['min.', Math.min(x, y), `minimum estimé : ${f(Math.min(x, y))} km`], ['moyen', km, `moyenne : ${f(km)} km`, 1], ['max.', Math.max(x, y), `maximum estimé : ${f(Math.max(x, y))} km`]])]; });
  dire('s-long', () => { const S = D.voyage.distances.find(x => x.distance === 300).saisons, froid = S.hiver && enHiver(D), L = froid ? S.hiver : S.chaud, m = L.reduce((a, b) => b.min_total < a.min_total ? b : a); return [m.v, 'km/h', `Vitesse optimale sur 300 km${froid ? ', en hiver' : ''}`, B(L.map(x => [x.v, x.min_total, `${x.v} km/h : ${dureeM(x.min_total)}, ${pluriel(x.arrets, 'arrêt')}`, x === m]), 'minutes selon la vitesse')]; });
  dire('s-vrais', () => { const {x, med} = ecartVrai(D.vrais.voyages); return [`${med < 0 ? '−' : '+'}${f(Math.abs(med))}`, '%', `de durée par rapport au calcul, sur ${x.length} voyages`]; });
  dire('s-ecarts', () => { const e = der(ecarts); return e ? [f(e.reel), '%', `consommés sur ${e.km} km, dernière étape`, B([['prévu', e.prevu, `prévu : ${f(e.prevu)} %`], ['réel', e.reel, `réel : ${f(e.reel)} %`, 1]], '% de batterie')] : null; });
  dire('s-limites', () => [f(100 * D.comptes.km_trajets / D.comptes.km), '%', 'des kilomètres enregistrés']);
  dire('s-retro', () => [f(D.retro.mediane, 1), '% d\'écart', `Écart médian sur ${pluriel(D.retro.n, 'trajet')}`]);
  dire('s-vitesse', () => { const c = v => D.vitesse.courbe.find(x => x.v === v).c; return [f(c(120)), '% aux 100 km', `À 120 km/h${D.provisoire?.vitesse ? ', valeur par défaut' : ', plus de 15 °C'}`, B([50, 70, 90, 110, 120].map(v => [v, c(v), `${v} km/h : ${f(c(v))} % aux 100 km`, v === 120]), 'selon la vitesse en km/h')]; });
  // la même comparaison que dans la page : la longueur où l'effet du froid est établi, sinon le dire
  dire('s-temperature', () => { for (const [k, nom] of [['courts', 'Moins de 5 km'], ['moyens', '5 à 20 km']]) { const T = D.temperature.filter(x => x[k]), a = T[0], b = T.length && T.reduce((p, q) => q[k].c < p[k].c ? q : p);
      if (a && a !== b && a[k].bas > b[k].haut) return [`× ${f(a[k].c / b[k].c, 1)}`, '', `${nom}, ${a.lo} à ${a.hi} °C`, B(T.slice(0, 5).map((t, i) => [`${f(t.temp)}°`, t[k].c, `${t.lo} à ${t.hi} °C : ${f(t[k].c)} % aux 100 km`, !i]), '% aux 100 km selon la température')]; }
    return ['—', '', "Pas d'écart significatif"]; });
  dire('s-bref', () => { const c = D.etat.conso, k = x => (100 - D.voyage.reserve) / x * 100; return [f(k(c[0])), 'km', `De 100 à ${D.voyage.reserve} %, base ${derniersJours(D).replace(/^vos /, '')}`]; });
  dire('s-usage', () => { const p = g => 100 * J.filter(g).length / J.length, a = p(x => x[1] < 5), b = p(x => x[1] >= 5 && x[1] < 20), c = p(x => x[1] >= 20); return J.length > 20 ? [f(a), '%', 'des trajets : moins de 5 km', B([['< 5', a, 'moins de 5 km', 1], ['5-20', b, '5 à 20 km'], ['> 20', c, '20 km et plus']], '% des trajets selon les km')] : null; });
  dire('s-mois', () => { const M = D.mois.filter(m => m.tous).slice(-4), m = der(M); return [f(m.tous.c), '% aux 100 km', `Tous les trajets, ${en(m.mois)}`, parMois(M, x => x.tous.c, x => `${f(x.tous.c)} % aux 100 km`)]; });
  dire('s-repete', () => { const [r, bas] = D.repete.rapport; return bas > 1 ? [`× ${f(r, 1)}`, '', 'Même trajet, par temps froid', B(D.repete.groupes.map((g, i) => { const c = 100 * g.points[0] / D.repete.km, n = g.nom.match(/\d+/g); return [n.length > 1 ? `${n[0]}-${n[1]}°` : `${/^Moins/.test(g.nom) ? '<' : '>'} ${n[0]}°`, c, `${g.nom} : ${f(c)} % aux 100 km`, !i]; }), '% aux 100 km selon la température')] : null; });
  dire('s-annonce', () => { const m = D.annonce.mois.filter(x => x.haut).pop(); return [f(m.reel[0]), 'km réels', `Pour 100 %, ${en(m.mois)}`, B([['affichés', m.haut, `affichés : ${f(m.haut)} km`], ['réels', m.reel[0], `réels : ${f(m.reel[0])} km`, 1]])]; });
  dire('s-ann-mois', () => { const M = D.annonce.mois.filter(x => x.haut).slice(-4), m = der(M); return [f(m.haut), 'km affichés', `Pour 100 %, ${en(m.mois)}`, M.length > 1 ? parMois(M, x => x.haut, x => `${f(x.haut)} km affichés`) : '']; });
  dire('s-temps', () => D.charge.min_10_80 ? [f(minutesBorne(D, 10, 80)), 'min', 'De 10 à 80 %, durée habituelle', B([50, 60, 70, 80].map(a => [a, minutesBorne(D, 10, a), `de 10 à ${a} % : ${f(minutesBorne(D, 10, a))} min`, a === 80]), 'minutes selon le niveau visé en %')] : null);
  reglerPrix(D);
  dire('s-essence', () => { const K = D.capacites_kwh.map(c => D.bilan.points / D.bilan.km * c / (1 - D.charge.perte)), k = (K[0] + K[1]) / 2; return k ? [f((mesLitres * monEssence / K[0] + mesLitres * monEssence / K[1]) / 2, 2), '€ le kWh', 'Seuil d\'équilibre avec l\'essence', B([['essence', mesLitres * monEssence, `essence : ${f(mesLitres * monEssence, 1)} € aux 100 km`], ['électrique', k * prixBorne(D), `${nomVoiture(D)}, ${auPrix(D)} : ${f(k * prixBorne(D), 1)} € aux 100 km`, 1]], '€ aux 100 km')] : null; });
  dire('s-prix', () => { reglerPrix(D); const L = coutParMois(D).filter((q, i, T) => q.connu || i && i < T.length - 1), z = der(L); return z.connu ? [euros(z.kwh * monPrix), '€', `Estimation, ${mois(z.m.slice(5) + '/' + z.m.slice(0, 4))}${z.m === moisEnCours(D) ? ' (en cours)' : ''}`, L.length > 1 ? barresCout(L.slice(-4), 150, 74) : ''] : null; });
  dire('s-prise', () => { const a = avecPrise(D, joursUtilises(D), 2.3, maPrise[1]), c = coutPrise(D, a, maPrise[0]); return [f(100 * (a.roules - a.ko.size) / a.roules), '% des jours', 'Prise domestique suffisante', B([['bornes', c.tout, `bornes uniquement : ${f(c.tout)} € par mois`], ['prise', c.ici, `avec une prise : ${f(c.ici)} € par mois`, 1]], '€ par mois')]; });
  dire('s-factures', () => [f(prixBorne(D), 2), '€ le kWh', `Tarif moyen payé${D.prix.source === 'france' ? ' en France' : ''}`, D.factures.pays.length > 1 ? B(D.factures.pays.slice(0, 3).map(x => [esc(x.pays), 100 * x.prix, `${x.pays} : ${f(x.prix, 2)} € le kWh`, x.pays === 'France']), 'centimes par kWh') : '']);
  dire('s-aout', () => [f(D.aout.eur), '€', `Recharges sur ${f(D.aout.km)} km`, B([['essence', D.aout.km * mesLitres / 100 * monEssence, `à l'essence : ${f(D.aout.km * mesLitres / 100 * monEssence)} €`], ['électrique', D.aout.eur, `payé sur les bornes : ${f(D.aout.eur)} €`, 1]])]);
  dire('s-habitudes', () => { const H = D.sessions.habitudes; const L = D.sessions.liste.filter(x => x.km).slice(-4); return [`${f(H.de)} → ${f(H.a)}`, '%', `Recharge habituelle, tous les ${f(H.km)} km`, L.length > 1 ? B(L.map((x, i) => ['', x.km, `recharge du ${court(x.jour)}, après ${f(x.km)} km`, i === L.length - 1]), `km avant les ${L.length} dernières recharges`) : '']; });
  dire('s-arrets', () => { const L = arretsCourts(D), m = milieu(L.map(x => x.arret)), p = milieu(L.map(x => x.prevu)); return L.length < 8 ? null : [f(m), 'min', `Durée médiane sur ${L.length} arrêts`, B([['prévu', p, `prévu : ${f(p)} min`], ['réel', m, `réel : ${f(m)} min`, 1]])]; });
  dire('s-charge', () => D.charge.min_10_80 ? [f(D.charge.min_10_80), 'min', 'Durée minimale de 10 à 80 %', B([['habituel', minutesBorne(D, 10, 80), `habituel : ${f(minutesBorne(D, 10, 80))} min`], ['minimum', D.charge.min_10_80, `minimum : ${f(D.charge.min_10_80)} min`, 1]])] : null);
  dire('s-capacite', () => { const m = capaciteMesuree(D); return m.bon ? [f((m.bas + m.haut) / 2, 1), 'kWh', 'Capacité utile mesurée'] :
    D.capacite?.coherent ? [f((D.capacite.bas + D.capacite.haut) / 2, 1), 'kWh', 'Capacité utile mesurée'] :
    [`${f(D.capacites0[0])} à ${f(D.capacites0[1])}`, 'kWh', 'Capacité utile estimée', B(D.capacites0.map((k, i) => [i ? 'max.' : 'min.', k, `${f(k)} kWh`]))]; });
  dire('s-soin', () => { const [a, b, c] = D.soin.temps; return [f(b), '%', 'du temps entre 20 et 80 %', B([['< 20', a, 'sous 20 %'], ['20-80', b, 'entre 20 et 80 %', 1], ['> 80', c, 'au-dessus de 80 %']])]; });
  dire('s-dernier', () => { const T = D.annonce.trajet, P = T.points, a = P[0], z = der(P), L = (T.tranches || []).slice(0, 7); return [f(z.km), 'km', `Batterie : ${a.n} → ${z.n} %`, L.length > 1 ? B(L.map(t => [f(t.a), t.pts, `du km ${f(t.de)} au km ${f(t.a)} : ${f(t.pts)} % de batterie`, 1]), '% de batterie selon les km') : '']; });
  dire('s-journal', () => [f(J.length), J.length > 1 ? 'trajets' : 'trajet', `${f(D.bilan.km)} km enregistrés`, B([2, 1, 0].map(k => { const jour = n => { const d = new Date(J[0][0] + 'T12:00'); d.setDate(d.getDate() - n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; }, a = jour(7 * k + 6), z = jour(7 * k), n = J.filter(x => x[0] >= a && x[0] <= z).length; return [court(a), n, `du ${court(a)} au ${court(z)} : ${pluriel(n, 'trajet')}`, !k]; }), 'trajets par semaine')]);
  dire('s-grandes', () => { const K = new Map(); J.forEach(x => K.set(x[0], (K.get(x[0]) || 0) + x[1])); const G = [...K].filter(x => x[1] >= 100), L = G.slice(0, 3).reverse(); return G.length ? [f(G.length), `journée${G.length > 1 ? 's' : ''}`, `De 100 km et plus`, B(L.map((x, i) => [court(x[0]), x[1], `le ${court(x[0])} : ${f(x[1])} km`, i === L.length - 1]), 'km par journée')] : null; });
  dire('s-calendrier', () => { const n = C.km.length, non = new Set(C.inconnu), L = C.km.slice(-7); return L.some((_, i) => non.has(n - L.length + i)) ? null : [f(L.reduce((a, b) => a + b, 0)), 'km', L.length > 1 ? `${L.length} derniers jours` : "Aujourd'hui", B(L.map((k, i) => { const d = new Date(C.debut + 'T12:00'); d.setDate(d.getDate() + n - L.length + i); return [dateFr(d, {weekday: 'narrow'}), k, `${dateFr(d, {weekday: 'long'})} : ${f(k)} km`, 1]; }), 'km par jour')]; });
  dire('s-records', () => { const R = extremes(D); return R.loin ? [f(R.loin.km), 'km', 'Distance maximale sans recharge', D.sessions.habitudes?.km ? B([['habituel', D.sessions.habitudes.km, `habituel : ${f(D.sessions.habitudes.km)} km entre deux recharges`], ['record', R.loin.km, `record : ${f(R.loin.km)} km`, 1]]) : ''] : null; });
  dire('s-annee', () => { const A = D.annee, P = A.points, au = n => kmAuJour(P, n), W = A.avant;
    const debut = m => Math.round((new Date(A.an, m, 1, 12) - new Date(A.an, 0, 1, 12)) / 864e5), T = [0, 3, 6, 9].filter(m => debut(m) < der(P)[0]).map((m, i, L) => [['janv.', 'avril', 'juil.', 'oct.'][i], au(debut(m + 3)) - au(debut(m)), `${['janvier à mars', 'avril à juin', 'juillet à septembre', 'octobre à décembre'][i]} : ${f(au(debut(m + 3)) - au(debut(m)))} km`, i === L.length - 1]);
    if (T.length > 1) return [f(A.km), 'km', `En ${A.an}${A.fini ? '' : ', à ce jour'}, par trimestre`, B(T)];
    const k = W && kmAuJour(W.points, der(P)[0]); return [f(A.km), 'km', `En ${A.an}, à ce jour`, W ? B([[W.an, k, `${W.an}, à la même date : ${f(k)} km`], [A.an, A.km, `${A.an} : ${f(A.km)} km`, 1]]) : '']; });
  dire('s-telephone', () => { const n = gardes().length; return [n || 'Aucun', n > 1 ? 'réglages' : 'réglage', 'Enregistré sur cet appareil']; });
  dire('s-semaine', () => { const S = D.semaine, G = S.part; return G == null ? null : [JOURS[G].replace(/^./, l => l.toUpperCase()), '', `Plus de journées au-delà de ${S.long_km} km`, B(S.jours.map((x, i) => [JOURS[i][0].toUpperCase(), 100 * x.long / x.n, `${JOURS[i]} : ${f(100 * x.long / x.n)} % des journées dépassent ${S.long_km} km`, i === G]), '% des journées')]; });
  dire('s-heures', () => { const K = D.heures.creneaux, l = K[D.heures.lent], v = Math.min(...K.map(x => x.min)); return l ? [`+${f(100 * (l.min / v - 1))}`, '%', `de temps entre ${l.de} h et ${l.a} h`, B(K.map(x => [`${x.de} h`, x.min, `de ${x.de} h à ${x.a} h : ${f(x.min)} min pour ${f(D.heures.km)} km`, x === l]), `minutes pour ${f(D.heures.km)} km`)] : null; });
  dire('s-km', () => { const m = der(D.usage.mois), v = x => x.km + x.manque; return [f(v(m)), 'km', `${m.incomplet ? 'Minimum ' : ''}${en(m.mois)}, environ ${f(D.usage.compteur.an)}/an`.replace(/^e/, 'E'), parMois(D.usage.mois.slice(-4), v, x => `${x.incomplet ? 'au moins ' : ''}${f(v(x))} km`)]; });
  return R;
}
// --- ce que le téléphone garde ---
const GARDES = {recents: 'Destinations récentes', maison: 'Maison', route: 'Dernier trajet cherché', trajet: 'Trajet en cours', but: 'Arrivée voulue', gps: 'Waze ou Google Maps', sansPeage: 'Éviter les péages', chargement: 'Chargement', moinsArrets: "Moins d'arrêts", ecarts: 'Prévu et réel', prix: 'Prix et essence', essence: 'Prix et essence', prise: 'Prise à la maison', kwh: 'kWh de vos factures'};
const gardes = () => { try { return [...new Set(Object.keys(localStorage).map(k => GARDES[k] || 'Autres réglages'))]; } catch { return []; } };
async function telephone() {
  if (document.activeElement !== $('#i-maison')) $('#i-maison').value = maison;
  const G = gardes(); let o = 0, n = 0;
  try { for (const nom of await caches.keys()) { const c = await caches.open(nom); for (const r of await c.keys()) { n++; o += (await (await c.match(r)).blob()).size; } } } catch { /* pas de copie sur ce navigateur */ }
  $('#tel-cases').innerHTML = cases([['Réglages', f(G.length), G.length ? esc(G.join(', ')) : 'aucun'], ['Copie hors ligne', n ? `${f(o / 1e6, 1)} Mo` : 'aucune', n ? `${pluriel(n, 'fichier')}, accès hors ligne` : 'créée à la prochaine visite']]);
  insecables($('#s-telephone'));
}
// « Maison » : une commune ou une adresse, vérifiée comme une destination, gardée ici seulement.
async function noterMaison(q) {
  const dit = $('#maison-dit'); q = q.trim();
  const garder = v => { maison = v; try { if (v) localStorage.setItem('maison', v); else localStorage.removeItem('maison'); } catch { /* sans mémoire */ } $('#i-maison').value = v; accueil(); telephone(); };
  if (!q) { garder(''); dit.textContent = 'Supprimé.'; return; }
  dit.textContent = 'Recherche…';
  try { await listes(); } catch { dit.textContent = 'Liste des communes indisponible. Réessayez.'; return; }
  if (!adresse(q) && sansCommune(q)) { dit.textContent = `Dans quelle commune ? Écrivez par exemple « ${q}, Lyon ».`; return; }
  const v = adresse(q) ? null : chercheVille(q)[0]; if (!v && !adresse(q)) { dit.textContent = `Commune introuvable : ${q}.`; return; }
  garder(v ? nomVille(v) : q); dit.textContent = 'Enregistré.';
}
$('#f-maison').onsubmit = e => { e.preventDefault(); noterMaison($('#i-maison').value); };
{ let t = 0; $('#i-maison').oninput = () => { clearTimeout(t); t = setTimeout(() => { const q = $('#i-maison').value; if (q.length > 1) listes().then(() => proposer('#villes-maison', chercheVille(q), q)).catch(() => {}); }, 250); }; }
async function oublier() { try { localStorage.clear(); sessionStorage.clear(); } catch { /* navigation privée */ } await oublierCopie(); }
async function oublierCopie() { try { for (const n of await caches.keys()) await caches.delete(n); } catch { /* sans copie */ } }
{ const b = $('#tel-effacer'); let sur = 0;
  // deux appuis : les kWh notés à la main ne se retrouvent pas
  b.onclick = async () => { if (!sur) { b.textContent = 'Confirmer la suppression'; sur = setTimeout(() => { sur = 0; b.textContent = 'Supprimer de cet appareil'; }, 5000); return; }
    clearTimeout(sur); b.disabled = true; await oublier(); location.reload(); };
  $('#tel-sortir').onclick = () => { location.href = 'reglages#compte'; }; }
// Dans toutes les rubriques : le nom d'abord, puis la description et les titres, enfin le texte de la page.
const MOTS = {'s-essence': 'co2 carbone écologie pollution thermique', 's-route': 'itinéraire destination autoroute péage waze maps', 's-portee': 'autonomie rayon distance', 's-annonce': 'autonomie compteur', 's-bornes': 'station chargeur ionity tesla', 's-temperature': 'hiver été chauffage', 's-repete': 'hiver température', 's-prix': 'coût budget argent',
  's-prise': 'maison domicile garage', 's-capacite': 'usure vieillissement santé kwh', 's-soin': 'usure vieillissement santé', 's-arrets': 'attente durée pause', 's-journal': 'export excel liste', 's-telephone': 'maison domicile déconnexion quitter mot de passe confidentialité', 's-heures': 'bouchons circulation', 's-annee': 'bilan 2026 kilométrage', 's-km': 'kilométrage compteur'};
// Les pages où l'on fait quelque chose n'ont pas de chiffre à montrer : un dessin prend la place.
const DESSINS = {'s-route': 'M5 21L9 3h6l4 18M12 6v3M12 12v3M12 18v3', 's-bornes': 'M13 2L5 13h6l-1 9 8-12h-6z', 'attendre': 'M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0-18 0M12 7v5l3.500 2'};
function pagesPour(q) {
  const M = nu(q).split(/[^a-z0-9]+/).filter(m => m.length > 1 || /\d/.test(m)); if (!M.length) return [];
  const mot = (t, m) => (' ' + nu(t)).split(/[^a-z0-9]+/).some(x => x.startsWith(m));
  return [...document.querySelectorAll('.vue>section[data-court]')].filter(x => !x.hidden).map(x => { const T = [x.dataset.court, `${x.dataset.dit} ${x.dataset.groupe} ${MOTS[x.id] || ''} ${[...x.querySelectorAll('h2,h3,label')].map(h => h.textContent).join(' ')}`, x.textContent];
    const R = M.map(m => T.findIndex(t => mot(t, m))); return R.includes(-1) ? null : {x, rang: Math.max(...R)}; }).filter(Boolean).sort((a, b) => a.rang - b.rang).filter((r, i) => i < (r.rang < 2 ? 8 : 5)).map(r => r.x);
}
function chercherPage(n, q) {
  const vide = nu(q).trim().length < 2, L = vide ? [] : pagesPour(q), u = n.querySelector('.trouve');
  n.classList.toggle('cherchant', !vide); u.hidden = !L.length; n.querySelector('[role=status]').textContent = vide ? '' : L.length ? '' : 'Aucune page trouvée. Essayez un autre mot.';
  u.innerHTML = L.map(x => `<li><a class="carte" href="#${x.id}"><b>${x.dataset.court}</b><span class="sous">${x.closest('.vue').dataset.nom}</span></a></li>`).join(''); insecables(u);
}
function pages() {
  const v = document.querySelector('.vue:not([hidden])'), S = [...v.querySelectorAll(':scope>section[data-court]')], libres = S.filter(x => !x.hidden), ici = libres.find(x => x.id === ancreVisee());
  S.forEach(x => x.classList.toggle('ici', x === ici));
  document.body.dataset.page = ici ? 'sujet' : S.length ? 'menu' : 'accueil';
  const tape = v.querySelector('.cherche input'), avant = tape && [tape.value, tape === document.activeElement];      // la page se redessine à chaque relevé : la recherche en cours reste
  v.querySelectorAll(':scope>.sous-menu,:scope>.fil,:scope>.suite').forEach(x => x.remove());
  document.title = `${(ici || v).dataset[ici ? 'court' : 'nom']} · DashWatt`;
  if (!S.length) return;
  if (!ici) {
    const R = reperes(donnees), n = document.createElement('nav'); n.className = 'sous-menu'; n.setAttribute('aria-label', v.dataset.nom);
    n.innerHTML = `<h2>${v.dataset.nom}</h2>` + [...new Set(libres.map(x => x.dataset.groupe))].map(g => `<h3>${g}</h3><ul class="n${libres.filter(x => x.dataset.groupe === g).length}">${libres.filter(x => x.dataset.groupe === g).map(x => { const r = R[x.id];
      return `<li><a class="carte t${r ? '' : ' simple'}" href="#${x.id}"><b>${x.dataset.court}</b>${r ? `<span class="t-v">${r[0]}<small> ${r[1]}</small></span><span class="sous">${r[2]}</span>${r[3] || ''}` : `${DESSINS[x.id] ? `<svg class="dessin" viewBox="0 0 24 24" aria-hidden="true"><path d="${DESSINS[x.id]}"/></svg>` : `<span class="sous">${x.dataset.dit}</span>`}`}</a></li>`; }).join('')}</ul>`).join('');
    n.querySelector('h2').insertAdjacentHTML('afterend', '<label class="cherche"><input type="search" aria-label="Chercher une page" autocomplete="off" enterkeyhint="search" placeholder="Chercher une page : prix, froid…"></label><ul class="trouve" hidden></ul><p class="sous" role="status"></p>');
    v.prepend(n); insecables(n); const i = n.querySelector('.cherche input'); i.oninput = () => chercherPage(n, i.value); i.onkeydown = e => { if (e.key === 'Enter') n.querySelector('.trouve a')?.click(); };
    if (avant?.[0]) { i.value = avant[0]; chercherPage(n, i.value); if (avant[1]) i.focus(); } return;
  }
  if (ici.id === 's-bornes') bornesDici();
  if (ici.id === 's-telephone') telephone();
  const fil = document.createElement('nav'), suite = document.createElement('nav'), k = libres.indexOf(ici), lien = (x, sens) => x ? `<a href="#${x.id}" class="${sens}">${x.dataset.court}</a>` : '';
  fil.className = 'fil'; fil.setAttribute('aria-label', 'Sous-menu');
  fil.innerHTML = `<a class="retour" href="#${v.dataset.vue}">${v.dataset.nom}</a><span class="freres">${libres.filter(x => x.dataset.groupe === ici.dataset.groupe).map(x => `<a href="#${x.id}"${x === ici ? ' aria-current="page"' : ''}>${x.dataset.court}</a>`).join('')}</span>`;
  suite.className = 'suite'; suite.setAttribute('aria-label', 'Pages voisines'); suite.innerHTML = lien(libres[k - 1], 'avant') + lien(libres[k + 1], 'apres');
  v.prepend(fil); v.append(suite);
}
// Trois panneaux sur la même échelle : un mois se compare au même type de trajet, jamais au mélange.
function moisParMois(mois) {
  const s = $('#g-mpm'), M = mois.slice(-12), noms = [['courts', 'Moins de 5 km'], ['moyens', '5 à 20 km'], ['longs', 'Plus de 20 km']];
  const vus = M.flatMap(m => noms.map(([k]) => m[k]).filter(Boolean));
  s.style.display = vus.length ? '' : 'none';
  if (!vus.length) { $('#mpm-note').textContent = 'Pas encore assez de trajets par mois.'; return; }
  const [g0, g1] = cadre(), h = [34, 200], ecart = etroit() ? 10 : 24, l = (g1 - g0 - 2 * ecart) / 3, pas = l / M.length;
  const max = Math.ceil(Math.max(...vus.map(c => c.haut)) / 20) * 20, Y = c => h[1] - c / max * (h[1] - h[0]);
  const saut = Math.ceil((etroit() ? 17 : 24) / pas), b2 = Math.min(6, pas * .36), dits = [];
  noms.forEach(([k, nom], i) => {
    const x0 = g0 + i * (l + ecart), X = j => x0 + (j + .5) * pas;
    el(s, 'text', {x: x0, y: 14, class: 'fort'}, nom);
    for (let y = 0; y <= max; y += 20) { el(s, 'line', {x1: x0, x2: x0 + l, y1: Y(y), y2: Y(y), class: 'grille-l'});
      if (!i) el(s, 'text', {x: g0 - 8, y: Y(y) + 4, 'text-anchor': 'end'}, y); }
    M.forEach((m, j) => { const c = m[k], court = m.mois.slice(0, 2);
      if ((M.length - 1 - j) % saut === 0) el(s, 'text', {x: X(j), y: 218, 'text-anchor': 'middle'}, court);
      if (c) { el(s, 'rect', {x: X(j) - b2, y: Y(c.haut), width: 2 * b2, height: Y(c.bas) - Y(c.haut), rx: 3, fill: 'var(--serie)', 'fill-opacity': .32});
        el(s, 'circle', {cx: X(j), cy: Y(c.c), r: Math.min(3, b2), fill: 'var(--serie)'}); }
      bulle(el(s, 'rect', {x: X(j) - pas / 2, y: h[0], width: pas, height: h[1] - h[0], fill: 'transparent'}),
        `${nom}, ${m.mois} : ` + (c ? `${f(c.c)} % aux 100 km (entre ${f(c.bas)} et ${f(c.haut)}), ${pluriel(c.n, 'trajet')}` : 'moins de 5 trajets ou de 5 journées')); });
    const P = M.filter(m => m[k]), b = P[P.length - 1], a = P[P.length - 2];
    if (a) dits.push([nom.toLowerCase(), a, b, k, b[k].bas > a[k].haut ? 'hausse' : b[k].haut < a[k].bas ? 'baisse' : null]);
  });
  el(s, 'text', {x: g1, y: 234, 'text-anchor': 'end'}, 'mois');
  const nets = dits.filter(d => d[4]);
  $('#mpm-note').textContent = nets.length ? nets.map(([n, a, b, k, sens]) => `${n[0].toUpperCase() + n.slice(1)} : ${f(b[k].c)} % en ${moisEcrit(b.mois)}, ${sens === 'hausse' ? 'contre' : 'au lieu de'} ${f(a[k].c)} en ${moisEcrit(a.mois)}.`).join(' ') : dits.length ? "Pas d'écart significatif sur 2 mois." : '';
}

// Ce qui change en même temps que la consommation. Pas de part attribuée à chaque cause : selon la méthode, le froid seul allait de −11 à +12 points.
function causesDuMois(D) {
  const G = new Map(); for (const x of D.journal || []) if (x[4] && x[6] !== null) { const m = x[0].slice(5, 7) + '/' + x[0].slice(0, 4); if (!G.has(m)) G.set(m, []); G.get(m).push(x); }
  const M = [...G].filter(([, T]) => T.length >= 15 && new Set(T.map(x => x[0])).size >= 5).slice(0, 4).reverse().map(([mois, T]) => { const km = T.reduce((s, x) => s + x[1], 0);      // le journal va du plus récent au plus ancien
    return {mois, temp: T.reduce((s, x) => s + x[1] * x[6], 0) / km, v: km / T.reduce((s, x) => s + x[1] / x[4], 0), long: km / T.length}; });
  $('#mois-causes').hidden = M.length < 2; if (M.length < 2) return;
  const a = M[M.length - 2], b = M[M.length - 1], nom = (m, o) => dateFr(new Date(+m.slice(3), +m.slice(0, 2) - 1, 15), {month: o}), froid = a.temp - b.temp >= 2, doux = b.temp - a.temp >= 2, vite = b.v / a.v >= 1.15, lent = b.v / a.v <= .87;
  $('#causes-dit').textContent = `En ${nom(b.mois, 'long')}, par rapport à ${nom(a.mois, 'long')} : ${froid ? 'plus froid' : doux ? 'plus doux' : 'même température'}, et ${vite ? 'une conduite plus rapide' : lent ? 'une conduite plus lente' : 'à peu près la même vitesse'}.${
(froid || doux) && (vite || lent) ? ' Part de chaque facteur non mesurable.' : ''}`;
  const t = (titre, c, u, d = 0) => `<div class="carte t"><h4>${titre}</h4><p class="t-v">${f(b[c], d)}<small> ${u}</small></p><p class="sous">${f(a[c], d)} en ${nom(a.mois, 'long')}</p>${barres(M.map((m, i) => [nom(m.mois, 'short'), m[c], `${nom(m.mois, 'long')} : ${f(m[c], d)} ${u}`, i === M.length - 1]), 150, 74)}</div>`;
  $('#causes').innerHTML = t('Température', 'temp', '°C') + t('Vitesse moyenne', 'v', 'km/h') + t('Trajet moyen', 'long', 'km');
}
addEventListener('beforeprint', () => Object.keys(aDessiner).forEach(dessiner));

function rendre(D) {
  resserrer(D);
  saison ??= enHiver(D) ? 'hiver' : 'chaud';
  document.querySelectorAll('svg[id]').forEach(s => { if (!s.dataset.h || s.id === 'g-profil' || s.id === 'g-carte') return; s.replaceChildren(); s.setAttribute('viewBox', `0 0 ${etroit() || 'demi' in s.dataset ? 360 : 720} ${s.dataset.h}`); });
  const B = D.bilan, V = D.vitesse, C = D.charge, F = D.factures, U = D.usage;
  const a = v => V.courbe.find(x => x.v === v);

  $('#modele').textContent = [D.voiture?.marque, D.voiture?.nom].filter(Boolean).join(' ');
  { const c = $('#lien-compte'), ok = D.jeton?.etat === 'ok'; c.textContent = ok ? 'Compte connecté' : 'Se connecter'; c.classList.toggle('coupe', !ok); }
  $('#periode').textContent = `${pluriel(B.trajets, 'trajet')} et ${f(B.km)} km mesurés, du ${B.debut} au ${B.fin}`;
  { const P = D.provisoire, L = P ? [P.vitesse && !P.lent || P.route || P.moyenne ? 'consommation' : '', P.charge ? 'recharge' : ''].filter(Boolean) : [], z = $('#provisoire');
    z.hidden = !L.length; z.textContent = `Valeurs par défaut : ${L.join(' et ')}`; }

  const act = D.controles.filter(c => c.gravite === 'action');
  $('#alerte').innerHTML = act.length ? `<div class="carte alerte">${act.map(c => `<p><b>${esc(c.titre)}.</b> ${
    esc(c.detail).replace(/(~\/\S+\.sh)/, '<code>$1</code>')}</p>`).join('')}</div>` : '';

  const W = D.voyage, H = W.hiver, res = W.reserve, plein = `de 100 à ${res} %`;
  const habituel = C.min_10_80 && Math.round(minutesBorne(D, 10, 80));
  $('#tuiles').innerHTML = [
    // l'autonomie du moment ; la moyenne de toutes les saisons, elle, est trop belle en hiver
    ...(D.etat && D.etat.conso ? [[`${f((100 - res) * 100 / D.etat.conso[0])} km`, `${plein}, base ${derniersJours(D).replace(/^vos /, '')} (intervalle : ${marge([(100 - res) * 100 / D.etat.conso[2], (100 - res) * 100 / D.etat.conso[1]])} km)`, 's-annonce']]
      : [[`${f(B.autonomie)} km`, `${plein}, base tous les trajets (intervalle : ${marge(B.autonomie_marge)} km)`, 's-usage']]),
...(D.aout ? [[`${marge(D.aout.eur_100)} €`, `aux 100 km, plus long voyage facturé (${f(D.aout.km)} km)`, 's-aout']] : []),
    ...(H && !H.publie ? [[`+${f(100 * (H.facteur - 1))} %`, `de consommation en hiver, trajets de 5 km et plus (intervalle : +${f(100 * (H.bas - 1))} à +${f(100 * (H.haut - 1))} %)`, 's-temperature']] : []),
    ...(habituel ? [[`${habituel} min`, `de 10 à 80 % sur borne rapide (minimum : ${C.min_10_80} min)`, 's-charge']] : []),
  ].map(([v, l, vue]) => `<a class="carte tuile" href="#${vue}"><div class="v">${v}</div><div class="l">${l}</div></a>`).join('');

  try { septJours(D); } catch (e) { reportError(e); }
  // --- en pratique : chaque phrase n'apparaît que si les données la soutiennent ---
  // [rubrique, ce qu'il faut retenir, les deux chiffres qui le montrent] ; les marges sont dans la rubrique.
  const conseils = [], A = D.annonce, froid = enHiver(D), nomMois = m => dateFr(new Date(+m.slice(3), +m.slice(0, 2) - 1, 1), {month: 'long'});
  { const c = D.mois.filter(x => x.courts), d = c[c.length - 1], e = c[0];
    if (froid && d && d !== e && d.courts.bas > e.courts.haut) conseils.push(['s-usage', 'Trajets courts par temps froid',
      `Moins de 5 km : ${f(e.courts.c)} % aux 100 km en ${nomMois(e.mois)}, ${f(d.courts.c)} % en ${nomMois(d.mois)}.`]); }
  if (A) {
    const lu = n => { const x = A.annoncee.find(q => q[0] === n); return x && [x[1], A.reelle[0] * n / 100, A.reelle[2] * n / 100]; };
    const [p, m] = [lu(100), lu(40)], z = (A.mois || []).filter(x => x.haut).pop();      // le dernier mois : l'écart change avec le froid
    if (p && p[0] > p[2]) conseils.push(['s-annonce', 'Autonomie affichée surestimée',
      (z && z.haut > z.reel[2] ? `En ${nomMois(z.mois)}, pour 100 % : ${f(z.haut)} km affichés, ${f(z.reel[0])} km réels.` : `Pour 100 % : ${f(p[0])} km affichés, ${f(p[1])} km réels.`) + (m && Math.abs(m[0] / m[1] - 1) < .15 ? ' Affichage fiable sous 50 %.' : '')]);
  }
  const P0 = D.provisoire || {};
  if (P0.vitesse && !P0.lent || P0.charge) conseils.push([P0.vitesse && !P0.lent ? 's-vitesse' : 's-charge', 'Valeurs par défaut', [P0.vitesse && !P0.lent ? `Vitesse : ${manqueVitesse(D)}.` : '', P0.charge ? 'Recharge : une recharge rapide requise (20 à 80 %).' : ''].filter(Boolean).join(' ')]);
  if (!P0.vitesse && !P0.charge) { const l = W.distances.find(x => x.distance === 400).saisons[froid ? 'hiver' : 'chaud'], oui = l.filter(x => x.gain && x.gain[1] > 0), non = l.filter(x => x.gain && x.gain[1] <= 0);
    if (oui.length) { const x = oui[oui.length - 1];
      conseils.push(['s-long', `Long trajet${froid ? ' en hiver' : ''} : ${x.v} km/h conseillé`, `Sur 400 km : ${x.gain[0]} min de moins qu'à ${l[0].v} km/h, arrêts compris.` +
        (non.length ? ` Au-delà : gain non significatif, recharge à ${non[non.length - 1].eur_c} € au lieu de ${x.eur_c} €.` : '')]); }
    else if (non.length) { const x = non[non.length - 1];
      conseils.push(['s-long', `Long trajet${froid ? ' en hiver' : ''} : gain non significatif à vitesse élevée`,
        `Sur 400 km, ${x.v} km/h au lieu de ${l[0].v} : de ${f(Math.abs(x.gain[1]))} min de plus à ${f(x.gain[2])} min de moins, ${x.eur_c} € de recharge au lieu de ${l[0].eur_c} €.`]); } }
  if (C.min_10_80 && C.min_80_100 > .6 * C.min_10_80) conseils.push(['s-charge', 'Borne rapide : 80 % maximum conseillé', `De 80 à 100 % : ${C.min_80_100} min, contre ${C.min_10_80} min de 10 à 80 %.`]);
  if (D.garee && D.garee.haut * 7 < 3) conseils.push(['s-soin', "Perte à l'arrêt", `${f(D.garee.points)} % sur ${f(D.garee.jours)} jours.`]);
  $('#conseils').innerHTML = conseils.map(([vue, titre, x]) => `<li><a href="#${vue}"><b>${titre}</b><span class="sous">${x}</span></a></li>`).join('');

  // Chaque rubrique n'est dessinée qu'à sa première ouverture : voir dessiner().
  aDessiner = {};
  aDessiner.conso = () => {
    annonce(D.annonce);
  // --- vitesse ---
  { const Z = D.vitesse_hiver, x = Z && a(Z.v), d = x && Z.c - x.c, r = V.rapides, sur = Z && Math.abs(d) < .1 * x.c;
    const c110 = a(110), c90 = a(90), P = D.provisoire?.vitesse; $('#vit-qui').textContent = P ? 'valeurs par défaut' : 'votre voiture';
    expliquer('#vit-desc', P ? D.provisoire.lent ? 'Inclut des valeurs par défaut : requis, 50 km à plus de 80 km/h.' : `Valeurs par défaut : ${manqueVitesse(D)}.` :
      `À 110 km/h, ${f(c110.c)} % aux 100 km, contre ${f(c90.c)} à 90.${r.km < 200 ? ` Marge large : peu de données au-dessus de ${r.seuil} km/h.` : ''}`, P ? D.voiture?.connue ? 'Valeurs par défaut : EV Database, e-208 de 50 kWh.' : 'Valeurs par défaut : EV Database, ramenées à votre batterie. Votre voiture peut différer.' : `${pluriel(V.n, 'trajet')} à plus de ${V.seuil} °C uniquement. Vitesse moyennée sur 2 minutes.`); }
  { const s = $('#g-vitesse'), g = cadre(), h = [12, 278];
    const X = v => g[0] + v / 130 * (g[1] - g[0]), Y = c => h[1] - Math.min(c, 100) / 100 * (h[1] - h[0]);
    axes(s, X, Y, etroit() ? [0, 30, 60, 90, 120] : [0, 20, 40, 60, 80, 100, 120], [0, 25, 50, 75, 100], g, 296);
    el(s, 'text', {x: g[1], y: 314, 'text-anchor': 'end'}, 'km/h (pour un trajet : moyenne)');
    el(s, 'text', {x: g[0] + 4, y: h[0] + 14}, '% de batterie aux 100 km');
    const pt = V.courbe;
    el(s, 'path', {fill: 'var(--bande)', d: 'M' + pt.map(p => `${X(p.v)},${Y(p.haut)}`).join('L') + 'L' +
      [...pt].reverse().map(p => `${X(p.v)},${Y(p.bas)}`).join('L') + 'Z'});
    V.trajets.forEach(p => bulle(el(s, 'circle', {cx: X(p.v), cy: Y(p.c), r: 4, fill: 'var(--doux)', 'fill-opacity': .75, class: 'cerne'}),
      `Trajet de ${f(p.km, 1)} km à ${p.v} km/h de moyenne : ${f(p.c)} % aux 100 km`));
    el(s, 'path', {fill: 'none', stroke: 'var(--serie)', 'stroke-width': 2, d: 'M' + pt.map(p => `${X(p.v)},${Y(p.c)}`).join('L')});
    pt.forEach(p => bulle(el(s, 'circle', {cx: X(p.v), cy: Y(p.c), r: 11, fill: 'transparent'}),
      `${p.v} km/h : ${f(p.c)} % aux 100 km (entre ${f(p.bas)} et ${f(p.haut)})`));
  }
  $('#t-vitesse').innerHTML = table(['Vitesse tenue', '% aux 100 km', `Autonomie ${plein}`, 'kWh aux 100 km'],
    V.courbe.filter(p => [50, 80, 90, 100, 110, 120].includes(p.v)).map(p => [`${p.v} km/h`, sous(`${f(p.c)} %`, marge([p.bas, p.haut])), sous(`${p.autonomie} km`, marge(p.autonomie_marge)), marge(p.kwh)]));

  parts(D.longueurs);
  $('#lon-cases').innerHTML = cases(D.longueurs.filter(l => l.conso).map(l => [l.nom[0].toUpperCase() + l.nom.slice(1), `${f(l.conso.c)} %`, marge([l.conso.bas, l.conso.haut])]));
  temperature(D.temperature, D.depart); attente(D);
  repete(D.repete);

  $('#longueurs').innerHTML = table(['Trajet', 'Vitesse moyenne', '% aux 100 km', `Autonomie ${plein}`],
    D.longueurs.map(l => [sous(l.nom, `${pluriel(l.n, 'trajet')}, ${f(l.km)} km`), `${l.v} km/h`, ...(l.conso ? [sous(`${f(l.conso.c)} %`, marge([l.conso.bas, l.conso.haut])), /^moins/.test(l.nom) ? '—' : `${f(100 * (100 - res) / l.conso.c)} km`] : ['—', '—'])]));

  const cel = x => x ? `${f(x.c)} %<br><span class="sous">${marge([x.bas, x.haut])}</span>` : '—';
  $('#t-mois').innerHTML = table(['Mois', 'Moins de 5 km', '5 à 20 km', 'Plus de 20 km', 'Tous'],
    D.mois.slice(-12).map(m => [sous(m.mois, `${pluriel(m.n, 'trajet')}, ${f(m.km)} km`), cel(m.courts), cel(m.moyens), cel(m.longs), cel(m.tous)]));
  moisParMois(D.mois); causesDuMois(D);

  };
  aDessiner.trajet = () => {
  route(D);
  calculateur(D);
  ouvrirPortee();
  vraisVoyages(D.vrais);
  $('#cal-dit0').textContent = D.provisoire?.moyenne ? 'Consommation par défaut.' : `D'après ${D.calcul.recent ? derniersJours(D) : `vos ${pluriel(B.trajets, 'trajet')}`} : ${f((D.calcul.recent || D.calcul.mixte)[0])} % aux 100 km.`;
  retro(D);
  // --- voyage ---
  expliquer('#voy-desc', D.provisoire?.vitesse || D.provisoire?.charge ? 'Inclut des valeurs par défaut.' : '', `Départ à 100 %, ${W.reserve} % de réserve à chaque borne et à l'arrivée. ${W.fixe} min ajoutées par arrêt, bornes supposées disponibles.`);
  $('#distances').innerHTML = W.distances.map(d => `<button type="button" data-d="${d.distance}">${d.distance} km</button>`).join('');
  $('#distances').onclick = e => { const b = e.target.closest('button'); if (b) { distance = +b.dataset.d; voyage(D); } };
  if (!W.hiver) saison = 'chaud';
  $('#saisons').innerHTML = W.hiver ? '<button type="button" data-s="chaud">Temps chaud</button><button type="button" data-s="hiver">Hiver</button>' : '';
  $('#saisons').onclick = e => { const b = e.target.closest('button'); if (b) { saison = b.dataset.s; voyage(D); } };
  voyage(D);

  };
  aDessiner.recharge = () => {
    attendre(D);                                // aussi appelé par etat() : ici pour une arrivée directe sur la rubrique
  tempsBorne(D);
  sessions(D); arretsRecharge(D);
  soin(D.soin);
  aout(D);
  // --- charge ---
  $('#ch-cases').innerHTML = cases([...(habituel ? [['De 10 à 80 %', `${habituel} min`, 'durée habituelle, borne rapide']] : []), ...(C.min_10_80 ? [['Durée minimale', `${C.min_10_80} min`, 'de 10 à 80 %']] : []), ...(C.min_80_100 ? [['De 80 à 100 %', `${C.min_80_100} min`, 'durée minimale']] : [])]);
  const bas80 = minutesBorne(D, 10, 80, 1) / 70, haut80 = minutesBorne(D, 80, 100, 1) / 20, freine = haut80 / bas80;
  expliquer('#ch-desc', D.provisoire?.charge ? 'Courbe par défaut.' : (C.courbe[C.courbe.length - 1]?.soc ?? 0) < 87 ? `Mesurée jusqu'à ${C.courbe[C.courbe.length - 1].soc + 1} % de batterie.` : freine >= 1.3 ? `Au-delà de 80 % : recharge ${f(freine, 1)} fois plus lente.` : 'Recharge peu ralentie au-delà de 80 %.', D.provisoire?.charge ? 'Courbe par défaut de la e-208. Requis : une recharge rapide de 20 à 80 %.' : 'Courbe de votre recharge la plus rapide, complétée par les autres. Durée réelle variable selon la borne et la température.');
  { const s = $('#g-charge'), g = cadre(), h = [12, 200], max = Math.ceil(Math.max(...C.courbe.map(p => p.pm))) + 1;
    const X = v => g[0] + v / 100 * (g[1] - g[0]), Y = k => h[1] - k / max * (h[1] - h[0]);
    axes(s, X, Y, [0, 20, 40, 60, 80, 100], [...Array(max + 1).keys()], g, 218);
    el(s, 'text', {x: g[1], y: 236, 'text-anchor': 'end'}, 'niveau de batterie (%)');
    el(s, 'text', {x: g[0] + 4, y: h[0] + 14}, '% de batterie ajouté par minute');
    const c = C.courbe, froid = r => r.temp !== null && r.temp < 15, P = C.relevees.filter(r => r.profil);
    // la recharge qui a donné la courbe de référence ne se dessine pas deux fois
    const reference = P.find(r => r.profil.length > 5 && r.profil.filter(w => { const q = c.find(z => z.soc === Math.floor(w[0])); return q && Math.abs(q.pm - w[1]) < .02; }).length > .8 * r.profil.length);
    P.filter(r => r !== reference).forEach(r => { const coul = froid(r) ? 'var(--reel)' : 'var(--doux)';
      chemin(s, r.profil, X, Y, coul, {'stroke-width': 1.5, 'stroke-opacity': .75}); });
    $('#ch-legende').innerHTML = `<span><i></i>courbe de référence</span><span><i class="fin"></i>autres recharges, 15 °C et plus</span>` + (P.some(froid) ? '<span><i class="reel"></i>recharges à moins de 15 °C</span>' : '');
    const passe = (r, de, a) => r.de <= de && r.a >= a, F0 = P.filter(r => froid(r) && passe(r, 40, 75)), F1 = P.filter(r => !froid(r) && passe(r, 40, 75));
    // temps de 40 à 75 % : la plage que presque toutes les recharges couvrent
    const t = r => { let m = 0; for (let n = 40; n < 75; n++) { const q = r.profil.reduce((u, w) => Math.abs(w[0] - n) < Math.abs(u[0] - n) ? w : u); m += 1 / q[1]; } return m; };
    const lire = L => L.map(r => Math.round(t(r))).sort((x, y) => x - y).join(', ').replace(/, (\d+)$/, ' et $1');
    $('#ch-note').textContent = F0.length && F1.length ? `De 40 à 75 % : ${lire(F1)} min par temps doux, ${lire(F0)} min à moins de 15 °C. ` + (Math.max(...F1.map(t)) > Math.max(...F0.map(t)) ?
      `La plus lente a eu lieu par temps doux : la borne compte donc au moins autant que le froid.` : `Trop peu de recharges pour accuser le froid : la borne compte aussi.`) + ` Sa puissance n'est pas connue ici.` : '';
    el(s, 'path', {fill: 'none', stroke: 'var(--serie)', 'stroke-width': 2, 'stroke-linejoin': 'round',
      d: 'M' + c.map(p => `${X(p.soc)},${Y(p.pm)}L${X(p.soc + 1)},${Y(p.pm)}`).join('L')});
    c.forEach(p => bulle(el(s, 'rect', {x: X(p.soc), y: h[0], width: X(1) - X(0) + .5, height: h[1] - h[0], fill: 'transparent'}), `À ${p.soc} % : ${f(p.pm, 1)} % par minute`));
  }
  tranches(D);
  $('#t-charge').closest('details').hidden = !C.relevees.length;
  $('#t-charge').innerHTML = table(['Recharge relevée', 'De', 'À', 'Durée', 'Air'],
    C.relevees.map(r => [r.jour, `${r.de} %`, `${r.a} %`, r.minutes ? sous(`${r.minutes} min`, `prévu ${f(minutesBorne(D, r.de, r.a))}`) : 'interrompu', r.temp === null ? '—' : `${r.temp} °C`]));
  chargePrevue(D);

  // --- factures ---
  prixChoisi(D);
  prise(D);
  capacite(D);
  $('#s-factures').hidden = !F;
  if (F) {
  $('#fac-desc').textContent = `Recharges payées, du ${F.debut} au ${F.fin}.`;
  $('#fac-chiffres').innerHTML = cases([['Payé', `${f(F.total.eur)} €`, `en ${pluriel(F.total.n, 'recharge')}`], ['Énergie', `${f(F.total.kwh)} kWh`, `soit ${f(F.total.eur / F.total.kwh, 2)} € le kWh${F.pays.length > 1 ? `, ${F.pays.filter(x => x.pays !== 'France').map(x => esc(x.pays)).join(' et ')} comprise${F.pays.length > 2 ? 's' : ''}` : ''}`], ['Puissance', `${f(F.kw_median)} kW`, `médiane, maximum ${f(F.kw_max)} kW`]]);
  $('#fac-pays').innerHTML = cases(F.pays.map(p => [esc(p.pays), `${f(p.prix, 2)} €`, `le kWh, soit ${marge(p.eur_100)} € aux 100 km. ${pluriel(p.n, 'recharge')}, ${f(p.eur)} €`]));
  reseauxPayes(F);
  expliquer('#fac-note', '', 'Tarifs variables selon la station et l\'heure. Coût aux 100 km : 110 km/h, plus de 15 °C, pertes de 7 % incluses (ADAC).'); }

  };
  aDessiner.donnees = () => {
    dernierTrajet(D.annonce, D.journal);
  annee(D); records(D);
  calendrier(D.calendrier);
  semaine(D.semaine); heuresLentes(D.heures);
  journal(D.journal);
  grandesJournees(D.journal); accueil();
  // --- mois ---
  expliquer('#mois-desc', U.mois.slice(-13).some(m => m.incomplet) ? '≥ : mois incomplet.' : '', `${U.compteur ? `Compteur : ${f(U.compteur.km)} km en ${U.compteur.jours} jours. ` : ''}${U.suite_km ? `Export de l'application jusqu'au ${U.fin}, trajets mesurés ensuite.` : `Trajets enregistrés : ${f(U.km)} km.`}`);
  { const m = U.mois[U.mois.length - 1], an = memesJours(D.calendrier), enCours = m && m.mois === dateFr(new Date(), {month: '2-digit', year: '2-digit'});
    $('#km-cases').innerHTML = cases([...(m ? [[enCours ? 'Ce mois-ci' : moisEcrit(m.mois.slice(0, 3) + '20' + m.mois.slice(3)), `${m.incomplet ? '≥ ' : ''}${f(m.km + m.manque)} km`, enCours ? 'en cours' : '']] : []), ...(U.compteur ? [['Par an', `${f(U.compteur.an)} km`, 'environ, au compteur']] : []),
      ...(an ? [['Un an plus tôt', `${f(an.avant)} km`, `du ${an.de} au ${an.a}, contre ${f(an.ici)} cette fois`]] : [])]); }
  { const s = $('#g-mois'), M = U.mois.slice(-13), g = etroit() ? [44, 276] : [52, 600], pas = 25, max = Math.max(...M.map(m => m.km + m.manque)), X = k => g[0] + k / max * (g[1] - g[0]);
    s.setAttribute('viewBox', `0 0 ${etroit() ? 360 : 720} ${M.length * pas + 6}`);
    M.forEach((m, i) => { const y = i * pas + 4, fin = X(m.km + m.manque);
      el(s, 'text', {x: g[0] - 8, y: y + 13, 'text-anchor': 'end'}, m.mois);
      if (m.km) el(s, 'path', {fill: 'var(--serie)', d: `M${g[0]},${y}H${X(m.km) - 3}q3,0 3,3v12q0,3 -3,3H${g[0]}Z`});
      if (m.manque) el(s, 'rect', {x: X(m.km) + 2, y: y + .5, width: fin - X(m.km) - 2, height: 17, fill: 'none', stroke: 'var(--doux)', 'stroke-dasharray': '4 3'});
      el(s, 'text', {x: fin + 7, y: y + 13, class: 'fort'}, m.km ? `${m.incomplet ? '≥ ' : ''}${f(m.km + m.manque)}` : 'aucun trajet');
      bulle(el(s, 'rect', {x: 0, y: y - 3, width: 720, height: pas, fill: 'transparent'}), `${m.mois} : ${f(m.km)} km de trajets connus` + (m.manque ? `, plus ${f(m.manque)} km vus au compteur` : '') + (m.incomplet ? '. Mois incomplet' : '')); });
  }

  // calculé sur les chiffres affichés : la somme doit tomber juste à la lecture
  const reste = D.comptes ? Math.abs(Math.round(D.comptes.km) - Math.round(D.comptes.km_trajets) - Math.round(D.comptes.km_trous)) : 0;
  $('#limites').innerHTML = [
    ...(D.comptes ? [`<b>Cohérence.</b> Écart entre recharges et consommation : ${Math.abs(D.comptes.ecart_bat) < .5 ? 'nul' : `${f(Math.abs(D.comptes.ecart_bat))} %`}. ` +
      `Compteur : ${f(D.comptes.km)} km, dont ${f(D.comptes.km_trajets)} enregistrés, ${f(D.comptes.km_trous)} sans relevé et ${f(reste)} d'origine inconnue.`] : []),
    `<b>Saison.</b> ${D.provisoire?.vitesse ? 'Courbe de vitesse : valeurs par défaut.' : `Courbe de vitesse : trajets entre ${V.temp[0]} et ${V.temp[1]} °C.`}` + (H && !H.publie ? ` Surconsommation en hiver : +${f(100 * (H.facteur - 1))} % (+${f(100 * (H.bas - 1))} à +${f(100 * (H.haut - 1))} %), sur ${pluriel(H.n, 'trajet')} de 5 km et plus.` : ''),
    `<b>Capacité.</b> La voiture transmet un pourcentage, pas des kWh. ` + (D.capacite?.coherent ? `Mesurée : ${marge([D.capacite.bas, D.capacite.haut], 1)} kWh utiles (${pluriel(D.capacite.n, 'recharge')} facturée${D.capacite.n > 1 ? 's' : ''})` :
      `Estimée : ${un(D.capacites_kwh[0])} kWh (13 % d'usure) à ${un(D.capacites_kwh[1])} kWh (neuve)`) + `, soit ${marge(D.capacites_kwh.map(k => B.points / B.km * k), 1)} kWh aux 100 km.` +
      (D.capacite?.coherent ? '' : D.capacite ? ' Factures et recharges mesurées incohérentes.' : '') +
      (D.voiture && !D.voiture.kwh && !D.voiture.connue ? ' Modèle inconnu : batterie de 50 kWh supposée, à corriger dans les réglages.' : ''),
    '<b>Vitesse.</b> Moyenne sur 2 minutes : variations plus courtes non visibles.',
    ...(V.controle ? [`<b>Précision du calcul.</b> Erreur médiane de ${f(V.controle.mediane, 0)} %, maximum ${f(V.controle.pire, 0)} %, sur ${V.controle.n} trajets de plus de 20 km.`] : []),
    ...D.controles.filter(c => c.gravite === 'info').map(c => `<b>${esc(c.titre)}.</b> ${esc(c.detail)}`),
  ].map(x => x.replace(/^<b>(.*?)\.?<\/b>\s*(.*)$/s, '<details><summary>$1</summary><p class="sous">$2</p></details>')).join('');
  { const c = D.comptes; $('#limites-cases').hidden = !c; if (c) $('#limites-cases').innerHTML = cases([['Kilomètres', `${f(100 * (c.km_trajets / c.km))} %`, `enregistrés, sur ${f(c.km)} km au compteur`], ['Non attribués', `${f(reste + Math.round(c.km_trous))} km`, `dont ${f(c.km_trous)} sans relevé`],
    ['Batterie', Math.abs(c.ecart_bat) < .5 ? 'Cohérent' : `${f(Math.abs(c.ecart_bat))} %`, Math.abs(c.ecart_bat) < .5 ? '' : 'd\'écart entre recharge et consommation']]); }

  };
  aDessiner.resume = () => { etat(D); };

  $('#pied').textContent = `${$('#periode').textContent}. Dernier relevé de la voiture : ${new Date(D.etat && D.etat.t > D.dernier_releve ? D.etat.t : D.dernier_releve).toLocaleString('fr-FR', {dateStyle: 'long', timeStyle: 'short'})}. ` +
    `Calcul du ${new Date(D.genere_le).toLocaleString('fr-FR', {dateStyle: 'long', timeStyle: 'short'})}. `;
  insecables($('header')); insecables($('#pied'));
  document.body.classList.remove('attente');
  dessiner(vueOuverte()); pages();
  prevoir();
}

// Les autres rubriques se dessinent quand le téléphone ne fait rien, une par une : au toucher, elles sont prêtes. Pas en mode voiture.
const oisif = window.requestIdleCallback ? f => requestIdleCallback(f, {timeout: 4000}) : f => setTimeout(f, 400);
let prevu = false;
function prevoir() {
  if (prevu) return; prevu = true;
  oisif(() => { prevu = false; const v = !enVoiture() && !document.hidden && Object.keys(aDessiner)[0]; if (!v) return; dessiner(v); if (v === vueOuverte()) pages(); prevoir(); });
}

const chemin = (s, pts, X, Y, couleur, plus = {}) =>
  pts.length && el(s, 'path', {fill: 'none', stroke: couleur, 'stroke-width': 2, 'stroke-linejoin': 'round', d: 'M' + pts.map(p => `${X(p[0])},${Y(p[1])}`).join('L'), ...plus});

// Espaces insécables : jamais de « : », « % » ou « km » seul en début de ligne.
// « 12/2026 » → « décembre 2026 » dans les phrases ; les tableaux gardent la forme courte
const moisEcrit = m => { const [a, b] = m.split('/'); return dateFr(new Date(+b < 100 ? 2000 + +b : +b, a - 1, 15), {month: 'long', year: 'numeric'}); };
// Une page = au plus une phrase visible par graphique. Tout le reste va dans un seul repli, en bas : « Méthode de calcul ».
// Les notes écrites dans index.html y descendent d'elles-mêmes, sauf .garder (un résultat, pas une explication).
function replis() {
  document.querySelectorAll('.vue>section[data-court]').forEach(x => {
    const d = document.createElement('details'); d.className = 'infos'; d.innerHTML = '<summary>Méthode de calcul</summary>';
    x.querySelectorAll('.note:not(.garder)').forEach(n => { if (!n.closest('details,.v-route,.v-vitesse,.v-arrets')) d.append(n); });
    x.append(d); });
}
// `texte` : la phrase du graphique ; `methode` : d'où elle vient, dans le repli de la page.
function expliquer(id, texte, methode) {
  const p = $(id), d = p.closest('section').querySelector(':scope>.infos'), m = `${id.slice(1)}-m`;
  p.textContent = texte;
  let n = document.getElementById(m);
  if (!n) { n = document.createElement('p'); n.id = m; n.className = 'note'; if (p.parentElement === d) p.after(n); else d.append(n); }
  n.textContent = methode;
  // sans phrase visible, c'est la méthode que lit un lecteur d'écran
  document.querySelectorAll(`[aria-describedby="${id.slice(1)}"],[aria-describedby="${m}"]`).forEach(v => v.setAttribute('aria-describedby', texte ? id.slice(1) : m));
}
replis();
// La voiture du compte : son nom, sa marque, son application. Rien n'est supposé quand le compte ne le dit pas.
const nomVoiture = D => D?.voiture?.nom || 'votre voiture', marqueDe = D => D.voiture?.marque || 'Le constructeur', appliDe = D => D.voiture?.appli || "l'application";
const manqueVitesse = D => { const P = D.provisoire, s = D.vitesse.seuil; return P.chauds < P.faut ? `${P.chauds}/${P.faut} trajets requis (plus de ${s} °C)` : `distance insuffisante (plus de ${s} °C)`; };
function insecables(racine = $('.wrap')) {
  const w = document.createTreeWalker(racine, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) { const n = w.currentNode, x = n.data.replace(/ (?=[:;?!%€»°])/g, '\u00a0').replace(/« /g, '«\u00a0').replace(/(\d) (?=(?:km|min|kWh|kW|h|trajets)\b)/g, '$1\u00a0');
    if (x !== n.data) n.data = x; }
}

// Le dernier trajet parmi les autres de même longueur : cher, sobre ou ordinaire ?
// rend [part, sorte de trajets, plus ?] ; null si trop peu de trajets semblables
function rang(km, c, J) {
  if (!J || km < 5) return null;
  const long = km >= 20, pairs = J.slice(1).filter(x => x[5] !== null && (x[1] >= 20) === long);
  if (pairs.length < 10) return null;
  const moins = pairs.reduce((t, x) => t + (Math.round(x[5]) < Math.round(c) ? 1 : Math.round(x[5]) === Math.round(c) ? .5 : 0), 0) / pairs.length, nom = long ? 'de 20 km et plus' : 'de 5 à 20 km';
  return moins >= .5 ? [f(100 * moins), nom, true] : [f(100 * (1 - moins)), nom, false];
}

function annonce(A) {
  // il faut assez de relevés au même niveau pour juger l'affichage ; avant, la rubrique attend
  $('#s-annonce').hidden = !A?.annoncee.length;
  $('#s-ann-mois').hidden = !A?.annoncee.length;
  if (!A?.annoncee.length) return;
  $('#g-perte-km').closest('.carte').hidden = !A.bandes.length;
  let g = etroit() ? [34, 346] : [42, 690];
  const X = n => g[1] - n / 100 * (g[1] - g[0]), niveaux = [100, 80, 60, 40, 20, 0];
  const lire = n => { const p = A.annoncee; let i = p.findIndex(q => q[0] >= n); if (i < 1) return p[Math.max(i, 0)][1];
    const [a, b] = [p[i - 1], p[i]]; return a[1] + (b[1] - a[1]) * (n - a[0]) / (b[0] - a[0]); };
  { const E = donnees?.etat, q = E?.affichee && E.niveau >= 20 && (donnees.calcul.recent?.[0] || E.conso?.[0]), n = q ? E.niveau : 80, lu = q ? E.affichee : lire(n), vrai = q ? 100 * n / q : A.reelle[0] * n / 100, e = lu / vrai - 1;      // les mêmes chiffres que l'accueil
    $('#ann-desc').textContent = Math.abs(e) < .05 ? `À ${n} % : ${f(lu)} km affichés, valeur fiable.` : `À ${n} % : ${f(lu)} km affichés, ${f(vrai)} km estimés.`; }
  expliquer('#ann-note', '', `Calcul sur ${f(A.n)} portions de trajet, toutes saisons confondues. Froid, montée et autoroute réduisent l'autonomie réelle.`);

  { const s = $('#g-annonce'), h = [12, 256], haut0 = Math.max(300, ...A.points.map(p => p[1]), A.reelle[2]), pasK = haut0 > 450 ? 200 : 100, Y = k => h[1] - k / (haut0 * 1.06) * (h[1] - h[0]);
    axes(s, X, Y, niveaux, Array.from({length: Math.floor(haut0 / pasK) + 1}, (_, i) => i * pasK), g, 274);
    el(s, 'text', {x: g[1], y: 293, 'text-anchor': 'end'}, 'niveau de batterie (%)');
    el(s, 'text', {x: g[1], y: h[0] + 14, 'text-anchor': 'end'}, 'km restants');
    const [r, bas, haut] = A.reelle;
    el(s, 'path', {fill: 'var(--reel)', 'fill-opacity': .18, d: `M${X(100)},${Y(haut)}L${X(0)},${Y(0)}L${X(100)},${Y(bas)}Z`});
    A.points.forEach(([n, a]) => el(s, 'circle', {cx: X(n), cy: Y(a), r: 2.2, fill: 'var(--serie)', 'fill-opacity': .35}));
    chemin(s, [[100, r], [0, 0]], X, Y, 'var(--reel)');
    chemin(s, A.annoncee, X, Y, 'var(--serie)');
    for (let n = 5; n <= 100; n += 5) bulle(el(s, 'rect', {x: X(n) - (g[1] - g[0]) / 40, y: h[0], width: (g[1] - g[0]) / 20, height: h[1] - h[0], fill: 'transparent'}),
      `À ${n} % : ${f(lire(n))} km affichés, ${f(r * n / 100)} km réels`);
  }
  g = [34, 346];                          // la suite est en demi-largeur
  const pertes = (id, cle, max, pas, ref, dec, unite, phrase) => {
    const s = $(id), h = [12, 168], Y = k => h[1] - k / max * (h[1] - h[0]), m = b => (b.lo + b.hi) / 2, coul = cle === 'annonces' ? 'var(--serie)' : 'var(--reel)';
    axes(s, X, Y, niveaux, Array.from({length: Math.floor(max / pas) + 1}, (_, i) => i * pas), g, 186);
    el(s, 'text', {x: g[1], y: 204, 'text-anchor': 'end'}, 'niveau de batterie (%)');
    if (ref) { el(s, 'line', {x1: g[0], x2: g[1], y1: Y(ref), y2: Y(ref), stroke: 'var(--doux)', 'stroke-dasharray': '4 3'});
      el(s, 'text', {x: g[0] + 4, y: Y(ref) + 14}, 'affichage fidèle'); }
    chemin(s, A.bandes.map(b => [m(b), b[cle][0]]), X, Y, coul);
    A.bandes.forEach(b => { const [c, lo, hi] = b[cle], x = X(m(b));
      el(s, 'line', {x1: x, x2: x, y1: Y(lo), y2: Y(Math.min(hi, max)), stroke: coul, 'stroke-width': 1.5});
      el(s, 'circle', {cx: x, cy: Y(c), r: 5, fill: coul, class: 'cerne'});
      // le chiffre se met du côté où la courbe ne passe pas : dessous si elle monte ensuite
      const suivant = A.bandes.filter(q => m(q) < m(b)).sort((p, q) => m(q) - m(p))[0];
      el(s, 'text', {x: x + 9, y: Y(c) + (suivant && suivant[cle][0] > c ? 19 : -7), class: 'gras halo'}, f(c, dec) + unite);
      bulle(el(s, 'rect', {x: x - (g[1] - g[0]) / 10, y: h[0], width: (g[1] - g[0]) / 5, height: h[1] - h[0], fill: 'transparent'}),
        `De ${b.hi} à ${b.lo} % : ${f(c, dec)}${unite} ${phrase} (intervalle : ${marge([lo, hi], dec)})`); });
  };
  const haut = (cle, pas) => Math.ceil(Math.max(...A.bandes.map(b => b[cle][2])) / pas) * pas;
  if (A.bandes.length) pertes('#g-perte-km', 'annonces', haut('annonces', .5), .5, 1, 1, '', 'km affiché par km roulé');
  if (A.bandes.length) pertes('#g-perte-bat', 'points', haut('points', 20), 20, 0, 0, ' %', 'de batterie aux 100 km');
  $('#t-annonce').innerHTML = table(['Batterie', 'Km affichés par km roulé', 'Batterie aux 100 km'],
    [...A.bandes].reverse().map(b => [sous(`${b.hi} à ${b.lo} %`, pluriel(b.n, 'portion')), sous(f(b.annonces[0], 1), marge(b.annonces.slice(1), 1)), sous(`${f(b.points[0])} %`, marge(b.points.slice(1)))]));

  const M = A.mois || [], ecart = m => 100 * (m.haut / m.reel[0] - 1), Z = M.filter(m => m.haut);
  $('#s-ann-mois').hidden = Z.length < 2;
  if (Z.length > 1) { const z = Z[Z.length - 1], a = Z[Z.length - 2];
    const air = m => { const T = (donnees?.journal || []).filter(x => x[6] !== null && x[0].startsWith(`${m.slice(3)}-${m.slice(0, 2)}`)); return T.reduce((t, x) => t + x[6], 0) / T.length; };
    $('#ann-mois-desc').textContent = z.haut < .97 * a.haut && ecart(z) > ecart(a) + 5 && air(z.mois) < air(a.mois) - 2 ? 'Par temps froid, l\'affichage baisse moins que l\'autonomie réelle.' : '';
    $('#ann-mois-cases').innerHTML = cases([['Affiché', `${f(z.haut)} km`, `pour 100 %, ${esc(moisEcrit(z.mois))}`], ['Réel', `${f(z.reel[0])} km`, marge(z.reel.slice(1))], ['Écart', `${ecart(z) < 0 ? '−' : '+'}${f(Math.abs(ecart(z)))} %`, `${ecart(a) < 0 ? '−' : '+'}${f(Math.abs(ecart(a)))} % en ${esc(moisEcrit(a.mois))}`]]);
    $('#t-ann-mois').innerHTML = table(['Mois', 'Affiché, batterie haute', 'Affiché, batterie basse', 'Réel'], M.slice(-12).reverse().map(m => [sous(m.mois, pluriel(m.n, 'portion')), m.haut ? `${m.haut} km` : '—', m.bas ? `${m.bas} km` : '—', sous(`${m.reel[0]} km`, marge(m.reel.slice(1)))])); }
}

// Normal ou non, et à quel prix. La prévision vient de l'essai à l'aveugle, qui ne connaît que les 30 jours d'avant ;
// sa ligne n'est reprise que si c'est bien ce trajet-là. Un petit trajet n'a ni prévision, ni coût lisible : 1 % près, c'est trop gros.
let dernier = null;
function situer(km, pts) {
  const D = donnees, R = D.retro, p = R?.trajets[R.trajets.length - 1], sur = p && km >= 20 && Math.abs(p[0] - km) < 1 && p[1] === pts ? p[2] : null, F = [];
  if (sur !== null) { const bas = sur * R.bas, haut = sur * R.haut;
    F.push(['Prévu', `${f(sur)} %`, `${pts > haut ? 'plus que prévu' : pts < bas ? 'moins que prévu' : 'conforme'} (${f(bas)} à ${f(haut)} %)`]); }
  reglerPrix(D);
  if (pts >= 5) F.push(['Électricité', `${marge(D.capacites_kwh.map(k => pts / 100 * k / (1 - D.charge.perte) * monPrix), pts < 20 ? 1 : 0)} €`, `à ${f(monPrix, 2)} € le kWh, ${prixTouche ? 'votre prix' : duPrixMoyen(D)}`]);
  { const r = rang(km, 100 * pts / km, D.journal); if (r) F.push([r[2] ? 'Consommation supérieure à' : 'Consommation inférieure à', ...(r[0] === '100' ? ['Tous', `vos autres trajets ${r[1]}`] : [`${r[0]} %`, `de vos trajets ${r[1]}`])]); }
  // les portions roulées vite, refaites à 110 : même calcul que le calculateur, à vitesse moyenne de portion
  { const m = D.route, L = (D.annonce?.trajet?.tranches || []).filter(x => x.v >= 114), pris = v => m.a + m.b / v + m.c * v * v, long = L.reduce((t, x) => t + x.a - x.de, 0);
    if (m && long >= 20) { const p = L.reduce((t, x) => t + (pris(x.v) - pris(110)) * (x.a - x.de), 0), min = L.reduce((t, x) => t + (x.a - x.de) * (60 / 110 - 60 / x.v), 0);
      if (Math.round(p) >= 1) F.push(['En roulant à 110', `−${f(p)} %`, `de batterie, ${f(min)} min de plus (estimation)`]); } }
  $('#traj-faits').hidden = !F.length;
  $('#traj-faits').innerHTML = cases(F);
}

// Portion par portion : la même distance peut coûter cinq fois plus, selon la pente et la vitesse.
function portions(L) {
  $('#traj-tranches').hidden = !L || L.length < 2; if (!L || L.length < 2) return;
  const s = $('#g-tr20'), e = etroit(), g = e ? [100, 240] : [120, 520], pas = 26, max = Math.max(1, ...L.map(x => x.pts)), X = v => g[0] + Math.max(0, v) / max * (g[1] - g[0]);
  s.replaceChildren(); s.setAttribute('viewBox', `0 0 ${e ? 360 : 720} ${L.length * pas + 4}`);
  L.forEach((x, i) => { const y = i * pas + 3, l = X(x.pts);
    el(s, 'text', {x: g[0] - 8, y: y + 14, 'text-anchor': 'end'}, `${x.de} à ${x.a} km`);
    if (x.pts > 0) el(s, 'path', {fill: 'var(--serie)', d: `M${g[0]},${y}H${l - 3}q3,0 3,3v12q0,3 -3,3H${g[0]}Z`});
    el(s, 'text', {x: l + 6, y: y + 14, class: 'fort'}, `${x.pts} %`); el(s, 'text', {x: e ? 356 : 640, y: y + 14, 'text-anchor': 'end'}, `${x.v} km/h`);
    bulle(el(s, 'rect', {x: 0, y: y - 3, width: 720, height: pas, fill: 'transparent'}), `De ${x.de} à ${x.a} km : ${x.pts} % de batterie, ${x.v} km/h de moyenne`); });
  const P = L.map(x => x.pts);
  $('#tr20-dit').textContent = `De ${Math.min(...P)} à ${Math.max(...P)} % de batterie à distance égale. Relief non mesuré par la voiture.`;
}

function dernierTrajet(A, J) {
  const T = A && A.trajet, g = [34, 346];
  $('#s-dernier').hidden = !T;
  if (!T) return;
  const P = T.points, z = P[P.length - 1], d = P[0], heure = t => new Date(t).toLocaleTimeString('fr-FR', {hour: '2-digit', minute: '2-digit'});
  // l'accueil montre le tout dernier d'un km ou plus (le journal va du plus récent au plus ancien) ; ici, le dernier assez long pour avoir des relevés en route : le dire quand ce n'est pas le même
  const N = (J || []).find(x => x[1] >= 1), iso = new Date(T.debut).toLocaleDateString('sv-SE'), autre = N && (N[0] > iso || N[0] === iso && Math.abs(N[1] - z.km) > 2);
  $('#s-dernier h2').textContent = autre ? 'Votre dernier trajet suivi en détail' : 'Votre dernier trajet';
  $('#traj-autre').hidden = !autre; if (autre) $('#traj-autre').textContent = `Le plus récent, ${f(N[1])} km, ${N[1] < 20 ? 'est trop court pour être détaillé' : 'est sans relevé en route'}.`;
  $('#traj-titre').textContent = `Le ${new Date(T.debut).toLocaleDateString('fr-FR')}, de ${heure(T.debut)} à ${heure(T.fin)}`;
  $('#traj-chiffres').innerHTML = cases([['Distance', `${f(z.km)} km`, `−${d.a - z.a} km d'autonomie affichée`], ['Batterie', `−${d.n - z.n} %`, `de ${d.n} à ${z.n} %`], ['Aux 100 km', `${f(100 * (d.n - z.n) / z.km)} %`, `${f(z.km / ((new Date(T.fin) - new Date(T.debut)) / 36e5))} km/h, arrêts compris`]]);
  situer(...dernier = [z.km, d.n - z.n]);
  portions(T.tranches);
  const pasX = z.km > 120 ? 40 : z.km > 50 ? 20 : z.km > 20 ? 10 : 5, xs = Array.from({length: Math.floor(z.km / pasX) + 1}, (_, i) => i * pasX);
  const Xt = k => g[0] + k / z.km * (g[1] - g[0]);
  { const s = $('#g-trajet'), h = [12, 206], max = Math.ceil(d.a / 50) * 50, Y = a => h[1] - Math.max(a, 0) / max * (h[1] - h[0]);
    axes(s, Xt, Y, xs, Array.from({length: max / 50 + 1}, (_, i) => i * 50), g, 224);
    el(s, 'text', {x: g[1], y: 243, 'text-anchor': 'end'}, 'km roulés');
    el(s, 'text', {x: g[1], y: h[0] + 14, 'text-anchor': 'end'}, 'km affichés');
    chemin(s, [[0, d.a], [Math.min(z.km, d.a), Math.max(d.a - z.km, 0)]], Xt, Y, 'var(--doux)', {'stroke-dasharray': '5 4', 'stroke-width': 1.5});
    chemin(s, P.map(p => [p.km, p.a]), Xt, Y, 'var(--serie)');
    P.forEach(p => { el(s, 'circle', {cx: Xt(p.km), cy: Y(p.a), r: 3, fill: 'var(--serie)'});
      bulle(el(s, 'circle', {cx: Xt(p.km), cy: Y(p.a), r: 12, fill: 'transparent'}), `Après ${f(p.km, 1)} km : ${p.a} km affichés, batterie à ${p.n} %`); });
  }
  { const s = $('#g-trajet-bat'), h = [12, 206], Y = n => h[1] - n / 100 * (h[1] - h[0]);
    axes(s, Xt, Y, xs, [0, 25, 50, 75, 100], g, 224);
    el(s, 'text', {x: g[1], y: 243, 'text-anchor': 'end'}, 'km roulés');
    chemin(s, P.map(p => [p.km, p.n]), Xt, Y, 'var(--reel)');
    P.forEach(p => { el(s, 'circle', {cx: Xt(p.km), cy: Y(p.n), r: 3, fill: 'var(--reel)'});
      bulle(el(s, 'circle', {cx: Xt(p.km), cy: Y(p.n), r: 12, fill: 'transparent'}), `Après ${f(p.km, 1)} km : batterie à ${p.n} %, ${p.a} km affichés`); });
  }
}

// --- maintenant ---
const depuis = t => { const m = Math.round((Date.now() - new Date(t)) / 60000);
  return m < 1 ? "à l'instant" : m < 60 ? `il y a ${m} min` : m < 1440 ? `il y a ${Math.round(m / 60)} h` : `il y a ${Math.round(m / 1440)} jour${m >= 2160 ? 's' : ''}`; };
// Petites barres d'une tuile. `L` : [libellé court, valeur ou null si inconnue, phrase complète, forte ?]
function barres(L, w, h) {
  const m = Math.max(...L.map(x => x[1] || 0), 1), p = w / L.length, l = Math.min(p - 3, 26), haut = h - 30, Y = v => 14 + haut * (1 - v / m), max = L.findIndex(x => x[1] === m);
  return `<svg class="mini" viewBox="0 0 ${w} ${h}" aria-hidden="true">${L.map(([n, v, dit, fort], i) => { const x = p * i + p / 2; return `<g><title>${esc(dit)}</title><rect class="m-zone" x="${(p * i).toFixed(1)}" y="0" width="${p.toFixed(1)}" height="${h}"/>${
    v === null ? `<text x="${x}" y="${h - 18}" text-anchor="middle">?</text>` : `<rect class="${fort ? 'm-fort' : 'm-doux'}" x="${(x - l / 2).toFixed(1)}" y="${Math.min(Y(v), h - 18).toFixed(1)}" width="${l.toFixed(1)}" height="${(v ? Math.max(2, h - 16 - Y(v)) : 0).toFixed(1)}" rx="2"/>`}${
    v !== null && (i === max || L.length < 8) ? `<text class="fort" x="${x}" y="${(Y(v) - 4).toFixed(1)}" text-anchor="middle">${f(v)}</text>` : ''}<text x="${x}" y="${h - 3}" text-anchor="middle">${n}</text></g>`; }).join('')}</svg>`;
}
function etat(D) {
  const E = D.etat, c = $('#etat');
  c.hidden = !E;
  if (!E) { $('#tableau').replaceChildren(); $('#attendre').hidden = $('#vers-attendre').hidden = true; return; }
  const r = D.calcul.recent, km = r ? r.map(c => 100 * E.niveau / c) : E.km;      // marge d'un trajet, pas d'une moyenne
  // la voiture peut s'endormir sans annoncer l'arrêt : passé ce délai, l'état est celui du dernier relevé, pas celui du moment
  const muette = E.etat !== 'garee' && Date.now() - new Date(E.t) > (E.etat === 'route' ? 15 : 60) * 60000;
  const mot = {charge: 'En charge', route: E.roule ? 'En route' : 'Contact mis', garee: E.branchee ? 'Garée, branchée' : 'Garée'}[E.etat], nom = muette ? `Dernier état : ${mot.toLowerCase()}` : mot;
  const T = D.tenir, V = D.annonce && D.annonce.trajet, R0 = D.voyage.reserve, charge = E.etat === 'charge', bas = E.niveau < R0;
  // en route : la consommation de ce trajet-ci, dès 10 km ; sinon la moyenne sur 30 jours
  const fait = E.etat === 'route' && !muette && V && V.compteur != null && new Date(E.t) - new Date(V.fin) < 20 * 60000 ? E.compteur - V.compteur : 0, pris = fait ? V.points[0].n - E.niveau : 0;
  const ici = fait >= 10 && pris >= 0 ? 100 * pris / fait : null, conso = ici ?? (E.conso ? E.conso[0] : null);
  const jours = T ? T.points.filter(p => p <= E.niveau - R0).length : 0;
  c.innerHTML = `<div class="t-tete"><h2>Batterie</h2><p class="statut"><span class="puce ${E.etat}">${nom}</span> <span class="sous">relevé ${depuis(E.t)}</span></p></div>
    <div class="t-bat"><p class="niveau">${E.niveau}<small> %</small></p>${km ? `<p class="t-km"><b>${f(km[0])} km réels</b><span class="sous">${marge([Math.min(km[1], km[2]), Math.max(km[1], km[2])])} selon la route</span>${E.affichee == null ? '' : `<span class="sous">Autonomie affichée : ${f(E.affichee)} km</span>`}</p>` : ''}</div>
    <svg class="jauge${charge ? ' charge' : bas ? ' bas' : ''}" viewBox="0 0 100 6" preserveAspectRatio="none" role="img" aria-label="Batterie à ${E.niveau} %, réserve à ${R0} %"><rect class="j-fond" width="100" height="6"/><rect class="j-val" width="${E.niveau}" height="6"/><rect class="j-res" x="${R0}" width=".5" height="6"/></svg>
    <div class="infos"><span>${f(E.compteur)} km au compteur</span>${E.temp === null ? '' : `<span>${f(E.temp)} °C dehors</span>`}</div>`;
  const nomJour = d => { const x = new Date(d + 'T12:00'), n = Math.round((new Date().setHours(12, 0, 0, 0) - x) / 864e5); return n === 0 ? "Aujourd'hui" : n === 1 ? 'Hier' : dateFr(x, {weekday: n < 7 ? 'long' : undefined, day: 'numeric', month: n < 7 ? undefined : 'long'}).replace(/^./, l => l.toUpperCase()); };
  const mois = D.mois.filter(m => m.tous).slice(-4), J = (D.journal || []).find(x => x[1] >= 1), S = D.sessions && D.sessions.liste.length ? D.sessions.liste[D.sessions.liste.length - 1] : null, nomM = (m, o) => dateFr(new Date(+m.slice(3), +m.slice(0, 2) - 1, 1), {month: o});
  const derniers = (D.journal || []).filter(x => x[1] >= 1).slice(0, 5).reverse(), charges = D.sessions ? D.sessions.liste.slice(-5) : [];
  const tuile = (vers, titre, v, unite, dit, dessin) => `<a class="carte t" href="#${vers}"><h2>${titre}</h2><p class="t-v">${v}<small> ${unite}</small></p>${dit ? `<p class="sous">${dit}</p>` : ''}${dessin || ''}</a>`;
  $('#tableau').innerHTML = [
    conso === null ? '' : tuile('s-mois', ici === null ? 'Consommation' : 'Ce trajet', f(conso), '% aux 100 km', ici === null ? E.repos > 30 ? 'Moyenne de vos derniers trajets' : 'Moyenne sur 30 jours' : `En ${f(fait)} km`, mois.length > 1 ? barres(mois.map((m, i) => [nomM(m.mois, 'short'), m.tous.c, `${nomM(m.mois, 'long')} : ${f(m.tous.c)} % aux 100 km`, i === mois.length - 1]), 150, 74) : ''),
    T ? tuile('s-semaine', 'Sans recharger', `${jours}${jours === T.points.length ? '+' : ''}`, `jour${jours > 1 ? 's' : ''}`, T.mediane ? `Base prudente : ${f(T.points[0])} % par jour` : `Base prudente : ${f(T.points[0])} % par jour`, barres([0, ...T.points.slice(0, 4)].map((p, i) => { const v = Math.max(0, E.niveau - p); return [i ? `+${i} j` : 'auj.', v, i ? `Après ${i} jour${i > 1 ? 's' : ''} : au moins ${f(v)} %, 9 fois sur 10` : `Maintenant : ${E.niveau} %`, v >= R0]; }), 150, 74)) : '',
    J ? tuile('s-dernier', fait ? 'Trajet en cours' : 'Dernier trajet', f(J[1]), 'km', `${nomJour(J[0])}, ${J[2]} → ${J[3]} %`, barres(derniers.map((x, i) => [new Date(x[0] + 'T12:00').getDate(), x[1], `${nomJour(x[0])} : ${f(x[1])} km, ${x[2]} → ${x[3]} %`, i === derniers.length - 1]), 150, 74)) : '',
    S ? tuile('s-habitudes', charge && S.a >= E.niveau - 3 && S.a <= E.niveau && new Date(E.t) - new Date(S.jour + 'T00:00') < 48 * 36e5 ? 'Recharge en cours' : 'Dernière recharge', `+${S.a - S.de}`, '%', `${nomJour(S.jour)}, ${S.de} → ${S.a} %${S.minutes ? `, ${f(S.minutes)} min` : ''}`, `<div class="charge">${barres(charges.map((x, i) => [new Date(x.jour + 'T12:00').getDate(), x.a - x.de, `${nomJour(x.jour)} : ${x.de} → ${x.a} %`, i === charges.length - 1]), 150, 74)}</div>`) : ''].join('');
  // en route : ce trajet-ci, à la minute, plutôt qu'une prévision en jours
  if (fait >= 5 && pris >= 0) c.insertAdjacentHTML('beforeend', `<p class="tenir"><b>Trajet en cours : ${f(fait)} km, ${pris} % de batterie.</b> <span class="sous">Depuis ${new Date(V.debut).toLocaleTimeString('fr-FR', {hour: '2-digit', minute: '2-digit'})}${ici !== null && E.conso ? `. Votre moyenne sur 30 jours : ${f(E.conso[0])} % aux 100 km` : ''}.</span></p>`);
  // garée : la tuile dit les jours ; une phrase seulement s'il y a quelque chose à faire
  if (T && E.etat === 'garee' && (bas || !jours)) c.insertAdjacentHTML('beforeend', `<p class="tenir"><b>${bas ? 'Rechargez dès que possible.' : E.branchee ? 'Branchée, recharge inactive.' : 'Rechargez avant votre prochain trajet.'}</b> <span class="sous">${
    bas ? `Niveau inférieur à la réserve de ${R0} %.` : `${E.branchee ? 'Vérifiez la programmation de la recharge. ' : ''}Consommation quotidienne : jusqu'à ${f(T.points[0])} %, 9 jours sur 10.`}</span></p>`);
  if (E.etat === 'charge' && E.rapide && E.niveau < 80) {
    const ecoule = (Date.now() - new Date(E.t)) / 60000, B = D.voyage.bornes, m = k => minutesBorne(D, E.niveau, 80, k) - ecoule;
    const heure = x => new Date(Date.now() + Math.max(0, x) * 60000).toLocaleTimeString('fr-FR', {hour: '2-digit', minute: '2-digit'});
    if (m() > 1) c.querySelector('.infos').insertAdjacentHTML('beforeend', `<span class="puce charge">80 % vers ${heure(m())}${B ? `, entre ${heure(m(B[0]))} et ${heure(m(B[1]))} selon la borne` : D.provisoire?.charge ? ', courbe par défaut' : ', au rythme habituel'}</span>`); }
  if (E.etat === 'charge' && E.reste) {
    // Prise lente : puissance à peu près constante, donc 80 % au prorata de ce que la voiture annonce pour 100 %.
    const fin = new Date(+new Date(E.t) + E.reste * 60000), a80 = new Date(+new Date(E.t) + E.reste * (80 - E.niveau) / (100 - E.niveau) * 60000), jour = d => d.toDateString();
    const quand = d => `${jour(d) === jour(new Date()) ? '' : jour(d) === jour(new Date(Date.now() + 864e5)) ? 'demain ' : dateFr(d, {weekday: 'long'}) + ' '}${d.toLocaleTimeString('fr-FR', {hour: '2-digit', minute: '2-digit'})}`;
    if (fin > Date.now()) c.insertAdjacentHTML('beforeend', `<p class="tenir"><b>${E.niveau < 80 && a80 > Date.now() ? `80 % vers ${quand(a80)}, ` : ''}100 % vers ${quand(fin)}.</b> <span class="sous">Recharge lente, temps restant indiqué par la voiture.</span></p>`); }
  if (E.etat === 'charge' && E.rapide && E.conso && E.niveau < 95) {
    // Depuis le dernier relevé, la charge a continué : on part de là, pas de maintenant.
    const ecoule = Math.max(0, (Date.now() - new Date(E.t)) / 60000), B = D.voyage.bornes, R = D.voyage.reserve;
    const L = ecoule > 20 ? [] : [10, 20, 30].map(m => { const n = k => niveauApres(D, E.niveau, m + ecoule, k); return [m, n(), B ? [n(B[1]), n(B[0])] : null]; });
    if (L.length) c.insertAdjacentHTML('beforeend', `<div class="tenir"><b>Si vous repartez dans…</b><ul class="depart">${L.map(([m, n, b]) =>
      `<li><span class="sous">${m} min</span><b>${n > R ? `${f(100 * (n - R) / E.conso[0])} km` : `sous ${R} %`}</b><span class="sous">${n} %${b ? `<br>(${marge(b)})` : ''}</span></li>`).join('')}</ul><p class="sous">Distance en gardant ${R} % de réserve.${B ? ' Entre parenthèses : selon la borne.' : ''}</p></div>`); }
  $('#etat-aide').hidden = !E.conso && !T;
  $('#etat-aide p').textContent = [km ? `Autonomie réelle : jusqu'à 0 %, à ${f((r || E.conso)[0])} % aux 100 km (trajets récents).` : '',
    T ? `Jours sans recharge : fiable 9 fois sur 10, ${R0} % de réserve, hors trajet de 50 km et plus.` : ''].filter(Boolean).join(' ');
  attendre(D);
}

// --- trouver une borne rapide ---
// Les deux listes (800 Ko à elles deux) ne se chargent qu'à la première recherche.
const nu = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim().replace(/\bst\b/g, 'saint').replace(/\bste\b/g, 'sainte');
let communes = null, bornesLues = null, bornesA = 0, evenements = null, evenementsA = 0;
// Un fichier déjà en route n'est pas redemandé : chaque lettre tapée relançait les 470 Ko des villes, et ces copies se gênaient.
const enCours = new Map();
const lire = u => { if (!enCours.has(u)) enCours.set(u, fetch(u, {cache: 'no-cache'}).then(r => { if (!r.ok || r.redirected) throw new Error(u); return r.json(); }).finally(() => enCours.delete(u))); return enCours.get(u); };
// Un fichier dont on peut se passer ne retient pas le calcul : après 9 s on continue sans lui. S'il arrive plus tard, il servira au calcul suivant.
const sansAttendre = (p, s = 9) => Promise.race([p, new Promise(ok => { setTimeout(ok, s * 1000, null); })]);
// La position du téléphone sert de commune. Elle reste en mémoire vive : ni enregistrée, ni envoyée.
const ICI = 'Ma position', estIci = q => nu(q) === 'ma position', nomVille = c => c[1] ? `${c[0]} (${c[1]})` : 'votre position';
let position = null, positionA = 0;
const localiser = () => position && Date.now() - positionA < 2 * 60000 ? Promise.resolve() : new Promise((ok, non) => {
  if (!navigator.geolocation) return non(new Error("Ce navigateur ne donne pas la position. Tapez une commune."));
  navigator.geolocation.getCurrentPosition(p => { position = [ICI, '', p.coords.latitude, p.coords.longitude]; positionA = Date.now(); ok(); },
    e => non(new Error(e.code === 1 ? "La position est refusée. Autorisez-la pour ce site dans les réglages du navigateur, ou tapez une commune." : "Position introuvable pour l'instant. Réessayez, ou tapez une commune.")),
    {enableHighAccuracy: true, timeout: 15000, maximumAge: 60000}); });
// Nombre de lettres à changer pour passer de a à b, abandonné au-delà de max.
function ecartNoms(a, b, max) {
  if (Math.abs(a.length - b.length) > max) return max + 1;
  let av = Array.from({length: b.length + 1}, (_, i) => i);
  for (let i = 1; i <= a.length; i++) { const l = [i]; let mini = i;
    for (let j = 1; j <= b.length; j++) { l[j] = Math.min(av[j] + 1, l[j - 1] + 1, av[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)); if (l[j] < mini) mini = l[j]; }
    if (mini > max) return max + 1; av = l; }
  return av[b.length];
}
// Les routes et les bornes s'arrêtent à la frontière. Sans cette liste, la correction des fautes de frappe menait de « Genève » à Renève (21).
// Une vraie commune française du même nom exact (Martigny, Anvers) reste trouvée, et la page signale l'autre.
const ETRANGER = [
  ["Suisse", "Saint-Julien-en-Genevois (74)", 'genève, geneva, lausanne, montreux, vevey, nyon, morges'],
  ["Suisse", "Chamonix-Mont-Blanc (74)", 'martigny, sion, verbier, zermatt, sierre'],
  ["Suisse", "Pontarlier (25)", 'berne, bern, neuchâtel, yverdon, fribourg'],
  ["Suisse", "Saint-Louis (68)", 'bâle, basel, zurich, lucerne, winterthour'],
  ["Espagne", "Le Perthus (66)", 'barcelone, barcelona, gérone, girona, figueras, figueres, valencia, saragosse, lloret de mar, tarragone, cadaquès'],
  ["Espagne", "Hendaye (64)", 'saint-sébastien, san sebastian, bilbao, madrid, pampelune, irun, santander'],
  ["Andorre", "L'Hospitalet-près-l'Andorre (09)", 'andorre, andorre-la-vieille, andorra, pas de la case'],
  ["Italie", "Modane (73)", 'turin, torino, milan, milano, suse'],
  ["Italie", "Menton (06)", 'vintimille, ventimiglia, san remo, sanremo, gênes, genova, rome, roma, florence, firenze, pise'],
  ["Italie", "Chamonix-Mont-Blanc (74)", 'aoste, aosta, courmayeur'],
  ["principauté de Monaco", "Beausoleil (06)", 'monaco, monte-carlo'],
  ["Luxembourg", "Thionville (57)", 'luxembourg, esch-sur-alzette'],
  ["Belgique", "Halluin (59)", 'bruges, gand, courtrai, ostende, tournai, anvers'],
  ["Belgique", "Quiévrechain (59)", 'bruxelles, brussels, mons'],
  ["Belgique", "Jeumont (59)", 'charleroi, namur'],
  ["Belgique", "Givet (08)", 'dinant, liège'],
  ["Allemagne", "Strasbourg (67)", 'fribourg-en-brisgau, freiburg, karlsruhe, stuttgart, munich, kehl, baden-baden'],
  ["Allemagne", "Forbach (57)", 'sarrebruck, saarbrücken, francfort, frankfurt, berlin'],
  ["Royaume-Uni", "Calais (62)", 'londres, london, douvres, dover']];
let horsNoms = null;
const horsFrance = q => { if (/\(|\d/.test(q)) return null;
  if (!horsNoms) { horsNoms = new Map(); for (const [pays, par, L] of ETRANGER) for (const x of L.split(', ')) horsNoms.set(nu(x), {pays, par}); }
  return horsNoms.get(nu(q.replace(/^\s*(à|a|au|aux|vers|pour)\s+(?=\S{3})/i, '').replace(/,?\s*(suisse|espagne|italie|belgique|allemagne|luxembourg)\s*$/i, m => nu(m) === nu(q) ? m : ''))) || null; };
const direHors = (q, h) => `« ${q.trim()} » est hors de France (${h.pays}) : les routes et les bornes connues ici s'arrêtent à la frontière. Gardez-y assez de batterie pour la suite.`;
// Commune la plus probable d'abord. Tolère un article oublié, une faute de frappe ou de dictée, un code postal, « centre », « 3e »…
const sansArticle = n => n.replace(/^(l|le|la|les) /, '');
// Codes postaux : chargés seulement si l'on en tape un. Les plus grandes communes du code d'abord.
let codes = null;
const codeTape = () => [...document.querySelectorAll('input')].some(i => /\b\d{5}\b/.test(i.value));
const duCode = code => !codes ? [] : communes.filter(c => (codes.get(c[5]) || '').split(',').some(x => x.includes('-') ? x.slice(0, 5) <= code && code <= x.slice(6) : x === code)).slice(0, 12);
const chercheVille = q => { if (estIci(q)) return position ? [position] : [];
  const code = (q.match(/\b(\d{5})\b/) || [])[1], dep = (q.match(/\((\w+)\)/) || [])[1] || code && (/^97/.test(code) ? code.slice(0, 3) : code.slice(0, 2)), n = nu(q.replace(/\(.*\)|\b\d{5}\b/g, '').replace(/^\s*(à|a|au|aux|vers|pour)\s+(?=\S{3})/i, ''));
  if (code && !n) return duCode(code);
  if (n.length < 2) return [];
  const ici = c => !dep || c[1] === dep || dep === '20' && /^2[AB]$/.test(c[1]), tri = (L, juste) => [...L.filter(juste), ...L.filter(c => !juste(c))].slice(0, 8);
  // « Saint-Martin 34170 » : la commune de ce nom dans ce code postal, s'il y en a une
  if (code && codes) { const V = duCode(code).filter(c => sansArticle(c[6]).startsWith(sansArticle(n))); if (V.length) return V; }
  // déjà triées par population ; l'outre-mer après, faute de route pour y aller : « Saint-Denis » est d'abord celle de Seine-Saint-Denis
  const memes = communes.filter(c => c[6].startsWith(n) && ici(c)), loin = c => c[1].length === 3, debut = [...memes.filter(c => !loin(c)), ...memes.filter(loin)];
  if (horsFrance(q) && !debut.some(c => c[6] === n)) return [];
  if (debut.length) {
    // « Clermont », « Aix » : la grande ville de ce nom passe avant un petit homonyme exact
    const exact = debut.find(c => c[6] === n), ville = debut.find(c => c[6].startsWith(n + ' '));
    const L = tri(debut, c => c[6] === n); return exact && ville && ville[7] <= 36 && exact[7] - ville[7] >= 16 ? [ville, ...L.filter(c => c !== ville)] : L; }
  if (n.length < 4) return [];
  const m = sansArticle(n), nus = communes.filter(c => ici(c) && sansArticle(c[6]).startsWith(m)); if (nus.length) return tri(nus, c => sansArticle(c[6]) === m);
  // une ou deux lettres d'écart, les noms proches les plus peuplés d'abord
  const colle = n.replace(/ /g, ''), max = colle.length >= 10 ? 2 : 1;
  const proches = communes.filter(ici).map(c => [ecartNoms(colle, c[6].replace(/ /g, ''), max), c]).filter(([d]) => d <= max).sort((a, b) => a[0] * 14 + a[1][7] - b[0] * 14 - b[1][7]).map(x => x[1]);
  if (proches.length) return proches.slice(0, 8);
  // sinon, le plus long bout de la phrase qui est une commune : « Nantes centre », « Lyon 3e »
  const mots = n.split(' '), noms = new Map(); for (const c of communes) if (ici(c) && !noms.has(c[6])) noms.set(c[6], c);
  for (let k = mots.length - 1; k > 0; k--) for (let i = 0; i + k <= mots.length; i++) { const c = noms.get(mots.slice(i, i + k).join(' ')); if (c && c[6].length > 2) return [c]; }
  return []; };
// Les autres communes que la saisie pouvait désigner : homonymes, ou une ville bien plus grande à une lettre près.
function confusions(q, v) {
  if (!v || !v[1] || estIci(q) || /\(/.test(q)) return [];
  if (/^\s*\d{5}\s*$/.test(q)) return duCode(q.trim()).filter(c => c !== v).slice(0, 5);
  const n = nu(q), juste = v[6] === n, L = chercheVille(q).filter(c => c !== v && (c[6] === n || !juste && c[7] < v[7] + 14)), g = n.length >= 4 && v[7] > 30 ? communes.find(c => c[7] <= Math.min(40, v[7] - 14) && c !== v && ecartNoms(n, c[6], 1) <= 1) : null;
  return [...new Set([g, ...L].filter(Boolean))].slice(0, 3);
}
function distance2(a, b, c, d) { const k = Math.PI / 180, x = (d - b) * k * Math.cos((a + c) / 2 * k), y = (c - a) * k; return 6371 * Math.hypot(x, y); }
let previsions = null, previsionsA = 0;
// Communes : colonnes compactes → [nom, département, lat, lon, altitude, INSEE, nom sans accents], les grandes villes d'abord.
function deplier(v) {
  const noms = v.nom.split('\n'), codes = v.insee.split('\n'); let la = 0, lo = 0;
  return noms.map((n, i) => { la += v.lat[i]; lo += v.lon[i]; const c = codes[i]; return [n, c.slice(0, c.startsWith('97') ? 3 : 2), la / 1e3, lo / 1e3, v.alt[i], c, nu(n), v.p[i]]; }).sort((a, b) => a[7] - b[7]);
}
async function listes() {
  const vieux = (t, min) => Date.now() - t > min * 60000;
  // tout en même temps : sur un réseau lent, l'attente compte plus que le poids
  await Promise.all([
    // sans prévision, le calcul se fait à la température de la voiture et sans vent
    !previsions || vieux(previsionsA, 60) ? sansAttendre(lire('previsions.json').then(p => { if (!p.t0 || !p.pts?.length || p.temp?.length !== p.pts.length) throw new Error('prévisions'); previsions = p; previsionsA = Date.now(); }).catch(() => { previsions = null; })) : null,
    !evenements || vieux(evenementsA, 5) ? sansAttendre(lire('evenements.json').then(e => { evenements = e; }, () => { /* on garde les anciens, avec leur âge */ }).then(() => { evenementsA = Date.now(); })) : null,
    communes ? null : lire('villes.json').then(v => { communes ??= deplier(v); }),
    // sans ce fichier, un nom de commune marche toujours
    codes || !codeTape() ? null : sansAttendre(Promise.all([lire('codes.json'), lire('villes.json')]).then(([c, v]) => { const L = c.codes.split('\n'), I = v.insee.split('\n'); if (L.length === I.length) codes = new Map(I.map((x, i) => [x, L[i]])); }).catch(() => {})),
    !bornesLues || vieux(bornesA, 5) ? lireBornes() : null]);
}
// Les stations changent peu et restent en cache ; l'état des places, une vingtaine de Ko, est relu à part.
let bornesEnCours = null;
// « IONITY GmbH IONITY Larzac » se lit « IONITY Larzac » ; un nom coupé par la source à 40 lettres s'arrête à un mot entier.
const nomBorne = n => { const x = n.replace(/^(.+?) (?:GmbH|SAS|SARL)(?: \1\b)?(?= |$)/i, '$1'); return (n.length < 40 ? x : x.replace(/[\s-]+[^\s-]*$/, '').replace(/[\s,–-]+$/, '') + '…').replace(/\s+/g, ' ').trim(); };
const lireBornes = () => bornesEnCours ??= (async () => {
  const [b, p] = await Promise.all([bornesLues || lire('bornes.json'), sansAttendre(lire('places.json').catch(() => null))]);
  bornesLues = p && p.liste !== b.liste ? await lire('bornes.json').catch(() => b) : b;
  if (p && p.liste === bornesLues.liste) { bornesLues.stations.forEach((q, i) => { q[6] = p.libres[i]; q[7] = p.pris[i]; q[8] = p.hs[i]; q[9] = p.age[i]; }); bornesLues.lu = p.lu; }
  // sans état récent, « libre » ne veut plus rien dire ; hors réseau, places.json lui-même vient de la copie du téléphone et peut dater
  if (Date.now() - new Date(bornesLues.lu) > 3 * 3600e3) bornesLues.stations.forEach(q => { q[6] = q[7] = q[8] = 0; q[9] = null; });
  if (!bornesLues.nommees) { bornesLues.nommees = true; bornesLues.stations.forEach(q => { q[2] = nomBorne(q[2]); }); }
  bornesA = Date.now() - (p ? 0 : 4 * 60000);
})().finally(() => { bornesEnCours = null; });
const proposer = (id, V, q = '') => { const code = (String(q).match(/\b\d{5}\b/) || [''])[0];       // le navigateur ne montre que ce qui contient le texte tapé
  $(id).innerHTML = V.filter(c => c[1]).map(c => `<option value="${esc(c[0])} (${esc(c[1])})"${code ? ` label="${esc(c[0])} ${code}"` : ''}></option>`).join(''); };
const versMaps = (la, lo, arrets = []) => `https://www.google.com/maps/dir/?api=1&amp;travelmode=driving&amp;destination=${+la},${+lo}${arrets.length ? `&amp;waypoints=${arrets.map(b => `${+b[0]},${+b[1]}`).join('%7C')}` : ''}`;
const versWaze = (la, lo) => `https://waze.com/ul?ll=${+la},${+lo}&amp;navigate=yes`;
const lien = (url, nom) => `<a href="${url}" target="_blank" rel="noopener noreferrer">${nom}</a>`;
// Ce qu'on sait d'une borne : ses places (texte, couleur) et le reste, en petit.
// Jours fériés de France : 2 = presque tout est fermé (1er janvier, 1er mai, 25 décembre), 1 = comptés comme un dimanche, 0 = jour ordinaire.
const feries = new Map();
function ferie(d) {
  const a = d.getFullYear(), cle = a * 400 + d.getMonth() * 31 + d.getDate(); if (feries.has(cle)) return feries.get(cle);
  // Pâques, algorithme de Meeus
  const n = a % 19, c = Math.floor(a / 100), u = a % 100, k = (19 * n + c - (c >> 2) - Math.floor((c - Math.floor((c + 8) / 25) + 1) / 3) + 15) % 30, l = (32 + 2 * (c % 4) + 2 * (u >> 2) - k - u % 4) % 7, m = Math.floor((n + 11 * k + 22 * l) / 451), x = k + l - 7 * m + 114;
  const paques = new Date(a, Math.floor(x / 31) - 1, x % 31 + 1), jour = `${d.getMonth() + 1}-${d.getDate()}`, ecart = Math.round((new Date(a, d.getMonth(), d.getDate()) - paques) / 864e5);
  const r = ['1-1', '5-1', '12-25'].includes(jour) ? 2 : ['5-8', '7-14', '8-15', '11-1', '11-11'].includes(jour) || [1, 39, 50].includes(ecart) ? 1 : 0;
  feries.set(cle, r); return r;
}
const plages = (S, d) => { const x = ferie(d); return x === 2 ? [] : S[x ? 6 : (d.getDay() + 6) % 7]; };
// Horaires déclarés à un moment donné : true ouverte, false fermée (ou sans doute fermée, un jour férié), null inconnus.
function ouverte(q, t) {
  if (!q[15]) return true; if (q[15] < 0) return null;
  const d = new Date(t), m = d.getHours() * 60 + d.getMinutes();
  return plages(bornesLues.horaires[q[15] - 1], d).some(([a, b]) => m >= a && m < b);
}
function horaires(q, t) {
  const o = ouverte(q, t); if (!q[15]) return ''; if (o === null) return '. Horaires inconnus';
  const d = new Date(t), m = d.getHours() * 60 + d.getMinutes(), S = bornesLues.horaires[q[15] - 1], h = x => `${Math.floor(x / 60) % 24} h${x % 60 ? ' ' + String(x % 60).padStart(2, '0') : ''}`, fete = ferie(d);
  if (o) { const fin = plages(S, d).find(([a, b]) => m >= a && m < b)[1]; return `. Ouverte jusqu'à ${fin === 1440 ? 'minuit au moins' : h(fin)}${fete ? ', <b>jour férié</b> : horaires du dimanche, à vérifier' : ''}`; }
  const quand = t - Date.now() < 10 * 60000 ? 'en ce moment' : 'à votre passage', dite = fete ? `Sans doute fermée ${quand}</b>, jour férié` : `Fermée ${quand}</b>`;
  for (let k = 0; k < 9; k++) { const e = new Date(d.getFullYear(), d.getMonth(), d.getDate() + k), x = plages(S, e).find(([a]) => k || a > m); if (x) return `. <b>${dite}, ouvre ${k ? ['dimanche', 'lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi'][e.getDay()] + ' ' : ''}à ${h(x[0])}`; }
  return `. <b>${dite}`;
}
// Ce que vous avez payé, réseau par réseau. Une ou deux recharges ne font pas un tarif : la fourchette et le nombre le disent.
const auKwh = x => x.n > 1 && f(x.bas, 2) !== f(x.haut, 2) ? `${f(x.bas, 2)} à ${f(x.haut, 2)} €` : `${f(x.prix, 2)} €`;
function reseauxPayes(F) {
  const L = F.reseaux || [], s = $('#g-reseaux'); $('#fac-reseaux').hidden = L.length < 3; if (L.length < 3) return;
  const a = L[0], z = L[L.length - 1], moy = (F.pays.find(x => x.pays === 'France') || F.total).prix; if (!z.prix) return void ($('#fac-reseaux').hidden = true);
  $('#fac-reseaux h3').textContent = F.pays.some(x => x.pays === 'France') ? 'En France, réseau par réseau' : 'Réseau par réseau';
  $('#res-desc').textContent = `${a.nom} est le moins cher : −${f(100 * (1 - a.prix / z.prix))} % par rapport à ${z.nom}.`;
  const et = etroit(), l = et ? 360 : 720, g = et ? [104, 232] : [140, 520], pas = 44, X = v => g[0] + v / z.prix * (g[1] - g[0]);
  s.replaceChildren(); s.setAttribute('viewBox', `0 0 ${l} ${L.length * pas}`);
  L.forEach((x, i) => { const y = i * pas + 8, b = X(x.prix);
    el(s, 'text', {x: g[0] - 8, y: y + 12, 'text-anchor': 'end', class: 'fort'}, x.nom);
    el(s, 'text', {x: g[0] - 8, y: y + 28, 'text-anchor': 'end'}, pluriel(x.n, 'recharge'));
    el(s, 'path', {fill: 'var(--serie)', d: `M${g[0]},${y}H${b - 4}q4,0 4,4v16q0,4 -4,4H${g[0]}Z`});
    el(s, 'text', {x: Math.max(b, moy ? X(moy) : 0) + 8, y: y + 17, class: 'fort'}, `${f(x.prix, 2)} €`);
    el(s, 'text', {x: l - 4, y: y + 17, 'text-anchor': 'end'}, `${f(x.kw)} kW`);
    bulle(el(s, 'rect', {x: 0, y: y - 8, width: l, height: pas, fill: 'transparent'}), `${x.nom} : ${auKwh(x)} le kWh, ${pluriel(x.n, 'recharge')}, ${f(x.kwh)} kWh, ${f(x.kw)} kW en moyenne (borne ${x.rapide ? 'rapide' : 'lente'})`); });
  if (moy) el(s, 'line', {x1: X(moy), x2: X(moy), y1: 0, y2: L.length * pas, stroke: 'var(--texte)', 'stroke-width': 2, class: 'cerne-t'});
}
// Même réseau, reconnu dans le nom de la borne : ce qui y a été payé. Les bornes lentes n'annoncent rien pour une rapide.
const reseauPaye = nom => { const n = nu(nom).replace(/ /g, ''); return (donnees?.factures?.reseaux || []).find(r => r.rapide && n.includes(r.mot)); };
// Coût des recharges d'un plan : à chaque borne le prix payé chez ce réseau, sinon le prix moyen. `ailleurs` : points pris hors d'un arrêt du plan.
// Euros de plus (ou de moins) par % de batterie, face au prix moyen payé en France ; 0 chez un réseau jamais payé.
// Sans facture en France : la moyenne de toutes ; sans facture : le prix des réglages.
const prixBorne = D => D.prix?.v ?? 0, enFrance = D => ({prix: prixBorne(D)});
// D'où vient ce prix : jamais « votre prix » quand personne n'a rien payé ni rien choisi.
const AUPRIX = {france: 'à votre prix moyen payé en France', factures: 'à votre prix moyen payé', reglage: 'au tarif de vos réglages', bornes: 'au tarif public de vos réseaux', suppose: 'au prix moyen estimé'};
const DUPRIX = {france: 'prix moyen payé en France', factures: 'prix moyen payé', reglage: 'tarif de vos réglages', bornes: 'tarif public de vos réseaux', suppose: 'prix moyen estimé'};
const auPrix = D => AUPRIX[D.prix?.source] || AUPRIX.suppose, duPrix = D => DUPRIX[D.prix?.source] || DUPRIX.suppose, paye = D => /^fa|^fr/.test(D.prix?.source || '');
// Une voiture qui dort n'a pas roulé ces 30 derniers jours : on nomme le mois de ses derniers trajets.
const derniersJours = D => D.etat?.repos > 30 && D.journal?.length ? `vos derniers trajets (${moisEcrit(`${D.journal[0][0].slice(5, 7)}/${D.journal[0][0].slice(0, 4)}`)})` : 'vos 30 derniers jours';
// Tout ce qui entre dans la batterie, prises comprises : sans facture, la part de recharge lente est comptée au tarif réglementé.
const prixMoyen = D => !paye(D) && D.prix?.usage ? D.prix.usage.v : prixBorne(D);
const duPrixMoyen = D => paye(D) || !D.prix?.usage ? duPrix(D) : D.prix.usage.lent === 0 ? 'recharge rapide uniquement' : D.prix.usage.lent === 100 ? 'recharge lente uniquement' : `${D.prix.usage.lent} % de recharge lente`;
const un = x => f(x, Number.isInteger(x) ? 0 : 1), euros = x => x > 0 && x < 1 ? 'Moins de 1' : f(x);
const surPrix = (D, q) => { const x = reseauPaye(q[2]), m = prixBorne(D); return x && m ? (x.prix - m) * (D.capacites_kwh[0] + D.capacites_kwh[1]) / 200 / (1 - D.charge.perte) : 0; };
// Le même trajet à la même allure, en préférant les réseaux moins chers : 5 min valent 1 €. Proposé à partir de 4 €, jamais choisi d'office.
// L'économie ne compte que l'écart de prix du kWh : arriver avec moins de batterie n'est pas une économie.
function moinsCher(D, S, base, options, vite, B) {
  if (!vite.arrets.length || vite.ici || options.branche || !prixBorne(D)) return null;
  const e = plusRapide(D, S, base, vite.allure, {...options, P: vite.P, euro: 5}); if (!e) return null;
  const surcout = t => deroule(D, S, t, base, B).reduce((a, p) => p.borne ? a + (p.a - p.de) * surPrix(D, p.borne.q) : a, 0);
  e.gagne = surcout(vite) - surcout(e); e.plus = e.duree - vite.duree;
  return e.gagne >= 4 && e.plus <= 20 ? e : null;
}
function coutRecharges(D, pas, ailleurs) {
  const prix = prixBorne(D), vus = new Map(), kwh = p => D.capacites_kwh.map(k => p / 100 * k / (1 - D.charge.perte)); if (!prix) return null;
  let points = Math.max(0, ailleurs), inconnus = points > 0, eur = points * prix;
  for (const p of pas) if (p.borne) { const x = reseauPaye(p.borne.q[2]), n = p.a - p.de; points += n; eur += n * (x ? x.prix : prix); if (x) vus.set(x.nom, x.prix); else inconnus = true; }
  if (points <= 0) return null;
  const L = [...vus].map(([n, p]) => `${esc(n)} (${f(p, 2)} €)`), noms = L.length > 1 ? `${L.slice(0, -1).join(', ')} et ${L[L.length - 1]}` : L[0];
  return {eur: kwh(eur), dit: !L.length ? `${auPrix(D)} (${f(prix, 2)} €/kWh). Tarif variable selon le réseau.` : `tarifs payés chez ${noms}${inconnus ? `, ${f(prix, 2)} € ailleurs` : ''}, ${moisEcrit(D.factures.fin.slice(3, 5) + '/' + D.factures.fin.slice(6))}.`};
}
function dejaPaye(nom) {
  const F = donnees?.factures, x = reseauPaye(nom);
  return x ? `. Tarif payé chez ${esc(x.nom)} : ${auKwh(x)} le kWh (${moisEcrit(F.fin.slice(3, 5) + '/' + F.fin.slice(6))})` : '';
}
function direBorne(q, cote, t = Date.now()) {
  const [la, lo, , adr, , n, lib, , hs, age, res, , , , aire] = q;
  const vieux = age === null ? null : age + (Date.now() - new Date(bornesLues.lu)) / 60000, quand = vieux === null ? '' : vieux < 60 ? `il y a ${f(Math.max(1, vieux))} min` : `il y a ${f(vieux / 60)} h`;
  const etat = age === null ? (hs === n ? 'Signalée hors service' : 'État inconnu') : tropTot(t) ? pluriel(n, 'place') : lib ? `${lib} libre${lib > 1 ? 's' : ''} sur ${n}` : `Aucune place signalée libre sur ${n}`;
  const liens = `${lien(versMaps(la, lo), 'Google Maps')} ${lien(versWaze(la, lo), 'Waze')}`, texte = () => `${esc(adr)}${quand ? `${adr ? '. ' : ''}Données mises à jour ${quand}` : ''}${hs && hs < n ? `. ${hs} hors service` : ''}${horaires(q, t)}${res ? '. Accès réservé' : ''}${estTesla(q) ? ". <b>Pas toujours ouverte aux autres marques</b> : vérifiez dans l'application Tesla, qui sert aussi à payer" : ''}${q[16] === 1 ? '. Carte bancaire acceptée' : q[16] === 0 ? '. Application ou badge requis' : ''}${!aire ? '' : cote === 'bon' ? ". Aire d'autoroute, dans votre sens (estimation)" : ". Aire d'autoroute : vérifiez qu'elle est dans votre sens"}${dejaPaye(q[2])}`, detail = () => `${texte()}. ${liens}`;
  if (ouverte(q, t) === false) return {puce: '<span class="puce-b non">Fermée</span>', detail: detail(), texte: texte(), liens};
  return {puce: `<span class="puce-b ${age === null ? (hs === n ? 'non' : '') : tropTot(t) ? '' : lib ? 'oui' : 'non'}">${etat}</span>`,
    detail: detail(), texte: texte(), liens};
}
function ligneBorne(q, ou, cote, t) {
  const b = direBorne(q, cote, t);
  return `<li class="borne-l"><div class="b-tete"><b>${esc(q[2].trim())}</b> ${b.puce}</div><p class="b-ou">${q[4]} kW, ${ou}</p>\n    <span class="sous">${b.texte}.</span><p class="b-liens">${b.liens}</p></li>`;
}
// Par la route, d'un point à une borne : minutes, km, et de quoi en déduire la batterie. Tout près, ou hors du réseau : à vol d'oiseau, 30 % de plus à 40 km/h.
function parLaRoute(A, P, q) {
  const droit = 1.3 * distance2(A[2], A[3], q[0], q[1]), court = {min: droit * 1.5, km: droit, auto: 0, monte: 0, descend: 0};
  if (!P || droit < 4 || q[11] == null) return court;
  const {u, v, km, s, alt, u: {length: n}} = reseau, e = q[11], d = q[12] / 10, acces = q[13] / 10; if (e >= n) return court;
  const x = Math.min(1, d / km[e]), [t, k, i] = [[u[e], x], [v[e], 1 - x]].map(([i, r]) => [P.T[i] + r * s[e] + acces * 90, P.K[i] + r * km[e] + acces, i]).sort((a, b) => a[0] - b[0])[0], dz = (q[17] ?? alt[i]) - alt[i];
  return Number.isFinite(t) ? {min: t / 60, km: k, auto: P.M[i], monte: P.H[i] + Math.max(0, dz), descend: P.B[i] + Math.max(0, -dz)} : court;
}
async function chercherBornes() {
  const dit = $('#bornes-dit'), q = $('#i-ville').value;
  if (q.trim().length < 2) { dit.textContent = ''; $('#bornes-liste').replaceChildren(); $('#bornes-note').hidden = $('#bornes-plus').hidden = true; return; }
  try { if (!communes) dit.textContent = 'Chargement des bornes…'; await listes(); } catch { dit.textContent = 'La liste des bornes ne répond pas. Réessayez dans un instant.'; return; }
  if (estIci(q)) try { dit.textContent = 'Recherche de votre position…'; await localiser(); } catch (e) { dit.textContent = e.message; $('#bornes-liste').replaceChildren(); $('#bornes-note').hidden = $('#bornes-plus').hidden = true; return; }
  if (q !== $('#i-ville').value) return;                                   // la saisie a continué pendant le chargement
  // une adresse : les distances partent de la rue, sinon de la mairie, et la page le dit
  const x = adresse(q), V = x ? chercheVille(x[0]) : sansCommune(q) ? [] : chercheVille(q); let v = V[0], perdue = '';
  if (x && v?.[5]) { const R = chercheRue(await ruesDe(v), x[1])[0]; if (q !== $('#i-ville').value) return; if (R) v = [`${R[0]}, ${v[0]}`, v[1], R[1], R[2], v[4]]; else perdue = ' Rue introuvable : distances depuis la mairie.'; }
  if (!x) proposer('#villes', V, q);
  if (!v) { dit.textContent = sansCommune(q) ? `Dans quelle commune ? Écrivez par exemple « ${q.trim()}, Lyon ».` : horsFrance(q) ? direHors(q, horsFrance(q)) : 'Commune introuvable.'; $('#bornes-liste').replaceChildren(); $('#bornes-note').hidden = $('#bornes-plus').hidden = true; return; }
  const kw = +$('#i-kw').value, libres = $('#i-libres').checked;
  const L = bornesLues.stations.map(b => [distance2(v[2], v[3], b[0], b[1]), b]).filter(([d, b]) => d <= 50 && b[4] >= kw && (!libres || b[6] > 0 && ouverte(b, Date.now()) !== false)).map(([, b]) => [null, b]);
  // la vraie route dès que le réseau est là ; en attendant, ou s'il ne vient pas, une estimation
  const P = reseau ? parcourir(v, 1) : null; L.forEach(x => { x[0] = parLaRoute(v, P, x[1]); }); L.sort((a, b) => a[0].min - b[0].min);
  if (!P) chargerReseau().then(() => { if (q === $('#i-ville').value) chercherBornes(); }, () => { /* l'estimation reste */ });
  dit.textContent = `${L.length ? `${L.length} station${L.length > 1 ? 's' : ''}` : 'Aucune station'} à moins de 50 km ${/^[aeiouyh]/.test(nu(nomVille(v))) ? "d'" : 'de '}${nomVille(v)}${L.length > 5 ? ', les plus proches d\'abord' : ''}.${perdue}`;
  if (!x) { const C = confusions(q, v); if (C.length) { dit.insertAdjacentHTML('beforeend', `<span class="autre-ville">Pas ${esc(nomVille(v))} ? ${C.map((c, k) => `<button type="button" data-k="${k}">${esc(nomVille(c))}</button>`).join(' ')}</span>`);
    dit.querySelectorAll('[data-k]').forEach(b => { b.onclick = () => { $('#i-ville').value = nomVille(C[+b.dataset.k]); chercherBornes(); }; }); } }
  // depuis sa position, voiture garée : ce qu'il resterait en arrivant (route comptée 1,4 fois plus longue, et le surcoût d'un départ)
  const E = donnees?.etat, reste = (r, b) => { if (!P || !estIci(q) || !E || !E.conso || E.etat !== 'garee') return '';
    const g = depense(donnees, {...r, s: r.min * 60, alt: b[17] ?? 0, la: b[0], lo: b[1], cap: cap(v[2], v[3], b[0], b[1])}, 110, h => meteo(b[0], b[1], Date.now() + h * 3600e3)), dep = donnees.depart; if (!g) return '';
    const n = E.niveau - g.total - (dep?.points || 0), m = E.niveau - g.pire - (dep?.haut || 0); return n < 1 ? ', hors de portée' : `, arrivée à ${f(n)} %${m < 5 ? m < 1 ? ', risque de ne pas arriver' : `, minimum ${f(m)} %` : ''}`; };
  const lister = n => { $('#bornes-liste').innerHTML = L.slice(0, n).map(([d, b]) => ligneBorne(b, `à ${f(d.km, d.km < 10 ? 1 : 0)} km, ${dureeM(d.min)}${reste(d, b)}`)).join(''); $('#bornes-plus').hidden = L.length <= n || n >= 30; insecables($('#bornes-liste')); };
  lister(5); { let n = 5; $('#bornes-plus').onclick = () => { lister(n += 5); $('#bornes-liste').children[n - 5]?.querySelector('a')?.focus({preventScroll: true}); }; }
  $('#bornes-note').hidden = false;
  $('#bornes-note').textContent = `${P ? 'Distances par la route, bouchons non inclus.' : 'Distances estimées, calcul par la route en cours.'} Disponibilité : opérateurs, ${depuis(bornesLues.lu)}.`;
  insecables($('#s-bornes'));
}
{ let t = 0; const f = $('#f-bornes'); f.oninput = () => { clearTimeout(t); t = setTimeout(chercherBornes, 250); }; f.onsubmit = e => { e.preventDefault(); chercherBornes(); }; }

// --- les bornes sur le trajet ---
// Le réseau routier (ROUTE 500, IGN) est dans la page : le trajet se calcule ici, rien n'est demandé à personne.
let reseau = null;
// Un seul téléchargement à la fois, même demandé de plusieurs endroits.
let reseauVient = null;
const chargerReseau = () => reseau ? Promise.resolve() : reseauVient ??= lireReseau().finally(() => { reseauVient = null; });
async function lireReseau() {
  const r = await lire('routes.json'), cumul = L => { let t = 0; return Int32Array.from(L, x => t += x); };
  const lat = Float64Array.from(cumul(r.lat), x => x / 1e3), lon = Float64Array.from(cumul(r.lon), x => x / 1e3), u = cumul(r.u), v = Int32Array.from(r.w, (w, i) => u[i] + w);
  const debut = new Int32Array(lat.length + 1);
  for (let i = 0; i < u.length; i++) { debut[u[i] + 1]++; debut[v[i] + 1]++; }
  for (let i = 0; i < lat.length; i++) debut[i + 1] += debut[i];
  const ou = debut.slice(), arete = new Int32Array(2 * u.length);
  for (let i = 0; i < u.length; i++) { arete[ou[u[i]]++] = i; arete[ou[v[i]]++] = i; }
  reseau = {version: r.version, lat, lon, u, v, km: Float64Array.from(r.hm, x => x / 10), mo: r.mo, de: r.de, alt: cumul(r.alt), s: r.s, am: Float64Array.from(r.am, x => x / 10), va: r.va, debut, arete, paye: new Float64Array(u.length), viaduc: new Set(r.pv)};
  if (r.pe) cumul(r.pe).forEach((e, i) => { reseau.paye[e] = r.ph[i] / 10; });
}
// La route la plus rapide entre une commune et chaque carrefour. sens = 1 : on en part ; -1 : on y va (les montées s'inversent).
// interdit : arête → sens fermés (1, 2 ou 3 pour les deux).
// Bouger un curseur ne change pas la route : les 8 dernières recherches sont gardées en mémoire vive, jamais ailleurs.
let parcours = {reseau: null, L: []};
function parcourir(ville, sens = 1, interdit = null) {
  const libre = !!interdit && interdit === reseau.payants;                 // « sans péage » se garde aussi ; une route fermée, non
  if (interdit && interdit.size && !libre) return chercherPartout(ville, sens, interdit);
  if (parcours.reseau !== reseau) parcours = {reseau, L: []};
  const L = parcours.L, i = L.findIndex(x => x.libre === libre && x.sens === sens && x.la === ville[2] && x.lo === ville[3]), x = i < 0 ? {libre, sens, la: ville[2], lo: ville[3], r: chercherPartout(ville, sens, libre ? interdit : null)} : L.splice(i, 1)[0];
  L.unshift(x); L.length = Math.min(L.length, 8);
  return x.r;
}
function chercherPartout(ville, sens, interdit) {
  const {lat, lon, u, v, km, s, am, mo, de, debut, arete} = reseau, n = lat.length, neuf = () => new Float64Array(n);
  const T = neuf().fill(Infinity), K = neuf(), M = neuf(), H = neuf(), B = neuf(), par = new Int32Array(n).fill(-1), via = new Int32Array(n).fill(-1), tas = [];
  const pousser = (t, i) => { let k = tas.length; tas.push([t, i]); while (k) { const p = (k - 1) >> 1; if (tas[p][0] <= t) break; tas[k] = tas[p]; k = p; } tas[k] = [t, i]; };
  const tirer = () => { const a = tas[0], x = tas.pop(); if (tas.length) { let k = 0; for (;;) { let c = 2 * k + 1; if (c >= tas.length) break; if (c + 1 < tas.length && tas[c + 1][0] < tas[c][0]) c++; if (tas[c][0] >= x[0]) break; tas[k] = tas[c]; k = c; } tas[k] = x; } return a; };
  // de la mairie aux carrefours voisins : à vol d'oiseau, 30 % de plus, à 40 km/h
  Array.from(lat, (_, i) => [distance2(ville[2], ville[3], lat[i], lon[i]) * 1.3, i]).sort((a, b) => a[0] - b[0]).slice(0, 8).forEach(([d, i]) => { T[i] = d * 90; K[i] = d; pousser(T[i], i); });
  while (tas.length) {
    const [t, i] = tirer();
    if (t > T[i]) continue;
    for (let k = debut[i]; k < debut[i + 1]; k++) { const e = arete[k], droit = u[e] === i, j = droit ? v[e] : u[e], tt = t + s[e];
      if (interdit && interdit.get(e) & (droit === (sens === 1) ? 1 : 2)) continue;
      if (tt < T[j]) { const m = droit === (sens === 1); T[j] = tt; K[j] = K[i] + km[e]; M[j] = M[i] + am[e]; H[j] = H[i] + (m ? mo : de)[e]; B[j] = B[i] + (m ? de : mo)[e]; par[j] = i; via[j] = e; pousser(tt, j); } }
  }
  return {T, K, M, H, B, par, via};
}
// Un tronçon A → B : la route, morceau par morceau, et chaque borne ramenée dessus (pos : km où on la quitte ; ecart : ce que coûte l'aller jusqu'à elle).
// Altitude d'un point libre (votre position) : celle de la commune ou du carrefour le plus proche.
function altitudeDe(ville) {
  if (Number.isFinite(ville[4])) return ville[4];
  let m = Infinity, z = null; const voir = (la, lo, a) => { const d = Math.abs(la - ville[2]) + Math.abs(lo - ville[3]) * .7; if (d < m && Number.isFinite(a)) { m = d; z = a; } };
  communes.forEach(c => voir(c[2], c[3], c[4])); reseau.lat.forEach((la, i) => voir(la, reseau.lon[i], reseau.alt[i]));
  return z;
}
function surLaRoute(A, B, kwMin, interdit) {
  const {u, v, km, s, am, mo, de, lat, lon, alt} = reseau, a = parcourir(A, 1, interdit), b = parcourir(B, -1, interdit);
  let c = -1, mieux = Infinity;
  for (let i = 0; i < a.T.length; i++) if (a.T[i] + b.T[i] < mieux) { mieux = a.T[i] + b.T[i]; c = i; }
  if (c < 0) return null;
  const total = [mieux, a.K[c] + b.K[c], a.M[c] + b.M[c]], suite = [c], chemin = [];
  for (let i = c; a.par[i] >= 0; i = a.par[i]) suite.unshift(a.par[i]);
  const avant = suite.length; for (let i = c; b.par[i] >= 0; i = b.par[i]) suite.push(b.par[i]);
  const deb = suite[0], fin = suite[suite.length - 1], bout = (ville, i, t, k, vers) => { const z = altitudeDe(ville), dz = z === null ? 0 : vers ? alt[i] - z : z - alt[i]; return ({km: k, auto: 0, s: t, monte: Math.max(0, dz), descend: Math.max(0, -dz), la: ville[2], lo: ville[3], alt: vers || z === null ? alt[i] : z, cap: vers ? cap(ville[2], ville[3], lat[i], lon[i]) : cap(lat[i], lon[i], ville[2], ville[3])}); };
  chemin.push(bout(A, deb, a.T[deb], a.K[deb], true));
  for (let k = 1; k < suite.length; k++) { const i = suite[k - 1], j = suite[k], e = k < avant ? a.via[j] : b.via[i], d = u[e] === i;
    chemin.push({km: km[e], auto: am[e], paye: reseau.viaduc.has(e) ? 0 : reseau.paye[e], viaduc: reseau.viaduc.has(e), s: s[e], monte: (d ? mo : de)[e], descend: (d ? de : mo)[e], la: (lat[i] + lat[j]) / 2, lo: (lon[i] + lon[j]) / 2, alt: alt[j], cap: cap(lat[i], lon[i], lat[j], lon[j])}); }
  chemin.push(bout(B, fin, b.T[fin], b.K[fin], false));
  // sens de parcours de chaque arête de la route : une aire de l'autre chaussée n'est pas atteignable
  const sens = new Map(), entree = new Map(); let km0 = a.K[deb];
  for (let k = 1; k < suite.length; k++) { const e = k < avant ? a.via[suite[k]] : b.via[suite[k - 1]]; sens.set(e, u[e] === suite[k - 1] ? 1 : 2); entree.set(e, km0); km0 += km[e]; }
  const jusqua = (P, e, d, acces) => { const x = Math.min(1, d / km[e]), p = P.T[u[e]] + x * s[e], q = P.T[v[e]] + (1 - x) * s[e];
    return p < q ? [p + acces * 90, P.K[u[e]] + x * km[e] + acces, u[e]] : [q + acces * 90, P.K[v[e]] + (1 - x) * km[e] + acces, v[e]]; };
  // Une borne posée sur une autre route de même durée ne fait pas perdre de temps, mais elle change tout le reste (tracé, relief, météo, arrêts voisins).
  // Où quitte-t-on la route pour l'atteindre, où la retrouve-t-on ? Plus de 20 km de route sautés : ce n'est plus ce trajet-ci.
  const sur = new Map(); { let t = a.K[deb]; suite.forEach((i, k) => { if (k) t += km[k < avant ? a.via[i] : b.via[suite[k - 1]]]; sur.set(i, t); }); }
  const rejoint = (P, i, bord) => { while (!sur.has(i)) { if (P.par[i] < 0) return bord; i = P.par[i]; } return sur.get(i); };
  const L = [], ailleurs = [];                // `ailleurs` : jamais au plan, mais utile si la borne prévue est en panne
  for (const q of bornesLues.stations) {
    if (q[4] < kwMin || q[11] == null || q[8] === q[5]) continue;            // hors service : écartée
    const x = jusqua(a, q[11], q[12] / 10, q[13] / 10), y = jusqua(b, q[11], q[12] / 10, q[13] / 10);
    if (x[0] + y[0] - total[0] > 900) continue;
    const parcours = sens.get(q[11]), cote = !q[14] ? null : q[14] === 4 ? 'bon' : q[14] === 3 || !parcours ? 'inconnu' : q[14] === parcours ? 'bon' : 'oppose';
    if (cote === 'oppose') continue;
    (!parcours && rejoint(b, y[2], total[1]) - rejoint(a, x[2], 0) > 20 ? ailleurs : L).push({q, cote, de: x[1], pos: Math.max(0, Math.min(total[1], (x[1] - y[1] + total[1]) / 2)), ecart: x.map((c, i) => Math.max(0, (c + y[i] - total[i]) / 2)), km: Math.max(0, x[1] + y[1] - total[1])});
  }
  return {total, L, ailleurs, chemin, sens, entree, depart: altitudeDe(A) ?? alt[deb]};
}
const cap = (a, b, c, d) => Math.atan2((d - b) * Math.cos((a + c) / 2 * Math.PI / 180), c - a);       // radians, 0 = nord, sens horaire
// Événements signalés sur ce tronçon, dans le sens parcouru. sens 0 : les deux sens, ou inconnu.
function signales(x) {
  if (!evenements || evenements.routes !== reseau.version) return [];
  return evenements.liste.flatMap(e => { const ou = e.sur.filter(([a, , s]) => x.sens.has(a) && (!s || s === x.sens.get(a))).map(([a, hm]) => x.entree.get(a) + (x.sens.get(a) === 1 ? hm / 10 : reseau.km[a] - hm / 10));
    return ou.length ? [{...e, pos: Math.max(0, Math.min(...ou))}] : []; });
}
const relever = S => { S.evenementsA = evenementsA; S.signales = S.troncons.flatMap(([x, decal]) => signales(x).map(e => ({...e, pos: e.pos + decal}))); };
const NATURES = {fermee: [0, 'route fermée'], accident: [1, 'accident'], bouchon: [2, 'bouchon'], eboulement: [2, 'éboulement ou affaissement'], neige: [2, 'neige ou verglas'], obstacle: [3, 'obstacle sur la route'], animaux: [3, 'animaux sur la route'], alternat: [3, 'circulation alternée'], voie: [4, 'une voie fermée'],
  basculement: [4, 'circulation basculée sur l\'autre chaussée'], meteo: [4, 'chaussée dégradée par la météo'], travaux: [5, 'travaux'], etroites: [5, 'voies rétrécies'], panne: [5, 'véhicule en panne'], chaussee: [6, 'chaussée abîmée'], aire: [6, 'aire de service fermée'], vitesse: [7, 'vitesse limitée']};
// Ce qui vaudra à l'heure du passage, regroupé par endroit (3 km), le plus gênant d'abord s'il faut choisir.
function surPlaceAlors(S, P, depart, retard = () => 0) {
  const V = S.signales.filter(e => { const t = depart + (lireA(P, 'min', e.pos) + retard(e.pos)) * 60000, h = new Date(t).getHours();
    return NATURES[e.quoi] && (!e.de || +new Date(e.de) <= t) && (!e.a || +new Date(e.a) > t) && !(e.periode === 'nuit' && h >= 7 && h < 20) && !(e.periode === 'jour' && (h < 7 || h >= 20)); }).sort((a, b) => a.pos - b.pos);
  const G = []; for (const e of V) { const g = G[G.length - 1]; if (g && g.route === e.route && e.pos - g.pos < 3) g.L.push(e); else G.push({pos: e.pos, route: e.route, ville: e.ville, L: [e]}); }
  G.forEach(g => { g.L.sort((a, b) => NATURES[a.quoi][0] - NATURES[b.quoi][0]); g.rang = NATURES[g.L[0].quoi][0] + (g.L[0].accotement ? 3 : 0);
    const mots = g.L.filter(e => e.quoi !== 'vitesse').map(e => NATURES[e.quoi][1] + (e.accotement ? ' sur le bas-côté' : '')), v = Math.min(...g.L.map(e => e.vitesse || 999));
    g.quoi = [...new Set(mots), ...(v < 999 ? [`${v} km/h maximum`] : [])].join(', '); const recent = g.L[0]; g.vu = ['accident', 'bouchon', 'panne', 'obstacle', 'animaux'].includes(recent.quoi) && recent.de ? recent.de : null; });
  return G;
}
// Sans péage : toutes les arêtes payantes sont fermées. S'il n'existe aucun autre chemin, la route normale est rendue.
let sansPeage = false; try { sansPeage = !!localStorage.getItem('sansPeage'); } catch { /* navigation privée */ }
const payants = () => reseau.payants ??= new Map([...reseau.paye].flatMap((k, e) => k ? [[e, 3]] : []));
// Péage d'une voiture (classe 1), en euros : [estimation, bas, haut]. 28 liaisons aux tarifs 2026 (Vinci, et Paris-Lyon) contre les km payants
// de ce réseau : 12,6 c/km en médiane, 27 sur 28 entre 10 et 15,7. Le viaduc de Millau est un forfait, plus cher du 15 juin au 15 septembre.
function peage(S, quand) {
  const km = S.chemin.reduce((t, x) => t + (x.paye || 0), 0), d = new Date(quand), j = 100 * (d.getMonth() + 1) + d.getDate(), pont = S.chemin.some(x => x.viaduc) ? j >= 615 && j <= 915 ? 13.8 : 11.3 : 0;
  return {km, pont, eur: [.126, .1, .157].map(c => c * km + pont)};
}
// Minutes de route en plus sans péage ; gardé pour les mêmes villes, un curseur ne le recalcule pas.
let gratuits = {cle: '', plus: null};
function sansPayer(villes, S) {
  const cle = reseau.version + villes.map(v => `${v[2]},${v[3]}`).join(';');
  if (gratuits.cle !== cle) { let t = 0; for (let k = 1; k < villes.length && t !== null; k++) { const x = surLaRoute(villes[k - 1], villes[k], Infinity, payants()); t = x && Number.isFinite(x.total[0]) ? t + x.total[0] : null; } gratuits = {cle, t}; }
  return gratuits.t === null ? null : (gratuits.t - S.total[0]) / 60;
}
// Le tronçon, en évitant une route signalée fermée à l'heure du passage si le détour reste sous 30 min. Sinon la route directe, et la page prévient.
function eviter(A, B, kwMin, quand) {
  const gratuit = sansPeage && surLaRoute(A, B, kwMin, payants()), interdit = new Map(gratuit ? payants() : []), direct = gratuit || surLaRoute(A, B, kwMin), evites = []; let x = direct;
  for (let n = 0; x && n < 4; n++) {
    const F = signales(x).filter(e => { const t = quand + x.total[0] * 1300 * e.pos / x.total[1]; return e.quoi === 'fermee' && !e.accotement && (!e.de || +new Date(e.de) <= t) && (!e.a || +new Date(e.a) > t) && e.pos > 1 && e.pos < x.total[1] - 1; });
    if (!F.length) break;
    F.forEach(e => { e.sur.forEach(([a, , s]) => { if (x.sens.has(a) && (!s || s === x.sens.get(a))) interdit.set(a, (interdit.get(a) || 0) | (s || 3)); }); evites.push(e); });
    x = surLaRoute(A, B, kwMin, interdit);
  }
  return !x || !Number.isFinite(x.total[0]) || !direct || x.total[0] - direct.total[0] > 1800 ? {x: direct, evites: [], interdit: null} : {x, evites: evites.map(e => ({...e, plus: (x.total[0] - direct.total[0]) / 60})), interdit};
}
// Plusieurs tronçons bout à bout : les étapes voulues sont des points de passage obligés, avec leur pause.
function assembler(villes, pauses, kwMin, quand = Date.now()) {
  const S = {total: [0, 0, 0], L: [], ailleurs: [], chemin: [], etapes: [], signales: [], troncons: [], evites: [], interdit: new Map(), depart: 0};
  for (let k = 1; k < villes.length; k++) {
    const {x, evites, interdit} = eviter(villes[k - 1], villes[k], kwMin, quand + S.total[0] * 1300); if (!x) return null;
    S.evites.push(...evites); interdit?.forEach((v, e) => S.interdit.set(e, v));
    if (k === 1) S.depart = x.depart;
    for (const c of ['L', 'ailleurs']) x[c].forEach(b => S[c].push({...b, pos: b.pos + S.total[1], de: b.de + S.total[1]}));
    S.troncons.push([x, S.total[1]]);
    S.chemin.push(...x.chemin); S.total = S.total.map((t, i) => t + x.total[i]);
    if (k < villes.length - 1) { const [pause = 0, kw = 0] = pauses[k - 1] || []; S.etapes.push({ville: villes[k], pos: S.total[1], pause, kw}); }
  }
  S.L.sort((x, y) => x.pos - y.pos); relever(S);
  return S;
}
// Prévision au point le plus proche, à l'heure du passage. null : rien de prévu pour ce moment.
function meteo(la, lo, t) {
  if (!previsions) return null;
  const h = Math.round((t - new Date(previsions.t0)) / 3600e3); if (h < 0 || h >= previsions.temp[0].length) return null;
  let k = 0, m = Infinity; previsions.pts.forEach((p, i) => { const d = (p[0] - la) ** 2 + ((p[1] - lo) * .7) ** 2; if (d < m) { m = d; k = i; } });
  return {temp: previsions.temp[k][h] / 10, pluie: previsions.pluie[k][h] / 10, est: previsions.est[k][h], nord: previsions.nord[k][h], alt: previsions.pts[k][2]};
}
const MASSE = 1600, RENDEMENT = .85, SCX = .64;      // kg avec occupants, moteur et transmission, m² (constructeur, arrondis)
// Ce que la voiture porte en plus des trajets relevés : [nom, kg, m² de prise au vent, m² au pire]. Prises au vent déduites d'essais publiés, à 102, 126 et 130 km/h :
// coffre de toit + 2,9 à + 4,6 kWh aux 100 km (e-308, Kona), deux vélos sur le hayon + 8,3 (e-308, un seul essai).
const CHARGES = {'': ['', 0, 0, 0], passagers: ['deux passagers de plus', 150, 0, 0], pleine: ['voiture pleine', 300, 0, 0]}, DEHORS = {'': ['', 0, 0, 0], coffre: ['coffre de toit', 50, .16, .21], velos: ['vélos sur le hayon', 40, .33, .43]};
let fardeau = {bord: '', dehors: ''}; try { const c = (localStorage.getItem('chargement') || '').split('|'); if (Object.hasOwn(CHARGES, c[0]) && Object.hasOwn(DEHORS, c[1] || '')) fardeau = {bord: c[0], dehors: c[1] || ''}; } catch { /* navigation privée */ }
const porte = i => CHARGES[fardeau.bord][i] + DEHORS[fardeau.dehors][i], chargement = () => [CHARGES[fardeau.bord][0], DEHORS[fardeau.dehors][0]].filter(Boolean);
// Ce que coûte un morceau de route, en points de batterie. `quand` : heures écoulées au milieu du morceau → prévision à cet endroit.
function depense(D, x, allure, quand) {
  const m = D.route, cap100 = (D.capacites_kwh[0] + D.capacites_kwh[1]) / 200, lent = Math.max(0, x.km - x.auto), hA = x.auto / (allure * .93), hR = Math.max(lent / 90, (x.s - x.auto / reseau.va * 3600) / 3600), vR = hR ? lent / hR : 0, heures = hA + hR;
  if (!heures) return null;
  const M = quand(heures / 2), temp = M ? M.temp - .0065 * (x.alt - M.alt) : D.etat && D.etat.temp !== null ? D.etat.temp : 12;
  const base = m.a * x.km + m.b * heures + m.c * (x.auto * allure ** 2 + lent * vR ** 2 * 1.15), ecart = Math.max(0, 18 - temp) * heures, froid = m.froid * ecart;
  // vent de face, à hauteur de voiture : 60 % de celui prévu à 10 m
  const face = M ? -.6 * (M.est * Math.sin(x.cap) + M.nord * Math.cos(x.cap)) : 0, aero = (km, v) => km ? .5 * 1.25 * SCX * (Math.max(0, v + face) ** 2 - v ** 2) / 12.96 * km * 1000 / 3.6e6 / RENDEMENT / cap100 : 0;
  const vent = aero(x.auto, allure) + aero(lent, vR), pluie = M && M.pluie >= .3 ? .05 * base : 0;
  const relief = (MASSE + porte(1)) * 9.81 / 3.6e6 * (x.monte / RENDEMENT - x.descend * RENDEMENT) / cap100;
  // chargement : 1 % du poids en frottement des pneus, et l'air que prend ce qui dépasse
  const pneus = .01 * porte(1) * 9.81 * x.km / 3600 / RENDEMENT / cap100, air = (km, v) => km ? .5 * 1.25 * Math.max(0, v + face) ** 2 / 12.96 * km / 3600 / RENDEMENT / cap100 : 0, prise = porte(2) || porte(3) ? air(x.auto, allure) + 1.15 * air(lent, vR) : 0, enPlus = pneus + porte(2) * prise;
  return {heures, prevu: !!M, temp, base, froid, vent, pluie, relief, charge: enPlus, total: base + froid + vent + pluie + relief + enPlus, pire: base * Math.max(1.2, m.pire) + m.froid_haut * ecart + vent * (vent > 0 ? 1.3 : .7) + 2 * pluie + relief + 1.2 * pneus + porte(3) * prise};
}
// Batterie et temps cumulés le long de la route, à une allure donnée sur autoroute.
// Base : le modèle calé sur vos trajets (D.route). Par-dessus : relief et vent, par le calcul ; pluie, par une règle courante.
function profil(D, S, allure, depart) {
  const X = {km: [0], min: [0], pts: [0], pire: [0], alt: [S.depart]}, part = {base: 0, relief: 0, froid: 0, vent: 0, pluie: 0, charge: 0}, tm = [];
  // chaque départ à froid coûte un peu, mesuré sur vos trajets ; compté au premier kilomètre
  const froidDepart = D.depart ? [D.depart.points, D.depart.haut] : [.8, 1.3]; part.froid = froidDepart[0];
  let [k, h, p, w] = [0, 0, ...froidDepart], prevu = true, monte = 0, descend = 0;
  for (const x of S.chemin) {
    const d = depense(D, x, allure, t => meteo(x.la, x.lo, depart + (h + t) * 3600e3 * 1.25));           // 1,25 : les arrêts, en gros
    if (!d) continue;
    if (!d.prevu) prevu = false;
    k += x.km; h += d.heures; p += d.total; w += d.pire; monte += x.monte; descend += x.descend;
    for (const c in part) part[c] += d[c]; tm.push([d.temp, x.km]);
    X.km.push(k); X.min.push(h * 60); X.pts.push(p); X.pire.push(w); X.alt.push(x.alt);
  }
  return {...X, part, prevu, monte, descend, temp: tm.reduce((a, [t, d]) => a + t * d, 0) / k};
}
const lireA = (P, cle, x) => { const K = P.km; let a = 0, b = K.length - 1; if (x >= K[b]) return P[cle][b]; while (b - a > 1) { const m = (a + b) >> 1; if (K[m] <= x) a = m; else b = m; } return P[cle][a] + (K[b] > K[a] ? (x - K[a]) / (K[b] - K[a]) : 0) * (P[cle][b] - P[cle][a]); };
// Le risque d'une borne, en minutes : place incertaine, accès réservé, peu de points, côté de l'autoroute inconnu. Sert à choisir, pas à la durée annoncée.
// Tesla : une partie des stations refuse les autres marques, et le fichier public les dit toutes en accès libre. Dernier recours seulement.
const estTesla = q => /\btesla\b/i.test(q[2]);
// L'état des places ne vaut que pour les 2 h qui viennent : pleine ce matin ne dit rien de demain. `t` : l'heure de passage.
const tropTot = t => t > Date.now() + 2 * 3600e3;
const risque = ({q, cote}, t = Date.now()) => (estTesla(q) ? 30 : 0) + (q[9] === null ? 6 : tropTot(t) ? 0 : q[6] ? (q[9] > 120 ? 4 : 0) : 10) + (q[10] ? 5 : 0) + (q[5] < 4 ? 3 : 0) + (q[14] && cote !== 'bon' ? 6 : 0);
// Pour cent de batterie pour monter de `m` mètres ; négatif en descendant, moins ce que le moteur ne récupère pas.
const hausse = (D, m) => (MASSE + porte(1)) * 9.81 / 3.6e6 * (m > 0 ? m / RENDEMENT : m * RENDEMENT) / ((D.capacites_kwh[0] + D.capacites_kwh[1]) / 200);
// Mètres à gravir entre la route et la borne. La route n'a son altitude qu'aux carrefours : l'écart est borné à 7 % de pente sur le détour.
const montee = (P, pos, x) => { const z = x?.q?.[17]; if (z == null) return 0; const m = 70 * x.ecart[1]; return Math.max(-m, Math.min(m, z - lireA(P, 'alt', pos))); };
const NIVEAUX = [20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100];
const ALLURES = [90, 100, 110, 120], LIMITE = 130;      // 130 est montré, jamais conseillé : voies rapides à 110 et autoroutes à 130 ne sont pas distinguées ici
// Minutes pour passer de 0 à n % sur une borne de cette puissance : votre courbe, ou la borne si elle est plus lente.
function cumulCharge(D, kw) {
  const c = D.charge.courbe, borne = kw / 60 / (Math.max(...D.capacites_kwh) / 100 / (1 - D.charge.perte)), m = [0];
  for (let n = 0; n < 100; n++) m.push(m[n] + Math.max(D.voyage.lenteur[1] / c[Math.max(0, Math.min(c.length - 1, n - c[0].soc))].pm, 1 / borne));
  return m;
}
// Le trajet le plus rapide, recharges comprises, à une allure donnée sur autoroute. Toutes les suites de bornes et de niveaux de départ
// sont comparées (programmation dynamique) ; chaque étape doit passer même au pire de la consommation.
function plusRapide(D, S, niveau, allure, {arrivee = D.voyage.reserve, depart: quand = Date.now(), branche = false, repos = 0, euro = 0, P = profil(D, S, allure, quand)} = {}) {
  // une valeur invalide rendrait toutes les comparaisons fausses, donc tout trajet « possible » : mieux vaut aucun résultat
  if (![niveau, arrivee, quand, P.pts[P.pts.length - 1], P.pire[P.pire.length - 1], P.min[P.min.length - 1]].every(Number.isFinite)) return null;
  const R = D.voyage.reserve, local = 100 * (D.route.a + D.route.b / 40 + D.route.c * 1600) / 100 * 1.25;      // % par km de détour : 40 km/h, froid ou côte compris
  // sur 10 km de route, les 5 bornes les plus prometteuses : les autres ne gagneraient rien
  const cases = new Map(); for (const x of S.L) { const k = Math.floor(x.pos / 10); if (!cases.has(k)) cases.set(k, []); cases.get(k).push(x); }
  const risqueLa = x => risque(x, quand + lireA(P, 'min', x.pos) * 60000), dePlus = x => euro ? euro * surPrix(D, x.q) : 0, cout = x => risqueLa(x) + 40 * dePlus(x) + x.ecart[0] / 30 + 1500 / Math.min(100, x.q[4]) + (x.q[15] > 0 && [1.1, 1.7].some(k => ouverte(x.q, quand + lireA(P, 'min', x.pos) * k * 60000) === false) ? 15 : 0);      // sans doute fermée au passage
  const point = (x, pos, ecart) => ({x, pos, ecart, haut: montee(P, pos, x), min: lireA(P, 'min', pos), pts: lireA(P, 'pts', pos), pire: lireA(P, 'pire', pos)});
  // une étape où l'on peut se brancher : un gain gratuit en temps, puisque la pause est voulue
  const sejours = S.etapes.filter(e => e.kw && e.pause).map(e => point({sejour: e, gain: e.pause / 60 * e.kw * .9 / Math.max(...D.capacites_kwh) * 100}, e.pos, [0, 0]));
  const L = [...cases.values()].flatMap(l => l.length < 6 ? l : l.map(x => [cout(x), x]).sort((x, y) => x[0] - y[0]).slice(0, 5).map(x => x[1])).map(x => point(x, x.pos, x.ecart)).concat(sejours).sort((x, y) => x.pos - y.pos);
  // batterie (au pire) à garder en arrivant à une borne pour pouvoir continuer jusqu'à une autre, devant ou à côté, si elle est prise ; en dessous, l'arrêt est compté 10 min de plus
  const parKm = local * 1.2;
  // le voisinage ne dépend ni de l'allure ni de l'heure : calculé une fois par trajet et par borne, du plus proche au plus lointain
  const autour = S.autour ??= new Map(), rangees = S.rangees ??= [...S.L, ...S.ailleurs].filter(x => x.q[8] !== x.q[5]).sort((a, b) => a.pos - b.pos);
  const voisines = ({q, pos, ecart}) => { let V = autour.get(q); if (V) return V; V = []; let i = 0, j = rangees.length; while (i < j) { const c = (i + j) >> 1; if (rangees[c].pos < pos - 5) i = c + 1; else j = c; }
    for (; i < rangees.length && rangees[i].pos <= pos + 80; i++) { const x = rangees[i], devant = x.pos - pos; if (x.q === q) continue; const droit = distance2(q[0], q[1], x.q[0], x.q[1]) * 1.4; if (droit >= 1 && devant < -1) continue;
      V.push({q: x.q, b: (droit < 1 ? droit : Math.max(droit, devant + ecart[1] + x.ecart[1])) * parKm + Math.max(0, hausse(D, (x.q[17] ?? 0) - (q[17] ?? 0))) + 3}); }
    autour.set(q, V.sort((a, b) => a.b - b.b)); return V; };
  const besoin = y => { const t = quand + y.min * 1.3 * 60000, x = voisines(y.x).find(({q}) => !(q[15] > 0) || ouverte(q, t) !== false && ouverte(q, t + 45 * 60000) !== false); return x ? x.b : Infinity; };
  const depart = point(null, 0, [0, 0]), fin = point(null, S.total[1], [0, 0]), charges = new Map();
  // le plus fort besoin entre deux points : un col se passe avant que la descente ne rende
  const monter = (de, a) => { let m = Math.max(de.pire, a.pire); const K = P.km; let i = 0, j = K.length; while (i < j) { const c = (i + j) >> 1; if (K[c] > de.pos) j = c; else i = c + 1; } for (; i < K.length && K[i] < a.pos; i++) if (P.pire[i] > m) m = P.pire[i]; return m; };
  const points = [depart, ...L, fin]; for (let i = 0; i < points.length; i++) points[i].rang = i;
  const palier = points.map((p, i) => i ? monter(points[i - 1], p) : p.pire);
  // déjà en charge rapide : rester jusqu'à tel ou tel niveau fait partie du choix (sans nouveau branchement)
  const surPlace = branche ? cumulCharge(D, 100) : null, etats = [{x: depart, a: niveau, t: 0, h: 0, avant: null}, ...(surPlace ? NIVEAUX.filter(a => a > niveau).map(a => ({x: depart, a, t: surPlace[a] - surPlace[Math.round(niveau)], h: surPlace[a] - surPlace[Math.round(niveau)], avant: null})) : [])], parBorne = [];
  let mieux = null;
  // ce qui ne dépend que des deux points, calculé une fois pour tous les niveaux de départ ; null si même un plein n'y suffit pas
  const relier = (x, y) => { const ec = x.ecart[1] + y.ecart[1], pire = y.pire - x.pire, cote = hausse(D, y.haut) + hausse(D, -x.haut), plus = ec * local * 1.2 + cote, garde = y === fin ? arrivee : y.x.sejour ? Math.min(R, 10) : x === depart && y.pos < 40 ? 5 : R;
    if (100 - pire - plus < garde || sejours.some(s => s.rang > x.rang && s.rang < y.rang)) return null;              // on ne passe pas une étape sans s'y arrêter
    let haut = -Infinity; for (let i = x.rang + 1; i <= y.rang; i++) haut = Math.max(haut, palier[i]);
    return {pire, plus, garde, creux: haut - x.pire, km: y.pos - x.pos + ec, min: y.min - x.min + (x.ecart[0] + y.ecart[0]) / 60, pts: y.pts - x.pts + ec * local + cote}; };
  // une descente ne remplit pas au-delà de 100 %, et le creux entre deux points doit tenir aussi
  const essayer = (e, l) => { const auPire = e.a - l.pire - l.plus;
    return auPire < l.garde || e.a - l.creux < 3 ? null : {km: l.km, min: l.min, pts: l.pts, arrive: Math.min(100, e.a - l.pts), auPire: Math.min(100, auPire)}; };
  // tous les états d'un même point de départ, avec leur liaison vers y
  const venus = (y, ecart = -Infinity) => [etats, ...parBorne].flatMap(E => { const x = E.find(Boolean)?.x; if (!x || x !== depart && y.pos - x.pos < ecart) return []; const l = relier(x, y); return l ? E.filter(Boolean).map(e => ({e, g: essayer(e, l)})).filter(v => v.g) : []; });
  for (const y of L) {
    if (y.x.sejour) {
      const T = venus(y).map(({e, g}) => { const n = Math.max(0, Math.round(g.arrive)); return {x: y, a: Math.min(100, Math.floor(n + y.x.gain)), t: e.t + g.min, h: e.h + g.min + y.x.sejour.pause, avant: e, g, n, charge: 0}; }).sort((a, b) => a.t - b.t || b.a - a.a);
      let haut = -1; parBorne.push(T.filter(e => e.a > haut && (haut = e.a, true))); continue;        // plus tard et moins chargé : inutile
    }
    const kw = y.x.q[4]; if (!charges.has(kw)) charges.set(kw, cumulCharge(D, kw));
    const limitee = y.x.q[15] > 0, peril = risqueLa(y.x), m = charges.get(kw), top = new Array(NIVEAUX.length).fill(null), cher = dePlus(y.x), mini = besoin(y), m0 = cher ? m.map((v, i) => v + i * cher) : m;      // m0 : les minutes, plus le prix converti en minutes
    if (!limitee) {
      // à niveau d'arrivée égal, seul le chemin le plus rapide peut servir, quel que soit le niveau de départ choisi ensuite
      const meilleur = new Array(101).fill(null), fixe = D.voyage.fixe + peril + repos;
      for (let k = parBorne.length; k >= 0; k--) { const E = k ? parBorne[k - 1] : etats; let x = null; for (const e of E) if (e) { x = e.x; break; }
        if (!x || x !== depart && y.pos - x.pos < 5) continue;
        const l = relier(x, y); if (!l) continue;
        for (const e of E) { if (!e || e.a - l.pire - l.plus < l.garde || e.a - l.creux < 3) continue;
          const n = Math.max(0, Math.round(Math.min(100, e.a - l.pts))), t0 = e.t + l.min + fixe + (e.a - l.pire - l.plus < mini ? 10 : 0); if (!meilleur[n] || t0 < meilleur[n].t0) meilleur[n] = {e, l, t0}; } }
      let b = null, bn = 0, n = 0;
      NIVEAUX.forEach((a, i) => { for (; n <= a - 5; n++) { const x = meilleur[n]; if (x && (!b || x.t0 - m0[n] < b.t0 - m0[bn])) { b = x; bn = n; } }
        if (b) top[i] = {x: y, a, t: b.t0 + m0[a] - m0[bn], h: b.e.h + b.l.min + D.voyage.fixe + m[a] - m[bn], avant: b.e, g: essayer(b.e, b.l), n: bn, charge: m[a] - m[bn]}; });
      parBorne.push(top); continue;
    }
    for (const {e, g} of venus(y, 5)) { const n = Math.max(0, Math.round(g.arrive)), t0 = e.t + g.min + D.voyage.fixe + peril + repos + (g.auPire < mini ? 10 : 0), h0 = e.h + g.min;      // h : l'heure vraie ; t compte aussi le risque
      if (limitee && ouverte(y.x.q, quand + h0 * 60000) === false) continue;
      for (let i = NIVEAUX.length - 1; i >= 0 && NIVEAUX[i] >= n + 5; i--) { const a = NIVEAUX[i], t = t0 + m0[a] - m0[n]; if (top[i] && t >= top[i].t) continue; const h = h0 + D.voyage.fixe + m[a] - m[n];
        if (limitee && ouverte(y.x.q, quand + (h + 15) * 60000) === false) continue;            // un quart d'heure de marge avant la fermeture
        top[i] = {x: y, a, t, h, avant: e, g, n, charge: m[a] - m[n]}; } }
    parBorne.push(top);
  }
  for (const {e, g} of venus(fin)) if (!mieux || e.t + g.min < mieux.t) mieux = {t: e.t + g.min, e, g};
  if (!mieux) return null;
  const tous = []; let e0 = mieux.e; for (; e0.avant; e0 = e0.avant) tous.unshift({...e0, x: e0.x.x, pos: e0.x.pos});
  const arrets = tous.filter(e => !e.x.sejour), branches = new Map(tous.filter(e => e.x.sejour).map(e => [e.x.sejour, e.a]));
  const route = tous.reduce((t, e) => t + e.g.min, mieux.g.min), charge = arrets.reduce((t, e) => t + e.charge, e0.t), pause = arrets.length * D.voyage.fixe, visites = S.etapes.reduce((t, e) => t + e.pause, 0);
  return {allure, P, ici: e0.t ? {a: e0.a, min: e0.t} : null, arrets, route, charge, pause, visites, duree: route + charge + pause + visites, choix: mieux.t, dernier: mieux.g, branches, km: tous.reduce((t, e) => t + e.g.km, mieux.g.km)};
}
function comparer(D, S, niveau, options, profils = {}) {
  // sans vraie portion d'autoroute, l'allure choisie ne change rien
  const T = (S.total[2] < 10 ? [110] : ALLURES).map(v => plusRapide(D, S, niveau, v, {...options, P: profils[v] ??= profil(D, S, v, options.depart)})).filter(Boolean);
  return T.length ? {T, top: T.reduce((a, b) => b.duree < a.duree - 1 ? b : a), profils} : null;
}
const memoire = {de: '', vers: '', etapes: []}; try { Object.assign(memoire, JSON.parse(localStorage.getItem('route') || '{}')); } catch { /* navigation privée */ }
// Rues de la commune d'arrivée : un petit fichier de ce serveur, demandé une fois la commune connue.
const rues = {};
async function ruesDe(c) {
  if (!c || !/^\d[\dAB]\d{3}$/.test(c[5])) return [];
  return rues[c[5]] ??= await lire(`rues/${c[5]}.json`).then(L => L.map(r => [...r, nu(r[0])])).catch(() => []);
}
// Le numéro est ignoré : le point est au milieu de la rue. Tous les mots saisis doivent s'y trouver.
function chercheRue(L, q) {
  const mots = nu(q.replace(/^\s*\d+\s*(bis|ter|quater)?[\s,]+/i, '')).split(' ').filter(Boolean);
  return mots.length ? L.filter(r => mots.every(m => ` ${r[3]}`.includes(` ${m}`))).sort((a, b) => a[3].length - b[3].length) : [];
}
// « 12 rue des Lilas, 31000 Toulouse », avec ou sans virgule, tapé ou dicté → [commune, rue]. null : ce n'est pas une adresse.
const VOIE = /^\s*(\d+\s*(bis|ter|quater)?[\s,]+)?(rue|avenue|av\.?|boulevard|bd|chemin|route|rte|impasse|all[ée]es?|place|cours|quai|square|passage|esplanade|mont[ée]e|sentier|faubourg|rond-point|promenade|ruelle|traverse|voie|lotissement|r[ée]sidence)\s/i;
function adresse(q) {
  const nom = x => nu(x.replace(/\(.*\)|\b\d{5}\b/g, '')); q = q.replace(/,?\s*france\s*$/i, '');
  if (!VOIE.test(q) || communes.some(c => c[6].startsWith(nom(q)))) return null;
  const P = q.split(',').map(x => x.trim()).filter(Boolean); if (/^\d+\s*(bis|ter|quater)?$/i.test(P[0]) && P.length > 1) P.splice(0, 2, `${P[0]} ${P[1]}`);
  if (P.length > 1 && chercheVille(P[P.length - 1])[0]) return [P[P.length - 1], P[0]];
  // sans virgule : la plus longue fin de phrase qui est exactement une commune, s'il reste un nom de rue devant : « rue de la Loge » n'est pas « rue de » à La Loge
  const nommee = r => (r + ' ').replace(VOIE, '').split(/[\s']+/).some(m => m && !/^(de|du|des|la|le|les|l|d|en|au|aux)$/i.test(m));
  const M = q.trim().split(/\s+/), noms = new Set(communes.map(c => c[6]));
  for (let i = 2; i < M.length; i++) { const fin = M.slice(i).join(' ').replace(/^(à|a)\s+/i, ''); if (noms.has(nom(fin)) || /^\d{5}$/.test(fin) && chercheVille(fin)[0]) if (nommee(M.slice(0, i).join(' ').replace(/\s+(à|a)$/i, ''))) return [fin, M.slice(0, i).join(' ').replace(/\s+(à|a)$/i, '')]; }
  return null;
}
// une rue sans sa commune : « rue des Lilas » ne doit pas mener à Rue, dans la Somme
const sansCommune = q => VOIE.test(q) && !(chercheVille(q)[0]?.[6] || '').startsWith(nu(q));
// Même route, même batterie au départ, même allure, à d'autres heures : froid, vent, pluie et horaires des bornes changent.
// Calculé à l'ouverture seulement, une heure à la fois pour ne pas figer l'écran.
function quandPartir(D, S, niveau, options, top, tour) {
  const z = $('#route-quand'); z.hidden = true; if (!top || !previsions) return;
  const fin = +new Date(previsions.t0) + previsions.temp[0].length * 3600e3, H = [options.depart], pas = 2 * 3600e3;
  for (let t = Math.ceil((options.depart + 3600e3) / pas) * pas; H.length < 13 && t + top.duree * 60000 < fin; t += pas) H.push(t);
  if (H.length < 4) return;
  z.hidden = false; for (const i of ['#quand-dit', '#quand-note']) $(i).textContent = ''; $('#quand-table').replaceChildren();
  const heure = (t, i) => i ? new Date(t).toLocaleString('fr-FR', {weekday: 'short', hour: '2-digit', minute: '2-digit'}) : options.depart > Date.now() + 5 * 60000 ? 'Heure choisie' : 'Maintenant';
  let fait = false;
  z.ontoggle = async () => {
    if (!z.open || fait) return; fait = true; const L = [];
    for (const [i, t] of H.entries()) { $('#quand-dit').textContent = `Calcul ${i + 1} sur ${H.length}…`; await new Promise(ok => setTimeout(ok, 0)); if (tour !== routeTour || !reseau || !bornesLues) return;
      const P = profil(D, S, top.allure, t), r = plusRapide(D, S, niveau, top.allure, {...options, branche: false, depart: t, P}); L.push({t, i, r, pts: P.pts[P.pts.length - 1], temp: P.temp, vent: P.part.vent, pluie: P.part.pluie}); }
    const ok = L.filter(x => x.r); if (!ok.length) { $('#quand-dit').textContent = 'Aucun départ possible à ce niveau de batterie.'; return; }
    const ici = L[0], sobre = ok.reduce((a, b) => b.pts < a.pts ? b : a), vite = ok.reduce((a, b) => b.r.duree < a.r.duree - 1 ? b : a), m = ici.r ? ici.r.duree - vite.r.duree : 0, p = ici.pts - sobre.pts, net = Math.max(3, .04 * ici.pts);
    $('#quand-dit').textContent = !ici.r ? `Départ impossible maintenant à ce niveau ; possible à partir de ${heure(ok[0].t, 1)}.` : m < 5 && p < net ? 'L\'heure de départ a peu d\'effet.' :
      `${m >= 5 ? `Le plus rapide : ${heure(vite.t, vite.i)}, ${f(m)} min de moins. ` : ''}${p >= net ? `Consommation la plus basse : ${heure(sobre.t, sobre.i)}, ${f(p)} % de batterie en moins.` : ''}`;
    $('#quand-table').innerHTML = table(['Départ', 'Durée', 'Batterie', 'Air'], L.map(x => [x.i ? `<button type="button" class="lien" data-t="${x.t}">${heure(x.t, 1)}</button>` : heure(x.t, 0), x.r ? sous(duree(Math.round(x.r.duree)), x.r.arrets.length ? pluriel(x.r.arrets.length, 'recharge') : 'sans recharge') : 'impossible', `${f(x.pts)} %`, sous(`${f(x.temp)} °C`, [x.vent >= Math.max(1, .02 * x.pts) ? 'vent de face' : x.vent <= -Math.max(1, .02 * x.pts) ? 'vent dans le dos' : '', x.pluie >= .5 ? 'pluie' : ''].filter(Boolean).join(', '))]));
    $('#quand-note').textContent = `À ${top.allure} km/h sur autoroute, départ à ${niveau} %. Bouchons et affluence aux bornes non inclus.`;
    $('#quand-table').onclick = e => { const b = e.target.closest('button'); if (!b) return; const d = new Date(+b.dataset.t); $('#i-route-sens').value = ''; $('#i-route-heure').value = new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); chercherRoute().then(replier); };
    insecables(z);
  };
}
let moinsArrets = false; try { moinsArrets = !!localStorage.getItem('moinsArrets'); } catch { /* navigation privée */ }
let routeTour = 0, prendre = null, enCalcul = false;
// En route : même destination, étapes restantes, mais depuis la position et le niveau du moment.
async function recalculer() {
  if (enCalcul || !trajet) return;
  enCalcul = true; conduite();
  const reste = trajet.etapes.slice(trajet.i).filter(x => x.visite), vers = trajet.vers;
  $('#i-route-niveau').dataset.pret = 1;
  $('#i-de-ville').value = ICI; $('#i-vers-ville').value = vers; $('#i-rue').value = trajet.rue || ''; $('#i-route-heure').value = ''; delete $('#i-route-niveau').dataset.touche; suivreNiveau(donnees);
  $('#etapes').replaceChildren(); reste.forEach(x => ajouterEtape(x.nom, x.pause, x.prise)); prendre = null;
  try { await chercherRoute(); } finally { enCalcul = false; }
  message = prendre ? '' : 'Recalcul impossible : ' + ($('#route-dit').textContent || 'aucun trajet sûr trouvé.');
  if (prendre) prendre();
  preparer(); conduite();
}
let message = '', enRoute = null, redessiner = null;
// Le tracé n'est qu'en mémoire. Si la page a été rechargée en route, il est refait depuis la position actuelle jusqu'à la fin de l'étape, sans rien enregistrer.
let retrouveA = 0;
function retrouver() {
  const pt = trajet && trajet.etapes[trajet.i];
  if (!pt || !position || !reseau || !bornesLues || !evenements || enRoute && enRoute.t === trajet.t && enRoute.fins[trajet.i] != null || Date.now() - retrouveA < 60000) return;
  retrouveA = Date.now();
  // déjà sur place : l'étape en cours est finie, le tracé part vers la suivante
  const la = distance2(position[2], position[3], pt.la, pt.lo) < 1.5, reste = trajet.etapes.slice(trajet.i + (la ? 1 : 0));
  if (!reste.length) return;
  const S = assembler([position, ...reste.map(e => [e.nom, '', e.la, e.lo])], [], Infinity); if (!S) { enRoute = null; return; }
  const fins = la ? {[trajet.i]: 0} : {}; reste.forEach((e, k) => { fins[trajet.i + (la ? 1 : 0) + k] = k < reste.length - 1 ? S.troncons[k + 1][1] : S.total[1]; });
  enRoute = {t: trajet.t, S, P: profil(donnees, S, trajet.allure || 110, Date.now()), fins};
}
// En mode voiture : le prochain événement gênant, à 40 km au plus.
function devant(km) {
  retrouver();
  if (!enRoute || !trajet || enRoute.t !== trajet.t || !evenements) return '';
  const {S, P, fins} = enRoute; if (S.evenementsA !== evenementsA) relever(S);
  const ici = fins[trajet.i] - km, passe = lireA(P, 'min', ici), g = surPlaceAlors(S, P, Date.now() - passe * 60000).find(x => x.rang <= 4 && x.pos > ici + .3 && x.pos < ici + 40);
  return g ? `<p class="c-dire">Dans ${f(Math.max(1, g.pos - ici))} km${g.route ? `, ${esc(g.route)}` : ''} : ${esc(g.quoi)}.</p>` : '';
}
const PAUSES = [[0, 'Sans arrêt'], [15, '15 min'], [30, '30 min'], [60, '1 h'], [120, '2 h'], [240, '4 h'], [600, 'La nuit, 10 h']];
const PRISES = [[0, 'Sans recharge'], [2.3, 'Prise ordinaire'], [7.4, 'Borne de 7 kW']];
function ajouterEtape(nom = '', pause = 0, kw = 0) {
  const n = $('#etapes').children.length; if (n >= 4) return;
  const d = document.createElement('div'); d.className = 'etape';
  d.innerHTML = `<label>Étape<input type="search" class="e-ville" list="villes-etapes" autocomplete="off" placeholder="Commune ou code postal"></label><label>Pause<select class="e-pause">${PAUSES.map(([m, t]) => `<option value="${m}">${t}</option>`).join('')}</select></label><label>Sur place<select class="e-kw">${PRISES.map(([k, t]) => `<option value="${k}">${t}</option>`).join('')}</select></label><button type="button" class="e-oter">Retirer</button>`;
  d.querySelector('.e-ville').value = nom; d.querySelector('.e-pause').value = pause; d.querySelector('.e-kw').value = kw;
  d.querySelector('.e-oter').onclick = () => { d.remove(); $('#route-etape').hidden = false; chercherRoute(); };
  $('#etapes').append(d); $('#route-etape').hidden = n >= 3;
  return d;
}
const dureeM = x => x < 59.5 ? `${f(x)} min` : duree(Math.round(x));
// Le déroulé : départ, étapes et recharges dans l'ordre, arrivée. Chaque ligne porte le tronçon qui y mène.
function deroule(D, S, top, niveau, B) {
  const P = top.P, local = (D.route.a + D.route.b / 40 + D.route.c * 1600) * 1.25, vide = [0, 0];
  const pts = [...top.arrets.map(e => ({borne: e.x, pos: e.pos, ecart: e.x.ecart, a: e.a, charge: e.charge})), ...S.etapes.map(e => ({visite: e, pos: e.pos, ecart: vide, a: top.branches.get(e)}))].sort((x, y) => x.pos - y.pos);
  pts.push({fin: B, pos: S.total[1], ecart: vide});
  let av = {pos: 0, ecart: vide, haut: 0}, n = niveau, bas = niveau, t = 0;
  for (const p of pts) {
    p.haut = montee(P, p.pos, p.borne); const ec = av.ecart[1] + p.ecart[1], cote = hausse(D, p.haut) + hausse(D, -av.haut), d = c => lireA(P, c, p.pos) - lireA(P, c, av.pos);
    p.km = p.pos - av.pos + ec; p.min = d('min') + (av.ecart[0] + p.ecart[0]) / 60; p.pts = d('pts') + ec * local + cote; p.pire = d('pire') + ec * local * 1.2 + cote;
    p.de = Math.min(100, n - p.pts); p.bas = Math.min(100, bas - p.pire); p.arr = t += p.min;
    if (p.borne) { t += D.voyage.fixe + p.charge; n = bas = p.a; } else { if (p.visite) t += p.visite.pause; n = p.a ?? p.de; bas = p.a ?? p.bas; }
    p.dep = t; av = p;
  }
  return pts;
}
// La batterie du départ à l'arrivée : elle baisse en roulant, remonte aux arrêts. Le temps en largeur, la réserve en pointillés.
function courbeTrajet(pas, part, reserve, heure) {
  const e = etroit(), W = e ? 330 : 820, H = 128, g = [26, W - 14], b = [16, H - 20], fin = pas[pas.length - 1], X = t => g[0] + t / Math.max(1, fin.arr) * (g[1] - g[0]), Y = n => b[1] - Math.max(0, n) / 100 * (b[1] - b[0]), P = (t, n) => `${X(t).toFixed(1)} ${Y(n).toFixed(1)}`;
  let t = 0, n = part, num = 0, route = '', charge = '', reperes = '';
  for (const p of pas) { route += `M${P(t, n)}L${P(p.arr, p.de)}`; n = p.a ?? p.de; t = p.dep;
    if (p.fin) break; if (n > p.de) charge += `M${P(p.arr, p.de)}L${P(p.dep, n)}`; else route += `M${P(p.arr, p.de)}L${P(p.dep, n)}`;
    if (p.borne) reperes += `<g><title>${esc(p.borne.q[2].trim())} : de ${f(p.de)} à ${p.a} %, ${f(p.charge)} min</title><circle class="ct-pt" cx="${X(p.arr).toFixed(1)}" cy="${Y(p.de).toFixed(1)}" r="8"/><text class="fort petit" x="${X(p.arr).toFixed(1)}" y="${(Y(p.de) + 4).toFixed(1)}" text-anchor="middle">${++num}</text></g>`; }
  return `<svg class="courbe-trajet" viewBox="0 0 ${W} ${H}" role="img" aria-label="Batterie pendant le trajet : départ à ${f(part)} %, ${num ? `${num} recharge${num > 1 ? 's' : ''}, ` : ''}arrivée à ${f(fin.de)} %">${[0, 50, 100].map(k => `<line class="grille-l" x1="${g[0]}" x2="${g[1]}" y1="${Y(k)}" y2="${Y(k)}"/><text x="${g[0] - 5}" y="${Y(k) + 4}" text-anchor="end">${k}</text>`).join('')}<line class="ct-res" x1="${g[0]}" x2="${g[1]}" y1="${Y(reserve)}" y2="${Y(reserve)}"/><path class="ct-route" d="${route}"/><path class="ct-charge" d="${charge}"/>${reperes}<circle class="ct-fin" cx="${X(fin.arr).toFixed(1)}" cy="${Y(fin.de).toFixed(1)}" r="4"/><text x="${g[0]}" y="${H - 4}">${heure ? heure(0) : 'départ'}</text><text x="${g[1]}" y="${H - 4}" text-anchor="end">${heure ? heure(fin.arr) : 'arrivée'}</text></svg>`;
}
// Si la borne prévue est prise ou en panne : celle qui fait perdre le moins de temps jusqu'à destination, avec le niveau d'arrivée au pire.
// Avancer sur la route ne coûte rien ; reculer se paie deux fois, et n'est proposé que si rien n'est à portée devant.
function secours(D, S, p, t) {
  const parKm = (D.route.a + D.route.b / 40 + D.route.c * 1600) * 1.25 * 1.2;
  const L = [...S.L, ...S.ailleurs].filter(x => x.q !== p.borne.q && x.q[8] !== x.q[5] && ouverte(x.q, t) !== false && ouverte(x.q, t + 45 * 60000) !== false).map(x => { const droit = distance2(p.borne.q[0], p.borne.q[1], x.q[0], x.q[1]) * 1.4, devant = x.pos - p.pos;
    const arriere = droit >= 1 && devant < -1, demiTour = arriere && (p.borne.q[14] || x.q[14]);       // pas de demi-tour sur une autoroute
    const km = demiTour ? Infinity : droit < 1 ? droit : arriere ? Math.max(droit, -devant + p.ecart[1] + x.ecart[1]) : Math.max(droit, devant + p.ecart[1] + x.ecart[1]);
    const recharge = 40 / 100 * Math.max(...donnees.capacites_kwh) / Math.min(x.q[4], 75) * 60;                  // de quoi repartir, à la puissance de la borne ou de la voiture
    return {q: x.q, cote: x.cote, km, arriere, bas: p.bas - km * parKm - Math.max(0, hausse(D, (x.q[17] ?? 0) - (p.borne.q[17] ?? 0))), perdu: (x.ecart[0] + p.ecart[0]) / 60 + (arriere ? -devant * 2 / 80 * 60 : 0) + recharge + risque(x, t) + km * .15}; })
    .filter(x => Number.isFinite(x.km) && x.bas >= 3 && (!x.arriere || x.km <= 40)).sort((x, y) => x.perdu - y.perdu);
  return L.find(x => !x.arriere) || L[0] || null;
}
// Le trajet vu d'en haut, dessiné ici : aucun fond de carte demandé ailleurs, donc rien du trajet ne sort.
const carteTrajet = $('#carte-trajet');                      // déplacée dans le plan à chaque calcul, d'où la référence gardée
function dessinerCarte(S, pas, A, B) {
  $('#route-plan .frise')?.before(carteTrajet);
  const s = carteTrajet.firstElementChild, e = etroit() || matchMedia('(min-width:1000px)').matches, W = e ? 360 : 720, C = S.chemin.filter(c => c.km > 0 || c.s > 0); s.replaceChildren(); carteTrajet.hidden = C.length < 4 || S.total[1] < 15; if (C.length < 4) return;
  const la = [A[2], ...C.map(c => c.la), B[2]], lo = [A[3], ...C.map(c => c.lo), B[3]], bas = Math.min(...la), haut = Math.max(...la), g = Math.min(...lo), d = Math.max(...lo), cos = Math.cos((bas + haut) / 2 * Math.PI / 180);
  // cadre : la forme du trajet décide de la hauteur, dans des limites raisonnables
  const m = e ? 42 : 60, lx = Math.max((d - g) * cos, .02), ly = Math.max(haut - bas, .02), H = Math.round(Math.min(e ? 330 : 400, Math.max(e ? 190 : 220, (W - 2 * m) * ly / lx + 2 * m))), z = Math.min((W - 2 * m) / lx, (H - 2 * m) / ly);
  const X = l => W / 2 + (l - (g + d) / 2) * cos * z, Y = l => H / 2 - (l - (bas + haut) / 2) * z, dans = (x, y, b = 0) => x > b && x < W - b && y > b && y < H - b;
  s.setAttribute('viewBox', `0 0 ${W} ${H}`);
  let fond = ''; for (let i = 0; i < reseau.u.length; i++) { if (reseau.am[i] < reseau.km[i] * .5) continue; const a = reseau.u[i], b = reseau.v[i], x = X(reseau.lon[a]), y = Y(reseau.lat[a]), x2 = X(reseau.lon[b]), y2 = Y(reseau.lat[b]); if (dans(x, y) || dans(x2, y2)) fond += `M${x.toFixed(1)},${y.toFixed(1)}L${x2.toFixed(1)},${y2.toFixed(1)}`; }
  el(s, 'path', {d: fond, class: 'c-fond'}); el(s, 'path', {d: la.map((l, i) => `${i ? 'L' : 'M'}${X(lo[i]).toFixed(1)},${Y(l).toFixed(1)}`).join(''), class: 'c-route'});
  // où l'on est au bout de tant de kilomètres
  const ou = k => { let t = 0; for (const c of S.chemin) { t += c.km; if (t >= k) return [X(c.lo), Y(c.la)]; } return [X(B[3]), Y(B[2])]; };
  const pris = [], libre = (x, y, l, h = 9) => dans(x, y, 4) && dans(x + l, y, 4) && !pris.some(([a, b, c, f]) => x < c && x + l > a && y - h < f && y + 4 > b);
  const garder = (x, y, l, h = 9) => pris.push([x - 3, y - h - 2, x + l + 3, y + 5]);
  const nommer = (x, y, t, cls, force) => { const l = t.length * (e ? 6.6 : 6), P = [[x + 11, y + 4], [x - 11 - l, y + 4], [x - l / 2, y - 12], [x - l / 2, y + 21]].find(([a, b]) => libre(a, b, l)); const q = P || force && [Math.max(4, Math.min(W - l - 4, x - l / 2)), y < 30 ? y + 21 : y - 12]; if (!q) return false; garder(q[0], q[1], l); el(s, 'text', {x: q[0], y: q[1], class: cls}, t); return true; };
  let n = 0; const points = [[X(A[3]), Y(A[2]), '', A[1] ? A[0] : 'Départ'], ...pas.map(p => p.fin ? [X(B[3]), Y(B[2]), '', B[1] ? B[0] : 'Arrivée'] : p.borne ? [...ou(p.pos), String(++n), ''] : [...ou(p.pos), '', p.visite.ville[0]])];
  points.forEach(([x, y]) => garder(x - 9, y + 5, 18, 14));
  for (let i = 1; i < la.length; i++) { const x = X(lo[i - 1]), y = Y(la[i - 1]), dx = X(lo[i]) - x, dy = Y(la[i]) - y, q = Math.ceil(Math.hypot(dx, dy) / 5); for (let k = 0; k < q; k++) pris.push([x + dx * k / q - 2, y + dy * k / q - 2, x + dx * k / q + 2, y + dy * k / q + 2]); }      // les noms évitent la route
  points.forEach(([x, y, num, nom]) => { el(s, 'circle', {cx: x, cy: y, r: num ? 9 : 6, class: num ? 'c-arret' : 'c-bout'}); if (num) el(s, 'text', {x, y: y + 4, 'text-anchor': 'middle', class: 'c-num'}, num); });
  points.forEach(([x, y, , nom]) => nom && nommer(x, y, nom.split(',').pop().trim(), 'fort', true));
  // quelques grandes villes pour se repérer
  let villes = 0; const deja = new Set([A[0], B[0]]); for (const c of communes) { if (villes >= (e ? 5 : 9) || c[7] > 44) break; const x = X(c[3]), y = Y(c[2]); if (!dans(x, y, 8) || deja.has(c[0]) || pris.some(([a, b, q, f]) => x > a - 4 && x < q + 4 && y > b - 4 && y < f + 4)) continue; if (nommer(x, y, c[0], '', false)) { el(s, 'circle', {cx: x, cy: y, r: 2.5, class: 'c-ville'}); villes++; } }
  s.setAttribute('aria-label', `Carte du trajet : ${n ? `${n} arrêt${n > 1 ? 's' : ''} de recharge` : 'sans recharge'}, ${f(S.total[1])} km.`);
}
function dessinerProfil(S, top, pas, niveau, R) {
  const s = $('#g-profil'), e = etroit(), g = e ? [46, 352] : [54, 708], P = top.P, tot = S.total[1], X = k => g[0] + k / tot * (g[1] - g[0]);
  s.replaceChildren(); s.setAttribute('viewBox', `0 0 ${e ? 360 : 720} 262`);
  const haut = Math.max(200, ...P.alt), rond = haut > 1200 ? 500 : haut > 500 ? 250 : 100, max = Math.ceil(haut / rond) * rond, Ya = a => 88 - Math.max(0, a) / max * 66, Yb = n => 226 - n / 100 * 100;
  el(s, 'text', {x: g[0], y: 12, class: 'fort'}, 'Altitude'); el(s, 'text', {x: g[0], y: 118, class: 'fort'}, 'Batterie');
  for (const a of [0, max]) { el(s, 'line', {x1: g[0], x2: g[1], y1: Ya(a), y2: Ya(a), class: 'grille-l'}); el(s, 'text', {x: g[0] - 6, y: Ya(a) + 4, 'text-anchor': 'end'}, `${f(a)}${a ? ' m' : ''}`); }
  el(s, 'path', {fill: 'var(--n2)', 'fill-opacity': .55, d: `M${X(0)},${Ya(0)}` + P.km.map((k, i) => `L${X(k).toFixed(1)},${Ya(P.alt[i]).toFixed(1)}`).join('') + `L${X(tot)},${Ya(0)}Z`});
  for (const n of [0, 50, 100]) { el(s, 'line', {x1: g[0], x2: g[1], y1: Yb(n), y2: Yb(n), class: 'grille-l'}); el(s, 'text', {x: g[0] - 6, y: Yb(n) + 4, 'text-anchor': 'end'}, n === 100 ? '100 %' : n); }
  el(s, 'line', {x1: g[0], x2: g[1], y1: Yb(R), y2: Yb(R), stroke: 'var(--action)', 'stroke-dasharray': '4 4', 'stroke-width': 1});
  let d = `M${X(0)},${Yb(niveau)}`, n = niveau, k0 = 0;
  for (const p of pas) { const p0 = lireA(P, 'pts', k0), brut = lireA(P, 'pts', p.pos) - p0, corr = p.pts - brut;       // le détour, réparti
    P.km.forEach((k, i) => { if (k > k0 && k < p.pos) d += `L${X(k).toFixed(1)},${Yb(Math.min(100, n - (P.pts[i] - p0) - corr * (k - k0) / (p.pos - k0))).toFixed(1)}`; });
    d += `L${X(p.pos).toFixed(1)},${Yb(p.de).toFixed(1)}`; if (p.a != null) d += `L${X(p.pos).toFixed(1)},${Yb(p.a).toFixed(1)}`;
    n = p.a ?? p.de; k0 = p.pos; }
  el(s, 'path', {d, fill: 'none', stroke: 'var(--serie)', 'stroke-width': 2, 'stroke-linejoin': 'round'});
  let num = 0; for (const p of pas) if (p.borne) { num++; el(s, 'circle', {cx: X(p.pos), cy: Yb(p.a), r: 9, fill: 'var(--carte)', stroke: 'var(--serie)', 'stroke-width': 2}); el(s, 'text', {x: X(p.pos), y: Yb(p.a) + 4, 'text-anchor': 'middle', class: 'fort'}, num);
    bulle(el(s, 'rect', {x: X(p.pos) - 16, y: 100, width: 32, height: 140, fill: 'transparent'}), `Arrêt ${num}, à ${f(p.pos)} km : de ${f(p.de)} à ${p.a} %`); }
  for (const k of [0, tot / 2, tot]) el(s, 'text', {x: X(k), y: 246, 'text-anchor': k ? k === tot ? 'end' : 'middle' : 'start'}, `${f(k)} km`);
}
const VENTS = v => v > .8 ? 'de face' : v < -.8 ? 'dans le dos' : 'sans effet notable';
// Le résultat tient en trois volets. Le formulaire se replie sur une demande explicite, jamais pendant qu'on règle un curseur.
// Une pause à deux pas d'une recharge prévue : les faire ensemble évite d'attendre deux fois. Seulement sans prise à l'étape.
function pauseALaBorne(D, pas, i) {
  const v = pas[i].visite; if (!v.pause || v.kw) return '';
  const x = [pas[i + 1], pas[i - 1]].filter(p => p && p.borne).map(p => ({p, km: 1.3 * distance2(v.ville[2], v.ville[3], p.borne.q[0], p.borne.q[1])})).sort((a, b) => a.km - b.km)[0]; if (!x || x.km > 5) return '';
  const gain = Math.min(v.pause, D.voyage.fixe + x.p.charge); if (gain < 10) return '';
  return `<span class="astuce"><b>Faites plutôt votre pause à la borne ${esc(x.p.borne.q[2].trim())}</b>, à ${x.km < 1 ? 'moins de 1 km' : `${f(x.km)} km environ`} : jusqu'à ${dureeM(gain)} de moins.</span>`;
}
// Attendre à la prise avant de partir vaut-il le coup ? Le même trajet, à la même allure, avec plus de batterie au départ.
async function plusCharge(D, S, niveau, options, top, tour) {
  const L = [{n: niveau, r: top}];
  for (const n of [50, 80, 100]) { if (n < niveau + 10) continue; await new Promise(ok => setTimeout(ok, 0)); if (tour !== routeTour || !reseau || !bornesLues) return;       // bornes ou routes en cours de relecture
    const r = plusRapide(D, S, n, top.allure, {...options, branche: false, P: top.P}); if (r) L.push({n, r}); if (r && !r.arrets.length) break; }
  const z = $('#plus-charge'); if (!z || tour !== routeTour || L.length < 2) return;
  const gain = r => Math.round(top.duree) - Math.round(r.duree), max = Math.max(...L.map(x => gain(x.r))), mieux = L.find(x => gain(x.r) >= 5 && gain(x.r) >= max - 5);      // le plus petit niveau qui donne presque tout le gain
  z.firstElementChild.textContent = `Départ avec plus de batterie : ${mieux ? `jusqu'à ${dureeM(max)} de moins` : 'gain négligeable'}`;
  $('#plus-charge-dit').textContent = `Temps de recharge avant départ non inclus.${mieux && mieux.n < L[L.length - 1].n ? ` Au-delà de ${mieux.n} % : gain négligeable.` : ''}`;
  $('#plus-charge-liste').innerHTML = L.map(({n, r}) => `<li><button type="button" data-n="${n}" aria-pressed="${n === niveau}"><b>${n} %</b><span>${dureeM(r.duree)}${n === niveau ? ', votre choix' : gain(r) >= 1 ? `, ${dureeM(gain(r))} de moins` : ', aucun gain'}</span><span class="sous">${r.arrets.length ? `${pluriel(r.arrets.length, 'arrêt')}, ${dureeM(r.charge)} de recharge` : 'sans recharge'}</span></button></li>`).join('');
  $('#plus-charge-liste').onclick = e => { const b = e.target.closest('button'); if (!b || +b.dataset.n === niveau) return; const c = $('#i-route-niveau'); c.value = b.dataset.n; c.dataset.touche = 1; chercherRoute().then(() => { replier(); $('#route-plan').scrollIntoView({block: 'start'}); }); };
  z.hidden = false; insecables(z);
}
function volet(k) {
  $('#s-route').dataset.volet = k;
  $('#route-plan').querySelectorAll('.volets button').forEach(b => b.setAttribute('aria-pressed', b.dataset.volet === k));
}
const rouvrir = () => { $('#s-route').classList.remove('replie'); $('#route-resume').hidden = true; };
function replier() {
  if (!$('#route-plan .frise')) return rouvrir();                       // rien trouvé : on garde de quoi corriger
  const E = [...$('#etapes').querySelectorAll('input[type=search]')].map(x => x.value.trim()).filter(Boolean);
  $('#route-resume b').textContent = `${[$('#i-de-ville').value, ...E, $('#i-rue').value ? `${$('#i-rue').value}, ${$('#i-vers-ville').value}` : $('#i-vers-ville').value].join(' → ')}, avec ${$('#i-route-niveau').value} %${optionsActives().map(x => `, ${x}`).join('')}`;
  $('#route-resume').hidden = false; $('#s-route').classList.add('replie'); volet('arrets'); $('#s-route').scrollIntoView({block: 'start'});
}
const reglerPeage = non => { sansPeage = non; $('#i-route-gratuit').checked = non; try { localStorage.setItem('sansPeage', non ? 1 : ''); } catch { /* sans mémoire */ } };
$('#i-route-gratuit').checked = sansPeage; setTimeout(direOptions); $('#i-route-gratuit').addEventListener('change', e => reglerPeage(e.target.checked));
for (const [id, k] of [['#i-route-bord', 'bord'], ['#i-route-dehors', 'dehors']]) { $(id).value = fardeau[k];
  $(id).addEventListener('change', e => { fardeau[k] = e.target.value; try { localStorage.setItem('chargement', `${fardeau.bord}|${fardeau.dehors}`); } catch { /* sans mémoire */ } }); }
// Recharger une fois arrivé : les bornes rapides autour du but, et si la batterie qui reste y suffit même au pire.
// Distance : à vol d'oiseau, 30 % de plus. Par km : la même règle que les détours du calcul (40 km/h, froid ou côte compris).
function laBas(D, B, reste, kwMin, t) {
  const m = D.route, parKm = (m.a + m.b / 40 + m.c * 1600) * 1.25, L = bornesLues.stations.filter(q => q[4] >= kwMin && !(q[8] === q[5] && q[5]) && !q[14]).map(q => ({q, km: 1.3 * distance2(B[2], B[3], q[0], q[1])})).sort((a, b) => a.km - b.km);
  const ou = x => x.km < 1 ? "à moins de 1 km de l'arrivée" : `à environ ${f(x.km)} km de l'arrivée`, pres = L.filter(x => x.km <= 15);
  if (!L.length) return '';
  if (!pres.length) { const x = L.find(y => !estTesla(y.q)) || L[0], besoin = Math.ceil(x.km * parKm), va = reste >= besoin + 5;      // 5 % gardés : la borne peut être en côte, ou en panne
    return `<p class="alerte-route${va ? ' calme' : ''} v-arrets" id="la-bas"><b>Pas de borne rapide à moins de 15 km de l'arrivée.</b> La plus proche : ${esc(x.q[2].trim())}, ${x.q[4]} kW, ${ou(x)}. Il faut environ ${besoin} % pour la rejoindre${va ? '' : `, et il pourrait n'en rester que ${f(Math.max(0, reste))} : arrivez avec plus de batterie (options), ou assurez-vous d'une prise sur place`}.</p>`; }
  // une place libre un peu plus loin vaut mieux qu'une borne muette toute proche
  const choix = pres.sort((a, b) => a.km + risque(a, t) / 3 - b.km - risque(b, t) / 3).slice(0, 3).sort((a, b) => a.km - b.km);
  return `<details class="v-arrets" id="la-bas"><summary>Recharger à l'arrivée : ${pres.length > 1 ? `${pres.length} bornes rapides` : 'une borne rapide'} à moins de 15 km</summary><ul class="faits">${choix.map(x => ligneBorne(x.q, ou(x), null, t)).join('')}</ul></details>`;
}
// S'arrêter pour gagner 5 % juste avant une ville pleine de bornes n'a pas de sens : la même allure en arrivant plus bas, si un arrêt
// disparaît (ou 10 min) et si une borne sûre reste à portée du niveau au pire. Proposé, jamais choisi d'office.
function plusBas(D, S, niveau, options, top, B, kwMin) {
  const m = D.route, parKm = (m.a + m.b / 40 + m.c * 1600) * 1.25;
  if (!top.arrets.length || top.ici) return null;
  const L = bornesLues.stations.filter(q => q[4] >= kwMin && !(q[8] === q[5] && q[5]) && !q[14] && !estTesla(q)).map(q => 1.3 * distance2(B[2], B[3], q[0], q[1])).filter(km => km <= 10).sort((a, b) => a - b);
  if (L.length < 2) return null;                      // une seule borne peut être prise ou en panne
  for (const arrivee of [10, 5]) { if (arrivee >= options.arrivee) continue;
    let x = plusRapide(D, S, niveau, top.allure, {...options, arrivee, P: top.P}); if (!x || x.ici) continue;
    if (top.duree - x.duree >= 3) x = comparer(D, S, niveau, {...options, arrivee}, {[top.allure]: top.P})?.top || x;      // l'allure est rechoisie quand on touche le bouton : annoncer ce trajet-là
    if (x.ici) continue;
    const moins = top.arrets.length - x.arrets.length, gagne = top.duree - x.duree;
    if (gagne < 3 || moins < 1 && gagne < 10 || x.dernier.auPire < L[1] * parKm + 2) continue;
    return {arrivee, moins, gagne, n: x.arrets.length, de: x.dernier.arrive, pire: x.dernier.auPire, bornes: L.length, km: L[0]}; }
  return null;
}
// Immobilisé, chauffage allumé, à l'endroit le plus juste du trajet : combien de temps avant 0 % ? Perte mesurée à l'arrêt contact mis.
// Compté depuis le niveau au pire et la perte la plus forte relevée. Seulement par des températures voisines de celles des relevés.
function siBloque(D, pas, temp, B) {
  const A = D.attente, L = pas.filter(p => Number.isFinite(p.bas)); if (!A || A.froid === null || !L.length || temp < A.froid - 5 || temp > A.doux + 5) return '';
  const p = L.reduce((x, y) => y.bas < x.bas ? y : x), min = Math.floor(Math.max(0, p.bas) / A.haut * 4) * 15, ou = p.fin ? nomVille(B) : p.visite ? nomVille(p.visite.ville) : p.borne.q[2].trim();
  return `<b>Marge en cas de bouchon, chauffage allumé : ${min < 30 ? 'moins de 30 min' : `environ ${dureeM(min)}`}</b> <span class="sous">à l'arrivée ${p.borne ? 'à la borne ' : 'à '}${esc(ou)}, minimum estimé : ${f(Math.max(0, p.bas))} %. ` +
    `Estimation : ${f(A.bas)} à ${f(A.haut)} % par heure, sur ${A.minutes} min mesurées.</span>`;
}
function inverser() {
  const a = $('#i-de-ville'), b = $('#i-vers-ville'), e = $('#etapes');
  [a.value, b.value] = [b.value, a.value]; $('#i-rue').value = ''; [...e.children].reverse().forEach(x => e.append(x));
  return chercherRoute();
}
// Le plan au niveau donné ou, s'il ne suffit pas, au plus petit niveau qui suffit.
function auMieux(D, S, niveau, options, profils = {}) {
  const tout = n => comparer(D, S, n, options, profils);
  let base = niveau, P = tout(niveau);
  if (!P && tout(100)) { let bas = niveau, haut = 100; while (haut - bas > 1) { const m = (bas + haut) >> 1; if (tout(m)) haut = m; else bas = m; } base = haut; P = tout(base); }
  return {base, P};
}
// Partir quand, pour arriver avant `but` ? La durée dépend de l'heure (météo) : trois passes suffisent à la caler.
// Marge : l'écart de ses vrais voyages au-delà de 250 km, sinon un quart d'heure, plus 5 min par recharge.
// Ce qui tient 3 fois sur 4 d'après ses trajets et ses arrêts passés : sans les 5 min, 6 fois sur 10 avec deux recharges.
const margeRoute = (D, km, min, arrets = 0) => { const L = D.vrais?.voyages || []; return Math.max(15 + 5 * arrets, km >= 250 && L.length >= 5 ? min * ecartVrai(L).med / 100 : 0); };
function departPour(but, plan, D) {
  let t = Math.max(Date.now(), but - 3 * 3600e3);
  for (let i = 0; i < 3; i++) { const x = plan(Math.max(Date.now(), t)); if (!x) break; t = but - (x.duree + margeRoute(D, x.km, x.duree, x.arrets.length)) * 60000; }
  return Math.floor(t / 300000) * 300000;
}
// Un réglage oublié dans le volet fermé changerait tous les trajets sans qu'on sache pourquoi : ceux qui sont actifs sont dits.
function optionsActives() {
  const h = $('#i-route-heure').value && new Date($('#i-route-heure').value), a = $('#i-route-arrivee').value, k = $('#i-route-kw').value;
  return [h && !isNaN(h) && `${$('#i-route-sens').value === 'arriver' ? 'arriver avant' : 'partir'} ${dateFr(h, {weekday: 'short', day: 'numeric'})} à ${h.toLocaleTimeString('fr-FR', {hour: '2-digit', minute: '2-digit'})}`,
    a !== '15' && `${a} % à l'arrivée`, k !== '50' && `bornes de ${k} kW et plus`, sansPeage && 'sans péage', ...chargement()].filter(Boolean);
}
function direOptions() { const L = optionsActives(); $('#options-dit').innerHTML = L.length ? `Options : <b>${esc(L.join(', '))}</b>` : "Options : horaire, niveau à l'arrivée, bornes, péages, chargement"; insecables($('#options-dit')); }
let reluA = 0;
async function chercherRoute() {
  direOptions();
  $('#route-dit').classList.add('utile');
  const moi = ++routeTour, dit = $('#route-dit'), vide = t => { rouvrir(); dit.textContent = t; $('#route-plan').replaceChildren(); for (const i of ['#route-autres', '#route-note', '#route-detail', '#route-evenements', '#route-quand']) $(i).hidden = true; };
  const de = $('#i-de-ville').value.trim(), vers = $('#i-vers-ville').value.trim(), niveau = +$('#i-route-niveau').value, D = donnees;
  // « Arriver plus bas » ne vaut que pour le trajet où il a été accepté : ailleurs, il n'y a peut-être pas de borne à l'arrivée
  { const z = $('#i-route-arrivee'); if (z.dataset.pour && z.dataset.pour !== `${de}|${vers}`) { z.value = z.dataset.avant; delete z.dataset.pour; direOptions(); } }
  const rangs = [...$('#etapes').children].map(d => [d.querySelector('.e-ville').value.trim(), +d.querySelector('.e-pause').value, +d.querySelector('.e-kw').value]).filter(x => x[0].length > 1);
  $('#o-route-niveau').textContent = `${niveau} %`; $('#i-route-niveau').ariaValueText = `${niveau} %`;
  if (de.length < 2 && vers.length < 2) return vide('');
  if (!D || !D.route) return vide('Le modèle de consommation n\'est pas disponible pour l\'instant.');
  const lent = setTimeout(() => { if (moi === routeTour) dit.textContent = 'Le réseau est lent : les routes et les bornes arrivent encore, 1,4 Mo la première fois…'; }, 6000);
  try { if (!reseau) dit.textContent = 'Chargement des routes et des bornes…'; await Promise.all([listes(), chargerReseau()]); } catch { return vide('Les routes ou les bornes ne répondent pas. Réessayez dans un instant.'); } finally { clearTimeout(lent); }
  { const x = adresse(vers); if (x && moi === routeTour) { [$('#i-vers-ville').value, $('#i-rue').value] = x; return chercherRoute(); }
    if (!x && moi === routeTour && sansCommune(vers)) return vide(`Dans quelle commune ? Écrivez par exemple « ${vers.trim()}, Lyon ».`); }
  if ([de, vers, ...rangs.map(x => x[0])].some(estIci)) try { dit.textContent = 'Recherche de votre position…'; await localiser(); } catch (e) { return moi === routeTour && vide(e.message); }
  if (moi !== routeTour) return;
  const Va = chercheVille(de), Vb = chercheVille(vers), A = Va[0], Ve = rangs.map(x => chercheVille(x[0]));
  let B = Vb[0], rue = $('#i-rue').value.trim(), precis = '';
  $('#l-rue').hidden = !B || !B[5];
  if (B && B[5]) {
    const L = await ruesDe(B); if (moi !== routeTour) return;
    if (rue) { const V = chercheRue(L, rue); $('#rues').innerHTML = V.slice(0, 12).map(r => `<option value="${esc(r[0])}"></option>`).join('');
      if (V.length) { const r = V[0]; precis = ''; B = [`${r[0]}, ${B[0]}`, B[1], r[1], r[2], B[4]]; } else precis = ` Rue introuvable à ${B[0]} : calcul jusqu'à la mairie.`; }
  }
  proposer('#villes-de', Va, de); proposer('#villes-vers', Vb, vers); proposer('#villes-etapes', Ve.flat());
  if (de.length < 2 || vers.length < 2) return vide(de.length < 2 ? "Indiquez d'où vous partez." : 'Indiquez où vous allez.');
  const perdu = !A ? de : !B ? vers : rangs.find((x, i) => !Ve[i][0])?.[0];
  // hors de France : le dire, et proposer d'aller jusqu'à la frontière
  const vaVers = (q, h) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = `Aller jusqu'à la frontière : ${h.par}`; b.onclick = () => { for (const i of [$('#i-de-ville'), $('#i-vers-ville'), ...document.querySelectorAll('#etapes .e-ville')]) if (i.value.trim() === q) i.value = h.par; $('#i-rue').value = ''; chercherRoute(); }; const z = document.createElement('span'); z.className = 'autre-ville'; z.append(b); dit.append(z); insecables(dit); };
  if (perdu && horsFrance(perdu)) { const h = horsFrance(perdu); vide(direHors(perdu, h)); return vaVers(perdu, h); }
  if (perdu) return vide(/^\s*\d{5}\s*$/.test(perdu) ? `Code postal ${perdu} introuvable. Tapez plutôt le nom de la commune.` : `Commune introuvable : ${perdu}. Vérifiez le nom, ou ajoutez le département, par exemple « Saint-Denis (93) ».`);
  const villes = [A, ...Ve.map(v => v[0]), B];
  if (villes.some((v, i) => i && v === villes[i - 1])) return vide('Deux points qui se suivent sont la même commune.');
  const loin = villes.find(x => !reseau.lat.some((la, i) => Math.abs(la - x[2]) < .15 && Math.abs(reseau.lon[i] - x[3]) < .2));
  if (loin) return vide(`Le réseau connu ici s'arrête avant ${nomVille(loin)} : France seulement, sans la Corse ni les îles.`);
  // page restée ouverte pendant une mise à jour des routes : on relit les deux, une fois ; un second désaccord vient du site, pas de la page
  if (bornesLues.routes !== reseau.version) { const dejaRelu = reluA && Date.now() - reluA < 60000; reseau = bornesLues = null; if (dejaRelu) return vide('Les routes sont en cours de mise à jour. Réessayez dans une minute.'); reluA = Date.now(); return chercherRoute(); }
  const choisie = $('#i-route-heure').value ? +new Date($('#i-route-heure').value) : 0, but = choisie && $('#i-route-sens').value === 'arriver' ? choisie : 0, monter = t => assembler(villes, rangs.map(x => [x[1], x[2]]), +$('#i-route-kw').value, Math.max(Date.now(), t)), R = D.voyage.reserve, E = D.etat;
  let voulu = choisie, S = monter(choisie);
  if (!S || !Number.isFinite(S.total[0]) || !S.total[1]) return vide('Aucune route trouvée entre ces communes.');
  try { localStorage.setItem('route', JSON.stringify({de, vers, rue, etapes: rangs})); } catch { /* sans mémoire */ }
  if (but) { const o = {repos: 5, arrivee: +$('#i-route-arrivee').value}; voulu = departPour(but, t => auMieux(D, S, niveau, {...o, depart: t}).P?.top, D); S = monter(voulu); }
  const plusTard = voulu > Date.now() + 5 * 60000, options = {repos: 5, arrivee: +$('#i-route-arrivee').value, depart: plusTard ? voulu : Date.now(), branche: !plusTard && !!E && E.etat === 'charge' && E.rapide && niveau === E.niveau};
  dit.textContent = `${/^[aeiouyh]/.test(nu(nomVille(A))) ? "D'" : 'De '}${nomVille(A)} à ${nomVille(B)}${rangs.length ? ` par ${Ve.map(v => v[0][0]).join(', ')}` : ''} : environ ${f(S.total[1])} km${S.total[2] >= 10 ? `, dont ${f(S.total[2])} d'autoroute ou de voie rapide` : ''}.${precis}`; dit.classList.toggle('utile', !!precis);      // formulaire replié : la phrase redit le titre, sauf si elle prévient de quelque chose
  for (const [champ, q, v] of [['#i-de-ville', de, A], ['#i-vers-ville', vers, Vb[0]]]) { const L = confusions(q, v); if (!L.length) continue; dit.classList.add('utile');
    dit.insertAdjacentHTML('beforeend', `<span class="autre-ville">Pas ${esc(nomVille(v))} ? ${L.map((c, k) => `<button type="button" data-k="${k}">${esc(nomVille(c))}</button>`).join(' ')}</span>`);
    dit.lastElementChild.querySelectorAll('button').forEach(b => { b.onclick = () => { $(champ).value = nomVille(L[+b.dataset.k]); chercherRoute(); }; }); }
  for (const q of [de, vers]) { const h = horsFrance(q); if (h) { dit.classList.add('utile'); dit.append(` « ${q} » est aussi une ville hors de France (${h.pays}).`); vaVers(q, h); } }
  // Pas assez de batterie pour la première borne : le plus petit niveau qui suffit, et quand il sera atteint.
  const profils = {}, {base, P} = auMieux(D, S, niveau, options, profils);
  for (const i of ['#route-autres', '#route-detail', '#route-evenements', '#route-quand']) $(i).hidden = true; $('#route-note').hidden = false;
  $('#route-quand').open = false; quandPartir(D, S, base, options, P?.top, moi);
  if (!P) { $('#route-plan').innerHTML = `<div class="verdict non"><div class="v">Aucun trajet sûr trouvé</div><p class="sous">Même en partant plein, il manque une borne assez proche. Essayez toutes les puissances, ou un niveau d'arrivée plus bas.</p></div>`; $('#route-note').hidden = true; return; }
  // chaque arrêt évité coûte peu : 5 min de malus en retirent un ou deux sur un long trajet, pour 2 min au plus ; 40 min donnent la version tranquille
  const M = P.top.arrets.length > 1 ? comparer(D, S, base, {...options, repos: 40}, profils)?.top : null, moins = M && M.arrets.length < P.top.arrets.length && M.duree <= P.top.duree * 1.12 ? M : null;
  const eco = moinsCher(D, S, base, options, P.top, B);
  if (P.T.length > 1) { const x = plusRapide(D, S, base, LIMITE, {...options, P: profils[LIMITE] ??= profil(D, S, LIMITE, options.depart)}); if (x) P.T.push(x); }
  const T = P.T, vite = P.top, auPlus = T.reduce((a, b) => b.duree < a.duree - 1 ? b : a), dur = dureeM, du = peage(S, options.depart), offrir = !sansPeage && (du.km >= 5 || du.pont);
  const ligneP = du.km >= 5 || du.pont ? `<p class="sous">Péage : ${du.km < 5 ? `${f(du.pont, 2)} €, le viaduc de Millau` : `environ ${f(du.eur[0])} € (${marge(du.eur.slice(1))} selon l'autoroute), pour ${f(du.km)} km payants${du.pont ? ' et le viaduc de Millau' : ''}`}.${sansPeage ? ' Aucun chemin sans péage ici.' : ''}</p>${offrir ? '<p class="autre-ville" id="sans-peage"><span>Sans péage : calcul…</span> <button type="button" id="route-gratuit">Éviter les péages</button></p>' : ''}`
    : sansPeage ? '<p class="autre-ville">Itinéraire sans péage : réglez aussi votre GPS pour les éviter. <button type="button" id="route-gratuit">Autoriser les péages</button></p>' : '';
  const lente = !plusTard && base > niveau && E && E.etat === 'charge' && E.reste && niveau === E.niveau ? Math.max(0, E.reste * (base - niveau) / (100 - niveau) - (Date.now() - new Date(E.t)) / 60000) : 0;
  let attente = lente, part = base, depart = options.depart + attente * 60000; const quand = plusTard || attente || base === niveau;
  const jour = x => new Date(x).toDateString() === new Date().toDateString() ? '' : dateFr(new Date(x), {weekday: 'long'}) + ' ', heure = min => { const x = depart + min * 60000; return jour(x) + new Date(x).toLocaleTimeString('fr-FR', {hour: '2-digit', minute: '2-digit'}); };
  const partir = () => { const j = jour(depart); return `${j}à ${heure(0).slice(j.length)}`; };      // « lundi à 09:10 », « à 09:10 »
  const montrer = top => {
    // les heures partent du moment où l'on quitte la prise ; la durée totale, elle, compte l'attente
    attente = top.ici ? top.ici.min : lente; part = top.ici ? top.ici.a : base; depart = options.depart + attente * 60000;
    const total = top.duree - (top.ici ? top.ici.min : 0);
    const n = top.arrets.length, pas = deroule(D, S, top, part, B), fin = pas[pas.length - 1], B2 = D.voyage.bornes, L2 = D.voyage.lenteur[1], bord = k => top.duree - top.charge + top.charge * k / L2;
    let num = 0;
    pas.forEach(p => { if (p.borne) p.plan = secours(D, S, p, depart + p.arr * 60000); });
    const auCas = p => { const x = p.plan; return `<span class="arret sous">${x ? `Borne de remplacement : ${esc(x.q[2].trim())}, ${x.q[4]} kW, ${x.km < 1 ? 'juste à côté' : `${x.arriere ? 'en revenant sur vos pas, à' : 'plus loin sur votre route, à'} environ ${f(x.km)} km`}${x.q[9] === null || tropTot(depart + p.arr * 60000) ? '' : `, ${x.q[6]} libre${x.q[6] > 1 ? 's' : ''} sur ${x.q[5]}`}${estTesla(x.q) ? ', pas toujours ouverte aux autres marques' : ''}. ${lien(versMaps(x.q[0], x.q[1]), 'Google Maps')} ${lien(versWaze(x.q[0], x.q[1]), 'Waze')}` : 'Aucune autre borne accessible : prévoyez une marge.'}</span>`; };
    // au prix moyen des bornes, pertes de charge comprises
    const cout = coutRecharges(D, pas, top.ici ? part - niveau : 0);
    // une frise : l'heure à gauche, ce qu'il y a à faire à droite
    const pas1 = (h, titre, corps, genre = '') => `<li class="${genre}"><span class="quand">${h}</span><div><b class="quoi">${titre}</b>${corps}</div></li>`, dit = t => `<span class="sous">${t}</span>`;
    const bas = top === vite && base === niveau && !top.visites ? plusBas(D, S, base, options, top, B, +$('#i-route-kw').value) : null;
    const basDit = bas ? `<div class="plus-bas v-arrets"><p><b>${bas.n ? bas.moins ? `Un arrêt de moins` : 'Une recharge plus courte' : 'Sans arrêt'} : ${dur(bas.gagne)} de moins.</b> Arrivée à ${f(bas.de)} % environ, minimum ${f(bas.pire)} %. ${bas.bornes} bornes rapides à moins de 10 km de l'arrivée.</p><button type="button" id="route-bas">Accepter un niveau plus bas</button></div>` : '';
    const lignes = pas1(quand ? heure(0) : '', A[1] ? esc(nomVille(A)) : 'Votre position', `<span class="agir">Départ avec ${part} %</span>`, 'debut') + pas.map((p, i) => { const h = quand ? heure(p.arr) : '', mene = `${f(p.km)} km, ${dur(p.min)} de route`;
      if (p.fin) return pas1(h, esc(nomVille(B)), `<span class="agir">Arrivée avec environ ${f(p.de)} %</span>${dit(`${mene}. Minimum estimé : ${f(Math.max(0, p.bas))} %.`)}`, 'fin');
      if (p.visite) return pas1(h, esc(p.visite.ville[0]), `<span class="agir">Arrivée avec environ ${f(p.de)} %${p.a != null ? `, départ avec ${p.a} %` : ''}${p.visite.pause ? `. Pause de ${dur(p.visite.pause)}${quand ? `, départ vers ${heure(p.dep)}` : ''}` : ''}</span>${dit(`${mene}.`)}${pauseALaBorne(D, pas, i)}`);
      num++; const b = direBorne(p.borne.q, p.borne.cote, depart + p.arr * 60000);
      return pas1(h, `${esc(p.borne.q[2].trim())} ${b.puce}`, `<span class="agir">Rechargez de ${f(p.de)} à <b>${p.a} %</b>, environ ${f(p.charge)} min${quand ? `. Départ vers ${heure(p.dep)}` : ''}</span>${dit(`${mene}${p.borne.km >= 1 ? `, détour de ${f(p.borne.km)} km compris` : ''}. ${p.borne.q[4]} kW. Minimum estimé à l'arrivée : ${f(Math.max(0, p.bas))} %.`)}${p.borne.q[14] && p.borne.cote !== 'bon' ? dit("Vérifiez que cette aire est dans votre sens.") : ''}<details class="plus"><summary>Adresse, GPS, autre borne</summary>${dit(b.detail)}${auCas(p)}</details>`, 'borne'); }).join('');
    // plus tranquille pour presque le même temps : à dire, le choix appartient au conducteur
    const calme = top === vite && !moins && T.filter(x => x.allure < top.allure && x.arrets.length < n && x.duree - top.duree <= 10).sort((x, y) => x.arrets.length - y.arrets.length || x.duree - y.duree)[0];
    const etapes = pas.slice(0, -1).map(p => p.borne ? p.borne.q : [p.visite.ville[2], p.visite.ville[3]]), pauses = top.pause + top.visites;
    const avance = but && Math.round((but - depart) / 60000 - total), butDit = but && jour(but) + new Date(but).toLocaleTimeString('fr-FR', {hour: '2-digit', minute: '2-digit'});
    // tout l'argent tient en une ligne ; le détail (prix, péages, version sans péage) se déplie
    const paye = du.km >= 5 || du.pont, somme = [cout?.eur || [0, 0], paye ? du.eur.slice(1) : [0, 0]].reduce((x, y) => [x[0] + y[0], x[1] + y[1]]);
    const argent = cout || paye ? `<details class="argent"><summary>${cout ? paye ? 'Recharges et péage' : 'Recharges' : 'Péage'} : environ ${marge(somme)} €</summary>${cout ? `<p class="sous">Recharges : environ ${marge(cout.eur)} €, ${cout.dit}</p>` : ''}${paye ? ligneP : ''}</details>${paye ? '' : ligneP}` : ligneP;
    $('#route-plan').innerHTML = (!but ? '' : but <= Date.now() ? '<p class="alerte-route"><b>Cette heure est déjà passée.</b> Voici le trajet en partant maintenant.</p>' : avance < 0 ? `<p class="alerte-route"><b>Arrivée ${dur(-avance)} après ${butDit}${plusTard ? '' : ', en partant maintenant'}.</b></p>` : `<p class="alerte-route ${plusTard ? 'bon' : 'calme'}"><b>Partez ${plusTard ? partir() : 'maintenant'} pour arriver avant ${butDit}.</b> ${avance ? `Il reste ${dur(avance)} de marge pour les imprévus.${avance >= 14 + 5 * top.arrets.length && avance < 30 + 5 * top.arrets.length && top.km < 250 ? ' Marge suffisante 3 fois sur 4 sur vos trajets passés.' : ''}` : 'Sans aucune marge.'}</p>`) + (top.ici ? `<p class="alerte-route calme"><b>Restez branché jusqu'à ${part} %, encore ${dur(attente)} environ.</b> Départ vers ${heure(0)}. Durée incluse dans le total.</p>` : options.branche ? '<p class="alerte-route bon"><b>Vous pouvez repartir maintenant.</b> Rester branché ici ne ferait pas gagner de temps.</p>' : part > niveau ? `<p class="alerte-route"><b>Ne partez pas encore : attendez ${part} %${E && E.par_point ? `, soit environ ${2 * Math.ceil(part * E.par_point / 2)} km affichés` : ''}.</b> ${attente ? `Vers ${heure(0)} à ce rythme de charge. ` : ''}Avec ${niveau} %, aucune borne de ce trajet n'est sûre d'être atteinte.</p>` : '') +
      `<div class="verdict oui"><div class="v">${dur(top.duree)} au total</div><p class="sous">${T.length > 1 ? `${top === auPlus && top === vite ? 'Le plus rapide, en' : top === moins ? 'Avec moins d\'arrêts, en' : top === eco ? 'Le moins cher, en' : 'En'} roulant à ${top.allure} km/h sur autoroute.` : ''}${enVrai(D, top.km, total)}</p>
        <ul class="depart"><li><span class="sous">Arrivée</span>${quand ? `<b>${heure(total).slice(jour(depart + total * 60000).length)}</b><span class="sous">${jour(depart + total * 60000)}avec environ ${f(fin.de)} %</span>` : `<b>${f(fin.de)} %</b><span class="sous">de batterie, environ</span>`}</li><li><span class="sous">Route</span><b>${dur(top.route)}</b><span class="sous">${f(top.km)} km</span></li><li><span class="sous">Recharge</span><b>${top.charge ? dur(top.charge) : 'aucune'}</b><span class="sous">${top.ici ? `ici${n ? `, puis ${n} arrêt${n > 1 ? 's' : ''}` : ' seulement'}` : n ? `${n} arrêt${n > 1 ? 's' : ''}` : 'pas nécessaire'}${pauses ? `, plus ${dur(pauses)} ${top.visites ? 'de pauses' : 'pour brancher'}` : ''}</span></li></ul>
        ${pas.length < 2 ? '' : `${courbeTrajet(pas, part, D.voyage.reserve, quand ? m => heure(m).slice(jour(depart + m * 60000).length) : null)}<div class="legende"><span><i></i>en roulant</span>${n ? '<span><i class="ct-l"></i>en charge</span>' : ''}<span><i class="ct-r"></i>réserve de ${D.voyage.reserve} %</span></div>`}
        ${argent}</div>` +
      `<p class="partir"><a href="#voiture" id="route-voiture">Mode voiture</a>${lien(versMaps(B[2], B[3], etapes.slice(0, 3)), etapes.length > 3 ? 'Google Maps, 3 arrêts' : 'Google Maps')}${etapes.length ? '' : lien(versWaze(B[2], B[3]), 'Waze')}</p>${etapes.length > 3 ? '<p class="sous">Google Maps ne reçoit que les 3 premiers arrêts.</p>' : ''}` +
      `<div class="choix volets" role="group" aria-label="Détail du trajet">${[['arrets', n ? 'Arrêts' : 'Étapes'], ['vitesse', 'Vitesse, départ'], ['route', 'Route, météo']].map(([k, t]) => `<button type="button" data-volet="${k}" aria-pressed="${k === $('#s-route').dataset.volet}">${t}</button>`).join('')}</div>` +
      `${basDit}<ol class="frise v-arrets">${lignes}</ol><p class="autre-ville v-arrets"><button type="button" id="route-retour">Préparer le retour, avec ${Math.max(5, Math.round(fin.de))} % au départ</button>${plusTard ? ' <button type="button" id="route-agenda">Ajouter à l\'agenda</button>' : ''}</p>${laBas(D, B, fin.bas, +$('#i-route-kw').value, depart + total * 60000)}` +
      (moins && (top === vite || top === moins) ? `<p class="autre-ville v-arrets">${top === vite ? `Avec ${moins.arrets.length} arrêt${moins.arrets.length > 1 ? 's' : ''} au lieu de ${n} : ${moins.duree - top.duree >= 1 ? `${dur(moins.duree - top.duree)} de plus` : 'même durée'}${moins.allure !== top.allure ? `, à ${moins.allure} km/h` : ''}. <button type="button" id="route-moins">Voir avec moins d'arrêts</button>` : `Version avec moins d'arrêts. Le plus rapide en compte ${vite.arrets.length} et gagne ${dur(Math.max(1, top.duree - vite.duree))}. <button type="button" id="route-moins">Voir le plus rapide</button>`}</p>` : '') +
      (eco && (top === vite || top === eco) ? `<p class="autre-ville v-arrets"><span>${top === vite ? `Moins cher : environ ${f(eco.gagne)} € de moins pour ${eco.plus >= 1 ? `${dur(eco.plus)} de plus` : 'la même durée'}, d'après ${duPrix(D)}.` : `Version la moins chère : environ ${f(eco.gagne)} € de moins que le plus rapide, ${eco.plus >= 1 ? `pour ${dur(eco.plus)} de plus` : 'pour la même durée'}.`}</span> <button type="button" id="route-eco">Voir le ${top === vite ? 'moins cher' : 'plus rapide'}</button></p>` : '') +
      (calme ? `<p class="v-arrets">À ${calme.allure} km/h, vous mettriez ${f(Math.max(1, calme.duree - top.duree))} min de plus, avec ${calme.arrets.length ? `${calme.arrets.length} arrêt${calme.arrets.length > 1 ? 's' : ''} au lieu de ${n}` : 'aucun arrêt'}.</p>` : '') +
      (T.length > 1 ? `<div class="v-vitesse"><h3>Selon votre vitesse sur autoroute</h3><p class="sous">Touchez une vitesse pour voir ses arrêts.${n && B2 ? ` À ${top.allure} km/h : de ${dur(bord(B2[0]))} à ${dur(bord(B2[1]))} selon les bornes.` : ''}</p><ul class="allures">${T.map(x => `<li><button type="button" data-allure="${x.allure}" aria-pressed="${x === top}"><b>${x.allure} km/h</b><span>${dur(x.duree)}${x.allure === LIMITE ? x.duree < vite.duree - 1 ? `, ${dur(vite.duree - x.duree)} de moins` : ', aucun gain' : x === vite ? auPlus === vite ? ', le plus rapide' : ', conseillé' : ''}</span><span class="sous">${x.allure === LIMITE ? 'Là où c\'est autorisé. ' : ''}${dur(x.route)} de route${x.arrets.length ? `, ${dur(x.charge)} de recharge en ${x.arrets.length} arrêt${x.arrets.length > 1 ? 's' : ''}` : ', sans recharge'}</span></button></li>`).join('')}</ul></div>` : '') +
      (n && !top.ici && part === niveau ? '<details class="v-vitesse" id="plus-charge" hidden><summary></summary><p class="sous" id="plus-charge-dit"></p><ul class="allures" id="plus-charge-liste"></ul></details>' : '');
    if ($('#plus-charge')) setTimeout(() => plusCharge(D, S, niveau, options, top, moi), 80);
    $('#route-plan').querySelectorAll('.volets button').forEach(b => { b.onclick = () => volet(b.dataset.volet); });
    // ce que chaque étape économiserait à 10 puis 20 km/h de moins : jamais plus, un conseil de 120 à 90 n'est pas suivi
    const surEtape = (Q, p, i) => lireA(Q, 'pts', p.pos) - lireA(Q, 'pts', i ? pas[i - 1].pos : 0), gains = (p, i) => T.length < 2 ? [] : [10, 20].map(m => top.allure - m).filter(v => v >= 90 && profils[v]).map(v => [v, +Math.max(0, surEtape(top.P, p, i) - surEtape(profils[v], p, i)).toFixed(1)]);
    // ce qu'il reste à dépenser à chaque dixième de l'étape : une côte au début ou à la fin ne donne pas la même arrivée
    const reste = (p, i) => { const de = i ? pas[i - 1].pos : 0; return Array.from({length: 11}, (_, j) => { const x = de + (p.pos - de) * j / 10, d = c => lireA(top.P, c, p.pos) - lireA(top.P, c, x), bord = 1 - j / 10;
      return [p.km * bord, d('pts') + (p.pts - (lireA(top.P, 'pts', p.pos) - lireA(top.P, 'pts', de))) * bord, d('pire') + (p.pire - (lireA(top.P, 'pire', p.pos) - lireA(top.P, 'pire', de))) * bord, d('min') + (p.min - (lireA(top.P, 'min', p.pos) - lireA(top.P, 'min', de))) * bord].map(v => +v.toFixed(1)); }); };
    prendre = () => { const e = donnees.etat;
      garderTrajet({t: Date.now(), i: 0, ici: top.ici ? part : options.branche ? niveau : null, vers, rue, allure: top.allure, km0: e && e.compteur, n0: e && e.niveau, etapes: pas.map((p, i) => ({reste: reste(p, i), gains: gains(p, i), ...(p.plan ? {secours: {nom: p.plan.q[2].trim(), kw: p.plan.q[4], la: p.plan.q[0], lo: p.plan.q[1], km: p.plan.km, arriere: p.plan.arriere}} : {}), ...(p.borne ? {nom: p.borne.q[2].trim(), kw: p.borne.q[4], la: p.borne.q[0], lo: p.borne.q[1], a: p.a} : p.visite ? {nom: p.visite.ville[0], la: p.visite.ville[2], lo: p.visite.ville[3], visite: true, pause: p.visite.pause, prise: p.visite.kw, vise: p.a ?? null} : {nom: B[1] ? B[0] : 'Votre position de départ', la: B[2], lo: B[3]}), de: p.de, arret: p.borne ? D.voyage.fixe + p.charge : p.visite ? p.visite.pause : 0, km: Math.max(.1, p.km), min: p.min, pts: p.pts, pire: p.pire}))}); };
    { const vrai = prendre; prendre = () => { vrai(); enRoute = {t: trajet.t, S, P: top.P, fins: pas.map(p => p.pos)}; }; }
    $('#route-voiture').onclick = prendre;
    // la comparaison sans péage coûte deux parcours du réseau : après l'affichage, pas avant
    if (offrir) setTimeout(() => { if (moi !== routeTour || !$('#sans-peage') || !reseau || !bornesLues) return; const plus = sansPayer(villes, S);
      if (plus === null) $('#sans-peage').remove(); else $('#sans-peage span').textContent = plus >= 1 ? `Sans péage : environ ${dur(plus)} de route en plus.` : 'Sans péage : même durée, à une minute près.'; insecables($('#route-plan')); }, 60);
    if ($('#route-gratuit')) $('#route-gratuit').onclick = () => { reglerPeage(!sansPeage); chercherRoute().then(() => $('#route-gratuit')?.focus({preventScroll: true})); };
    // le retour repart du niveau prévu à l'arrivée ; relief, vent et sens des aires sont recalculés
    $('#route-retour').onclick = () => { const n = $('#i-route-niveau'); n.value = Math.max(5, Math.round(fin.de)); n.dataset.touche = 1; $('#i-route-heure').value = ''; inverser().then(replier); };
    if ($('#route-agenda')) $('#route-agenda').onclick = () => { let k = 0; const ou = A[1] ? nomVille(A) : 'Votre position';
      telecharger('trajet.ics', 'text/calendar', agenda({debut: depart, fin: depart + total * 60000, titre: `${A[1] ? `${ou} – ` : 'Trajet vers '}${nomVille(B)}`, lieu: nomVille(B), texte: [`${heure(0)} : départ (${ou}) avec ${part} %`,
        ...pas.map(p => p.fin ? `${heure(p.arr)} : arrivée avec environ ${f(p.de)} %, minimum ${f(Math.max(0, p.bas))} %` : p.visite ? `${heure(p.arr)} : ${p.visite.ville[0]}${p.visite.pause ? `, pause de ${dur(p.visite.pause)}` : ''}` :
          `${heure(p.arr)} : recharge ${++k}, ${p.borne.q[2].trim()} (${p.borne.q[4]} kW), de ${f(p.de)} à ${p.a} %, environ ${f(p.charge)} min\n${versMaps(p.borne.q[0], p.borne.q[1]).replace(/&amp;/g, '&')}`), '', 'Prévision du ' + new Date().toLocaleDateString('fr-FR') + ' : recalculez avant le départ.'].join('\n')})); };
    if (bas) $('#route-bas').onclick = () => { const z = $('#i-route-arrivee'); z.dataset.avant = z.value; z.dataset.pour = `${de}|${vers}`; z.value = String(bas.arrivee); direOptions(); chercherRoute().then(() => { replier(); $('#route-plan').scrollIntoView({block: 'start'}); }); };
    if ($('#route-eco')) $('#route-eco').onclick = () => { montrer(top === vite ? eco : vite); $('#route-plan').scrollIntoView({block: 'start'}); };
    if ($('#route-moins')) $('#route-moins').onclick = () => { moinsArrets = top === vite; try { localStorage.setItem('moinsArrets', moinsArrets ? 1 : ''); } catch { /* sans mémoire */ } montrer(moinsArrets ? moins : vite); $('#route-plan').scrollIntoView({block: 'start'}); };
    $('#route-plan').querySelectorAll('[data-allure]').forEach(b => { b.onclick = () => { montrer(T.find(x => x.allure === +b.dataset.allure)); volet('arrets'); $('#route-plan').scrollIntoView({block: 'start'}); $('[data-volet=arrets][aria-pressed]').focus({preventScroll: true}); }; });
    const Q = top.P, q = Q.part, pt = x => `${x >= 0 ? '+' : '−'}${f(Math.abs(x))} %`;
    $('#route-detail').hidden = false;
    $('#route-besoin').innerHTML = `<b>Énergie nécessaire : environ ${f(Q.pts[Q.pts.length - 1])} % de batterie</b>, recharges incluses.`;
    $('#route-parts').innerHTML = [['Rouler', `${f(q.base)} %`, `${f(S.total[1])} km`], ['Relief', pt(q.relief), `${f(Q.monte)} m de montée, ${f(Q.descend)} m de descente`],
      ['Froid', pt(q.froid), `${f(Q.temp)} °C en moyenne, départ à froid inclus`], ...(Q.prevu ? [['Vent', pt(q.vent), VENTS(q.vent)], ['Pluie', pt(q.pluie), q.pluie >= .5 ? 'prévue sur une partie du trajet' : 'peu ou pas prévue']] : [['Vent et pluie', '?', 'pas de prévision pour ce moment']]), ...(chargement().length ? [['Chargement', pt(q.charge), esc(chargement().join(', '))]] : [])].map(([a, b, c]) => `<li><span>${a}</span><b>${b}</b><span class="sous">${c}</span></li>`).join('');
    $('#route-bloque').innerHTML = siBloque(D, pas, Q.temp, B); $('#route-bloque').hidden = !$('#route-bloque').innerHTML;
    // les arrêts déjà passés retardent l'heure du passage
    const G = surPlaceAlors(S, top.P, depart, km => pas.reduce((t, p) => t + (p.pos < km ? (p.borne ? D.voyage.fixe + p.charge : p.visite ? p.visite.pause : 0) : 0), 0)), choix = [...G].sort((a, b) => a.rang - b.rang).slice(0, 6).sort((a, b) => a.pos - b.pos);
    $('#route-evenements').hidden = !evenements;
    const evite = [...new Map(S.evites.map(e => [e.route + e.ville, e])).values()].map(e => `<li><b>${esc([e.route, e.ville].filter(Boolean).join(', '))} : route fermée, évitée.</b> <span class="sous">${e.plus >= 1 ? `Détour d'environ ${f(e.plus)} min, déjà compté. ` : ''}Votre GPS peut proposer un autre passage.</span></li>`).join('');
    $('#evenements').innerHTML = evite + (choix.length ? choix.map(g => `<li><b>${esc([g.route, g.ville].filter(Boolean).join(', ') || 'Sur votre route')}</b>, à ${f(g.pos)} km du départ : ${esc(g.quoi)}${g.vu ? ` <span class="sous">signalé ${depuis(g.vu)}</span>` : ''}</li>`).join('') : evite ? '' : '<li>Aucun événement signalé à l\'heure de passage.</li>');
    if (evenements) $('#evenements-note').textContent = `${G.length > choix.length ? `${G.length - choix.length} autres, mineurs, non affichés. ` : ''}Source : Bison Futé, ${depuis(evenements.lu)}. Autoroutes à péage et départementales non couvertes, retard non inclus.`;
    dessinerProfil(S, top, pas, part, R); dessinerCarte(S, pas, A, B);
    redessiner = () => { dessinerProfil(S, top, pas, part, R); dessinerCarte(S, pas, A, B); };
    const pris = top.arrets.map(e => e.x.q), autres = S.L.filter(x => !pris.includes(x.q) && x.de > 2 && x.km <= 12).sort((x, y) => risque(x, depart) + x.ecart[0] / 30 - risque(y, depart) - y.ecart[0] / 30).slice(0, 8).sort((x, y) => x.de - y.de);
    $('#route-autres').hidden = !autres.length;
    $('#route-liste').innerHTML = autres.map(x => ligneBorne(x.q, `à ${f(x.de)} km du départ, détour ${x.km < 1 ? 'de moins de 1 km' : `d'environ ${f(x.km)} km`}`, x.cote, depart + lireA(top.P, 'min', x.de) * 60000)).join('');
    insecables($('#s-route'));
  };
  montrer(moinsArrets && moins || vite); retenir(B === Vb[0] ? nomVille(B) : `${rue}, ${nomVille(Vb[0])}`);
  const m = D.route;
  expliquer('#route-note', `Bouchons et travaux non inclus. ${tropTot(depart) ? 'Disponibilité des bornes inconnue à cette date' : `Disponibilité des bornes : ${depuis(bornesLues.lu)}`}${previsions ? `, météo : ${depuis(previsions.lu)}` : ''}.`, `Consommation : ${D.provisoire?.route ? `valeurs par défaut (${Math.min(D.provisoire.trajets, D.provisoire.faut)}/${D.provisoire.faut} trajets requis)` : `${m.n_tous} de vos trajets, écart médian de ${f(100 * m.median)} %`}. Vitesses, relief, vent et péages estimés (IGN, Copernicus, Open-Meteo, Vinci Autoroutes).`);
  insecables($('#s-route'));
}
function route(D) {
  dessinerEcarts();
  const n = $('#i-route-niveau');
  if (!n.dataset.pret) { n.value = D.etat ? Math.max(5, D.etat.niveau) : 80; n.dataset.pret = 1; $('#i-de-ville').value = memoire.de; $('#i-vers-ville').value = memoire.vers; $('#i-rue').value = memoire.rue || ''; $('#l-rue').hidden = !memoire.rue; memoire.etapes.forEach(x => ajouterEtape(...x));
    // position déjà autorisée : le départ se remplit seul ; sinon, rien n'est demandé avant un appui sur le bouton
    navigator.permissions?.query({name: 'geolocation'}).then(p => { if (p.state === 'granted') $('#i-de-ville').value = ICI; }).catch(() => {}); }
  suivreNiveau(D);
}
// Le niveau de départ suit la voiture tant qu'on n'y touche pas.
function suivreNiveau(D) {
  const n = $('#i-route-niveau');
  if (!n.dataset.touche && D.etat) n.value = Math.max(5, D.etat.niveau);
  $('#o-route-niveau').textContent = `${n.value} %`; n.ariaValueText = `${n.value} %`;
  if (!choix.touche && choix.niveau !== null && D.etat && choix.niveau !== Math.max(5, D.etat.niveau)) calculateur(D);
}
$('#i-route-niveau').addEventListener('input', e => { e.target.dataset.touche = 1; });
$('#i-route-arrivee').addEventListener('change', e => { delete e.target.dataset.pour; });
// Accueil : une destination, un geste. Les dernières restent dans ce navigateur.
let maison = ''; try { maison = (localStorage.getItem('maison') || '').slice(0, 120); } catch { /* navigation privée */ }
let recents = []; try { const x = JSON.parse(localStorage.getItem('recents') || '[]'); if (Array.isArray(x)) recents = x.filter(r => typeof r === 'string').slice(0, 4); } catch { /* navigation privée */ }
if (!recents.length && memoire.vers && !estIci(memoire.vers)) recents = [memoire.vers];
function retenir(nom) { if (estIci(nom)) return; recents = [nom, ...recents.filter(r => r !== nom)].slice(0, 4); try { localStorage.setItem('recents', JSON.stringify(recents)); } catch { /* sans mémoire */ } accueil(); }
// Garé tout près du but, même si l'on n'a pas visé le bon coin de la ville : au dernier tronçon, presque tous les km faits.
// Le lien « Reprendre » disparaît aussitôt ; le trajet, lui, n'est oublié qu'après 2 h sans bouger.
function presqueFini() {
  const E = donnees?.etat, pt = trajet && trajet.i === trajet.etapes.length - 1 && trajet.etapes[trajet.i];
  if (!pt || !E || E.etat !== 'garee' || trajet.km0 == null || E.compteur - trajet.km0 < Math.max(2, pt.km * .9)) return false;
  if (trajet.gare?.km !== E.compteur) garderTrajet({...trajet, gare: {km: E.compteur, t: Date.now()}});
  else if (Date.now() - trajet.gare.t > 2 * 3600e3) garderTrajet(null);
  return true;
}
function accueil() {
  // « Maison » d'abord, si elle est enregistrée, puis les dernières destinations
  const L = [...(maison ? [['Maison', maison]] : []), ...recents.filter(r => r !== maison).map(r => [r, r])], puces = L.map(([nom, v], i) => `<button type="button" data-n="${i}"${nom === v ? '' : ` title="${esc(v)}"`}>${esc(nom)}</button>`).join(' ');
  const poser = (id, html, faire) => { const z = $(id); z.hidden = !html; z.innerHTML = html; z.querySelectorAll('button').forEach(b => { b.onclick = () => faire(L[+b.dataset.n][1]); }); };
  poser('#aller-recents', puces + (maison ? '' : ' <a href="#s-telephone" id="aller-maison">Enregistrer « Maison »</a>'), allerA);
  // les mêmes villes, en un appui, là où l'on aurait à les retaper
  poser('#route-recents', puces, v => { $('#i-vers-ville').value = v; $('#i-rue').value = ''; return $('#i-de-ville').value.trim().length > 1 ? chercherRoute().then(() => { if ($('#route-plan .frise')) replier(); }) : $('#i-de-ville').focus(); });
  poser('#bornes-recents', puces, v => { $('#i-ville').value = v; chercherBornes(); });
  const fini = presqueFini(), t = !fini && trajet && trajet.etapes[trajet.etapes.length - 1]; $('#aller-reprendre').hidden = !t;
  if (t) $('#aller-reprendre').innerHTML = `<a href="#voiture">Reprendre le trajet vers ${esc(t.nom)}</a>`;
}
async function allerA(vers) {
  if (!vers || vers.trim().length < 2) return $('#i-aller').focus();
  $('#i-route-niveau').dataset.pret = 1;            // sinon le trajet mémorisé, remis à la première ouverture du formulaire, écraserait celui-ci
  $('#i-de-ville').value = ICI; $('#i-vers-ville').value = vers; $('#i-rue').value = ''; $('#i-route-heure').value = ''; $('#etapes').replaceChildren(); $('#route-etape').hidden = false;
  delete $('#i-route-niveau').dataset.touche; if (donnees) suivreNiveau(donnees);
  location.hash = '#s-route'; await chercherRoute();
  replier();
}
// Dès qu'on touche un champ, ce que le calcul demandera arrive : les villes d'abord (suggestions), puis les routes. Pas en mode économie de données.
const avancer = () => { listes().then(() => navigator.connection?.saveData ? null : chargerReseau()).catch(() => {}); };
for (const i of ['#f-aller', '#f-route', '#f-portee']) $(i).addEventListener('focusin', avancer, {once: true});
$('#f-aller').onsubmit = e => { e.preventDefault(); allerA($('#i-aller').value); };
{ let t = 0;  $('#i-aller').oninput = () => { clearTimeout(t); t = setTimeout(() => { const q = $('#i-aller').value; if (q.length > 1) listes().then(() => { if (!adresse(q) && !sansCommune(q)) proposer('#villes-aller', chercheVille(q), q); else $('#villes-aller').replaceChildren(); }).catch(() => {}); }, 250); }; }
{ let t = 0; const g = $('#f-route'); g.oninput = () => { clearTimeout(t); t = setTimeout(chercherRoute, 350); }; g.onsubmit = e => { e.preventDefault(); clearTimeout(t); chercherRoute().then(replier); };
  $('#route-resume button').onclick = () => { rouvrir(); $('#i-vers-ville').focus(); };
  $('#route-etape').onclick = () => ajouterEtape()?.querySelector('input').focus();
  $('#route-ici').onclick = () => { $('#i-de-ville').value = ICI; chercherRoute(); };
  $('#bornes-ici').onclick = () => { $('#i-ville').value = ICI; chercherBornes(); };
  $('#route-inverser').onclick = inverser; }

// --- jusqu'où aller sans recharger ---
// Même dépense que le calculateur, cumulée sur l'arbre des routes les plus rapides depuis le départ. Une route n'est « sûre » que si
// tout ce qui précède l'est : un col qu'on ne passe pas cache la vallée derrière. Au retour, la même route à l'envers, même météo.
function portee(D, A, niveau, allure, retour, quand = Date.now()) {
  const a = parcourir(A, 1), {lat, lon, u, km, s, am, mo, de, alt} = reseau, n = lat.length, R = D.voyage.reserve, z = altitudeDe(A), memo = new Map();
  const prevision = (la, lo, t) => { const c = `${Math.round(la * 5)},${Math.round(lo * 5)},${Math.round(t / 3600e3)}`; if (!memo.has(c)) memo.set(c, meteo(la, lo, t)); return memo.get(c); };
  const P = new Float64Array(n).fill(Infinity), W = new Float64Array(n).fill(Infinity), etat = new Uint8Array(n), bords = [], froid = D.depart ? [D.depart.points, D.depart.haut] : [.8, 1.3], fois = retour ? 2 : 1;
  const ajouter = (i, p, w, x) => { const h = a.T[i] / 3600, S = retour ? [x, {...x, monte: x.descend, descend: x.monte, cap: x.cap + Math.PI}] : [x];
    for (const y of S) { const d = depense(D, y, allure, t => prevision(y.la, y.lo, quand + (h + t) * 3600e3)); if (d) { p += d.total; w += d.pire; } }
    return [p, w]; };
  const ordre = []; for (let i = 0; i < n; i++) if (a.T[i] < 9 * 3600) ordre.push(i); ordre.sort((i, j) => a.T[i] - a.T[j]);
  for (const i of ordre) { const j = a.par[i], e = a.via[i];
    if (j < 0) { const dz = z === null ? 0 : alt[i] - z; [P[i], W[i]] = ajouter(i, froid[0] * fois, froid[1] * fois, {km: a.K[i], auto: 0, s: a.T[i], monte: Math.max(0, dz), descend: Math.max(0, -dz), la: A[2], lo: A[3], alt: alt[i], cap: cap(A[2], A[3], lat[i], lon[i])}); }
    else { if (!etat[j]) continue; const d = u[e] === j;
      [P[i], W[i]] = ajouter(i, P[j], W[j], {km: km[e], auto: am[e], s: s[e], monte: (d ? mo : de)[e], descend: (d ? de : mo)[e], la: (lat[i] + lat[j]) / 2, lo: (lon[i] + lon[j]) / 2, alt: alt[i], cap: cap(lat[j], lon[j], lat[i], lon[i])}); }
    etat[i] = niveau - W[i] >= R && (j < 0 || etat[j] === 2) ? 2 : niveau - P[i] >= R ? 1 : 0;
    if (j >= 0 && etat[j] === 2 && etat[i] < 2) bords.push(a.K[j]); }
  bords.sort((x, y) => x - y);
  return {A, etat, K: a.K, T: a.T, bout: (x, i) => ajouter(i, P[i], W[i], x), R, niveau, bords, prevu: !!prevision(A[2], A[3], quand)};
}
// Les communes les plus peuplées atteintes : km, reste prévu et reste au pire. Même fin de trajet que le calculateur (8 carrefours voisins,
// le plus rapide) : entre deux routes presque égales, l'une bien plus longue, les deux pages doivent choisir la même.
function villesAPortee(X, max) {
  const {lat, lon, alt} = reseau, L = []; let b = Infinity, h = -Infinity, g = Infinity, d = -Infinity;
  for (let i = 0; i < lat.length; i++) if (X.etat[i]) { b = Math.min(b, lat[i]); h = Math.max(h, lat[i]); g = Math.min(g, lon[i]); d = Math.max(d, lon[i]); }
  for (const c of communes) { if (L.length >= max || c[7] > 60) break;
    if (c[2] < b || c[2] > h || c[3] < g || c[3] > d || distance2(X.A[2], X.A[3], c[2], c[3]) < 12 || L.some(x => distance2(x.c[2], x.c[3], c[2], c[3]) < 8)) continue;
    const V = []; for (let i = 0; i < lat.length; i++) if (Math.abs(lat[i] - c[2]) < .15 && Math.abs(lon[i] - c[3]) < .22) V.push([distance2(c[2], c[3], lat[i], lon[i]) * 1.3, i]);
    let t = Infinity, m = null; V.sort((x, y) => x[0] - y[0]).slice(0, 8).forEach(([k, i]) => { if (X.T[i] + k * 90 < t) { t = X.T[i] + k * 90; m = [k, i]; } });
    if (!m || !X.etat[m[1]]) continue;
    const [k, i] = m, dz = Number.isFinite(c[4]) ? c[4] - alt[i] : 0, [p, w] = X.bout({km: k, auto: 0, s: k * 90, monte: Math.max(0, dz), descend: Math.max(0, -dz), la: c[2], lo: c[3], alt: alt[i], cap: cap(lat[i], lon[i], c[2], c[3])}, i), reste = X.niveau - p, pire = X.niveau - w;
    if (reste >= X.R) L.push({c, km: X.K[i] + k, reste, pire, sur: X.etat[i] === 2 && pire >= X.R}); }
  return L.sort((x, y) => x.km - y.km);
}
// Les bornes rapides atteintes, même dépense que pour les communes. Le morceau de route jusqu'à la borne part du carrefour d'où l'on arrive le plus tôt.
function bornesAPortee(X) {
  const {u, v, km, s, am, mo, de, alt, lat, lon} = reseau, L = []; if (!bornesLues || bornesLues.routes !== reseau.version) return L;
  for (const b of bornesLues.stations) { const e = b[11]; if (b[4] < 50 || e == null || !(e < u.length) || !X.etat[u[e]] && !X.etat[v[e]]) continue;
    const part = Math.min(1, b[12] / 10 / km[e]), acces = b[13] / 10;
    // deux routes de même durée (3 min près) peuvent différer de 50 km : la moins favorable des deux, pour ne rien promettre de trop
    const C = [[u[e], part, mo[e], de[e]], [v[e], 1 - part, de[e], mo[e]]].map(([i, r, m, d]) => ({i, r, m, d, t: X.T[i] + r * s[e]})), t0 = Math.min(C[0].t, C[1].t), P = C.filter(c => c.t <= t0 + 180);
    if (P.some(c => !X.etat[c.i])) continue;
    const x = P.map(({i, r, m, d, t}) => { const dz = (b[17] ?? alt[i]) - alt[i], [p, w] = X.bout({km: r * km[e] + acces, auto: r * am[e], s: r * s[e] + acces * 90, monte: Math.max(r * m, dz, 0), descend: Math.max(r * d, -dz, 0), la: b[0], lo: b[1], alt: b[17] ?? alt[i], cap: cap(lat[i], lon[i], b[0], b[1])}, i);
      return {b, km: X.K[i] + r * km[e] + acces, min: (t + acces * 90) / 60, reste: X.niveau - p, sur: X.etat[i] === 2 && X.niveau - w >= X.R}; }).sort((a, c) => a.reste - c.reste)[0];
    if (x.reste >= X.R) L.push(x); }
  return L.sort((x, y) => x.min - y.min);
}
function dessinerPortee(X, V, S = []) {
  const s = $('#g-portee'), e = etroit(), Wi = e ? 360 : 720, H = e ? 360 : 460, {lat, lon, u, v, km, am} = reseau; s.replaceChildren(); s.setAttribute('viewBox', `0 0 ${Wi} ${H}`);
  let b = Infinity, h = -Infinity, g = Infinity, d = -Infinity; for (let i = 0; i < lat.length; i++) if (X.etat[i]) { b = Math.min(b, lat[i]); h = Math.max(h, lat[i]); g = Math.min(g, lon[i]); d = Math.max(d, lon[i]); }
  if (b > h) return false;
  const cos = Math.cos(X.A[2] * Math.PI / 180), z = Math.min((Wi - 50) / Math.max((d - g) * cos, .1), (H - 50) / Math.max(h - b, .1)), x = l => Wi / 2 + (l - (g + d) / 2) * cos * z, y = l => H / 2 - (l - (b + h) / 2) * z, dans = (p, q, m = 0) => p > m && p < Wi - m && q > m && q < H - m;
  const T = ['', '', '']; for (let i = 0; i < u.length; i++) { const p = u[i], q = v[i], n = Math.min(X.etat[p], X.etat[q]); if (!n && am[i] < km[i] * .5) continue; const x1 = x(lon[p]), y1 = y(lat[p]), x2 = x(lon[q]), y2 = y(lat[q]); if (dans(x1, y1) || dans(x2, y2)) T[n] += `M${x1.toFixed(1)},${y1.toFixed(1)}L${x2.toFixed(1)},${y2.toFixed(1)}`; }
  ['c-fond', 'p-peut', 'p-sur'].forEach((c, i) => el(s, 'path', {d: T[i], class: c}));
  if (S.length) el(s, 'path', {d: S.map(({b}) => `M${x(b[1]).toFixed(1)},${y(b[0]).toFixed(1)}h0`).join(''), class: 'p-borne'});
  const pris = [], nommer = (px, py, t, cls) => { const l = t.length * 6.8, q = [[px + 9, py + 4], [px - 9 - l, py + 4], [px - l / 2, py - 10], [px - l / 2, py + 19]].find(([p, r]) => dans(p, r, 6) && p + l < Wi - 4 && !pris.some(([a, o, c2, f2]) => p < c2 && p + l > a && r - 11 < f2 && r + 4 > o)); if (!q) return false; pris.push([q[0] - 3, q[1] - 12, q[0] + l + 3, q[1] + 5]); el(s, 'text', {x: q[0], y: q[1], class: cls}, t); return true; };
  const ax = x(X.A[3]), ay = y(X.A[2]); pris.push([ax - 8, ay - 8, ax + 8, ay + 8]); V.forEach(({c}) => { const p = x(c[3]), q = y(c[2]); pris.push([p - 4, q - 4, p + 4, q + 4]); });
  nommer(ax, ay, X.A[1] ? X.A[0] : 'Départ', 'fort'); V.forEach(({c}) => { if (nommer(x(c[3]), y(c[2]), c[0], '')) el(s, 'circle', {cx: x(c[3]), cy: y(c[2]), r: 3, class: 'c-ville p-ville'}); });
  el(s, 'circle', {cx: ax, cy: ay, r: 6, class: 'c-bout'});
  return true;
}
let porteeTour = 0;
async function chercherPortee() {
  const moi = ++porteeTour, D = donnees, dit = $('#portee-dit'), q = $('#i-por-ville').value.trim(), n = +$('#i-por-niveau').value, retour = $('#i-por-retour').checked;
  $('#o-por-niveau').textContent = `${n} %`; $('#i-por-niveau').ariaValueText = `${n} %`;
  const vide = t => { if (moi !== porteeTour) return; dit.textContent = t; $('#portee').hidden = true; };
  if (q.length < 2) return vide("Indiquez d'où vous partez.");
  if (!D || !D.route) return vide("Le modèle de consommation n'est pas disponible pour l'instant.");
  try { if (!reseau) dit.textContent = 'Chargement des routes…'; await Promise.all([listes(), chargerReseau()]); } catch { return vide('Les routes ne répondent pas. Réessayez dans un instant.'); }
  if (estIci(q)) try { await localiser(); } catch (e) { return vide(e.message); }
  if (moi !== porteeTour) return;
  // une adresse : on part de sa commune, la rue ne change rien à cette échelle
  { const x = adresse(q); if (x) { $('#i-por-ville').value = x[0]; return chercherPortee(); } if (sansCommune(q)) return vide(`Dans quelle commune ? Écrivez par exemple « ${q}, Lyon ».`); }
  const L = chercheVille(q), A = L[0]; proposer('#villes-por', L, q);
  if (!A) return vide(horsFrance(q) ? direHors(q, horsFrance(q)) : `Commune introuvable : ${q}.`);
  if (!reseau.lat.some((la, i) => Math.abs(la - A[2]) < .15 && Math.abs(reseau.lon[i] - A[3]) < .2)) return vide(`${nomVille(A)} n'est pas couverte : France continentale uniquement.`);
  const X = portee(D, A, n, +$('#i-por-allure').value, retour), B = X.bords, V = villesAPortee(X, etroit() ? 6 : 10), toutes = retour ? [] : bornesAPortee(X), S = toutes.filter(x => x.sur);
  $('#portee').hidden = false;
  if (!dessinerPortee(X, V, S) || !B.length) return vide(`Avec ${n} %, rechargez avant de partir : réserve de ${X.R} % atteinte.`);
  const c = p => 5 * Math.floor(B[Math.floor((B.length - 1) * p)] / 5), [k1, k2] = [c(.25), c(.9)];
  dit.innerHTML = `${A[1] ? `Depuis ${esc(nomVille(A))}` : 'Depuis votre position'} : <b>${!k2 ? 'moins de 5 km' : k1 === k2 ? `environ ${f(k1)} km` : `de ${f(k1)} à ${f(k2)} km selon la direction`}</b>${retour ? ' aller-retour' : ''} sans recharge. Minimum estimé : ${X.R} % ${retour ? 'au retour' : "à l'arrivée"}.`;
  { const C = confusions(q, A); if (C.length) { dit.insertAdjacentHTML('beforeend', `<span class="autre-ville">Pas ${esc(nomVille(A))} ? ${C.map((c, i) => `<button type="button" data-k="${i}">${esc(nomVille(c))}</button>`).join(' ')}</span>`);
    dit.querySelectorAll('[data-k]').forEach(b => { b.onclick = () => { $('#i-por-ville').value = nomVille(C[+b.dataset.k]); chercherPortee(); }; }); } }
  // aller-retour : on ne recharge pas, les bornes n'ont rien à y faire
  { const cent = S.filter(x => x.b[4] >= 100), P = S[0]; $('#portee-bornes').hidden = $('#portee-leg').hidden = retour || !S.length;
    $('#portee-bornes').innerHTML = S.length ? cases([['Bornes rapides', f(S.length), `accessibles, dont ${f(cent.length)} de 100 kW et plus`], ['La plus proche', `${f(P.km, P.km < 10 ? 1 : 0)} km`, `${esc(P.b[2])}, ${f(P.b[4])} kW, arrivée à ${f(P.reste)} %`],
      ...(cent.length && cent[0] !== P ? [['En 100 kW', `${f(cent[0].km, cent[0].km < 10 ? 1 : 0)} km`, `${esc(cent[0].b[2])}, il resterait ${f(cent[0].reste)} %`]] : [])]) : ''; }
  $('#portee-villes').innerHTML = V.map((x, i) => `<li><button type="button" class="lien" data-i="${i}">${esc(nomVille(x.c))}</button>, ${f(x.km)} km <span class="sous">Environ ${f(Math.max(0, x.reste))} % ${retour ? 'au retour' : "à l'arrivée"}, minimum ${f(Math.max(0, x.pire))} %.${x.sur ? '' : ' Marge faible.'}</span></li>`).join('');
  $('#portee-villes-t').hidden = !V.length;
  $('#portee-villes').querySelectorAll('button').forEach(b => { b.onclick = () => { const N = $('#i-route-niveau'); N.dataset.pret = 1; N.value = n; N.dataset.touche = 1; $('#i-de-ville').value = estIci(q) ? ICI : nomVille(A); $('#i-vers-ville').value = nomVille(V[+b.dataset.i].c); $('#i-rue').value = ''; $('#i-route-heure').value = ''; $('#etapes').replaceChildren(); $('#route-etape').hidden = false; location.hash = '#s-route'; chercherRoute().then(replier); }; });
  $('#portee-note').textContent = `Relief${X.prevu ? ' et météo inclus' : ' inclus, météo indisponible'}. ${retour ? 'Retour par la même route. ' : ''}Départ immédiat, route la plus rapide, péages inclus.${chargement().length ? ` Chargement : ${chargement().join(', ')}.` : ''}`;
  insecables($('#s-portee'));
}
// Le niveau suit la voiture et le départ suit le calculateur, tant qu'on n'y touche pas. Rien n'est demandé au téléphone sans un appui.
async function ouvrirPortee() {
  if (location.hash !== '#s-portee' || !donnees) return;
  const n = $('#i-por-niveau'), v = $('#i-por-ville');
  if (!n.dataset.touche) n.value = donnees.etat ? Math.max(5, donnees.etat.niveau) : 80;
  if (!v.dataset.touche) v.value = $('#i-de-ville').value || memoire.de || '';
  if (estIci(v.value) && !position && (await navigator.permissions?.query({name: 'geolocation'}).catch(() => null))?.state !== 'granted') v.value = '';
  chercherPortee();
}
addEventListener('hashchange', ouvrirPortee);
{ let t = 0; const g = $('#f-portee'); g.oninput = e => { e.target.dataset.touche = 1; clearTimeout(t); t = setTimeout(chercherPortee, 250); }; g.onsubmit = e => { e.preventDefault(); clearTimeout(t); chercherPortee(); };
  $('#por-ici').onclick = () => { $('#i-por-ville').value = ICI; $('#i-por-ville').dataset.touche = 1; chercherPortee(); }; }

// --- mode voiture ---
// Pour un téléphone sur son support : une seule information à la fois, en très gros, rien à taper.
// Le trajet choisi reste dans le navigateur (localStorage) ; la position, elle, n'est jamais enregistrée.
// Relu dans la mémoire du navigateur : les noms sont échappés à l'affichage, tout autre texte perd ici de quoi former une balise.
const assainir = (v, k) => typeof v === 'string' ? ['nom', 'vers', 'rue'].includes(k) ? v : v.replace(/[<>"'&]/g, '') : Array.isArray(v) ? v.map(w => assainir(w, k)) : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).map(([c, w]) => [c, assainir(w, c)])) : v;
let trajet = null, veille = null, suivi = null, battement = null, listeProche = false, arbre = null;
try { const x = JSON.parse(localStorage.getItem('trajet') || 'null'); if (x && Date.now() - x.t < 24 * 3600e3) trajet = assainir(x); } catch { /* navigation privée */ }
function garderTrajet(x) { trajet = x; try { if (x) localStorage.setItem('trajet', JSON.stringify(x)); else localStorage.removeItem('trajet'); } catch { /* sans mémoire */ } }
// Km par la route entre la position et un point : un seul parcours du réseau par étape, puis une simple lecture.
function kmParRoute(la, lo) {
  if (!position || !reseau) return null;
  const interdit = enRoute && enRoute.S.interdit.size ? enRoute.S.interdit : null, cle = `${la},${lo}${interdit ? ',i' : ''}`, droit = distance2(position[2], position[3], la, lo);
  if (droit < 3) return droit * 1.2;
  if (!arbre || arbre.cle !== cle) arbre = {cle, ...parcourir(['', '', la, lo], -1, interdit)};
  let t = Infinity, km = null;
  for (let i = 0; i < reseau.lat.length; i++) { if (Math.abs(reseau.lat[i] - position[2]) > .12 || Math.abs(reseau.lon[i] - position[3]) > .17) continue;
    const d = distance2(position[2], position[3], reseau.lat[i], reseau.lon[i]) * 1.2, x = arbre.T[i] + d * 60; if (x < t) { t = x; km = arbre.K[i] + d; } }
  return km;
}
const enVoiture = () => location.hash === '#voiture';
// Chaque étape atteinte dit si la prévision était juste : batterie prévue et consommée, sans lieu ni heure.
let ecarts = []; try { ecarts = JSON.parse(localStorage.getItem('ecarts') || '[]'); } catch { /* navigation privée */ }
function noterEcart(pt, E) {
  const reel = trajet.n0 - E.niveau;
  if (trajet.n0 == null || pt.km < 10 || reel < 3) return;              // trop court : l'arrondi du niveau l'emporterait
  ecarts = [...ecarts, {j: E.t.slice(0, 10), km: Math.round(pt.km), prevu: +pt.pts.toFixed(1), pire: +pt.pire.toFixed(1), reel}].slice(-50);
  try { localStorage.setItem('ecarts', JSON.stringify(ecarts)); } catch { /* sans mémoire */ }
}
function dessinerEcarts() {
  const n = ecarts.length, s = $('#s-ecarts'); s.hidden = !n; if (!n) return;
  const tenu = ecarts.filter(e => e.reel <= e.pire).length;
  $('#ecarts-dit').textContent = `${n} étape${n > 1 ? 's' : ''} suivie${n > 1 ? 's' : ''} en mode voiture, dont ${tenu} dans la marge prévue.`;
  $('#ecarts').innerHTML = [...ecarts].reverse().slice(0, 10).map(e => `<li><b>${f(e.prevu)} % prévus, ${e.reel} % consommés</b> <span class="sous">${jourLong(e.j)}, ${e.km} km. Maximum prévu : ${f(e.pire)} %.</span></li>`).join('');
  insecables(s);
}
function suivante(sens = 1) { const q = trajet.quitte || {}, E = donnees.etat || {};      // quitte : niveau et compteur en fin de recharge
  garderTrajet({...trajet, quitte: null, n0: q.n ?? E.niveau, i: Math.max(0, Math.min(trajet.etapes.length - 1, trajet.i + sens)), km0: q.km ?? E.compteur, pose: false}); conduite(); }
// Points (1), points au pire (2) et minutes (3) qu'il reste, à tant de km de la fin de l'étape.
function resteA(pt, km, c) {
  const L = pt.reste, simple = [null, pt.pts, pt.pire ?? pt.pts * 1.3, pt.min][c] * km / pt.km;
  if (!L || km >= L[0][0]) return L ? L[0][c] * km / L[0][0] : simple;
  const j = Math.max(1, L.findIndex(x => x[0] <= km)), [a, b] = [L[j - 1], L[j]];
  return b[c] + (a[0] > b[0] ? (km - b[0]) / (a[0] - b[0]) : 0) * (a[c] - b[c]);
}
// Étape atteinte : se brancher s'il y a une prise, puis ce qui vient et si la batterie y suffit.
function etapeSurPlace(pt, apres, E) {
  const brancher = pt.prise && pt.vise && E.niveau < pt.vise - 1, court = apres && !brancher && E.niveau - (apres.pire ?? apres.pts * 1.3) < 5;
  return `<p class="c-quoi">Vous êtes à votre étape</p><p class="c-nom">${esc(pt.nom)}</p><p class="c-gros">${brancher ? pt.vise : E.niveau} %</p>` +
    (brancher ? `<p class="c-puis">Branchez-vous et rechargez jusque-là. Batterie à ${E.niveau} %.</p>` : '') +
    (apres ? `<p class="c-puis">Ensuite : ${esc(apres.nom)}, à ${f(apres.km)} km.</p>` : '') + (court ? '<p class="c-dire">Batterie insuffisante pour la suite : rechargez avant de partir.</p>' : '');
}
// Où en est l'étape par rapport au plan : consommé depuis le départ, et ce que le plan prévoyait au même endroit.
function auPlan(pt, km, E) {
  const fait = pt.km - km, reel = trajet.n0 - E.niveau, prevu = Math.round(pt.pts - resteA(pt, km, 1));
  if (trajet.n0 == null || fait < 8 || reel < 0 || prevu < 4) return '';
  const ecart = reel - prevu, pire = (pt.pire ?? pt.pts * 1.3) - resteA(pt, km, 2);
  return `<p class="c-puis c-plan c-ecart">${Math.abs(ecart) <= Math.max(2, .1 * prevu) ? 'Comme prévu' : ecart < 0 ? 'Mieux que prévu' : reel <= pire + 1 ? 'Un peu plus que prévu' : 'Nettement plus que prévu'} : ${reel} % pris pour ${prevu} attendus.</p>`;
}
// Minutes jusqu'à la destination, recharges et pauses prévues comprises, quand il en reste `m` avant de quitter ou d'atteindre l'étape en cours.
const arretDe = e => e.arret ?? (e.a ? donnees.voyage.fixe + minutesBorne(donnees, Math.max(0, Math.round(e.de)), e.a) : e.pause || 0);      // sans `arret` : trajet gardé par une ancienne version
function jusquAuBout(m, surPlace) {
  const L = trajet.etapes.slice(trajet.i); if (L.length < 2) return null;
  return m + (surPlace ? 0 : arretDe(L[0])) + L.slice(1).reduce((t, e) => t + e.min + arretDe(e), 0);
}
// Un message tout prêt, envoyé par l'application que l'on choisit : le site, lui, n'envoie rien.
function prevenir(texte) {
  if (navigator.share) return navigator.share({text: texte}).catch(() => {});
  return navigator.clipboard?.writeText(texte).then(() => { message = 'Message copié.'; conduite(); }).catch(() => {});
}
// Le trajet en fond d'écran, discret, sous les chiffres : le nord en haut, ce qui est fait plus sombre, la position en bleu.
let fondVu = '';
function fondCarte() {
  const s = $('#c-carte'); retrouver();
  if (listeProche || !trajet || !enRoute || enRoute.t !== trajet.t) { s.replaceChildren(); fondVu = ''; return; }
  const c = $('#c-centre').getBoundingClientRect(), W = innerWidth, H = innerHeight, bas = Math.min(c.bottom, H), R = enRoute.S.chemin.filter(x => x.km > 0), cle = [W, H, Math.round(c.top), Math.round(bas), trajet.t, trajet.i, R.length, position?.[2], position?.[3]].join();
  if (cle === fondVu) return; fondVu = cle; s.replaceChildren(); if (R.length < 3 || bas - c.top < 120) return;
  s.setAttribute('viewBox', `0 0 ${W} ${H}`);
  const la = R.map(x => x.la), lo = R.map(x => x.lo), moi = position, la2 = moi ? [...la, moi[2]] : la, lo2 = moi ? [...lo, moi[3]] : lo;
  const n = Math.max(...la2), z0 = Math.min(...la2), o = Math.min(...lo2), e = Math.max(...lo2), cos = Math.cos((n + z0) / 2 * Math.PI / 180), m = 22;
  const g0 = W > H ? W * .5 : 0, z = Math.min((W - g0 - 2 * m) / Math.max((e - o) * cos, .02), (bas - c.top - 2 * m) / Math.max(n - z0, .02)), X = l => (W + g0) / 2 + (l - (o + e) / 2) * cos * z, Y = l => (c.top + bas) / 2 - (l - (n + z0) / 2) * z;
  let ici = 0; if (moi) { let d = Infinity; la.forEach((l, i) => { const x = distance2(moi[2], moi[3], l, lo[i]); if (x < d) { d = x; ici = i; } }); if (d > 8) ici = 0; }
  const trait = (a, b) => la.slice(a, b).map((l, i) => `${i ? 'L' : 'M'}${X(lo[a + i]).toFixed(1)},${Y(l).toFixed(1)}`).join('');
  if (ici) el(s, 'path', {d: trait(0, ici + 1), class: 'cc-route cc-fait'}); el(s, 'path', {d: trait(ici, la.length), class: 'cc-route'});
  trajet.etapes.slice(trajet.i).forEach((x, i, L) => el(s, 'circle', {cx: X(x.lo), cy: Y(x.la), r: i < L.length - 1 ? 7 : 9, class: i < L.length - 1 ? 'cc-arret' : 'cc-fin'}));
  if (moi) el(s, 'circle', {cx: X(moi[3]), cy: Y(moi[2]), r: 9, class: 'cc-moi'});
}
// Prêt à repartir : où l'on va, et les boutons de guidage visent cette étape, plus la borne que l'on quitte.
const versApres = (e, E) => `Direction ${esc(e.nom)} : ${f(e.km)} km, arrivée avec environ ${f(Math.max(0, E.niveau - e.pts))} %.`;
const dernierePart = e => trajet && e === trajet.etapes[trajet.etapes.length - 1];
// Un doigt posé sur l'écran : ne rien redessiner dessous, sinon l'appui se perd (le GPS met à jour chaque seconde).
let doigt = 0;
{ const zone = $('#conduite'), lever = () => { if (doigt) { doigt = 0; conduite(); } };
  zone.addEventListener('pointerdown', () => { doigt = Date.now(); });
  zone.addEventListener('click', () => { doigt = 0; }, true);
  for (const e of ['pointerup', 'pointercancel']) addEventListener(e, () => { if (doigt) setTimeout(lever, 150); }); }
// Même contenu : on ne touche à rien.
// Le GPS utilisé la dernière fois passe devant ; Waze au départ, c'est celui de l'utilisateur.
function gps(la, lo) {
  let g = 'waze'; try { g = localStorage.getItem('gps') || g; } catch { /* sans mémoire */ }
  const L = {waze: [versWaze(la, lo), 'Waze'], maps: [versMaps(la, lo), 'Google Maps']}, dit = k => lien(...L[k]).replace('<a ', `<a data-gps="${k}" `);
  return g === 'maps' ? dit('maps') + dit('waze') : dit('waze') + dit('maps');
}
const poser = (id, html) => { const z = $(id); if (z.pose !== html) { z.innerHTML = html; z.pose = html; } };
// La borne prévue est passée sans s'arrêter : à moins de 3 km d'elle, puis 4 km de plus à vol d'oiseau. Le trajet se refait seul, une fois,
// pour ne pas envoyer en arrière quelqu'un qui conduit.
let passage = {cle: '', min: Infinity, fait: false}, avis = null;
function depassee(pt) {
  const cle = `${trajet.t}|${trajet.i}`, d = distance2(position[2], position[3], pt.la, pt.lo);
  if (passage.cle !== cle) passage = {cle, min: d, fait: false};
  passage.min = Math.min(passage.min, d);
  if (passage.fait || enCalcul || passage.min >= 3 || d < passage.min + 4) return;
  passage.fait = true; const nom = pt.nom;
  setTimeout(() => recalculer().then(() => { if (!message) avis = {t: Date.now(), dit: `${nom} dépassée, étape changée. Votre GPS vise encore l'ancienne.`}; conduite(); }), 0);
}
// Arriver bas n'est tranquille que si l'on sait où se brancher ensuite : la meilleure borne autour de l'arrivée, état des places compris.
function borneLaBas(pt, t) {
  if (!bornesLues) return '';
  const x = bornesLues.stations.map(q => ({q, km: 1.3 * distance2(pt.la, pt.lo, q[0], q[1])})).filter(({q, km}) => km <= 10 && !(q[8] === q[5] && q[5]) && !q[14] && !estTesla(q) && ouverte(q, t) !== false).sort((a, b) => a.km + risque(a) / 3 - b.km - risque(b) / 3)[0];
  return x ? `<ul class="c-bornes" id="c-la-bas"><li>${lien(versMaps(x.q[0], x.q[1]), `<b>Pour recharger là-bas : ${esc(x.q[2].trim())}</b><span>${x.km < 1 ? 'sur place' : `à ${f(x.km)} km`}, ${x.q[4]} kW${x.q[9] === null ? '' : `, ${x.q[6]} libre${x.q[6] > 1 ? 's' : ''} sur ${x.q[5]}`}</span>`)}</li></ul>` : '';
}
function conduite() {
  const D = donnees, E = D && D.etat;
  if (doigt && Date.now() - doigt < 3000) return;
  if (!enVoiture() || !D) return;
  if (!E) { $('#c-centre').innerHTML = '<p class="c-quoi">Aucun relevé de la voiture</p>'; return; }
  const age = Math.max(0, (Date.now() - new Date(E.t)) / 60000), heure = min => new Date(Date.now() + min * 60000).toLocaleTimeString('fr-FR', {hour: '2-digit', minute: '2-digit'}), charge = E.etat === 'charge';
  const ref = D.calcul.recent || D.calcul.mixte, pt = trajet && trajet.etapes[trajet.i], arret = pt && pt.a;
  let km = pt ? kmParRoute(pt.la, pt.lo) : null;
  const parPosition = km !== null, roules = pt && trajet.km0 != null ? E.compteur - trajet.km0 : 0;
  if (pt && !parPosition) km = Math.max(0, pt.km - roules);
  // arrivé : par la position, sinon voiture garée avec les kilomètres de l'étape au compteur (à 1 km près)
  const surLieu = pt && (parPosition ? km < (arret ? .5 : .7) : E.etat === 'garee' && pt.km > 3 && roules > 0 && km < 1 && new Date(E.t) > trajet.t);
  // arrivé à la borne et en charge, puis reparti : étape suivante, sans toucher l'écran
  const surPlace = arret && (parPosition ? km < 1.5 : roules > pt.km * .7);
  if (charge && surPlace && new Date(E.t) > trajet.t && !trajet.pose) { noterEcart(pt, E); garderTrajet({...trajet, pose: true}); }
  if (charge && surPlace && trajet.quitte?.n !== E.niveau) garderTrajet({...trajet, quitte: {n: E.niveau, km: E.compteur}});
  // encore branché au point de départ : l'étape commencera avec le niveau et le compteur du moment où l'on repart
  if (charge && pt && !trajet.i && !surPlace && trajet.n0 !== E.niveau) garderTrajet({...trajet, n0: E.niveau, km0: E.compteur});
  if (arret && trajet.pose && !charge && (parPosition ? km > 2 : E.etat === 'route' && E.niveau >= pt.de + 5)) return suivante();
  if (arret && parPosition && !charge && !trajet.pose && E.etat === 'route') depassee(pt);
  if (pt && pt.visite && parPosition) { if (km < 1 && !trajet.pose) { noterEcart(pt, E); garderTrajet({...trajet, pose: true}); } else if (trajet.pose && km > 2) return suivante(); }
  if (pt && !arret && !pt.visite && parPosition && km < .7 && !trajet.pose && age < 5) { noterEcart(pt, E); garderTrajet({...trajet, pose: true}); }
  { const s = $('#c-barre'); s.querySelector('.cb-val').setAttribute('width', E.niveau); s.querySelector('.cb-res').setAttribute('x', donnees.voyage.reserve); s.setAttribute('class', E.etat === 'charge' ? 'charge' : E.niveau < donnees.voyage.reserve ? 'bas' : ''); }
  $('#c-batterie').innerHTML = `<b>${E.niveau} %</b>${E.affichee == null ? '' : ` <span>${f(E.affichee)} km affichés</span>`}`;
  let c, ton = '', plafond = 60, bout = null, apres = null;               // bout : minutes jusqu'à la destination finale
  if (charge) {
    const but = surPlace && pt.a ? pt.a : pt && pt.vise && trajet.pose ? pt.vise : pt && trajet.ici && !trajet.i ? trajet.ici : 80, reste = but - E.niveau;
    const min = reste <= 0 ? 0 : E.rapide ? minutesBorne(D, E.niveau, but) - age : E.reste ? E.reste * reste / (100 - E.niveau) - age : null;
    if (pt && min !== null) bout = surPlace ? jusquAuBout(Math.max(0, min), true) : !trajet.i ? jusquAuBout(Math.max(0, min) + pt.min, false) : null;
    const pret = min !== null && min <= 0; ton = pret ? 'bon' : ''; if (pret && surPlace) apres = trajet.etapes[trajet.i + 1];
    c = pret ? `<p class="c-quoi">Recharge suffisante${E.niveau >= but ? '' : ' (estimation)'}</p><p class="c-gros">Repartez</p><p class="c-puis">${but} % ${apres ? 'suffisent. ' + versApres(apres, E) : surPlace || pt && trajet.ici && !trajet.i ? 'suffisent pour la prochaine étape' : 'atteints'}</p>` :
      `<p class="c-quoi">Rechargez jusqu'à</p><p class="c-gros">${but} %</p><p class="c-puis">${min === null ? 'En charge' : `Encore ${min < 60 ? `${f(Math.max(1, min))} min` : duree(Math.round(min))}, départ vers ${heure(min)}`}</p>`;
    // la suite : ce qu'il resterait à l'arrivée en débranchant tout de suite, et l'heure d'arrivée en attendant
    const suite = surPlace ? trajet.etapes[trajet.i + 1] : pt && !trajet.i && trajet.ici ? pt : null;
    if (suite && !pret) { const la = E.niveau - suite.pts, pire = E.niveau - suite.pire, nom = suite.a ? 'la prochaine borne' : 'l\'arrivée';
      c += la < 1 ? '<p class="c-puis">Partir maintenant : pas assez de batterie.</p>' : `<p class="${pire < 5 ? 'c-dire' : 'c-puis'}">Partir maintenant : ${f(la)} % à ${nom}, minimum ${pire < 1 ? '0' : f(pire)} %${pire < 5 ? '. Batterie insuffisante' : ''}.</p>`; }
    if (suite && bout === null && min !== null && dernierePart(suite)) c += `<p class="c-puis c-plan">Arrivée vers ${heure(Math.max(0, min) + suite.min)}, en attendant ${but} %.</p>`;
  } else if (pt) {
    // depuis le dernier relevé la voiture a continué : ce qu'elle a pu consommer est retiré
    const avance = E.etat === 'route' && parPosition ? Math.min(60, age * 1.3) : 0, la = E.niveau - resteA(pt, km + avance, 1), pire = E.niveau - resteA(pt, km + avance, 2);
    // la plus petite baisse de vitesse qui redonne 5 % au pire ; à défaut, la plus grande permise (20 km/h)
    const part = Math.min(1, km / pt.km), utiles = (pt.gains || []).filter(x => x[1] * part >= 1), mieux = utiles.find(x => pire + x[1] * part >= 5) || utiles[utiles.length - 1];
    ton = pire >= 5 ? 'bon' : la >= 4 ? 'juste' : 'non'; plafond = km;
    bout = arret && surLieu ? jusquAuBout(trajet.pose ? 0 : arretDe(pt), true) : jusquAuBout(resteA(pt, km, 3), false);
    // l'état de la borne prévue, relu en route ; sans place libre, la borne de secours s'affiche
    const q = arret && bornesLues ? bornesLues.stations.find(x => x[0] === pt.la && x[1] === pt.lo && x[4] === pt.kw) : null, su = q && q[9] !== null, sx = pt.secours;
    const places = !q ? '' : q[8] === q[5] ? '<p class="c-dire">Signalée hors service.</p>' : ouverte(q, Date.now() + resteA(pt, km, 3) * 60000) === false ? '<p class="c-dire">Fermée à votre arrivée, d\'après ses horaires.</p>' : !su ? '' : q[6] ? `<p class="c-puis">${q[6]} libre${q[6] > 1 ? 's' : ''} sur ${q[5]}${Date.now() - new Date(bornesLues.lu) > 20 * 60000 ? `, ${depuis(bornesLues.lu)}` : ''}</p>` : '<p class="c-dire">Aucune place signalée libre.</p>';
    const repli = sx && sx.arriere != null && (q && (q[8] === q[5] || su && !q[6] || ouverte(q, Date.now() + resteA(pt, km, 3) * 60000) === false) || km < 1.5) ? `<ul class="c-bornes"><li>${lien(versMaps(sx.la, sx.lo), `<b>${km < 1.5 ? 'Si elle est hors service' : 'Sinon'} : ${esc(sx.nom)}</b><span>${sx.kw} kW, ${sx.km < 1 ? 'juste à côté' : sx.arriere ? `demi-tour, ${f(sx.km)} km environ` : `${f(sx.km)} km plus loin, sur votre route`}</span>`)}</li></ul>` : '';
    c = `<p class="c-quoi">${arret ? 'Prochaine borne' : pt.visite ? 'Prochaine étape' : 'Destination'}</p><p class="c-nom">${esc(pt.nom)}${arret ? `, ${pt.kw} kW` : ''}</p><p class="c-gros">${f(km)} km</p>
      <p class="c-puis">Arrivée vers ${heure(resteA(pt, km, 3))}, avec environ ${f(Math.max(0, la))} %</p>${ton === 'juste' && !arret && !pt.visite && km < 15 ? '' : auPlan(pt, km + avance, E)}${ton === 'juste' ? `<p class="c-dire">Marge faible : ${mieux ? `à ${mieux[0]} km/h sur autoroute, arrivée à ${f(la + mieux[1] * part)} % environ` : 'roulez souplement, coupez le chauffage'}.</p>` : ton === 'non' ? '<p class="c-dire">Batterie insuffisante : rechargez avant.</p>' : ''}${devant(km)}${places}${repli}${!arret && !pt.visite && ton !== 'non' && la < D.voyage.reserve && km < 15 ? borneLaBas(pt, Date.now() + resteA(pt, km, 3) * 60000) : ''}`;
    // sur place : plus de distance ni d'heure d'arrivée, mais ce qu'il reste à faire
    if (surLieu) { const fini = arret && trajet.pose; if (fini) apres = trajet.etapes[trajet.i + 1]; ton = fini || !arret ? 'bon' : '';
      c = arret ? fini ? `<p class="c-quoi">Recharge terminée</p><p class="c-gros">Repartez</p><p class="c-puis">${E.niveau} %${E.niveau < pt.a - 2 ? `, pour ${pt.a} % prévus : recalculez avant de partir` : ''}</p>${apres ? `<p class="c-puis">${versApres(apres, E)}</p>` : ''}` : `<p class="c-quoi">${parPosition ? 'Vous y êtes' : 'Vous devriez y être'} : ${esc(pt.nom)}</p><p class="c-nom">Branchez-vous jusqu'à</p><p class="c-gros">${pt.a} %</p>${places}${q && q[16] === 0 ? '<p class="c-puis c-plan">Carte bancaire non annoncée : application ou badge.</p>' : ''}${repli}` :
        pt.visite ? etapeSurPlace(pt, trajet.etapes[trajet.i + 1], E) : `<p class="c-quoi">${parPosition ? 'Vous êtes' : 'Vous devriez être'} à destination</p><p class="c-nom">${esc(pt.nom)}</p><p class="c-gros">${E.niveau} %</p>${E.niveau < D.voyage.reserve ? borneLaBas(pt, Date.now()) : ''}`; }
  } else {
    const reel = 100 * E.niveau / ref[0], sur = 100 * Math.max(0, E.niveau - D.voyage.reserve) / ref[2]; ton = E.niveau < D.voyage.reserve ? 'non' : '';
    c = `<p class="c-quoi">Autonomie estimée</p><p class="c-gros">${f(reel)} km</p><p class="c-puis">${sur >= 1 ? `minimum estimé : ${f(sur)} km` : 'Rechargez dès que possible'}</p>`;
  }
  const proche = listeProche || ton === 'non';
  let L = [];
  // en trajet, une borne qui éloigne de la destination passe après, et c'est écrit
  const but = trajet && trajet.etapes[trajet.etapes.length - 1], recul = (q, d) => but && d > 3 ? Math.max(0, distance2(q[0], q[1], but.la, but.lo) - distance2(position[2], position[3], but.la, but.lo)) : 0;
  if (proche && position && bornesLues) L = bornesLues.stations.map(q => { const d = distance2(position[2], position[3], q[0], q[1]) * 1.3; return {q, d, recul: recul(q, d)}; }).filter(x => x.d <= (listeProche ? 60 : plafond * .9) && x.q[8] !== x.q[5] && ouverte(x.q, Date.now() + x.d * 60000) !== false)
    .sort((x, y) => x.d + 2 * x.recul + risque(x) - y.d - 2 * y.recul - risque(y)).slice(0, 3);
  // « rechargez avant » n'a de sens que s'il y a où : sinon un seul message, celui qui aide
  const seule = ton === 'non' && !listeProche && position && bornesLues && !L.length && pt && pt.a && c.includes('Batterie insuffisante : rechargez avant.');
  if (seule) c = c.replace('Batterie insuffisante : rechargez avant.', 'Batterie insuffisante, aucune borne rapide plus proche : ralentissez, coupez le chauffage.');
  const but2 = trajet && trajet.etapes[trajet.etapes.length - 1], dernier = pt && pt === but2, nomBut = but2 && (but2.nom === 'Votre position de départ' ? '' : but2.nom);
  if (bout !== null) c += `<p class="c-puis c-plan">À destination vers ${heure(bout)}, ${apres && !trajet.etapes.slice(trajet.i + 1).some(e => e.a || e.visite) ? 'en partant maintenant' : trajet.etapes.slice(trajet.i).some(e => e.a) ? 'recharge comprise' : 'pause comprise'}.</p>`;
  const fin = bout ?? (dernier && !charge && !surLieu ? resteA(pt, km, 3) : null);
  $('#c-centre').className = `c-centre ${ton}`;
  $('#c-centre').innerHTML = (proche && L.length && listeProche ? '' : c) + (proche ? L.length ? `<p class="c-quoi">Bornes proches</p><ul class="c-bornes">${L.map(({q, d, recul}) => `<li>${lien(versMaps(q[0], q[1]), `<b>${esc(q[2].trim())}</b><span>${f(Math.max(1, d))} km environ${recul > 2 ? ', en sens inverse' : ''}${estTesla(q) ? ', parfois réservée aux Tesla' : ''}, ${q[4]} kW, ${q[9] === null ? 'état inconnu' : `${q[6]} libre${q[6] > 1 ? 's' : ''}`}</span>`)}</li>`).join('')}</ul>` : seule ? '' :
    `<p class="c-puis">${position ? bornesLues ? listeProche ? 'Aucune borne rapide à moins de 60 km.' : 'Aucune borne rapide plus proche : ralentissez, coupez le chauffage.' : 'Chargement des bornes…' : 'Position inconnue : autorisez-la pour voir les bornes proches.'}</p>` : '');
  poser('#c-boutons', (pt && !listeProche && !(surLieu && parPosition && !apres && !pt.visite) ? gps((apres || pt).la, (apres || pt).lo) : !pt && !listeProche && E.etat !== 'route' ? '<a href="#aller" class="c-large">Choisir une destination</a>' : '') +
    `<button type="button" id="c-proche" aria-pressed="${listeProche}">${listeProche ? 'Retour' : 'Bornes proches'}</button>` + (pt && !listeProche ? `<button type="button" id="c-recalc"${enCalcul ? ' disabled' : ''}>${enCalcul ? 'Calcul…' : "Recalculer d'ici"}</button><button type="button" id="c-suite">${trajet.i < trajet.etapes.length - 1 ? 'Étape suivante' : 'Terminer'}</button>${fin !== null ? '<button type="button" id="c-prevenir" aria-label="Envoyer mon heure d\'arrivée">Prévenir</button>' : ''}` : ''));
  $('#c-quitter').hash = $('#route-plan .frise') ? 's-route' : 'resume';             // retour au trajet affiché, s'il y en a un
  $('#c-boutons').querySelectorAll('[data-gps]').forEach(a => { a.onclick = () => { try { localStorage.setItem('gps', a.dataset.gps); } catch { /* sans mémoire */ } }; });
  if ($('#c-prevenir')) $('#c-prevenir').onclick = () => prevenir(`J'arrive${nomBut ? ` à ${nomBut}` : ''} vers ${heure(fin)}${dernier ? '' : ', arrêts compris'}. C'est une estimation, sans les bouchons.`);
  $('#c-proche').onclick = () => { listeProche = !listeProche; if (listeProche) preparer(); conduite(); };
  if ($('#c-recalc')) $('#c-recalc').onclick = recalculer;
  if ($('#c-suite')) $('#c-suite').onclick = () => { if (trajet.i < trajet.etapes.length - 1) suivante(); else { garderTrajet(null); conduite(); } };
  // en route ou en charge, un relevé par minute : au-delà de 10 min, le niveau affiché n'est plus sûr
  const fige = panne === 'session' ? '<p class="c-dire">Session expirée : <a href="./">reconnectez-vous</a>, à l\'arrêt.</p>' : E.etat !== 'garee' && age > 10 ? `<p class="c-dire">${panne ? 'Pas de réseau. ' : ''}Batterie plus à jour : dernier relevé ${depuis(E.t)}.</p>` : '';
  if (fige) $('#c-centre').insertAdjacentHTML('beforeend', fige);
  if (avis && Date.now() - avis.t < 3 * 60000 && trajet) $('#c-centre').insertAdjacentHTML('afterbegin', `<p class="c-dire">${esc(avis.dit)}</p>`);
  $('#c-pied').textContent = `${message ? message + ' ' : ''}Batterie relevée ${depuis(E.t)}. ${pt && !charge ? parPosition ? 'Distance selon votre position.' : 'Distance selon le compteur, à la dernière lecture.' : ''} À régler à l'arrêt.`;
  insecables($('#conduite')); fondCarte();
}
const preparer = () => Promise.all([listes(), chargerReseau()]).then(conduite).catch(() => {});
const eveiller = () => { if (enVoiture() && !document.hidden) navigator.wakeLock?.request('screen').then(v => { veille = v; }).catch(() => {}); };
function basculer() {
  const oui = enVoiture();
  accueil(); $('#conduite').hidden = !oui; document.body.classList.toggle('en-voiture', oui);
  if (oui) {
    scrollTo(0, 0); conduite(); eveiller(); if (trajet) preparer();
    battement ??= setInterval(conduite, 15000);
    if (navigator.geolocation) suivi ??= navigator.geolocation.watchPosition(p => { position = [ICI, '', p.coords.latitude, p.coords.longitude]; positionA = Date.now(); conduite(); }, () => {}, {enableHighAccuracy: true, maximumAge: 10000});
  } else {
    clearInterval(battement); battement = null; listeProche = false;
    if (suivi !== null) navigator.geolocation.clearWatch(suivi); suivi = null;
    veille?.release().catch(() => {}); veille = null;
  }
}
addEventListener('hashchange', basculer);
document.addEventListener('visibilitychange', eveiller);
$('#etat-bornes').onclick = () => { $('#i-ville').value = ICI; location.hash = '#s-bornes'; chercherBornes(); };

// --- « j'attends qu'elle affiche combien ? » ---
// Le tableau de bord ne montre que des kilomètres : la réponse se donne dans cette unité.
let but = 20; try { but = +localStorage.getItem('but') || 20; } catch { /* navigation privée */ }
function attendre(D) {
  const E = D.etat, C = D.calcul.recent || D.calcul.mixte, a = $('#attendre');
  a.hidden = !E || !C || E.etat === 'route';
  $('#vers-attendre').hidden = a.hidden || (E.etat !== 'charge' && E.niveau >= 40);        // sur l'accueil, seulement quand la question se pose
  if (a.hidden) return;
  $('#attendre-titre').textContent = E.etat === 'charge' ? 'Quand repartir ?' : 'Rejoindre une borne';
  const calculer = () => {
    but = +$('#i-but').value;
    $('#o-but').textContent = `${but} km`; $('#i-but').ariaValueText = `${but} km`;
    // le pire trajet des 60 derniers jours, d'une longueur comparable ; jamais mieux que la marge du calculateur
    const depuis60 = new Date(new Date(E.t) - 60 * 864e5).toISOString().slice(0, 10);
    const vus = (D.journal || []).filter(x => x[0] >= depuis60 && x[1] >= Math.max(10, but / 2) && x[5] !== null).map(x => x[5]), pire = Math.max(C[2], ...vus);
    // la côte et le départ à froid s'ajoutent : ils peuvent prendre 5 % en 3 km
    const cote = +$('#i-cote').value * MASSE * 9.81 / 3.6e6 / RENDEMENT / ((D.capacites_kwh[0] + D.capacites_kwh[1]) / 200), plus = cote + (D.depart ? D.depart.haut : 1.3);
    const mini = Math.ceil(pire * but / 100 + plus + 2), sur = Math.ceil(pire * but / 100 + plus + 5), ratio = E.par_point || null;
    const bord = n => ratio ? `${2 * Math.ceil(n * ratio / 2)} km` : `${n} %`, reste = n => Math.max(0, Math.round(n - C[0] * but / 100 - cote - (D.depart ? D.depart.points : .8)));
    const min = n => E.etat !== 'charge' ? null : E.rapide ? minutesBorne(D, E.niveau, n) : E.reste ? E.reste * (n - E.niveau) / (100 - E.niveau) : null;
    const vers = n => { const m = min(n); return m === null ? '' : ` Vers ${new Date(Math.max(Date.now(), +new Date(E.t) + m * 60000)).toLocaleTimeString('fr-FR', {hour: '2-digit', minute: '2-digit'})} au rythme actuel.`; };
    $('#attendre-dit').innerHTML = sur > 100 ? `<p class="attendre-v">Distance trop grande sans recharge</p>` :
      E.niveau >= sur ? `<p class="attendre-v bon">${E.etat === 'charge' ? 'Vous pouvez partir' : `Oui, pour ${but} km`}</p><p>Environ ${reste(E.niveau)} % à l'arrivée.</p>` :
      `<p class="attendre-v">${E.etat === 'charge' ? 'Attendez' : 'Rechargez'} jusqu'à ${bord(sur)}</p><p>${ratio ? `Autonomie à atteindre au tableau de bord, soit ${sur} % de batterie.` : 'Niveau de batterie à atteindre.'}${vers(sur)} Environ ${reste(sur)} % à l'arrivée.</p>
       <p class="sous">Minimum : ${bord(mini)}${ratio ? ` (${mini} %)` : ''}. En dessous, risque de panne.</p>`;
    expliquer('#attendre-note', 'Prévoyez une marge si aucune autre borne n\'est proche.', `Calcul sur ${vus.length && pire > C[2] ? 'votre consommation maximale des 60 derniers jours' : 'la consommation maximale estimée'} (${f(pire)} % aux 100 km), relief et départ à froid inclus. Météo non incluse.`);
    $('#vers-attendre').innerHTML = `<b>${$('#attendre-titre').textContent}</b><span class="sous">${$('#attendre-dit .attendre-v').textContent}${/km$/.test($('#attendre-dit .attendre-v').textContent) && !/^Oui/.test($('#attendre-dit .attendre-v').textContent) || E.etat === 'charge' ? `, pour faire ${but} km` : ''}</span>`;
    insecables(a); insecables($('#vers-attendre'));
  };
  $('#i-but').value = but;
  $('#f-attendre').oninput = () => { calculer(); try { localStorage.setItem('but', but); } catch { /* sans mémoire */ } };
  $('#f-attendre').onsubmit = e => e.preventDefault();
  calculer();
}

// --- calculateur ---
// Où recharger, combien, combien de temps. Tout est prévu à la consommation du PIRE de la marge ;
// seul le niveau en arrivant à la borne, donc la durée, est pris à la consommation moyenne.
function plan(D, niveau, distance, c, pire) {
  const R = D.voyage.reserve, borne = 100 * (niveau - R) / pire;
  // d'habitude ça passe : un point de contrôle vaut mieux qu'un arrêt inutile
  if (niveau - c * distance / 100 >= R) return {mi: Math.round(distance / 2), seuil: Math.ceil(R + pire * (distance - Math.round(distance / 2)) / 100)};
  const avant = borne < 10, km = avant ? 0 : Math.floor(borne);          // à moins de 10 km : autant charger d'abord
  const de = Math.round(niveau - c * km / 100), besoin = R + pire * (distance - km) / 100, a = Math.max(Math.min(100, de + 10), Math.ceil(besoin / 5) * 5);
  if (a > 100) {                                                          // plusieurs arrêts, chacun jusqu'à 80 %
    const portee = n => 100 * (n - R) / pire, reste = distance - (avant ? portee(100) : borne + portee(80));
    return {avant, km, arrets: (avant ? 0 : 1) + Math.ceil(reste / portee(80) - 1e-9)};
  }
  return {avant, km, de, a, min: Math.round(minutesBorne(D, de, a))};
}
const direPlan = (D, p, retour) => {
  const R = D.voyage.reserve;
  if (p.mi) return `<b>Recharge probablement inutile.</b> Vérifiez ${retour ? 'avant de repartir' : `à mi-parcours, vers ${f(p.mi)} km`} : ${p.seuil} % requis, sinon rechargez.`;
  if (!p.a) return p.avant ? `<b>Départ à 100 %, puis ${p.arrets} arrêt${p.arrets > 1 ? 's' : ''}</b>, recharge jusqu'à 80 %.` :
    `<b>${p.arrets} arrêts</b>, recharge jusqu'à 80 %, le premier avant ${f(p.km)} km.`;
  return `<b>${p.avant ? `Rechargez avant de partir, jusqu'à ${p.a} %` : `Un arrêt avant ${f(p.km)} km, jusqu'à ${p.a} %`}.</b> ` +
    `Environ ${p.min} min sur borne rapide${D.voyage.bornes ? ` (${fourchette(D, p.de, p.a)} selon la borne)` : ''}${p.avant ? '' : `, plus ${D.voyage.fixe} min d'arrêt`}. Minimum estimé à l'arrivée : ${R} %.`;
};
// Au-delà de 100 km : combien de temps, à la moyenne vraiment tenue sur vos trajets de cette longueur.
function tempsRoute(D, total, c, vitesse, P) {
  const E = D.vrais && D.vrais.etapes, R = D.voyage.reserve;
  // les arrêts du plan affiché dessous, avec une recharge à la consommation moyenne
  const n = !P || P.mi ? 0 : P.a ? 1 : P.arrets, pts = Math.max(10, c * total / 100 - (choix.niveau - R));
  const charge = !n ? 0 : P.a ? P.min + (P.avant ? 0 : D.voyage.fixe) : n * (minutesBorne(D, R, Math.min(100, R + pts / n)) + D.voyage.fixe);
  const v = vitesse || (choix.distance >= 100 && E ? E.v : 0), h = (v, plus = 0) => duree(5 * Math.round((60 * total / v + plus) / 5));
  return {n, charge, route: v && h(v), tout: v && h(v, charge), marge: v && !vitesse ? [h(E.haut), h(E.bas)] : null};
}
// L'écart médian des vrais longs voyages, pour dire une durée à prévoir. Sous 250 km, rien n'a été comparé.
function ecartVrai(L) { const x = L.map(v => 100 * (v.minutes / v.prevu - 1)).sort((a, b) => a - b); return {x, med: (x[(x.length - 1) >> 1] + x[x.length >> 1]) / 2}; }
function enVrai(D, km, min) {
  const L = D.vrais?.voyages || []; if (km < 250 || L.length < 5) return '';
  const {med} = ecartVrai(L); if (med < 5) return '';
  return ` <b>Durée réelle probable : ${dureeM(5 * Math.round(min * (1 + med / 100) / 5))}</b> (+${f(med)} % sur vos ${L.length} longs voyages).`;
}
function vraisVoyages(V) {
  const L = V ? V.voyages : [];
  $('#s-vrais').hidden = L.length < 5;
  if (L.length < 5) return;
  const {x, med} = ecartVrai(L), signe = n => `${n < 0 ? '−' : '+'}${f(Math.abs(n))}`;
  $('#vrais-desc').textContent = `${L.length} voyages de 250 km et plus.`;
  const T = [...L].reverse().slice(0, 12), s = $('#g-vrais'), et = etroit(), g = et ? [78, 296] : [120, 630], pas = 44, max = Math.max(...T.flatMap(v => [v.minutes, v.prevu])), X = m => g[0] + m / max * (g[1] - g[0]);
  s.replaceChildren(); s.setAttribute('viewBox', `0 0 ${et ? 360 : 720} ${T.length * pas}`);
  T.forEach((v, i) => { const y = i * pas + 6, d = new Date(v.jour + 'T12:00'), r = X(v.minutes - v.min_arrets), b = X(v.minutes);
    el(s, 'text', {x: g[0] - 8, y: y + 11, 'text-anchor': 'end'}, `${dateFr(d, {day: 'numeric', month: 'short'})} ${et ? String(d.getFullYear()).slice(2) : d.getFullYear()}`);
    el(s, 'text', {x: g[0] - 8, y: y + 25, 'text-anchor': 'end', class: 'petit'}, `${f(v.km)} km`);
    el(s, 'rect', {x: g[0], y, width: Math.max(0, r - g[0] - 1), height: 20, fill: 'var(--serie)'});
    el(s, 'path', {fill: 'var(--reel)', d: `M${r + 1},${y}H${Math.max(r + 1, b - 4)}q4,0 4,4v12q0,4 -4,4H${r + 1}Z`});
    el(s, 'line', {x1: X(v.prevu), x2: X(v.prevu), y1: y - 4, y2: y + 24, stroke: 'var(--texte)', 'stroke-width': 2, class: 'cerne-t'});
    el(s, 'text', {x: Math.max(b, X(v.prevu)) + 7, y: y + 14, class: 'fort'}, duree(v.minutes));
    bulle(el(s, 'rect', {x: 0, y: y - 6, width: 720, height: pas, fill: 'transparent'}), `${jourLong(v.jour)} : ${f(v.km)} km en ${duree(v.minutes)}, dont ${dureeM(v.min_arrets)} d'arrêt (${pluriel(v.arrets, 'arrêt')}). Calculé : ${duree(v.prevu)}.`); });
  $('#t-vrais').innerHTML = table(['Voyage', 'Durée', 'Calculée', 'Arrêts'], T.map(v => [sous(jourCourt(v.jour) + ' ' + v.jour.slice(0, 4), `${f(v.km)} km à ${f(v.v)} km/h`), duree(v.minutes), duree(v.prevu), sous(dureeM(v.min_arrets), pluriel(v.arrets, 'arrêt'))]));
  // la route est reprise telle quelle dans le calcul : tout l'écart vient donc des arrêts, à qui l'on rend sa vraie moyenne
  const parArret = L.reduce((t, v) => t + v.min_arrets, 0) / L.reduce((t, v) => t + v.arrets, 0), plus = L.map(v => v.minutes - v.prevu).sort((a, b) => a - b), mil = (plus[(plus.length - 1) >> 1] + plus[plus.length >> 1]) / 2;
  $('#vrais-cases').innerHTML = cases([['Durée', `${signe(med)} %`, `de ${signe(x[0])} à ${signe(x[x.length - 1])} %`], ['Soit', `${mil < 0 ? '−' : '+'}${dureeM(Math.abs(mil))}`, 'par voyage, médiane'], ['Un arrêt, recharge ou non', dureeM(parArret), 'en moyenne, repas inclus']]);
  expliquer('#vrais-note', '', `Le calcul inclut la recharge et ${donnees ? donnees.voyage.fixe : 7} min par arrêt. Repas, attente et visites non inclus.`);
}
// Aller-retour trop juste : et si une prise attend là-bas ? Le niveau à atteindre pour rentrer au pire de la marge.
function surPlace(D, c, bas, haut) {
  const R = D.voyage.reserve, la = x => choix.niveau - x * choix.distance / 100, vise = Math.ceil((R + haut * choix.distance / 100) / 5) * 5;
  if (la(haut) < 0) return '';                                          // l'aller lui-même n'est pas sûr
  return `<p class="plan"><b>Si vous pouvez recharger sur place</b>, vous y arrivez avec environ ${f(la(c))} % (${marge([la(haut), la(bas)])}). ${vise > 100 ?
    'Même un plein ne garantit pas le retour sans arrêt.' : `Repartez avec ${vise} % ou plus.`}</p>`;
}
const choix = {niveau: null, distance: 100, retour: false, allure: null, saison: null};
function calculateur(D) {
  const C = D.calcul, E = D.etat, recent = C.recent, form = $('#calcul');
  $('#i-allure').innerHTML = (recent ? '<option value="recent">Comme ' + derniersJours(D) + '</option>' : '<option value="mixte">Votre moyenne, toutes saisons</option>') +
    Object.keys(C.chaud).map(v => `<option value="${v}">${v} km/h tenus</option>`).join('');
  const hiver = Object.keys(C.hiver).length > 0;
  if (!choix.touche) choix.niveau = E ? Math.max(5, E.niveau) : 100;
  choix.allure ??= recent ? 'recent' : 'mixte';
  choix.saison ??= enHiver(D) ? 'hiver' : 'chaud';
  $('#i-niveau').value = choix.niveau; $('#i-distance').value = choix.distance; $('#i-retour').checked = choix.retour;
  $('#i-allure').value = choix.allure; $('#i-saison').value = choix.saison;
  $('#i-saison').querySelector('[value=hiver]').disabled = !hiver;
  const calculer = e => {
    if (e && e.target && e.target.id === 'i-niveau') choix.touche = true;
    choix.niveau = +$('#i-niveau').value; choix.distance = +$('#i-distance').value; choix.retour = $('#i-retour').checked;
    const total = choix.distance * (choix.retour ? 2 : 1);
    choix.allure = $('#i-allure').value; choix.saison = $('#i-saison').value;
    $('#o-niveau').textContent = `${choix.niveau} %`; $('#o-distance').textContent = choix.retour ? `${choix.distance} km × 2 = ${total} km` : `${choix.distance} km`;
    $('#i-niveau').ariaValueText = `${choix.niveau} %`; $('#i-distance').ariaValueText = `${choix.distance} km`;
    const vitesse = choix.allure in C.chaud;
    $('#l-saison').hidden = !vitesse;
    const [c, bas, haut] = vitesse ? C[choix.saison][choix.allure] : choix.allure === 'recent' ? C.recent : C.mixte;
    const reste = x => choix.niveau - x * total / 100, [m, pire, mieux] = [reste(c), reste(haut), reste(bas)], R = D.voyage.reserve;
    const cas = pire >= R ? 'oui' : mieux < 0 ? 'non' : 'limite';
    const P = cas === 'oui' ? null : plan(D, choix.niveau, total, c, haut);
    const titre = m >= 0 ? `Environ ${f(m)} % ${choix.retour ? 'au retour' : "à l'arrivée"}${P && !P.mi ? ', sans recharger' : ''}` : 'Recharge nécessaire en route';
    const portee = Math.max(0, 100 * (choix.niveau - R) / c);
    $('#verdict').className = 'verdict ' + cas;
    const T = tempsRoute(D, total, c, vitesse && +choix.allure, P), fr = enFrance(D), E2 = D.vrais && D.vrais.etapes;
    // toute l'énergie du trajet, comme si elle était rachetée à la borne
    const eur = fr && D.capacites_kwh.map(k => c * total / 100 * k / 100 / (1 - D.charge.perte) * fr.prix);
    const cases = [
      ...(T.route ? [['Durée', T.tout, T.n ? `dont ${T.route} de route` : T.marge && T.marge[0] !== T.marge[1] ? `de ${T.marge[0]} à ${T.marge[1]}` : 'de route']] : []),
      ['Recharge', T.n ? P.avant && P.a ? 'avant' : `${T.n} arrêt${T.n > 1 ? 's' : ''}` : 'aucune', T.n ? `${T.charge < 60 ? `${f(T.charge)} min` : duree(Math.round(T.charge))} environ` : cas === 'oui' ? '' : 'marge faible'],
      ...(eur ? [['Énergie', `${marge(eur, eur[1] < 10 ? 1 : 0)} €`, paye(D) ? 'à votre prix moyen payé' : auPrix(D)]] : [])];
    $('#verdict').innerHTML = `<div class="v">${titre}</div><p class="sous">${
      {oui: `Minimum estimé : ${f(pire)} %.`,
       non: `Il manque au moins ${f(-mieux)} % de batterie.`,
       limite: `Entre ${f(Math.max(0, pire))} et ${f(Math.max(0, mieux))} %${pire < 0 ? ' : risque de ne pas arriver' : ''}.`}[cas]}</p>
      <ul class="depart">${cases.map(([a, b, d]) => `<li><span class="sous">${a}</span><b>${b}</b><span class="sous">${d}</span></li>`).join('')}</ul>` +
      (P ? `<p class="plan">${direPlan(D, P, choix.retour)}</p>` : '') +
      (choix.retour && cas !== 'oui' && m < R ? surPlace(D, c, bas, haut) : '');
    expliquer('#verdict-note', `${choix.niveau} % : environ ${f(portee)} km en gardant ${R} % de réserve.`, `${D.provisoire?.moyenne ? 'Consommation par défaut' : D.retro && !vitesse ? `Marge calculée sur ${pluriel(D.retro.n, 'trajet')}` : 'Marge estimée d\'après vos trajets'}. Relief et vent non inclus${T.route ? ', ni repas ni attente à la borne' : ''}.`);
    insecables($('#s-calcul'));
  };
  form.oninput = calculer; form.onsubmit = e => e.preventDefault();
  calculer();
}

// --- temps à la borne ---
// Même calcul que voyage.CourbeCharge.minutes : hors de la plage relevée, la valeur connue la plus proche.
function minutesBorne(D, de, a, lenteur = D.voyage.lenteur[1]) {
  const c = D.charge.courbe, pm = n => c[Math.max(0, Math.min(c.length - 1, n - c[0].soc))].pm;
  let m = 0;
  for (let n = de; n < a; n++) m += 1 / pm(n);
  return m * lenteur;
}
// Temps de chaque tranche de 10 %, et niveau où repartir pour avancer le plus vite sur un long trajet :
// points gagnés / (minutes de charge + minutes perdues à s'arrêter), en arrivant à la réserve.
// Le contraire : le niveau atteint après `min` minutes.
// Le temps annoncé partout ailleurs, contre les recharges suivies minute par minute. La lenteur habituelle vient des factures quand il y en a.
// Les arrêts d'une heure au plus : au-delà, la voiture attendait surtout son conducteur. `prevu` : ce que le calculateur aurait compté, branchement compris.
const milieu = V => { const x = [...V].sort((a, b) => a - b), k = x.length >> 1; return x.length % 2 ? x[k] : (x[k - 1] + x[k]) / 2; };
const arretsCourts = D => (D.sessions?.liste || []).filter(x => x.arret && x.arret <= 60).map(x => ({...x, prevu: minutesBorne(D, x.de, x.a) + D.voyage.fixe}));
// Au-delà de 80 %, la charge ralentit : temps estimé sur la courbe, et celui qu'aurait pris la même batterie entre 20 et 70 %. Dès trois arrêts et 20 points.
function auDela(D, L) {
  const H = L.filter(x => x.a > 80).map(x => ({pts: x.a - Math.max(80, x.de), min: minutesBorne(D, Math.max(80, x.de), x.a)})), pts = H.reduce((t, x) => t + x.pts, 0), min = H.reduce((t, x) => t + x.min, 0); if (H.length < 3 || pts < 20) return [];
  return [['Au-delà de 80 %', `environ ${dureeM(min)}`, `en ${f(H.length)} arrêts, pour ${f(pts)} % de batterie`], ['Entre 20 et 70 %', `environ ${dureeM(pts * minutesBorne(D, 20, 70) / 50)}`, 'pour la même énergie']];
}
function arretsRecharge(D) {
  const L = arretsCourts(D); $('#s-arrets').hidden = L.length < 8; if (L.length < 8) return;
  const tout = L.reduce((t, x) => t + x.arret, 0), med = milieu(L.map(x => x.arret)), ecart = Math.round(milieu(L.map(x => x.arret - x.prevu))), pts = L.reduce((t, x) => t + x.a - x.de, 0);
  $('#arr-desc').textContent = `${f(L.length)} recharges d'une heure au plus.`;
  $('#arr-cases').innerHTML = cases([['Un arrêt de recharge', `${f(med)} min`, `médiane, de ${f(Math.min(...L.map(x => x.arret)))} à ${f(Math.max(...L.map(x => x.arret)))}`], ['Total', dureeM(tout), `depuis le ${jourCourt(L[0].jour)}`],
    ['Pour 10 % de batterie', `${f(10 * tout / pts, 1)} min`, 'branchement inclus'], ['Écart avec la prévision', Math.abs(ecart) < 1 ? 'nul' : `${ecart > 0 ? '+' : '−'}${f(Math.abs(ecart))} min`, 'médiane'], ...auDela(D, L)]);
  const s = $('#g-arrets'), V = [...L].reverse().slice(0, 12), e = etroit(), pas = 24, g = e ? [58, 340] : [74, 690], X = m => g[0] + m / 60 * (g[1] - g[0]), bas = V.length * pas + 8;
  s.replaceChildren(); s.setAttribute('viewBox', `0 0 ${e ? 360 : 720} ${bas + 20}`);
  [0, 15, 30, 45, 60].forEach(n => { el(s, 'line', {x1: X(n), x2: X(n), y1: 0, y2: bas, class: 'grille-l'}); el(s, 'text', {x: X(n), y: bas + 15, 'text-anchor': 'middle'}, n); });
  V.forEach((x, i) => { const y = i * pas + 6;
    el(s, 'text', {x: g[0] - 10, y: y + 12, 'text-anchor': 'end'}, jourCourt(x.jour)); el(s, 'rect', {x: g[0], y, width: X(x.arret) - g[0], height: 16, rx: 3, fill: 'var(--serie)'});
    el(s, 'text', {x: g[0] + 6, y: y + 12, class: 'dedans'}, x.arret); el(s, 'line', {x1: X(Math.min(60, x.prevu)), x2: X(Math.min(60, x.prevu)), y1: y - 3, y2: y + 19, stroke: 'var(--texte)', 'stroke-width': 2});
    bulle(el(s, 'rect', {x: 0, y: y - 4, width: 720, height: pas, fill: 'transparent'}), `${jourLong(x.jour)} : ${f(x.arret)} min d'arrêt pour aller de ${x.de} à ${x.a} %, ${f(x.prevu)} prévues`); });
  expliquer('#arr-note', '', `Arrêts d'une heure au plus, entre deux trajets. Durée prévue : temps de recharge habituel, plus ${f(D.voyage.fixe)} min.`);
  insecables($('#s-arrets'));
}
function chargePrevue(D) {
  const L = D.charge.relevees.filter(r => r.minutes && r.a - r.de >= 20).map(r => ({...r, e: r.minutes - minutesBorne(D, r.de, r.a)})), z = $('#ch-prevu'); z.hidden = L.length < 5; if (z.hidden) return;
  const med = V => { const x = [...V].sort((a, b) => a - b), k = x.length >> 1; return x.length % 2 ? x[k] : (x[k - 1] + x[k]) / 2; }, tard = L.reduce((a, b) => b.e > a.e ? b : a), F = L.filter(r => r.temp !== null && r.temp < 15), froid = F.length >= 4 ? med(F.map(r => r.e)) : null;
  $('#ch-prevu-cases').innerHTML = cases([['Écart habituel', `${f(med(L.map(r => Math.abs(r.e))))} min`, `sur ${f(L.length)} recharges`], ['Retard maximal', `${tard.e < .5 ? 'aucun' : `+${f(tard.e)} min`}`, `${f(tard.minutes)} min, de ${f(tard.de)} à ${f(tard.a)} %`],
    ...(froid === null ? [] : [['Sous 15 °C', Math.abs(froid) < .5 ? 'à l\'heure' : `${froid > 0 ? '+' : '−'}${f(Math.abs(froid))} min`, `écart habituel, sur ${f(F.length)} recharges`]])]);
  $('#ch-prevu-dit').textContent = `Temps branché uniquement, hors temps d'arrêt (${f(D.voyage.fixe)} min).`;
}
function niveauApres(D, de, min, lenteur = D.voyage.lenteur[1]) {
  let a = de;
  while (a < 100 && minutesBorne(D, de, a + 1, lenteur) <= min) a++;
  return a;
}
function tranches(D) {
  const s = $('#g-tranches'), T = [10, 20, 30, 40, 50, 60, 70, 80, 90].map(n => [n, minutesBorne(D, n, n + 10)]), R = D.voyage.reserve;
  const e = etroit(), g = e ? [84, 310] : [100, 640], pas = 22, max = Math.max(...T.map(t => t[1])), X = v => g[0] + v / max * (g[1] - g[0]);
  s.setAttribute('viewBox', `0 0 ${e ? 360 : 720} ${T.length * pas + 4}`);
  T.forEach(([n, m], i) => { const y = i * pas + 3;
    el(s, 'text', {x: g[0] - 8, y: y + 12, 'text-anchor': 'end'}, `${n} à ${n + 10} %`);
    el(s, 'path', {fill: 'var(--serie)', d: `M${g[0]},${y}H${X(m) - 3}q3,0 3,3v10q0,3 -3,3H${g[0]}Z`});
    el(s, 'text', {x: X(m) + 6, y: y + 12, class: 'fort'}, `${f(m)} min`);
    bulle(el(s, 'rect', {x: 0, y: y - 3, width: 720, height: pas, fill: 'transparent'}), `De ${n} à ${n + 10} % : ${f(m, 1)} min`); });
  const rythme = a => (a - R) / (minutesBorne(D, R, a) + D.voyage.fixe), L = []; for (let a = R + 10; a <= 100; a++) L.push([a, rythme(a)]);
  const mieux = Math.max(...L.map(x => x[1])), bons = L.filter(x => x[1] >= .97 * mieux).map(x => x[0]), cinq = x => 5 * Math.round(x / 5), perte = a => f(100 * (1 - rythme(a) / mieux));
  expliquer('#tr-note', `Niveau conseillé sur long trajet : repartir entre ${cinq(bons[0])} et ${cinq(bons[bons.length - 1])} %.`, `Calcul pour une arrivée à ${R} %, avec ${D.voyage.fixe} min par arrêt. Jusqu'à 100 %, chaque minute d'arrêt ajoute ${perte(100)} % de km en moins.`);
}
// La fourchette vraiment vue sur les recharges suivies : la borne compte plus que tout le reste.
const fourchette = (D, de, a) => { const B = D.voyage.bornes; return B && marge([minutesBorne(D, de, a, B[0]), minutesBorne(D, de, a, B[1])]); };
const borne = {de: null, a: 80};
function tempsBorne(D) {
  const E = D.etat, L = D.voyage.lenteur, fr = enFrance(D), form = $('#temps');
  $('#temps-desc').textContent = `${D.provisoire?.charge ? 'Courbe par défaut.' : `${pluriel(D.charge.relevees.length, 'recharge')} rapide${D.charge.relevees.length > 1 ? 's' : ''} mesurée${D.charge.relevees.length > 1 ? 's' : ''}.`} Hors temps d'arrêt (${D.voyage.fixe} min).`;
  borne.de ??= E && E.niveau <= 70 ? Math.max(5, E.niveau) : D.voyage.reserve;
  $('#i-de').value = borne.de; $('#i-a').value = borne.a;
  const calculer = e => {
    borne.de = +$('#i-de').value; borne.a = +$('#i-a').value;
    // les deux curseurs gardent au moins 5 % d'écart : celui qu'on ne touche pas s'efface
    if (borne.a < borne.de + 5) { if (e && e.target.id === 'i-a') borne.de = Math.max(5, borne.a - 5); else borne.a = Math.min(100, borne.de + 5); $('#i-de').value = borne.de; $('#i-a').value = borne.a; }
    $('#o-de').textContent = `${borne.de} %`; $('#o-a').textContent = `${borne.a} %`;
    $('#i-de').ariaValueText = `${borne.de} %`; $('#i-a').ariaValueText = `${borne.a} %`;
    const m = k => Math.round(minutesBorne(D, borne.de, borne.a, k)), pts = borne.a - borne.de;
    const kwh = D.capacites_kwh.map(c => pts * c / 100 / (1 - D.charge.perte)), C = D.calcul.recent || D.calcul.mixte;
    const fin = borne.a > 80 && borne.de < 80 ? minutesBorne(D, 80, borne.a) : 0;
    $('#temps-verdict').innerHTML = `<div class="v">Environ ${m(L[1])} min</div><p class="sous">${D.voyage.bornes ? `De ${fourchette(D, borne.de, borne.a)} min selon la borne.` : `Minimum estimé : ${m(1)} min.`}</p>` +
      `<ul class="depart">${cases([['kWh facturés', marge(kwh), 'pertes incluses'], ...(fr ? [['Coût en €', marge(kwh.map(k => k * fr.prix)), duPrix(D)]] : []), ['Autonomie ajoutée', `${f(100 * pts / C[0])} km`, 'environ']])}</ul>` +
      (fin > 5 ? `<p class="sous">Arrêt à 80 % : ${f(fin)} min de moins.</p>` : '');
    insecables($('#temps-verdict'));
  };
  form.oninput = calculer; form.onsubmit = e => e.preventDefault();
  calculer();
}

// --- où part la batterie ---
function parts(L) {
  const s = $('#g-parts'), e = etroit(), g = e ? [58, 354] : [92, 712], tout = k => L.reduce((a, l) => a + l[k], 0);
  $('#parts-legende').innerHTML = L.map((l, i) => `<span><i class="pave p${i}"></i>${esc(l.nom)}</span>`).join('');
  [['n', 'Trajets'], ['km', 'Km'], ['points', 'Batterie']].forEach(([k, nom], r) => { let x = g[0]; const y = r * 36 + 6, T = tout(k);
    el(s, 'text', {x: g[0] - 10, y: y + 17, 'text-anchor': 'end'}, nom);
    L.forEach((l, i) => { const w = l[k] / T * (g[1] - g[0]), pc = Math.round(100 * l[k] / T);
      el(s, 'rect', {x, y, width: Math.max(w - 2, 1), height: 26, rx: 3, class: 'p' + i});
      if (w > 34) el(s, 'text', {x: x + w / 2, y: y + 17, 'text-anchor': 'middle', class: 'sur' + i}, pc + ' %');
      bulle(el(s, 'rect', {x, y, width: w, height: 26, fill: 'transparent'}), `Trajets de ${l.nom} : ${pc} % ${k === 'n' ? 'des trajets' : k === 'km' ? 'des kilomètres' : 'de la batterie utilisée en roulant'}`); x += w; }); });
  const p = (l, k) => 100 * l[k] / tout(k), c = L[0];
  const g0 = L.reduce((a, l) => l.points > a.points ? l : a);
  $('#parts-note').textContent = L.length ? `${f(p(g0, 'points'))} % de la consommation : trajets de ${g0.nom}.` : '';
}

// --- prévu contre réel ---
function retro(D) {
  const R = D.retro;
  $('#s-retro').hidden = !R;
  if (!R) return;
  const s = $('#g-retro'), g = cadre(), h = [12, 256], max = Math.ceil(Math.max(...R.trajets.flatMap(x => [x[1], x[2]])) / 20) * 20;
  const X = v => g[0] + v / max * (g[1] - g[0]), Y = v => h[1] - v / max * (h[1] - h[0]), pas = Array.from({length: max / 20 + 1}, (_, i) => i * 20);
  axes(s, X, Y, pas, pas, g, 274);
  el(s, 'text', {x: g[1], y: 293, 'text-anchor': 'end'}, '% de batterie prévu');
  el(s, 'text', {x: g[0] + 4, y: h[0] + 14}, '% de batterie consommé');
  const bord = k => k <= 1 ? [X(max), Y(max * k)] : [X(max / k), Y(max)];
  el(s, 'path', {fill: 'var(--bande)', d: `M${X(0)},${Y(0)}L${bord(R.bas)}L${X(max)},${Y(max)}L${bord(R.haut)}Z`});
  el(s, 'line', {x1: X(0), y1: Y(0), x2: X(max), y2: Y(max), stroke: 'var(--doux)', 'stroke-dasharray': '4 3'});
  R.trajets.forEach(([km, reel, prevu]) => { el(s, 'circle', {cx: X(prevu), cy: Y(reel), r: 5, fill: 'var(--serie)', class: 'cerne'});
    bulle(el(s, 'circle', {cx: X(prevu), cy: Y(reel), r: 12, fill: 'transparent'}), `Trajet de ${km} km : ${f(prevu)} % prévus, ${reel} % utilisés`); });
  expliquer('#retro-desc', `Écart habituel : ${f(R.mediane, 1)} % · maximum : ${f(R.pire)} %`, `Vos ${pluriel(R.n, 'trajet')} de 20 km et plus, prévus à partir des 30 jours précédents. Vitesse, température et relief non pris en compte.`);
}

// --- température ---
function repete(P) {
  $('#s-repete').hidden = !P;
  if (!P) return;
  const G = P.groupes, [r, bas, haut] = P.rapport, a = G[0], b = G[G.length - 1], s = $('#g-repete'), e = etroit();
  $('#rep-desc').textContent = `Trajet de ${f(P.km, 1)} km, effectué ${P.n} fois. ` + (bas > 1 ?
    `Consommation × ${f(r, 1)} par temps froid (intervalle : ${marge([bas, haut], 1)}).` : 'Pas d\'écart significatif selon la température.');
  const g = e ? [104, 326] : [130, 640], pas = 40, max = Math.max(...G.map(x => x.points[2])), X = v => g[0] + v / max * (g[1] - g[0]);
  s.setAttribute('viewBox', `0 0 ${e ? 360 : 720} ${G.length * pas + 22}`);
  for (let v = 0; v <= max; v++) { el(s, 'line', {x1: X(v), x2: X(v), y1: 0, y2: G.length * pas, class: 'grille-l'}); el(s, 'text', {x: X(v), y: G.length * pas + 15, 'text-anchor': 'middle'}, `${v} %`); }
  G.forEach((x, i) => { const y = i * pas + 20, [c, lo, hi] = x.points;
    el(s, 'text', {x: g[0] - 10, y: y - 1, 'text-anchor': 'end', class: 'fort'}, x.nom);
    el(s, 'text', {x: g[0] - 10, y: y + 12, 'text-anchor': 'end'}, `${pluriel(x.n, 'trajet')}`);
    el(s, 'rect', {x: X(lo), y: y - 7, width: X(hi) - X(lo), height: 14, rx: 4, fill: 'var(--serie)', 'fill-opacity': .32});
    el(s, 'circle', {cx: X(c), cy: y, r: 4.5, fill: 'var(--serie)'});
    el(s, 'text', {x: X(c), y: y - 11, 'text-anchor': 'middle', class: 'fort'}, `${f(c, 1)} %`);
    bulle(el(s, 'rect', {x: 0, y: y - 20, width: 720, height: pas, fill: 'transparent'}), `${x.nom} : ${f(c, 1)} % de batterie par trajet (entre ${f(lo, 1)} et ${f(hi, 1)}), ${pluriel(x.n, 'trajet')} de ${x.minutes} min`); });
  expliquer('#rep-note', '% de batterie par trajet. Barre : intervalle à 95 %.', 'Trajets de même longueur, à 400 m près. Itinéraire non vérifié.');
}
// À l'arrêt contact mis : mesuré minute par minute. Ce que coûterait un bouchon, que le calculateur de trajet ne compte pas.
function attente(D) {
  const A = D.attente, p = $('#attente-dit'); p.hidden = !A; if (!A) return;
  p.innerHTML = `<b>À l'arrêt, contact mis : environ ${f(A.points)} % par heure</b> (${marge([A.bas, A.haut])} selon l'arrêt)${A.froid === null ? '' : A.froid === A.doux ? `, à ${f(A.froid)} °C` : `, entre ${f(A.froid)} et ${f(A.doux)} °C`}. ` +
    `<span class="sous">Estimation sur ${A.n} arrêt${A.n > 1 ? 's' : ''}, ${A.minutes} min.</span>`;
  insecables(p.parentElement);
}
function temperature(T, depart) {
  $('#s-temperature').hidden = !T || T.length < 3;
  if (!T || T.length < 3) return;
  const s = $('#g-temperature'), g = cadre(), h = [12, 256], series = [['courts', 'var(--serie)', -3], ['moyens', 'var(--reel)', 3]];
  const max = Math.ceil(Math.max(...T.flatMap(x => series.map(([k]) => x[k] ? x[k].haut : 0))) / 25) * 25;
  const t0 = Math.min(0, 5 * Math.floor(Math.min(...T.map(x => x.temp)) / 5)), X = v => g[0] + (v - t0) / (35 - t0) * (g[1] - g[0]), Y = c => h[1] - c / max * (h[1] - h[0]);
  axes(s, X, Y, Array.from({length: (35 - t0) / 5 + 1}, (_, i) => t0 + 5 * i), Array.from({length: max / 25 + 1}, (_, i) => i * 25), g, 274);
  el(s, 'text', {x: g[1], y: 293, 'text-anchor': 'end'}, 'température extérieure (°C)');
  el(s, 'text', {x: g[1], y: h[0] + 14, 'text-anchor': 'end'}, '% de batterie aux 100 km');
  series.forEach(([k, coul, dx]) => { const P = T.filter(x => x[k]);
    chemin(s, P.map(x => [x.temp, x[k].c]), v => X(v) + dx, Y, coul);
    P.forEach(x => { const c = x[k], px = X(x.temp) + dx;
      el(s, 'line', {x1: px, x2: px, y1: Y(c.bas), y2: Y(c.haut), stroke: coul, 'stroke-width': 1.5, 'stroke-opacity': .6});
      el(s, 'circle', {cx: px, cy: Y(c.c), r: 5, fill: coul, class: 'cerne'});
      bulle(el(s, 'circle', {cx: px, cy: Y(c.c), r: 13, fill: 'transparent'}), `De ${x.lo} à ${x.hi} °C, trajets ${k === 'courts' ? 'de moins de 5 km' : 'de 5 à 20 km'} : ${f(c.c)} % aux 100 km (intervalle : ${marge([c.bas, c.haut])}, ${c.n} trajets)`); }); });
  // la longueur où l'effet du froid est établi, les petits trajets d'abord : ce sont eux qui paient le plus le chauffage
  const [cle, nomC] = [['courts', 'Sous 5 km'], ['moyens', 'De 5 à 20 km']].find(([k]) => { const P = T.filter(x => x[k]); return P.length > 1 && P[0][k].bas > Math.min(...P.map(x => x[k].haut)); }) || [];
  const P = T.filter(x => x[cle]), froid = P[0], bas = P.length ? P.reduce((a, b) => a[cle].c < b[cle].c ? a : b) : null, etabli = !!cle && froid !== bas;
  $('#temp-desc').textContent = etabli ? `${nomC}, consommation × ${f(froid[cle].c / bas[cle].c, 1)} entre ${froid.lo} et ${froid.hi} °C (référence : ${bas.lo} à ${bas.hi} °C).` : Math.min(...T.map(x => x.lo)) >= 15 ? 'Aucun trajet par temps froid à comparer.' : 'Pas d\'effet significatif du froid à ce jour.';
  $('#temp-chiffres').hidden = !etabli && !depart;
  $('#temp-chiffres').innerHTML = cases([...(etabli ? [[`De ${f(froid.lo)} à ${f(froid.hi)} °C`, `${f(froid[cle].c)} %`, `aux 100 km (${marge([froid[cle].bas, froid[cle].haut])})`], [`De ${f(bas.lo)} à ${f(bas.hi)} °C`, `${f(bas[cle].c)} %`, `aux 100 km (${marge([bas[cle].bas, bas[cle].haut])})`]] : []),
    ...(depart ? [['Chaque départ', `${f(depart.points, 1)} %`, `à 5 °C, équivalent à ${f(depart.km, 1)} km`]] : [])]);
  expliquer('#temp-note', 'Traits verticaux : intervalle à 95 %.', 'Températures : capteur de la voiture, sinon stations Météo-France. Tranches de moins de 5 trajets et trajets de plus de 20 km exclus.');
  const cel = x => x ? sous(`${f(x.c)} %`, marge([x.bas, x.haut])) : '—';
  $('#t-temperature').innerHTML = table(['Température', 'Moins de 5 km', '5 à 20 km'], T.map(x => [`${x.lo} à ${x.hi} °C`, cel(x.courts), cel(x.moyens)]));
}

const jourCourt = j => dateFr(new Date(j + 'T12:00'), {day: 'numeric', month: 'short'});
const jourLong = j => dateFr(new Date(j + 'T12:00'), {weekday: 'long', day: 'numeric', month: 'long', year: 'numeric'});

// --- habitudes de recharge ---
let sessionsVues = 12;
function sessions(D) {
  const S = D.sessions, H = S && S.habitudes, G = D.garee;
  $('#s-habitudes').hidden = !H;
  if (!H) return;
  expliquer('#hab-desc', `${pluriel(H.n, 'recharge')} depuis le ${D.bilan.debut}.`, 'Suivi minute par minute si disponible. Sinon, déduction d\'après le niveau de batterie entre deux trajets.');
  $('#hab-tuiles').innerHTML = [
    [`${f(H.de)} → ${f(H.a)} %`, 'recharge habituelle'],
    ...(H.km ? [[`${f(H.km)} km`, 'distance habituelle entre recharges']] : []),
    [`${H.sous_15} sur ${H.n}`, `sous 15 % au départ ; ${H.au_dela_90} au-delà de 90 %`],
    ...(G ? [[`${f(7 * G.par_jour, 1)} %`, `de perte par semaine à l'arrêt (${G.n} arrêts de plus de 8 h)`]] : []),
  ].map(([v, l]) => `<div class="carte tuile"><div class="v">${v}</div><div class="l">${l}</div></div>`).join('');
  const s = $('#g-sessions'), L = [...S.liste].reverse().slice(0, sessionsVues), plus = $('#ses-plus');
  s.replaceChildren();
  plus.hidden = S.liste.length <= sessionsVues;
  plus.textContent = `Afficher les ${S.liste.length} recharges`;
  plus.onclick = () => { sessionsVues = Infinity; sessions(D); };
  const pas = 24, e = etroit(), g = e ? [58, 292] : [74, 620], X = n => g[0] + n / 100 * (g[1] - g[0]), bas = L.length * pas + 8;
  s.setAttribute('viewBox', `0 0 ${e ? 360 : 720} ${bas + 20}`);
  [0, 25, 50, 75, 100].forEach(n => { el(s, 'line', {x1: X(n), x2: X(n), y1: 0, y2: bas, class: 'grille-l'}); el(s, 'text', {x: X(n), y: bas + 15, 'text-anchor': 'middle'}, n + ' %'); });
  L.forEach((x, i) => { const y = i * pas + 6;
    el(s, 'text', {x: g[0] - 10, y: y + 12, 'text-anchor': 'end'}, jourCourt(x.jour));
    el(s, 'rect', {x: X(x.de), y, width: X(x.a) - X(x.de), height: 16, rx: 4, fill: 'var(--serie)'});
    el(s, 'text', {x: X(x.de) - 5, y: y + 12, 'text-anchor': 'end', class: 'fort'}, x.de);
    if (x.a > 94 && x.a - x.de > 12) el(s, 'text', {x: X(x.a) - 5, y: y + 12, 'text-anchor': 'end', class: 'dedans'}, x.a);      // sinon l'étiquette touche les km
    else el(s, 'text', {x: X(x.a) + 5, y: y + 12, class: 'fort'}, x.a);
    if (x.km) el(s, 'text', {x: e ? 358 : 712, y: y + 12, 'text-anchor': 'end'}, `${f(x.km)} km`);
    bulle(el(s, 'rect', {x: 0, y: y - 4, width: 720, height: pas, fill: 'transparent'}), `${jourLong(x.jour)} : de ${x.de} à ${x.a} %` +
      (x.minutes ? `. Mesurée de ${x.releve[0]} à ${x.releve[1]} % en ${x.minutes} min` : '. Durée inconnue') + (x.km ? `. ${f(x.km)} km depuis la précédente` : '')); });
}

// Les conseils viennent de la notice officielle : ne rien y ajouter qui n'y soit pas.
function soin(S) {
  $('#s-soin').hidden = !S;
  if (!S) return;
  const s = $('#g-soin'), W = etroit() ? 360 : 720, noms = ['sous 20 %', 'de 20 à 80 %', 'au-dessus de 80 %'], coul = ['var(--reel)', 'var(--serie)', 'var(--reel)'];
  s.setAttribute('viewBox', `0 0 ${W} 62`);
  let x = 0;
  S.temps.forEach((v, i) => { const l = v / 100 * W;
    const e = el(s, 'rect', {x: x + (i ? 1 : 0), y: 20, width: Math.max(1, l - (i ? 1 : 0) - (i < 2 ? 1 : 0)), height: 22, rx: 3, fill: coul[i]});
    bulle(e, `${f(v)} % du temps ${noms[i]}`);
    if (Math.round(v) < 1) { x += l; return; }                         // rien à cet endroit : pas d'étiquette
    el(s, 'text', {x: [0, x + l / 2, W][i], y: 13, 'text-anchor': ['start', 'middle', 'end'][i], class: 'fort'}, `${f(v)} %`);
    el(s, 'text', {x: [0, x + l / 2, W][i], y: 57, 'text-anchor': ['start', 'middle', 'end'][i]}, noms[i]);
    x += l; });
  const A = S.arrets, R = S.recharges, hors = A.bas + A.haut;
  const trop = R.haut / R.n;
  $('#soin-desc').textContent = trop > .5 ? `${f(100 * trop)} % de vos recharges dépassent 80 % (limite conseillée).` : hors > A.n / 4 ? `${hors} arrêts longs sur ${A.n} hors de la plage de 20 à 80 %.`.replace(/^1 arrêts longs/, '1 arrêt long') :
    S.temps[0] > 10 ? `${f(S.temps[0])} % du temps sous 20 % : rechargez plus tôt.` : 'Recommandations respectées.';
  $('#t-soin').innerHTML = cases([['Entre 20 et 80 %', `${f(S.temps[1])} %`, 'du temps'], ['Recharges', `${R.n - R.haut} sur ${R.n}`, 'arrêtées à 80 % ou moins'],
    ['Longs arrêts', `${A.n - hors} sur ${A.n}`, 'entre 20 et 80 %']]);
  expliquer('#soin-note', '', `Source : notice e-208 (janvier 2023)${donnees?.voiture && !donnees.voiture.connue ? ', la vôtre peut différer' : ''} ; seuils d'arrêt de 20 et 80 % choisis ici. Ne mesure pas l'usure.`);
}
function aout(D) {
  const A = D.aout;
  $('#s-aout').hidden = !A;
  if (!A) return;
  reglerPrix(D);                                    // réglages mémorisés vérifiés avant d'être affichés
  $('#aout-desc').textContent = `Du ${A.du} au ${A.au}, ${f(A.km)} km au compteur.`;
  $('#aout-cases').innerHTML = cases([['Payé', `${f(A.eur)} €`, `${marge(A.eur_100)} € aux 100 km`], ['Énergie', `${f(A.kwh)} kWh`, `${marge(A.kwh_100)} aux 100 km, pertes incluses`],
    ['Branchée', duree(Math.round(A.minutes)), `en ${A.n} recharges, soit ${f(A.minutes / A.km * 100)} min pour 100 km`], ['À l\'essence', `${f(A.km * mesLitres / 100 * monEssence)} €`, `pour ces kilomètres, à ${f(mesLitres, 1)} L aux 100 km et ${f(monEssence, 2)} € le litre`]]);
  expliquer('#aout-note', '', 'Calcul d\'après vos factures et le compteur. Recharges hors factures non incluses.');
}

// --- calendrier ---
const SEUILS = [1, 20, 60, 150];
// Le même calcul que partout, au prix que vous payez vraiment : prise à la maison, borne de ville ou d'autoroute.
let monPrix = -1, mesLitres = 6, prixTouche = false; try { [monPrix, mesLitres] = JSON.parse(localStorage.getItem('prix') || '[-1,6]').map(Number); prixTouche = monPrix >= 0 && monPrix <= 1; } catch { /* navigation privée */ }
// moyenne nationale du SP95-E10 fin décembre 2026 ; se règle sur la page
const ESSENCE = 1.89; let monEssence = ESSENCE; try { monEssence = +localStorage.getItem('essence') || ESSENCE; } catch { /* navigation privée */ } if (!(monEssence >= 1.2 && monEssence <= 2.5)) monEssence = ESSENCE;
// sans prix choisi : celui des factures ou des réglages. Appelé par chaque rubrique qui s'en sert, quel que soit l'ordre d'ouverture.
// Ce que la batterie utilisée a coûté chaque mois. Un mois dont plus d'un quart des jours manque reste inconnu ; s'il en manque moins, c'est un minimum.
const moisEnCours = D => { const d = new Date(D.genere_le); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`; };
function coutParMois(D) {
  const C = D.calendrier, J = D.journal || []; if (!C || !J.length) return [];
  const M = new Map(), non = new Set(C.inconnu), debut = J[J.length - 1][0]; for (const x of J) { const m = x[0].slice(0, 7), q = M.get(m) || {m, pts: 0, km: 0, vides: 0, jours: 0}; q.pts += Math.max(0, x[2] - x[3]); q.km += x[1]; M.set(m, q); }
  C.km.forEach((_, i) => { const d = new Date(C.debut + 'T12:00'); d.setDate(d.getDate() + i); const j = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`, q = M.get(j.slice(0, 7)); if (q) { q.jours++; if (non.has(i) || j < debut) q.vides++; } });
  const parPoint = (D.capacites_kwh[0] + D.capacites_kwh[1]) / 200 / (1 - D.charge.perte);
  return [...M.values()].reverse().map(q => ({...q, kwh: q.pts * parPoint, connu: q.vides <= q.jours / 4, mini: q.vides > 0})).slice(-6);
}
// Des cases « titre, chiffre, précision » : la même forme sur toutes les pages. Le HTML reçu doit déjà être échappé.
const cases = L => L.map(([a, b, c]) => `<li><span class="sous">${a}</span><b>${b}</b>${c ? `<span class="sous">${c}</span>` : ''}</li>`).join('');
const barresCout = (L, w, h) => barres(L.map((q, i) => { const n = new Date(q.m + '-15T12:00'); return [dateFr(n, {month: 'short'}), q.connu ? q.kwh * monPrix : null, `${dateFr(n, {month: 'long'})} : ${q.connu ? `${q.mini ? 'au moins ' : 'environ '}${f(q.kwh * monPrix)} €, ${f(q.km)} km` : 'trop de jours inconnus'}`, i === L.length - 1]; }), w, h);
function reglerPrix(D) {
  if (!(monPrix >= 0 && monPrix <= 1)) monPrix = Math.min(1, Math.round(prixMoyen(D) * 100) / 100);
  if (!(mesLitres >= 4 && mesLitres <= 10)) mesLitres = 6;
}
// --- capacité : les kWh d'une facture et les niveaux relevés par la voiture ---
// Même calcul que croisements.capacite() : pertes de 5 à 10 % en charge rapide, un demi-point d'arrondi sur chaque niveau, 30 points au moins.
// Ce qui est tapé reste sur ce téléphone, et resserre les coûts qui y sont affichés.
let mesKwh = {}; try { const x = JSON.parse(localStorage.getItem('kwh') || '{}'); if (x && typeof x === 'object' && !Array.isArray(x)) mesKwh = x; } catch { /* sans mémoire */ }
const cleR = r => `${r.jour} ${r.releve.join('-')}`;
function capaciteMesuree(D) {
  const L = (D.sessions?.liste || []).filter(r => r.releve && r.releve[1] - r.releve[0] >= 30 && Math.abs(r.releve[0] - r.de) <= 1 && Math.abs(r.releve[1] - r.a) <= 1), M = L.filter(r => mesKwh[cleR(r)] > 0).map(r => { const k = mesKwh[cleR(r)], p = r.releve[1] - r.releve[0]; return {r, k, bas: 100 * k * .9 / (p + 1), haut: 100 * k * .95 / (p - 1)}; });
  // une capacité très loin de celle annoncée trahit une faute de frappe ou la mauvaise recharge
  const C0 = D.capacites_supposees || D.capacites_kwh, ok = M.filter(m => m.haut >= .87 * C0[0] && m.bas <= 1.13 * C0[1]), bas = Math.max(...ok.map(m => m.bas)), haut = Math.min(...ok.map(m => m.haut));
  return {L, M, ok, bas, haut, bon: ok.length > 0 && bas <= haut};
}
function resserrer(D) {
  D.capacites0 ??= D.capacites_kwh; const m = capaciteMesuree(D);
  D.capacites_kwh = m.bon ? [m.bas, m.haut].map(x => Math.round(x * 10) / 10) : D.capacites0;
}
function capacite(D) {
  const {L} = capaciteMesuree(D); $('#s-capacite').hidden = !L.length; if (!L.length) return;
  const s = $('#i-cap-r'), i = $('#i-cap-k'), avant = s.value, R = [...L].reverse();
  s.innerHTML = R.map(r => `<option value="${cleR(r)}">${jourCourt(r.jour)}, de ${r.releve[0]} à ${r.releve[1]} %</option>`).join('');
  if (R.some(r => cleR(r) === avant)) s.value = avant;
  $('#cap-desc').textContent = D.capacite?.coherent ? `Mesurée : ${marge([D.capacite.bas, D.capacite.haut], 1)} kWh utiles, d'après vos factures.` : `Estimée : ${un(D.capacites0[0])} à ${un(D.capacites0[1])} kWh. Saisissez une facture pour la mesurer.`;
  const remettre = () => { const k = mesKwh[s.value]; i.value = k ? String(k).replace('.', ',') : ''; };
  const dire = () => { const m = capaciteMesuree(D), ici = m.M.find(x => cleR(x.r) === s.value), n = m.ok.length;
    $('#cap-dit').innerHTML = ici && !m.ok.includes(ici) ? `<div class="v">Valeur à vérifier</div><p class="sous">Capacité obtenue : ${marge([ici.bas, ici.haut])} kWh, hors des valeurs possibles.</p>`
      : !n ? '' : m.bon ? `<div class="v">${f((m.bas + m.haut) / 2, 1)} kWh utiles</div><p class="sous">Entre ${f(m.bas, 1)} et ${f(m.haut, 1)}, d'après ${n} recharge${n > 1 ? 's' : ''}. Coûts ajustés sur cet appareil.</p>`
      : `<div class="v">Factures incohérentes</div><p class="sous">Au moins une valeur ne correspond pas à sa recharge.</p>`; };
  s.onchange = () => { remettre(); dire(); };
  i.oninput = () => { const k = parseFloat(i.value.replace(',', '.')); if (k > 0 && k < 100) mesKwh[s.value] = k; else delete mesKwh[s.value];
    try { localStorage.setItem('kwh', JSON.stringify(mesKwh)); } catch { /* sans mémoire */ } resserrer(D); dire(); prixChoisi(D); insecables($('#s-capacite')); };
  $('#f-cap').onsubmit = e => e.preventDefault();
  if (document.activeElement !== i) remettre(); dire();
  expliquer('#cap-note', 'Enregistré sur cet appareil uniquement.', 'Énergie facturée, moins 5 à 10 % de pertes (ADAC), divisée par la part de batterie ajoutée. Recharges de 30 % et plus, relevées en entier.');
}
// CO₂ : essence, extraction et raffinage compris (Base Empreinte de l'ADEME, 2,70 kg le litre) ; électricité française, de la moyenne 2025 de RTE (19,6 g le kWh)
// à ses pires heures de l'année (58 g). Fabrication des voitures non comptée. À relire chaque année, au bilan électrique de mars.
const CO2_LITRE = 2.7, CO2_KWH = [.02, .06];
function casesCO2(D, kwh) {
  const ess = mesLitres * CO2_LITRE, e = [Math.min(...kwh) * CO2_KWH[0], Math.max(...kwh) * CO2_KWH[1]], A = D.annee, t = A && [ess - e[1], ess - e[0]].map(x => x * A.km / 1e5);
  return [['CO₂, 100 km', `${marge(e, 1)} kg`, `contre ${f(ess)} à l'essence`], ...(t && A.km > 500 ? [[`CO₂ évité en ${A.an}`, t[1] < 1 ? `${marge(t.map(x => 1000 * x))} kg` : `${marge(t, 1)} t`, `sur ${f(A.km)} km, hors fabrication`]] : [])];
}
// Ce que coûtent 100 km chez chaque réseau déjà payé, contre une voiture à essence. La capacité incertaine donne une marge :
// tant qu'elle passe des deux côtés du trait, on dit « à peu près pareil », pas « moins cher ».
function faceEssence(D, moyen) {
  const kwh = D.capacites_kwh.map(k => moyen / 100 * k / (1 - D.charge.perte)), seuil = mesLitres * monEssence, s = $('#g-face');
  expliquer('#face-note', '', `Énergie uniquement, hors entretien et fabrication. Sources : ADEME et RTE (CO₂)${monEssence === ESSENCE ? ', moyenne nationale de l\'E10 en décembre 2026 (essence)' : ''}.`);
  const suppose = !prixTouche && !paye(D) && D.prix?.source !== 'reglage' && !D.prix?.usage;
  const L = [...(D.factures?.reseaux || []).map(x => [x.nom, x.prix]), [prixTouche || paye(D) || !D.prix?.usage && !suppose ? 'Votre tarif' : suppose ? 'Prix estimé' : 'Coût moyen', monPrix, 1]].map(([nom, prix, moi]) => ({nom, prix, moi, e: kwh.map(k => k * prix)})).sort((a, b) => a.prix - b.prix);
  const egal = kwh.map(k => seuil / k).sort((a, b) => a - b), dit = x => x.e[1] < seuil ? 'moins cher que l\'essence' : x.e[0] > seuil ? 'plus cher que l\'essence' : 'équivalent';
  const m = L.filter(x => !x.moi), n = [m.filter(x => x.e[1] < seuil).length, m.filter(x => x.e[0] > seuil).length];
  const egaux = m.length - n[0] - n[1];
  $('#face-desc').textContent = !m.length && suppose ? `Moins cher que l'essence sous ${f(egal[0], 2)} €/kWh.` : !m.length ? `À ${f(monPrix, 2)} € le kWh, recharger revient ${kwh.every(k => k * monPrix < seuil) ? 'moins cher que' : kwh.every(k => k * monPrix > seuil) ? 'plus cher que' : 'au même prix que'} l'essence.` :
    n[0] === m.length ? `${m.length > 1 ? `Vos ${m.length} réseaux sont tous moins chers` : 'Votre réseau est moins cher'} que l'essence.` : n[1] === m.length ? `${m.length > 1 ? `Vos ${m.length} réseaux sont tous plus chers` : 'Votre réseau est plus cher'} que l'essence.` :
    `Sur vos ${m.length} réseaux : ${[[n[0], 'moins cher'], [n[1], 'plus cher']].filter(x => x[0]).map(([k, t]) => `${k} ${t}${k > 1 ? 's' : ''}`).concat(egaux ? [`${egaux} équivalent${egaux > 1 ? 's' : ''}`] : []).join(', ')}.`;
  $('#face-cases').innerHTML = cases([['Essence, 100 km', `${f(seuil, 1)} €`, `${f(mesLitres, 1)} L à ${f(monEssence, 2)} €`], ["Seuil d'équilibre", `${f((egal[0] + egal[1]) / 2, 2)} €`, `le kWh, de ${marge(egal, 2)}`], ...casesCO2(D, kwh)]);
  const et = etroit(), g = et ? [96, 288] : [130, 600], pas = 34, max = Math.max(seuil, ...L.map(x => x.e[1])) * 1.02, X = v => g[0] + v / max * (g[1] - g[0]);
  s.replaceChildren(); s.setAttribute('viewBox', `0 0 ${et ? 360 : 720} ${L.length * pas}`);
  L.forEach((x, i) => { const y = i * pas + 7, m = (x.e[0] + x.e[1]) / 2, b = X(m), moi = x.moi;
    el(s, 'text', {x: g[0] - 8, y: y + 14, 'text-anchor': 'end', ...(moi ? {class: 'fort'} : {})}, x.nom);
    el(s, 'path', {fill: 'var(--serie)', d: `M${g[0]},${y}H${Math.max(g[0], b - 4)}q4,0 4,4v12q0,4 -4,4H${g[0]}Z`});
    el(s, 'text', {x: Math.max(b, m < seuil ? X(seuil) : 0) + 8, y: y + 14, class: 'fort'}, `${f(m, 1)} €`);
    bulle(el(s, 'rect', {x: 0, y: y - 7, width: 720, height: pas, fill: 'transparent'}), `${x.nom}, ${f(x.prix, 2)} € le kWh : ${marge(x.e, 1)} € aux 100 km, ${dit(x)}`); });
  el(s, 'line', {x1: X(seuil), x2: X(seuil), y1: 0, y2: L.length * pas, stroke: 'var(--texte)', 'stroke-width': 2, class: 'cerne-t'});
}
// --- une prise la nuit : les jours relevés, rejoués avec un branchement chaque soir ---
// Batterie la plus grande des deux possibles (la plus lente à remplir), 90 % de la puissance, arrêt à 80 %, jamais sous la réserve : ce qui manque est pris sur une borne.
let maPrise = [.2, 10]; try { const L = JSON.parse(localStorage.getItem('prise') || '[]').map(Number); if (L[0] >= .1 && L[0] <= .4 && L[1] >= 4 && L[1] <= 14) maPrise = L.slice(0, 2); } catch { /* navigation privée */ }
function joursUtilises(D) {
  const C = D.calendrier, J = D.journal || []; if (!C || !J.length) return [];
  const pts = new Map(), non = new Set(C.inconnu), debut = J[J.length - 1][0]; for (const x of J) pts.set(x[0], (pts.get(x[0]) || 0) + Math.max(0, x[2] - x[3]));
  return C.km.map((km, i) => { const d = new Date(C.debut + 'T12:00'); d.setDate(d.getDate() + i); const j = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; return {j, d, km, pts: pts.get(j) || 0, non: non.has(i)}; }).filter(x => x.j >= debut);
}
function avecPrise(D, L, kw, h, haut = 80) {
  const nuit = h * kw * .9 / Math.max(...D.capacites_kwh) * 100, bas = D.voyage.reserve; let n = haut, manque = 0, total = 0, connus = 0, roules = 0; const ko = new Set();
  L.forEach((x, i) => { if (x.non) { n = haut; return; } connus++; if (x.pts) roules++; total += x.pts; n -= x.pts; if (n < bas) { ko.add(i); manque += bas - n; n = bas; } n = Math.min(haut, n + nuit); });
  return {connus, roules, total, manque, ko, nuit};
}
// euros par mois : à la prise (10 % de pertes) plus ce qui reste à prendre sur les bornes, contre tout sur les bornes
function coutPrise(D, a, prix) {
  const kwh = (D.capacites_kwh[0] + D.capacites_kwh[1]) / 200, mois = 30.4 / a.connus, borne = p => p * kwh / (1 - D.charge.perte) * prixBorne(D) * mois;
  return {borne, tout: borne(a.total), ici: (a.total - a.manque) * kwh / .9 * prix * mois + borne(a.manque)};
}
function prise(D) {
  const L = joursUtilises(D), fr = prixBorne(D), t = avecPrise(D, L, 2.3, 10); $('#s-prise').hidden = !fr || t.connus < 30 || !t.total; if ($('#s-prise').hidden) return;
  $('#i-prise-prix').value = maPrise[0]; $('#i-prise-h').value = maPrise[1];
  const calculer = () => {
    maPrise = [+$('#i-prise-prix').value, +$('#i-prise-h').value]; const [prix, h] = maPrise, a = avecPrise(D, L, 2.3, h), b = avecPrise(D, L, 7.4, h), bons = a.roules - a.ko.size, plus = a.ko.size - b.ko.size, mieux = Math.round(coutPrise(D, a, prix).ici - coutPrise(D, b, prix).ici);
    $('#o-prise-prix').textContent = `${f(prix, 2)} €`; $('#o-prise-h').textContent = `${h} h`; $('#i-prise-prix').ariaValueText = `${f(prix, 2)} euro`; $('#i-prise-h').ariaValueText = `${h} heures`;
    $('#prise-desc').textContent = `Prise domestique suffisante ${bons} jour${bons > 1 ? 's' : ''} sur ${a.roules}. ` + (plus > 0 ? `Borne de 7 kW : ${pluriel(plus, 'jour')} de plus.` : mieux >= 5 ? `Borne de 7 kW : ${f(mieux)} € de moins par mois.` : 'Borne de 7 kW : aucun gain.');
    const {borne, ici, tout} = coutPrise(D, a, prix);
    $('#prise-cases').innerHTML = cases([['Avec la prise', `${f(ici)} €`, `par mois, dont ${f(borne(a.manque))} sur les bornes`], ['Bornes uniquement', `${f(tout)} €`, `par mois, à ${f(fr, 2)} € le kWh`],
      ['Recharge par nuit', `${f(Math.min(a.nuit, 100))} %`, `${h} h à 2,3 kW`], ['Part à domicile', `${f(100 * (1 - a.manque / a.total))} %`, 'de l\'énergie']]);
    const s = $('#g-prise'), l = etroit() ? 360 : 720, g = [30, l - 4], H = [8, 132], max = Math.max(100, ...L.map(x => x.pts)), pas = (g[1] - g[0]) / L.length, Y = v => H[1] - v / max * (H[1] - H[0]);
    s.replaceChildren(); s.setAttribute('viewBox', `0 0 ${l} 156`);
    for (const v of [0, 50, 100]) { el(s, 'line', {x1: g[0], x2: g[1], y1: Y(v), y2: Y(v), stroke: 'var(--bord)'}); el(s, 'text', {x: g[0] - 5, y: Y(v) + 4, 'text-anchor': 'end'}, `${v}`); }
    L.forEach((x, i) => { const X = g[0] + i * pas, w = Math.max(1, pas - (pas > 4 ? 1.5 : .6)), ko = a.ko.has(i);
      if (x.non) el(s, 'rect', {x: X, y: H[0], width: pas, height: H[1] - H[0], fill: 'var(--bord)', 'fill-opacity': .55});
      else if (x.pts) el(s, 'rect', {x: X, y: Y(x.pts), width: w, height: H[1] - Y(x.pts), fill: ko ? 'var(--reel)' : 'var(--serie)'});
      if (x.d.getDate() === 1 && i < L.length - 12) el(s, 'text', {x: X, y: 150}, dateFr(x.d, {month: 'short'}));
      bulle(el(s, 'rect', {x: X, y: 0, width: pas, height: H[1], fill: 'transparent'}), `${dateFr(x.d, {weekday: 'long', day: 'numeric', month: 'long'})} : ${x.non ? 'inconnu' : `${f(x.pts)} % utilisés, ${f(x.km)} km${ko ? ', borne nécessaire' : ''}`}`); });
    insecables($('#s-prise')); };
  expliquer('#prise-note', '', `Simulation : 2,3 kW chaque soir, tarif ${maPrise[0] === .2 ? 'réglementé de 0,20 €/kWh' : 'choisi ci-dessus'}${L.length > t.connus ? `, ${pluriel(L.length - t.connus, 'jour')} sans relevé exclu${L.length - t.connus > 1 ? 's' : ''}` : ''}. Installation électrique à faire vérifier.`);
  $('#f-prise').oninput = () => { calculer(); try { localStorage.setItem('prise', JSON.stringify(maPrise)); } catch { /* sans mémoire */ } }; $('#f-prise').onsubmit = e => e.preventDefault();
  calculer();
}
function prixChoisi(D) {
  const fr = prixBorne(D), C = D.calcul.recent || D.calcul.mixte, B = D.bilan, H = D.sessions?.habitudes, L = D.sessions?.liste, an = D.usage?.compteur?.an;
  $('#c-prix').hidden = !C || !B; if (!C || !B) return;
  reglerPrix(D);
  $('#i-prix').value = monPrix; $('#i-litres').value = mesLitres; $('#i-essence').value = monEssence;
  const eur = points => D.capacites_kwh.map(k => points / 100 * k / (1 - D.charge.perte) * monPrix), dire = (points, d = 0) => `${marge(eur(points), d)} €`;
  const calculer = () => {
    monPrix = +$('#i-prix').value; mesLitres = +$('#i-litres').value; monEssence = +$('#i-essence').value; $('#o-essence').textContent = `${f(monEssence, 2)} €`; $('#i-essence').ariaValueText = `${f(monEssence, 2)} euro`; $('#o-prix').textContent = `${f(monPrix, 2)} €`; $('#o-litres').textContent = `${f(mesLitres, 1)} L aux 100 km`;
    { const L = coutParMois(D).filter((q, i, T) => q.connu || i && i < T.length - 1), K = L.filter(q => q.connu && !q.mini), z = K[K.length - 1], a = K[K.length - 2], nom = q => dateFr(new Date(q.m + '-15T12:00'), {month: 'long'});
      $('#prix-mois').hidden = L.length < 2; if (L.length > 1) { $('#pm-barres').innerHTML = barresCout(L, 340, 110);
        // un mois commencé ne se compare pas à un mois entier : on le dit, et le coût aux 100 km, lui, se compare
        $('#pm-chiffres').innerHTML = cases([z, a].filter(Boolean).map(q => [`${nom(q).replace(/^./, l => l.toUpperCase())}${q.m === moisEnCours(D) ? ', en cours' : ''}`, `${euros(q.kwh * monPrix)} €`, `${f(q.km)} km${q.km >= 100 ? `, soit ${f(100 * q.kwh * monPrix / q.km, 1)} € aux 100 km` : ''}`]));
        $('#pm-dit').textContent = `${L.some(q => !q.connu) ? ' « ? » : données insuffisantes.' : ''}${L.some(q => q.connu && q.mini) ? ` ${L.filter(q => q.connu && q.mini).map(nom).join(', ').replace(/^./, l => l.toUpperCase())} : données incomplètes.` : ''}`; } }
    $('#i-prix').ariaValueText = `${f(monPrix, 2)} euro`; $('#i-litres').ariaValueText = `${f(mesLitres, 1)} litres aux 100 km`;
    const moyen = 100 * B.points / B.km;
    $('#prix-cases').innerHTML = cases([['Pour 100 km', dire(C[0], 1), `à ${f(C[0])} % aux 100 km, ${D.calcul.recent ? derniersJours(D) : D.provisoire?.moyenne ? 'consommation estimée' : 'votre moyenne'}`], ['De 20 à 80 %', dire(60, 1), 'une recharge'],
      ...(H && L?.length ? [[`Vos ${H.n} recharges`, dire(H.points), `estimation depuis le ${esc(B.debut)}`]] : []),
      ...(an ? [['Par an, environ', `${marge(eur(an * moyen / 100).map(x => Math.round(x / 10) * 10))} €`, `pour ${f(an)} km, à ${f(moyen)} % aux 100 km`]] : [])]);
    faceEssence(D, moyen); aout(D);
    insecables($('#c-prix')); insecables($('#s-essence')); };
  expliquer('#prix-note', '', `${!paye(D) && D.prix?.usage ? `Tarif initial : ${f(D.prix.usage.v, 2)} €/kWh, ${duPrixMoyen(D)}. ` : ''}Pertes de recharge incluses (${f(100 * D.charge.perte)} %), hors entretien et assurance.`);
  $('#f-prix').oninput = e => { prixTouche ||= e?.target?.id === 'i-prix'; calculer(); if (dernier) situer(...dernier); try { localStorage.setItem('prix', JSON.stringify([prixTouche ? monPrix : -1, mesLitres])); if (monEssence !== ESSENCE) localStorage.setItem('essence', monEssence); else localStorage.removeItem('essence'); } catch { /* sans mémoire */ } }; $('#f-prix').onsubmit = e => e.preventDefault(); $('#f-essence').oninput = $('#f-prix').oninput; $('#f-essence').onsubmit = e => e.preventDefault();
  calculer();
}
let calJour = '';
// Le temps au volant vient de la distance et de la vitesse de chaque trajet ; une recharge jamais vue n'est pas annoncée comme absente.
function casesJour(km, T, R) {
  const L = T.filter(t => t[1] > 0 && t[4] > 0), min = L.reduce((a, t) => a + 60 * t[1] / t[4], 0), plus = R.reduce((a, r) => a + r.a - r.de, 0);
  return cases([['Distance', `${f(km)} km`, T.length ? pluriel(T.length, 'trajet') : ''],
    ...(T.length ? [['Batterie', `${f(T.reduce((a, t) => a + t[2] - t[3], 0))} %`, 'utilisés']] : []),
    ...(T.length && L.length === T.length && min >= 1 ? [['Au volant', dureeM(min), 'environ']] : []),
    ...(R.length ? [[R.length > 1 ? `${f(R.length)} recharges` : 'Recharge', `+${f(plus)} %`, R.map(r => `${f(r.de)}\u00a0→\u00a0${f(r.a)}\u00a0%`).join(', ')]] : [])]);
}
// Les 30 derniers jours finis, contre les mêmes dates un an plus tôt. Un jour inconnu d'un côté est retiré des deux ; sous 7 jours, rien.
function memesJours(C) {
  if (!C) return null;
  const inconnu = new Set(C.inconnu), t0 = new Date(C.debut + 'T12:00'), rang = d => Math.round((d - t0) / 864e5), dit = d => dateFr(d, {day: 'numeric', month: 'short'}); let ici = 0, avant = 0, n = 0, de = null, a = null;
  for (let k = 30; k >= 1; k--) { const d = new Date(t0), i = C.km.length - 1 - k; d.setDate(d.getDate() + i); const v = new Date(d); v.setFullYear(v.getFullYear() - 1); const j = rang(v);
    if (i < 0 || j < 0 || inconnu.has(i) || inconnu.has(j)) continue; ici += C.km[i]; avant += C.km[j]; n++; de ??= d; a = d; }
  return n >= 7 && n >= .8 * (Math.round((a - de) / 864e5) + 1) ? {ici, avant, n, de: de.getMonth() === a.getMonth() ? de.getDate() : dit(de), a: dit(a)} : null;
}
// --- l'année au compteur : il ne perd aucun kilomètre, même quand les trajets manquent ---
const kmAuJour = (P, n) => { const i = P.findIndex(p => p[0] >= n); if (i < 0) return P[P.length - 1][1]; if (!i) return P[0][1]; const [a, b] = [P[i - 1], P[i]]; return a[1] + (b[1] - a[1]) * (n - a[0]) / (b[0] - a[0]); };
let anVu = 0;                                  // l'année choisie ; 0 : la plus récente
function annee(D) {
  const V = D.annee, W = V && V.avant, A = W && anVu === W.an ? W : V, s = $('#g-annee'); $('#s-annee').hidden = !A; if (!A) return;
  const choix = $('#an-choix'); choix.hidden = !W;
  if (W) { choix.innerHTML = [V, W].map(x => `<button type="button" data-an="${x.an}" aria-pressed="${x === A}">${x.an}</button>`).join(''); choix.onclick = e => { const b = e.target.closest('button'); if (b) { anVu = +b.dataset.an; annee(D); choix.querySelector('[aria-pressed=true]').focus(); } }; }
  const P = A.points, z = P[P.length - 1], reste = A.jours - z[0], jour = n => new Date(A.an, 0, n, 12), court = d => dateFr(d, {day: 'numeric', month: 'long'});
  const M = (D.usage?.mois || []).filter(m => m.mois.endsWith('/' + String(A.an).slice(2)) && !m.incomplet).map(m => [m.mois, m.km + m.manque]).sort((a, b) => b[1] - a[1])[0];
  $('#an-titre').textContent = `Votre année ${A.an}`;
  $('#an-desc').textContent = A.fini ? `Du 1er janvier au 31 décembre ${A.an}.` : reste > 60 ? `Du 1er janvier au ${court(jour(z[0]))}.` : reste > 0 ? `Encore ${pluriel(reste, 'jour')} avant la fin de l'année.` : 'Dernier jour de l\'année.';
  $('#an-cases').innerHTML = cases([['Au compteur', `${f(A.km)} km`, `${f(A.km / Math.max(1, A.fini ? A.jours : z[0]))} km par jour en moyenne`], ['Jours roulés', `${f(100 * A.roules / A.connus)} %`, `${f(A.roules)} jours sur ${f(A.connus)} connus`],
    ['Plus longue journée', `${f(A.grand[0])} km`, `le ${court(new Date(A.grand[1] + 'T12:00'))}`], ...(M ? [['Plus gros mois', `${f(M[1])} km`, moisEcrit(M[0].slice(0, 3) + A.an)]] : []), ...(W && A === V && !A.fini ? [[`À la même date en ${W.an}`, `${f(kmAuJour(W.points, z[0]))} km`, `${f(W.km)} sur toute l'année`]] : [])]);
  const e = etroit(), l = e ? 360 : 720, g = [44, l - 10], h = [14, 214], pas = A.km > 8000 ? 4000 : A.km > 3000 ? 2000 : 500, max = Math.max(pas, Math.ceil(A.km / pas) * pas), X = n => g[0] + n / A.jours * (g[1] - g[0]), Y = k => h[1] - k / max * (h[1] - h[0]);
  s.replaceChildren(); s.setAttribute('viewBox', `0 0 ${l} 240`);
  for (let k = 0; k <= max; k += pas) { el(s, 'line', {x1: g[0], x2: g[1], y1: Y(k), y2: Y(k), stroke: 'var(--bord)'}); el(s, 'text', {x: g[0] - 6, y: Y(k) + 4, 'text-anchor': 'end'}, f(k)); }
  for (let m = 0; m < 12; m += e ? 2 : 1) { const d = Math.round((new Date(A.an, m, 1, 12) - new Date(A.an, 0, 1, 12)) / 864e5); el(s, 'text', {x: X(d), y: 234}, dateFr(new Date(A.an, m, 1), {month: 'short'})); }
  for (let i = 1; i < P.length; i++) if (P[i][2]) el(s, 'path', {fill: 'none', stroke: 'var(--doux)', 'stroke-width': 2, 'stroke-dasharray': '5 4', d: `M${X(P[i - 1][0])},${Y(P[i - 1][1])}L${X(P[i][0])},${Y(P[i][1])}`});
  el(s, 'path', {fill: 'none', stroke: 'var(--serie)', 'stroke-width': 2.5, 'stroke-linejoin': 'round', d: P.map((p, i) => `${!i || p[2] ? 'M' : 'L'}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join('')});
  el(s, 'circle', {cx: X(z[0]), cy: Y(z[1]), r: 4.5, fill: 'var(--serie)'}); el(s, 'text', {x: X(z[0]) + (X(z[0]) < g[0] + 80 ? 9 : -8), y: Y(z[1]) + (X(z[0]) < g[0] + 80 ? 5 : -6), 'text-anchor': X(z[0]) < g[0] + 80 ? 'start' : 'end', class: 'fort'}, `${f(z[1])} km`);
  P.forEach((p, i) => { if (!i) return; const a = (X(P[i - 1][0]) + X(p[0])) / 2, b = i < P.length - 1 ? (X(p[0]) + X(P[i + 1][0])) / 2 : g[1]; bulle(el(s, 'rect', {x: a, y: h[0], width: Math.max(.5, b - a), height: h[1] - h[0], fill: 'transparent'}), `${court(jour(p[0]))} : ${f(p[1])} km depuis le 1er janvier`); });
  expliquer('#an-note', '', 'Distance lue au compteur. Pointillés : trajets absents des données.');
  insecables($('#s-annee'));
}
// Trajets comparables : 25 km au moins (en dessous, 1 % de batterie pèse trop), sans filtrer sur la batterie : les plus sobres disparaîtraient.
function extremes(D) {
  const J = D.journal || [], L = J.filter(x => x[1] >= 25 && x[2] > x[3] && x[4]).map(x => ({jour: x[0], km: x[1], c: 100 * (x[2] - x[3]) / x[1], v: x[4], air: x[6]})).sort((a, b) => a.c - b.c);
  const haut = (T, val) => T.reduce((m, x) => !m || val(x) > val(m) ? x : m, null);
  return {L, loin: haut((D.sessions?.liste || []).filter(x => x.km), x => x.km), long: haut(J, x => x[1]), bas: haut(J, x => -x[3]), froid: haut(J.filter(x => x[6] !== null && x[1] >= 1), x => -x[6])};
}
function records(D) {
  const R = extremes(D), L = R.L, J = D.journal || []; $('#s-records').hidden = L.length < 12 || !R.loin; if ($('#s-records').hidden) return;
  const le = (j, an) => dateFr(new Date(j + 'T12:00'), {day: 'numeric', month: 'long', ...(an ? {year: 'numeric'} : {})}), sobre = L[0], fort = L[L.length - 1];
  const bref = j => dateFr(new Date(j + 'T12:00'), {day: 'numeric', month: 'short'}), detail = x => `${f(x.km)} km à ${f(x.v)} km/h de moyenne, le ${le(x.jour)}`;
  $('#rec-desc').textContent = `${f(J.length)} trajets depuis le ${le(J[J.length - 1][0], true)}.`;
  $('#rec-cases').innerHTML = cases([['Sans recharger', `${f(R.loin.km)} km`, `jusqu'à ${f(R.loin.de)} %, le ${bref(R.loin.jour)}`], ['Plus long trajet', `${f(R.long[1])} km`, `de ${f(R.long[2])} à ${f(R.long[3])} %, le ${bref(R.long[0])}`],
    ['Consommation minimale', `${f(sobre.c)} %`, `aux 100 km, à ${f(sobre.v)} km/h, le ${bref(sobre.jour)}`], ['Consommation maximale', `${f(fort.c)} %`, `aux 100 km, à ${f(fort.v)} km/h, le ${bref(fort.jour)}`],
    ['Batterie au plus bas', `${f(R.bas[3])} %`, `à l'arrivée, le ${bref(R.bas[0])}`], ...(R.froid ? [['Plus froid', `${f(R.froid[6])} °C`, `dehors, le ${bref(R.froid[0])}`]] : [])]);
  const n = Math.round(L.length / 4), moy = T => { const h = T.reduce((t, x) => t + x.km / x.v, 0); return T.reduce((t, x) => t + x.km, 0) / h; };
  $('#rec-dit').textContent = `Vitesse moyenne : ${f(moy(L.slice(0, n)))} km/h pour les ${n} consommations les plus basses, ${f(moy(L.slice(-n)))} km/h pour les ${n} plus élevées.`;
  const s = $('#g-records'), e = etroit(), W = e ? 360 : 720, g = [34, W - 4], h = [12, 190], max = Math.ceil(fort.c / 20) * 20, Y = v => h[1] - v / max * (h[1] - h[0]), p = (g[1] - g[0]) / L.length;
  s.replaceChildren(); s.setAttribute('viewBox', `0 0 ${W} 214`);
  for (let k = 0; k <= max; k += 20) { el(s, 'line', {x1: g[0], x2: g[1], y1: Y(k), y2: Y(k), class: 'grille-l'}); el(s, 'text', {x: g[0] - 5, y: Y(k) + 4, 'text-anchor': 'end'}, k ? `${k}` : '0 %'); }
  L.forEach((x, i) => { const a = g[0] + i * p; el(s, 'rect', {x: a + 1, y: Y(x.c), width: Math.max(1, Math.min(p - 2, 24)), height: h[1] - Y(x.c), rx: 2, class: i < n || i >= L.length - n ? 'm-fort' : 'm-doux'});
    bulle(el(s, 'rect', {x: a, y: 0, width: p, height: h[1], fill: 'transparent'}), `${f(x.c)} % aux 100 km : ${detail(x)}${x.air === null ? '' : `, ${f(x.air)} °C`}`); });
  el(s, 'text', {x: g[0], y: 208}, 'consommation minimale'); el(s, 'text', {x: g[1], y: 208, 'text-anchor': 'end'}, 'maximale');
  expliquer('#rec-note', '', 'Trajets de 25 km et plus uniquement, le niveau de batterie étant arrondi à 1 %. Relief, température et vent non isolés.');
  insecables($('#s-records'));
}
function calendrier(C) {
  $('#s-calendrier').hidden = !C;
  if (!C) return;
  const s = $('#g-calendrier'), e = etroit(), jour0 = new Date(C.debut + 'T12:00'), decale = (jour0.getDay() + 6) % 7, inconnu = new Set(C.inconnu), partiel = new Set(C.partiel);
  const total = Math.ceil((C.km.length + decale) / 7), vues = Math.min(total, e ? 26 : 53), saute = total - vues, W = e ? 360 : 720, x0 = e ? 32 : 24, p = (W - x0) / vues;
  s.setAttribute('viewBox', `0 0 ${W} ${7 * p + 20}`);
  ['lun.', 'mer.', 'ven.'].forEach((j, i) => el(s, 'text', {x: 0, y: 16 + (2 * i + .75) * p, class: 'petit'}, j));
  let moisVu = -1, xVu = -99;
  C.km.forEach((km, i) => { const k = i + decale, col = Math.floor(k / 7) - saute, d = new Date(jour0); d.setDate(d.getDate() + i);
    if (col < 0) return;
    const x = x0 + col * p, y = 16 + (k % 7) * p;
    if (d.getMonth() !== moisVu && k % 7 === 0) { moisVu = d.getMonth(); if (x - xVu > (e ? 34 : 26)) { el(s, 'text', {x, y: 10, class: 'petit'}, dateFr(d, {month: 'short'})); xVu = x; } }
    const c = inconnu.has(i) ? 'x' : SEUILS.filter(z => km >= z).length;
    el(s, 'rect', {x: x + 1, y: y + 1, width: p - 2, height: p - 2, rx: 2, class: 'c' + c, 'data-i': i}); });
  const dire = ev => { const i = ev.target.dataset.i, b = $('#bulle');
    if (i === undefined) { b.style.display = 'none'; return; }
    const d = new Date(jour0); d.setDate(d.getDate() + +i);
    placer(ev, `${dateFr(d, {weekday: 'long', day: 'numeric', month: 'long', year: 'numeric'})} : ${inconnu.has(+i) ? 'données absentes' : C.km[i] ? `${partiel.has(+i) ? 'au moins ' : ''}${f(C.km[i])} km` : 'pas de trajet'}`); };
  s.onpointermove = s.onpointerdown = dire; s.onpointerleave = () => { $('#bulle').style.display = 'none'; };
  // un jour touché reste affiché sous le dessin ; les flèches évitent de viser un carré de 11 points
  const parJour = new Map(); for (const t of donnees.journal || []) { if (!parJour.has(t[0])) parJour.set(t[0], []); parJour.get(t[0]).push(t); }
  const premier = Math.max(0, saute * 7 - decale), iso = i => { const d = new Date(jour0); d.setDate(d.getDate() + i); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
  const choisir = i => { calJour = iso(i); s.querySelector('.vu')?.classList.remove('vu'); s.querySelector(`[data-i="${i}"]`)?.classList.add('vu');
    const R = (donnees.sessions?.liste || []).filter(r => r.jour === calJour), T = parJour.get(calJour) || [], d = dateFr(new Date(calJour + 'T12:00'), {weekday: 'long', day: 'numeric', month: 'long', year: 'numeric'});
    $('#cal-dit').innerHTML = `<b>${esc(d[0].toUpperCase() + d.slice(1))}</b>${inconnu.has(i) ? '<span class="sous">Données absentes.</span>' : !C.km[i] ? '<span class="sous">Pas de trajet.</span>' : partiel.has(i) ? '<span class="sous">Minimum : données incomplètes.</span>' : ''}`;
    { const z = $('#cal-chiffres'); z.hidden = inconnu.has(i) || !C.km[i]; z.innerHTML = z.hidden ? '' : casesJour(C.km[i], T, R); insecables(z); }
    $('#cal-avant').disabled = i <= premier; $('#cal-apres').disabled = i >= C.km.length - 1; $('#cal-voir').hidden = !T.length;
    $('#cal-avant').onclick = () => choisir(i - 1); $('#cal-apres').onclick = () => choisir(i + 1);
    $('#cal-voir').onclick = () => { Object.assign(tri, {mois: calJour, filtre: 'tous', n: 20}); journal(donnees.journal); location.hash = '#s-journal'; };
    insecables($('#cal-dit')); };
  s.onclick = ev => { if (ev.target.dataset.i !== undefined) choisir(+ev.target.dataset.i); };
  { const i = calJour ? Math.round((new Date(calJour + 'T12:00') - jour0) / 864e5) : -1; choisir(i >= premier && i < C.km.length ? i : Math.max(premier, C.km.reduce((d, k, j) => k > 0 ? j : d, 0))); }      // sinon la dernière journée roulée : passé minuit, aujourd'hui est vide
  const connus = C.km.filter((_, i) => !inconnu.has(i)), roules = connus.filter(k => k > 0).sort((a, b) => a - b), record = C.km.indexOf(Math.max(...C.km)), dr = new Date(jour0); dr.setDate(dr.getDate() + record);
  $('#cal-desc').textContent = saute > 0 ? `${e ? 'Six' : 'Douze'} derniers mois. Touchez un jour pour le détail.` : 'Touchez un jour pour le détail.';
  $('#cal-repere').innerHTML = cases([['Journée type', `${f(roules[Math.floor(roules.length / 2)])} km`, 'par jour d\'utilisation'], ['Jours avec trajet', `${f(100 * roules.length / connus.length)} %`, 'des journées connues'],
    ['Record', `${f(C.km[record])} km`, `le ${dateFr(dr, {day: 'numeric', month: 'short', year: 'numeric'})}`]]);
  $('#cal-legende').innerHTML = [['c0', 'aucun trajet'], ['c1', `moins de ${SEUILS[1]} km`], ['c2', `${SEUILS[1]} à ${SEUILS[2]}`], ['c3', `${SEUILS[2]} à ${SEUILS[3]}`], ['c4', `${SEUILS[3]} km et plus`], ['cx', 'données absentes']]
    .map(([c, t]) => `<span><svg class="carre" viewBox="0 0 12 12" aria-hidden="true"><rect x="1" y="1" width="10" height="10" rx="2" class="${c}"/></svg>${t}</span>`).join('');
}

// --- journal ---
const LONGUEURS = [['tous', 'Tous', () => true], ['courts', 'Moins de 5 km', k => k < 5], ['moyens', '5 à 20 km', k => k >= 5 && k < 20], ['longs', '20 km et plus', k => k >= 20]];
const tri = {filtre: 'tous', mois: '', col: 0, sens: -1, n: 20};
const pluriel = (n, mot) => `${f(n)} ${mot}${n > 1 ? 's' : ''}`;
// --- les 7 derniers jours, parmi les autres semaines connues ---
// Pas de consommation : une semaine n'a pas assez de trajets pour conclure.
function septJours(D) {
  const C = D.calendrier, J = D.journal, a = $('#sept'), S = [];
  a.hidden = $('#sept-bloc').hidden = true;
  if (!C || !J) return;
  const non = new Set(C.inconnu), n = C.km.length;
  // des tranches de 7 jours en remontant ; une semaine avec un jour inconnu ne compte pas
  for (let k = 0; 7 * (k + 1) <= n; k++) { const i = n - 7 * (k + 1), L = [...Array(7).keys()].map(j => i + j);
    S.push(L.some(j => non.has(j)) ? null : L.reduce((t, j) => t + C.km[j], 0)); }
  const [km, ...reste] = S, autres = reste.filter(x => x !== null);
  if (km == null || autres.length < 8) return;
  const jour = d => { const x = new Date(C.debut + 'T12:00'); x.setDate(x.getDate() + n - 1 - d); return x; }, iso = x => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`;
  const du = iso(jour(6)), T = J.filter(x => x[0] >= du), pts = T.reduce((t, x) => t + x[2] - x[3], 0), long = Math.max(...T.map(x => x[1])), rech = D.sessions ? D.sessions.liste.filter(x => x.jour >= du).length : 0;
  const moins = autres.filter(x => x < km).length, plus = autres.filter(x => x > km).length, court = {day: 'numeric', month: 'long'};
const quatorze = [...Array(14).keys()].map(k => { const d = jour(13 - k), i = n - 14 + k; return [dateFr(d, {weekday: 'narrow'}), non.has(i) ? null : C.km[i], `${dateFr(d, {weekday: 'long', day: 'numeric', month: 'long'})} : ${non.has(i) ? 'inconnu' : `${f(C.km[i])} km`}`, k > 6]; });
  a.innerHTML = `<h2>7 derniers jours</h2><p class="t-v">${f(km)}<small> km</small></p><p class="sous">${!moins && !plus ? `Identique à vos ${autres.length} autres semaines` : moins >= plus ? `Supérieur à ${moins} de vos ${autres.length} autres semaines` : `Inférieur à ${plus} de vos ${autres.length} autres semaines`}.</p>${barres(quatorze, 340, 96)}<p class="sous">En clair : semaine précédente.</p>`;
  $('#sept-titre').textContent = `7 derniers jours, du ${dateFr(jour(6), jour(6).getMonth() === jour(0).getMonth() ? {day: 'numeric'} : court)} au ${dateFr(jour(0), court)}`;
  $('#sept-suite').innerHTML = cases([['Distance', `${f(km)} km`, T.length ? `au plus long, ${f(long)} km` : ''], ...(T.length ? [['Batterie', `${f(pts)} %`, `en ${pluriel(T.length, 'trajet')}`]] : []), ...(rech ? [['Recharges', f(rech), '']] : [])]);
  $('#sept-bloc').hidden = false;
  a.hidden = false;
}

// --- semaine ---
const JOURS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'];
function semaine(S) {
  $('#s-semaine').hidden = !S;
  if (!S) return;
  const s = $('#g-semaine'), e = etroit(), g = e ? [74, 300] : [84, 620], pas = 28, J = S.jours, X = v => g[0] + v * (g[1] - g[0]);
  const T = [['creux', 'var(--creux)', 'sans trajet'], ['court', 'var(--n2)', `moins de ${S.long_km} km`], ['long', 'var(--n4)', `${S.long_km} km ou plus`]];
  $('#sem-legende').innerHTML = T.map(([c, , t]) => `<span><i class="pave s-${c}"></i>${t}</span>`).join('');
  s.setAttribute('viewBox', `0 0 ${e ? 360 : 720} ${7 * pas + 20}`);
  el(s, 'text', {x: g[1] + 8, y: 11}, 'typique');
  J.forEach((j, i) => { const y = i * pas + 20, parts = [j.zero, j.n - j.zero - j.long, j.long];
    el(s, 'text', {x: g[0] - 8, y: y + 14, 'text-anchor': 'end', ...(i === S.part && {class: 'fort'})}, JOURS[i]);
    let k = 0;
    parts.forEach((p, q) => { if (p) el(s, 'rect', {x: X(k / j.n) + (k ? 1 : 0), y, width: Math.max(1, X(p / j.n) - g[0] - 2), height: 19, rx: 2, fill: T[q][1], ...(q === 0 && {stroke: 'var(--bord)'})}); k += p; });
    el(s, 'text', {x: g[1] + 8, y: y + 14, class: 'fort'}, `${j.mediane} km`);
    bulle(el(s, 'rect', {x: 0, y: y - 4, width: e ? 360 : 720, height: pas, fill: 'transparent'}),
      `${j.n} ${JOURS[i]}s : ${parts[0]} sans trajet, ${parts[1]} sous ${S.long_km} km, ${parts[2]} au-delà`); });
  const p = S.part, autres = J.filter((_, i) => i !== p), som = k => autres.reduce((a, j) => a + j[k], 0);
  const calme = S.mediane ? `Distance médiane du lundi au vendredi : ${S.mediane} km.` : 'Aucun trajet la plupart des jours de semaine.', C = donnees?.calendrier;
  expliquer('#sem-desc', p === null ? calme : `Le ${JOURS[p]} : ${f(100 * J[p].long / J[p].n)} % de longues journées, contre ${f(100 * som('long') / som('n'))} % les autres jours.`, `Calcul sur ${f(J.reduce((a, j) => a + j.n, 0))} journées${C ? ` depuis ${dateFr(new Date(C.debut + 'T12:00'), {month: 'long', year: 'numeric'})}` : ''}. ${p === null ? 'Aucun jour ne se distingue de façon significative.' : 'Écart significatif au seuil de 1 %.'}`);
}

// --- la circulation, vue par vos trajets de semaine : temps pour la même distance selon l'heure ---
function heuresLentes(H) {
  $('#s-heures').hidden = !H; if (!H) return;
  const s = $('#g-heures'), e = etroit(), W = e ? 360 : 720, g = [78, W - 66], pas = 34, C = H.creneaux, max = Math.max(...C.map(c => c.haut)), X = v => g[0] + v / max * (g[1] - g[0]), nom = c => `${c.de} h à ${c.a} h`;
  s.setAttribute('viewBox', `0 0 ${W} ${C.length * pas + 2}`);
  C.forEach((c, i) => { const y = i * pas + 6, la = i === H.lent;
    el(s, 'text', {x: g[0] - 8, y: y + 15, 'text-anchor': 'end', ...(la && {class: 'fort'})}, nom(c));
    el(s, 'rect', {x: g[0], y, width: X(c.min) - g[0], height: 21, rx: 3, fill: la ? 'var(--n4)' : 'var(--n2)'});
    el(s, 'line', {x1: X(c.bas), x2: X(c.haut), y1: y + 10.5, y2: y + 10.5, stroke: 'var(--texte)', 'stroke-width': 1.5});
    el(s, 'text', {x: X(c.haut) + 8, y: y + 15, class: 'fort'}, `${f(c.min, 1)} min`);
    bulle(el(s, 'rect', {x: 0, y: y - 6, width: W, height: pas, fill: 'transparent'}), `${nom(c)} : ${f(c.min, 1)} min pour ${H.km} km, marge ${marge([c.bas, c.haut], 1)}`); });
  const l = C[H.lent], v = C.reduce((a, b) => b.min < a.min ? b : a);
  $('#heu-desc').textContent = l ? `En semaine, de ${l.de} h à ${l.a} h : ${f(100 * (l.min / v.min - 1))} % de temps en plus qu'entre ${v.de} h et ${v.a} h.`
    : 'Pas d\'écart significatif selon l\'heure, en semaine.';
  $('#heu-note').textContent = `${pluriel(H.n, 'trajet')} de 2 à 20 km, rapportés à la même longueur, hors week-end. Trait : intervalle à 95 % ; routes non identiques.`;
}

// Le même total partout : celui du calendrier, arrondi une seule fois à partir des distances exactes.
const kmJour = (j, km) => { const C = donnees?.calendrier, i = C ? Math.round((new Date(j + 'T12:00') - new Date(C.debut + 'T12:00')) / 864e5) : -1; return C && Math.abs(C.km[i] - km) < 1.5 ? C.km[i] : km; };
// Une journée de route en un dessin : la batterie selon les km parcourus. Sans heure ni lieu.
function grandesJournees(J) {
  const jours = new Map(); for (const t of [...(J || [])].reverse()) { if (!jours.has(t[0])) jours.set(t[0], []); jours.get(t[0]).push(t); }
  const G = [...jours].map(([j, T]) => ({j, T, km: T.reduce((s, t) => s + t[1], 0)})).filter(g => g.km >= 100).slice(-4).reverse();
  $('#s-grandes').hidden = !G.length; const z = $('#grandes'); z.replaceChildren(); if (!G.length) return;
  $('#gra-desc').textContent = G.length > 1 ? `Vos ${G.length} dernières journées à 100 km ou plus.` : 'Votre dernière journée à 100 km ou plus.';
  const e = etroit(), W = e ? 360 : 720, g = [34, W - 12], max = Math.max(...G.map(x => x.km)), X = k => g[0] + k / max * (g[1] - g[0]), Y = n => 104 - n / 100 * 92;
  for (const {j, T, km} of G) {
    let k = 0, pris = 0, av = null; const R = [], bouts = T.map(t => { const r = {k0: k, k1: k += t[1], de: t[2], a: t[3], km: t[1]}; pris += Math.max(0, t[2] - t[3]); if (av !== null && t[2] - av >= 3) R.push([r.k0, av, t[2]]); av = t[3]; return r; });
    const su = T.reduce((t, x) => t + (x[6] == null ? 0 : x[1]), 0);        // km dont la température est connue
    const jour = dateFr(new Date(j + 'T12:00'), {weekday: 'long', day: 'numeric', month: 'long'}), dit = `${f(kmJour(j, km))} km, ${R.length ? `${R.length} recharge${R.length > 1 ? 's' : ''} en route` : 'sans recharge en route'}, ${f(pris)} % de batterie, soit ${f(100 * pris / km)} % aux 100 km${su >= km / 2 ? `, par ${f(T.reduce((t, x) => t + (x[6] == null ? 0 : x[6] * x[1]), 0) / su)} °C` : ''}`;
    z.insertAdjacentHTML('beforeend', `<div class="grande"><p><b>${esc(jour[0].toUpperCase() + jour.slice(1))}</b> <span class="sous">${dit}</span></p></div>`);
    const s = el(z.lastElementChild, 'svg', {viewBox: `0 0 ${W} 124`, role: 'img', 'aria-label': `${jour} : ${dit}`});
    for (const n of [0, 50, 100]) { el(s, 'line', {x1: g[0], x2: g[1], y1: Y(n), y2: Y(n), class: 'grille-l'}); el(s, 'text', {x: g[0] - 5, y: Y(n) + 4, 'text-anchor': 'end'}, n ? `${n}` : '0 %'); }
    R.forEach(([x, a, b]) => { el(s, 'line', {x1: X(x), x2: X(x), y1: Y(a), y2: Y(b), class: 'g-charge'}); });
    bouts.forEach(b => el(s, 'line', {x1: X(b.k0), x2: X(b.k1), y1: Y(b.de), y2: Y(b.a), class: 'g-roule'}));
    // le gain de chaque recharge, les plus grosses d'abord quand la place manque
    const places = []; [...R].sort((a, b) => b[2] - b[1] - a[2] + a[1]).forEach(([x, a, b]) => { const p = X(x); if (places.some(q => Math.abs(q - p) < 48) || R.some(r => r[0] > x && X(r[0]) - p < 44)) return; places.push(p); el(s, 'text', {x: Math.min(p + 5, W - 44), y: Math.max(12, Y(b) - 4), class: 'fort'}, `+${b - a} %`); });
    el(s, 'text', {x: X(km), y: 120, 'text-anchor': 'end'}, `${f(kmJour(j, km))} km`);
    bouts.forEach(b => bulle(el(s, 'rect', {x: X(b.k0), y: 0, width: Math.max(6, X(b.k1) - X(b.k0)), height: 108, fill: 'transparent'}), `${f(b.km, 1)} km, de ${b.de} à ${b.a} %`));
  }
  insecables(z);
}
function journal(J) {
  $('#s-journal').hidden = !J;
  if (!J) return;
  const colonnes = [['Date', 0], ['Distance', 1], ['Batterie', null], ['Vitesse moyenne', 4], ['% aux 100 km', 5], ['Air', 6]];
  $('#jou-desc').textContent = 'Consommation non calculée sous 5 km.';
  // un mois, ou le jour choisi dans le calendrier
  const M = [...new Set(J.map(x => x[0].slice(0, 7)))], nomMois = m => dateFr(new Date(m + '-15T12:00'), {month: 'long', year: 'numeric'}), nomJour = j => dateFr(new Date(j + 'T12:00'), {day: 'numeric', month: 'long', year: 'numeric'});
  if (tri.mois && !J.some(x => x[0].startsWith(tri.mois))) tri.mois = '';
  $('#jou-mois').innerHTML = [['', 'Toutes les dates'], ...(tri.mois.length === 10 ? [[tri.mois, `Le ${nomJour(tri.mois)}`]] : []), ...M.map(m => [m, nomMois(m)])].map(([v, n]) => `<option value="${v}"${v === tri.mois ? ' selected' : ''}>${n}</option>`).join('');
  $('#jou-mois').onchange = e => { tri.mois = e.target.value; tri.n = 20; journal(J); }; $('#f-jou').onsubmit = e => e.preventDefault();
  const P = J.filter(x => x[0].startsWith(tri.mois)), L = P.filter(x => LONGUEURS.find(l => l[0] === tri.filtre)[2](x[1])), km = L.reduce((a, x) => a + x[1], 0), pris = L.reduce((a, x) => a + x[2] - x[3], 0);
  $('#jou-somme').innerHTML = L.length ? cases([['Trajets', f(L.length), ''], ['Distance', `${f(km)} km`, ''], ...(km >= 20 ? [['Aux 100 km', `${f(100 * pris / km)} %`, '']] : [['Batterie', `${f(pris)} %`, '']])]) : '<li>Aucun trajet de cette longueur sur la période.</li>';
  if (tri.col || tri.sens > 0) L.sort((a, b) => { const [p, q] = [a[tri.col], b[tri.col]];
    return p === null ? 1 : q === null ? -1 : (p < q ? -1 : p > q ? 1 : 0) * tri.sens; });
  $('#jou-filtre').innerHTML = LONGUEURS.map(([k, n, ok]) => `<button type="button" data-k="${k}" aria-pressed="${k === tri.filtre}">${n} (${P.filter(x => ok(x[1])).length})</button>`).join('');
  $('#t-journal').innerHTML = `<table><thead><tr>${colonnes.map(([n, c]) => c === null ? `<th scope="col">${n}</th>` :
    `<th scope="col"${c === 4 ? ' class="large"' : ''}${c === tri.col ? ` aria-sort="${tri.sens > 0 ? 'ascending' : 'descending'}"` : ''}><button type="button" data-c="${c}">${n}${c === tri.col ? (tri.sens > 0 ? ' ▲' : ' ▼') : ''}</button></th>`).join('')}</tr></thead><tbody>` +
    L.slice(0, tri.n).map(x => `<tr><td>${dateFr(new Date(x[0] + 'T12:00'), {day: '2-digit', month: '2-digit', year: '2-digit'})}</td><td>${f(x[1], 1)} km</td><td>${x[2]} → ${x[3]} %</td><td class="large">${
      x[4] === null ? '—' : x[4] + ' km/h'}</td><td>${x[5] === null ? '—' : x[5] + ' %'}</td><td>${x[6] === null ? '—' : x[6] + ' °C'}</td></tr>`).join('') + '</tbody></table>';
  $('#jou-plus').hidden = L.length <= tri.n;
  $('#jou-filtre').onclick = e => { const b = e.target.closest('button'); if (b) { tri.filtre = b.dataset.k; tri.n = 20; journal(J); } };
  $('#t-journal').onclick = e => { const b = e.target.closest('button'); if (!b) return;
    const c = +b.dataset.c; if (c === tri.col) tri.sens = -tri.sens; else { tri.col = c; tri.sens = -1; }
    journal(J); $(`#t-journal [data-c="${c}"]`).focus(); };
  $('#jou-csv').onclick = () => {
    const fr = v => v === null ? '' : String(v).replace('.', ',');       // virgule et point-virgule : Excel français
    const txt = '\ufeffdate;km;batterie_depart;batterie_arrivee;vitesse_moyenne;pct_aux_100_km;air_c\r\n' + L.map(x => x.map(fr).join(';')).join('\r\n');
    telecharger(`trajets-${tri.filtre}${tri.mois && '-' + tri.mois}.csv`, 'text/csv', txt); };
  $('#jou-plus').onclick = () => { tri.n += 50; journal(J); };
  insecables($('#s-journal'));
}

function telecharger(nom, type, texte) {
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([texte], {type}));
  a.download = nom; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
// Un trajet pour l'agenda du téléphone (iCalendar, RFC 5545) : fabriqué ici, envoyé nulle part. Lignes coupées à 75 octets, rappel une demi-heure avant.
function agenda({debut, fin, titre, lieu, texte}) {
  const t = x => new Date(x).toISOString().replace(/[-:]|\.\d+/g, ''), net = x => x.replace(/[\u00a0\u202f]/g, ' ').replace(/\\/g, '\\\\').replace(/([;,])/g, '\\$1').replace(/\r?\n|\r/g, '\\n'), oct = new TextEncoder();
  const plier = l => { let s = '', n = 0; for (const c of l) { const k = oct.encode(c).length; if (n + k > 74) { s += '\r\n '; n = 1; } s += c; n += k; } return s; };
  return ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//conso-reelle//trajet//FR', 'BEGIN:VEVENT', `UID:${t(debut)}-${Math.random().toString(36).slice(2)}@conso-reelle`, `DTSTAMP:${t(Date.now())}`, `DTSTART:${t(debut)}`, `DTEND:${t(fin)}`,
    `SUMMARY:${net(titre)}`, `LOCATION:${net(lieu)}`, `DESCRIPTION:${net(texte)}`, 'BEGIN:VALARM', 'ACTION:DISPLAY', `DESCRIPTION:${net(titre)}`, 'TRIGGER:-PT30M', 'END:VALARM', 'END:VEVENT', 'END:VCALENDAR', ''].map(plier).join('\r\n');
}
function voyage(D) {
  const W = D.voyage, H = W.hiver, F = enFrance(D);
  document.querySelectorAll('#distances button').forEach(b => b.setAttribute('aria-pressed', +b.dataset.d === distance));
  document.querySelectorAll('#saisons button').forEach(b => b.setAttribute('aria-pressed', b.dataset.s === saison));
  const lignes = W.distances.find(x => x.distance === distance).saisons[saison];
  const ref = lignes[0].v, gain = x => !x ? '—' : sous(`${x[0] > 0 ? '−' : '+'}${Math.abs(x[0])} min`, x[1] > 0 ? 'significatif' : 'non significatif');
  const vite = lignes.reduce((a, l) => l.min_total < a.min_total ? l : a), prixDe = l => l.arrets ? l.eur_c : 0, plus = prixDe(vite) - prixDe(lignes[0]);
  $('#voyage').innerHTML = `<ul class="depart">${cases([['Le plus rapide', `${vite.v} km/h`, `${duree(vite.min_total)}, ${pluriel(vite.arrets, 'arrêt')}`],
    ...(vite.gain ? [[`Contre ${ref} km/h`, `${vite.gain[0] > 0 ? '−' : '+'}${Math.abs(vite.gain[0])} min`, vite.gain[1] > 0 ? '' : 'non significatif'], ['Aux bornes', plus ? `${plus < 0 ? '−' : '+'}${Math.abs(plus)} €` : 'Pareil', vite.arrets || lignes[0].arrets ? `${prixDe(vite)} € au lieu de ${prixDe(lignes[0])}` : 'aucun arrêt']] : [])])}</ul>` +
    `<div class="legende espace"><span><i class="pave serie"></i>sur la route</span><span><i class="pave reel"></i>aux bornes</span></div>` +
    `<svg id="g-long" aria-describedby="voy-desc" data-h="0" role="img" aria-label="Durée du trajet selon la vitesse : route et arrêts"></svg>` +
    '<details><summary>Données détaillées</summary><div class="table">' + table(['Vitesse tenue', 'Arrêts', 'Durée totale', `Par rapport à ${ref} km/h`, 'Coût aux bornes'],
    lignes.map(l => [`${l.v} km/h`, l.arrets ? sous(l.arrets, `à ${l.jusqua} %, ${l.min_arrets} min`) : '0', sous(duree(l.min_total), `${duree(l.duree[0])} à ${duree(l.duree[1])}`),
      gain(l.gain), l.arrets ? sous(`${l.eur_c} €`, marge(l.eur)) : '0 €'])) + '</div>' +
    `<p class="note">Arrêts : niveau à atteindre et durée totale. « Significatif » : au seuil de 95 %.</p></details>`;
  expliquer('#voy-note', '', `Sous chaque valeur : intervalle à 95 %${saison === 'hiver' ? `. Surconsommation en hiver : ${f(100 * (H.facteur - 1))} %${H.publie ? ', valeur par défaut' : ''}` : ''}. Coût : ${f(F.prix, 2)} €/kWh, ${duPrix(D)}, hors recharge de départ.`);
  const s = $('#g-long'), et = etroit(), g = et ? [62, 282] : [80, 620], pas = 36, max = Math.max(...lignes.map(l => l.min_total)), X = m => g[0] + m / max * (g[1] - g[0]);
  s.setAttribute('viewBox', `0 0 ${et ? 360 : 720} ${lignes.length * pas}`);
  lignes.forEach((l, i) => { const y = i * pas + 6, r = X(l.min_total - l.min_arrets), b = X(l.min_total);
    el(s, 'text', {x: g[0] - 8, y: y + 15, 'text-anchor': 'end'}, `${l.v} km/h`);
    el(s, 'rect', {x: g[0], y, width: Math.max(0, r - g[0] - 1), height: 20, fill: 'var(--serie)'});
    if (l.min_arrets) el(s, 'path', {fill: 'var(--reel)', d: `M${r + 1},${y}H${Math.max(r + 1, b - 4)}q4,0 4,4v12q0,4 -4,4H${r + 1}Z`});
    el(s, 'text', {x: b + 7, y: y + 15, class: 'fort'}, duree(l.min_total));
    bulle(el(s, 'rect', {x: 0, y: y - 6, width: 720, height: pas, fill: 'transparent'}), `${l.v} km/h : ${duree(l.min_total)}, dont ${l.min_arrets} min aux bornes (${pluriel(l.arrets, 'arrêt')}). De ${duree(l.duree[0])} à ${duree(l.duree[1])}.`); });
  insecables();
}

// Une rubrique à la fois. L'adresse la retient : retour arrière et favoris fonctionnent.
function montrer(defiler) {
  const vues = [...document.querySelectorAll('.vue')], ancre = ancreVisee();
  const cible = vues.find(v => v.dataset.vue === ancre) || (ancre && document.getElementById(ancre)?.closest('.vue')) || vues[0];
  vues.forEach(v => { v.hidden = v !== cible; });
  document.querySelectorAll('#menu a').forEach(a => a.hash === '#' + cible.dataset.vue ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  $('#bulle').style.display = 'none';
  dessiner(cible.dataset.vue);
  pages();
  if (defiler && !viserPartie()) scrollTo(0, 0);
}
// #aller, raccourci de l'icône : le champ est prêt à taper. Les autres adresses ouvrent leur page en haut.
function viserPartie() {
  if (visee() !== 'aller') return false;
  $('#aller').scrollIntoView(); $('#i-aller').focus({preventScroll: true});
  return true;
}
// Ajouter à l'écran d'accueil : le bouton n'existe que si le téléphone le permet ; sur iPhone, la marche à suivre.
{ const z = $('#installer'), deja = matchMedia('(display-mode: standalone)').matches || navigator.standalone, iphone = /iPhone|iPad/.test(navigator.userAgent);
  let invite = null;
  addEventListener('beforeinstallprompt', e => { e.preventDefault(); invite = e; if (!deja) { z.innerHTML = '<button type="button" class="bouton">Ajouter à l\'écran d\'accueil</button><p class="note">Un appui long sur l\'icône ouvre directement le mode voiture, la destination ou les bornes.</p>'; z.hidden = false;
    z.firstElementChild.onclick = () => { invite.prompt(); invite.userChoice.then(() => { z.hidden = true; }); }; } });
  addEventListener('appinstalled', () => { z.hidden = true; });
  if (iphone && !deja) { z.innerHTML = '<p class="note">Pour l\'avoir en plein écran : bouton Partager de Safari, puis « Sur l\'écran d\'accueil ». Il faudra se connecter une fois de plus.</p>'; z.hidden = false; } }
let vu = null, donnees = null, lu = 0, frais = null, panne = null;      // avant montrer() : une arrivée directe sur un sous-menu les lit déjà
addEventListener('hashchange', () => montrer(true));
montrer(false);

// Sur téléphone, les tableaux de détail partent repliés : le graphique dit l'essentiel.
if (etroit()) document.querySelectorAll('details[open]').forEach(d => { d.open = false; });

const signaler = html => { document.body.classList.remove('attente'); $('#alerte').innerHTML = `<div class="carte alerte">${html}</div>`; };
// une page peut s'ouvrir ou se fermer avec l'état de la voiture (« Repartir ou attendre », en route)
const vieillir = () => { if (donnees) { const h = $('#attendre').hidden; conduite(); etat(donnees); suivreNiveau(donnees); insecables($('#etat')); if (h !== $('#attendre').hidden) pages(); } };
// Entre deux calculs complets, le dernier relevé seul : quelques octets, refaits chaque minute sur le serveur.
function appliquer() {
  const E = donnees && donnees.etat;
  if (!E || !frais || new Date(frais.t) < new Date(E.t) || Object.keys(frais).every(k => frais[k] === E[k])) return false;
  const c = E.conso, n = frais.niveau; Object.assign(E, frais, c ? {km: [c[0], c[2], c[1]].map(x => Math.round(100 * n / x))} : {});
  return true;
}
function rafraichir() {
  return fetch('etat.json', {cache: 'no-cache'}).then(r => { panne = r.redirected || r.status === 401 ? 'session' : r.ok ? null : 'site'; return panne ? null : r.json(); }).then(e => { if (panne) conduite(); if (e && e.t && Number.isFinite(e.niveau)) { frais = e; if (appliquer()) vieillir(); } }).catch(() => { panne = 'reseau'; conduite(); });
}
// Une page restée ouverte garde son ancien code : dire qu'une nouvelle version est en ligne, sans recharger d'office.
// En mode voiture, où ce message ne se voit pas, elle se recharge seule, mais jamais en roulant ni pendant un calcul. Le trajet est gardé.
let neuve = false;
function renouveler() {
  if (!neuve || !enVoiture() || document.hidden || enCalcul || listeProche || !donnees?.etat || donnees.etat.etat === 'route') return;
  // le contact vient peut-être d'être mis : un relevé trop vieux ne prouve pas l'arrêt
  if (Date.now() - new Date(donnees.etat.t) > 5 * 60000 && donnees.etat.etat !== 'garee') return;
  try { if (Date.now() - (+sessionStorage.getItem('renouvele') || 0) < 5 * 60000) return; sessionStorage.setItem('renouvele', Date.now()); } catch { return; }
  neuve = false; location.reload();
}
let version = null, versionA = 0;
function verifierVersion() {
  if (Date.now() - versionA < (enVoiture() ? 4 : 10) * 60000) return; versionA = Date.now();
  fetch('app.js', {method: 'HEAD', cache: 'no-store'}).then(r => { const v = r.ok && !r.redirected && r.headers.get('last-modified'); if (!v) return;
    if (version && v !== version) { neuve = true; renouveler(); }
    if (version && v !== version && !$('#neuf')) { $('#alerte').insertAdjacentHTML('beforebegin', '<div class="carte alerte" id="neuf" role="status"><b>Une nouvelle version de cette page est en ligne.</b> <button type="button" id="recharger">Recharger</button></div>'); $('#recharger').onclick = () => location.reload(); }
    version ??= v; }).catch(() => {});
}
// Sans réseau, la page garde ses chiffres mais dit leur âge : figée, elle les ferait passer pour frais.
function coupure() {
  const txt = `<b>Pas de réponse du site.</b> Dernier relevé reçu : ${depuis(donnees.etat ? donnees.etat.t : donnees.genere_le)}. Nouvel essai automatique.`;
  if ($('#coupure')) $('#coupure').innerHTML = txt; else $('#alerte').insertAdjacentHTML('afterbegin', `<div class="carte alerte" id="coupure" role="status">${txt}</div>`);
}
function charger() {
  let secours = false;
  lu = Date.now(); verifierVersion();
  // no-cache : le serveur répond 304, sans renvoyer le fichier, si rien n'a changé
  fetch('donnees.json', {cache: 'no-cache'}).then(r => {
    if (r.redirected || r.status === 401) { signaler('<p><b>Session expirée.</b> <a href="./">Se reconnecter</a> pour voir les dernières mesures.</p>'); return null; }
    if (!r.ok) throw new Error('erreur ' + r.status);
    secours = r.headers.has('x-secours');
    return r.json();
  }).then(D => { if (!D) return;
    const retard = (Date.now() - new Date(D.genere_le)) / 60000;      // calculés toutes les 15 min
    if (D.genere_le !== vu) { const premier = !donnees; vu = D.genere_le; donnees = D; appliquer();
      $('#incomplet')?.remove();
      try { rendre(D); } catch (e) { reportError(e); document.body.classList.remove('attente'); $('#alerte').insertAdjacentHTML('beforebegin', '<div class="carte alerte" id="incomplet" role="status"><b>Affichage incomplet.</b> Les données sont bien arrivées, mais une partie n\'a pas pu s\'afficher.</div>'); }
      conduite(); if (premier) requestAnimationFrame(viserPartie); } else { donnees = D; appliquer(); vieillir(); }
    $('#retard')?.remove(); $('#coupure')?.remove();
    if (secours) return coupure();                                  // copie gardée sur ce téléphone par sw.js
    if (retard > 60) $('#alerte').insertAdjacentHTML('afterbegin', `<div class="carte alerte" id="retard"><b>Chiffres en retard.</b> Le dernier calcul a été fait ${depuis(D.genere_le)}, alors qu'il a lieu tous les quarts d'heure : la génération est sans doute en panne.</div>`); })
    .catch(e => {
      if (!vu) return signaler(`<p><b>Données indisponibles.</b> ${e instanceof TypeError ? 'Le site ne répond pas : vérifiez votre réseau.' : esc(e.message)} Nouvel essai automatique.</p>`);
      vieillir(); coupure(); });
}
charger(); rafraichir();
// La page est recalculée toutes les 5 min quand la voiture roule ou charge, toutes les 15 sinon.
let tour = 0;
setInterval(() => { const active = donnees && donnees.etat && donnees.etat.etat !== 'garee';
  if (document.hidden) return;
  renouveler();
  if (active || !donnees || $('#coupure') || ++tour % 4 === 0) charger(); else vieillir(); }, 75000);
setInterval(() => { if (!document.hidden && donnees && donnees.etat) rafraichir();                     // garée aussi : elle peut repartir à tout moment
  if (!document.hidden && enVoiture() && trajet && Date.now() - bornesA > 5 * 60000) preparer(); }, 20000);
addEventListener('online', () => charger());
// au retour sur l'onglet ou l'application, des chiffres frais plutôt que ceux d'hier
document.addEventListener('visibilitychange', () => { if (document.hidden) return; rafraichir(); if (Date.now() - lu > 60000) charger(); });
matchMedia('(max-width:640px)').addEventListener('change', () => { if (donnees) rendre(donnees); redessiner?.(); });
matchMedia('(min-width:1000px)').addEventListener('change', () => redessiner?.());
basculer();
addEventListener('load', () => navigator.serviceWorker?.register('sw.js').catch(() => {}));
