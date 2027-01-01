'use strict';
const $ = s => document.querySelector(s);
let E = null, saisie = false, provisoire = null, lu = 0;

async function envoyer(chemin, corps = {}, brut = false, accord = null) {
  const r = await fetch(`api/${chemin}${await moi()}`, {method: 'POST', headers: {'X-DashWatt': '1', ...(accord && {'X-DashWatt-Accord': accord}), 'Content-Type': brut ? 'text/csv' : 'application/json'}, body: brut ? corps : JSON.stringify(corps)});
  const x = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(x.erreur || 'Le serveur ne répond pas.');
  return x;
}
// Les actions sensibles redemandent un mot de passe, échangé contre une autorisation qui ne sert qu'une fois.
let repondre = null;
const confirmer = () => !E.confirmer ? null : new Promise((oui, non) => { repondre = {oui, non}; $('#i-confirmer').value = ''; $('#dit-confirmer').textContent = ''; $('#d-confirmer').showModal(); });
const sensible = async (chemin, corps, brut) => envoyer(chemin, corps, brut, await confirmer());
// Un formulaire : bouton bloqué pendant l'envoi, erreur dite juste en dessous.
async function agir(bouton, dit, f) {
  $(dit).textContent = ''; if (bouton) bouton.disabled = true;
  try { const x = await f(); if (x && 'jeton' in x) montrer(x); } catch (e) { $(dit).textContent = e.message; } finally { if (bouton) bouton.disabled = false; }
}
const depuis = t => { const m = Math.round((Date.now() - new Date(t)) / 60000); return m < 2 ? "à l'instant" : m < 90 ? `il y a ${m} min` : m < 2880 ? `il y a ${Math.round(m / 60)} h` : `il y a ${Math.round(m / 1440)} jours`; };
const nb = (x, d = 0) => x.toLocaleString('fr-FR', {minimumFractionDigits: d, maximumFractionDigits: d}), pluriel = (n, mot) => `${nb(n)} ${mot}${n > 1 ? 's' : ''}`;
// Les petits « i » : une précision à toucher, jamais une information nécessaire.
document.addEventListener('click', e => { const b = e.target.closest('.aide'); if (!b) return; e.preventDefault(); const t = document.getElementById(b.getAttribute('aria-controls')); t.hidden = !t.hidden; b.setAttribute('aria-expanded', String(!t.hidden)); });
function cases(ul, L) {
  // la page se relit toutes les 4 s : une liste inchangée n'est pas redessinée, une aide ouverte le reste
  const cle = JSON.stringify(L); if (ul.dataset.cle === cle) return; ul.dataset.cle = cle;
  ul.replaceChildren(...L.map(([a, b, c, aide], i) => { const li = document.createElement('li'); for (const [n, t, k] of [['span', a, 'sous'], ['b', b, ''], ['span', c, 'sous']]) if (t) { const x = document.createElement(n); x.textContent = t; x.className = k; li.append(x); }
    if (aide) { const x = document.createElement('button'), y = document.createElement('span'); x.type = 'button'; x.className = 'aide'; x.textContent = 'i'; y.id = `${ul.id}-a${i}`; y.className = 'sous infobulle'; y.textContent = aide; y.hidden = true;
      for (const [k, v] of [['aria-expanded', 'false'], ['aria-controls', y.id], ['aria-label', `Aide : ${a}`]]) x.setAttribute(k, v); li.lastChild.append(' ', x); li.append(y); }
    return li; }));
}

function montrer(x) {
  if (x.entrer) { $('#entrer').hidden = false; $('#tout').hidden = true; return; }
  const premier = !E; E = x;
  const J = x.jeton, C = x.en_cours, tourne = !!C && C.code === null, etat = J.etat || 'vierge', main = x.a_la_main && !tourne, nu = !x.relie && !x.trajets;
  $('#entrer').hidden = true; $('#tout').hidden = false; $('#retour').hidden = !x.page;
  // Tant qu'aucune voiture n'est connue, la page n'est qu'un formulaire de connexion.
  for (const id of ['#voiture', '#provisoire', '#fichiers']) $(id).hidden = nu;
  $('#alertes').hidden = nu || x.demo; alertes();
  document.body.classList.toggle('accueil', nu); $('#logo').hidden = !nu;
  $('#titre').textContent = nu ? 'Suivi de votre voiture' : 'Compte et réglages'; $('#t-compte').textContent = x.relie ? 'Votre compte' : 'Se connecter';
  cases($('#cases'), !x.relie ? [] : [
    ['État', etat === 'ok' ? 'Connecté' : etat === 'mort' ? 'Déconnecté' : etat === 'inconnu' ? 'Démarrage' : 'Connexion interrompue', etat === 'ok' ? '' : J.message],
    ['Session renouvelée', J.renouvele ? depuis(J.renouvele) : '—', ''],
    ['Reconnexion', x.automatique ? 'Automatique' : 'Manuelle', x.automatique ? 'identifiants enregistrés' : 'identifiants non enregistrés'],
    ['Trajets enregistrés', nb(x.trajets || 0), '']].slice(0, x.demo ? 1 : 4));
  $('#suite').textContent = x.demo ? 'Démonstration : voiture et trajets fictifs.' : C ? (C.code === 4 && !main ? 'Connexion à terminer sur l\'appareil qui l\'a commencée.' : C.message)
      : nu && x.restaurable ? `Données supprimées, restaurables jusqu'au ${new Date(x.restaurable).toLocaleDateString('fr-FR', {day: 'numeric', month: 'long'})}.`
    : nu ? 'Importe vos 60 derniers jours de trajets.'
      : !x.relie ? `Déconnecté. ${pluriel(x.trajets, 'trajet')} enregistré${x.trajets > 1 ? 's' : ''}.`
        : x.dort ? `Aucun trajet depuis 60 jours${x.dort.niveau != null ? ` (batterie à ${x.dort.niveau} %, ${nb(x.dort.compteur)} km au compteur)` : ''}. Le suivi commencera au prochain trajet.` : !x.page ? 'Import des trajets en cours.' : '';
  $('#suite').classList.toggle('attend', tourne);
  $('#f-compte').hidden = x.demo || tourne || (x.relie && !saisie);
  $('#f-code').hidden = !main; if (main) { $('#lien').href = x.a_la_main; $('#scheme').textContent = {peugeot: 'mymap', citroen: 'mymacsdk', driveds: 'mymdssdk', opel: 'mymopsdk', vauxhall: 'mymvxsdk'}[(x.a_la_main.match(/idpcvs\.(\w+)\./) || [])[1]] + '://'; }
  const calme = !x.demo && !tourne;
  $('#sortir').hidden = !calme || !x.relie; $('#purger').hidden = !calme || x.relie || !x.trajets; $('#verrouiller').hidden = !x.verrou;
  $('#restaurer').hidden = !calme || !x.restaurable;
  $('#changer').hidden = !calme || !x.relie || saisie; $('#manuel').hidden = !calme || !x.relie || main || etat === 'ok';
  if (premier) { const r = x.reglages; $('#i-batterie').value = r.batterie; $('#i-kwh').value = r.kwh ?? ''; $('#i-prix').value = r.prix_borne ?? ''; batterie(); }
  $('#i-batterie').options[0].textContent = x.voiture.kwh ? `Automatique (${x.voiture.kwh} kWh, selon votre compte)` : 'Automatique';
  if (x.page && (!provisoire || Date.now() - lu > 60000) && (lu = Date.now())) fetch('donnees.json').then(r => r.json()).then(D => { provisoire = D.provisoire && {...D.provisoire, prix: D.prix, kwh: D.capacites_kwh}; avance(); trouve(); }).catch(() => {});
  avance(); trouve();
}
function batterie() { const a = $('#i-batterie').value === 'autre'; $('#l-kwh').hidden = !a; $('#i-kwh').required = a; }
function avance() {
  const P = provisoire, etat = ok => ok ? 'Par défaut' : 'Vos mesures';
  cases($('#avance'), P ? [
    ['Consommation selon la vitesse', etat(P.vitesse), !P.vitesse ? '' : P.lent ? 'requis : 50 km à plus de 80 km/h' : P.chauds >= P.faut ? 'distance insuffisante (plus de 15 °C)' : `${P.chauds}/${P.faut} trajets requis (plus de 15 °C)`, P.vitesse && !P.lent ? 'Le chauffage fausse la mesure par temps froid.' : ''],
    ['Long trajet', etat(P.route), P.route ? `${Math.min(P.trajets, P.faut)}/${P.faut} trajets requis, dont 10 de plus de 20 km` : ''],
    ['Recharge', etat(P.charge), P.charge ? 'requis : une recharge rapide de 20 à 80 %' : '']] : [['Tous les calculs', 'Par défaut', 'en attente de vos trajets']]);
}

// Ce que personne n'a eu à saisir, et d'où ça vient.
function trouve() {
  const P = provisoire, r = E.reglages, p = P?.prix, k = E.voiture.kwh;
  cases($('#trouve'), [
    ['Modèle', [E.voiture.marque, E.voiture.nom].filter(Boolean).join(' ') || 'Inconnu', ''],
    ['Capacité estimée', P?.kwh ? `${nb(P.kwh[0])} à ${nb(P.kwh[1])} kWh` : k ? `${nb(k)} kWh` : '—', r.batterie !== 'auto' ? 'votre choix' : k ? 'selon l\'usure' : 'valeur par défaut'],
    ...(p ? [['Tarif borne rapide', `${nb(p.v, 2)} €/kWh`, {reglage: 'votre choix', bornes: `tarif public ${(p.reseaux || []).join(', ')}`, suppose: 'prix moyen estimé'}[p.source] || 'selon vos factures']] : []),
    ...(p?.usage ? [['Coût moyen', `${nb(p.usage.v, 2)} €/kWh`, p.usage.lent === 100 ? 'recharge lente uniquement' : p.usage.lent === 0 ? 'recharge rapide uniquement' : `${p.usage.lent} % de recharge lente`]] : [])]);
}

// L'alerte de recharge : ce navigateur s'abonne, le serveur l'envoie. L'abonnement n'est reconnu que par son empreinte.
const PUSH = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
const abonnement = async () => PUSH ? (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription() : null;
const empreinte = async t => [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(t)))].map(o => o.toString(16).padStart(2, '0')).join('').slice(0, 16);
const b64 = o => btoa(String.fromCharCode(...new Uint8Array(o))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
// Le serveur répond pour cet appareil seulement : il ne donne ni la liste des autres, ni la clé.
const moi = async () => { const a = await abonnement().catch(() => null); return a ? `?appareil=${await empreinte(a.endpoint)}` : ''; };
function alertes() {
  const oui = E.alertes.ici && PUSH && Notification.permission === 'granted', bloque = PUSH && Notification.permission === 'denied', n = E.alertes.nombre - E.alertes.ici;
  const iphone = !PUSH && /iPhone|iPad/.test(navigator.userAgent);
  cases($('#alerte-etat'), [['Cet appareil', oui ? 'Activée' : !PUSH ? 'Indisponible' : bloque ? 'Bloquée' : 'Désactivée', iphone ? 'ajoutez la page à l\'écran d\'accueil' : !PUSH ? 'navigateur non pris en charge' : bloque ? 'notifications à autoriser dans le navigateur' : ''],
    ...(n > 0 ? [['Autres appareils', nb(n), '']] : [])]);
  $('#al-activer').hidden = !PUSH || oui || bloque; $('#al-essai').hidden = $('#al-retirer').hidden = !oui; $('#al-seul').hidden = n < 1;
}
$('#al-activer').onclick = e => agir(e.target, '#dit-alertes', async () => {
  if (await Notification.requestPermission() !== 'granted') { alertes(); throw new Error('Notifications non autorisées.'); }
  const accord = await confirmer(), {cle} = await envoyer('alerte', {action: 'preparer'}, false, accord);
  $('#dit-alertes').textContent = 'Activation en cours.';
  await navigator.serviceWorker.register('sw.js'); const {pushManager: p} = await navigator.serviceWorker.ready;
  let a = await p.getSubscription(); if (a && b64(a.options.applicationServerKey) !== cle) { await a.unsubscribe(); a = null; }      // clé d'un ancien compte
  try { a ||= await p.subscribe({userVisibleOnly: true, applicationServerKey: cle}); } catch { throw new Error('Ce navigateur refuse les notifications.'); }
  const x = await envoyer('alerte', {action: 'activer', abonnement: a.toJSON()}, false, accord); $('#dit-alertes').textContent = ''; return x; });
$('#al-essai').onclick = e => agir(e.target, '#dit-alertes', async () => { const x = await envoyer('alerte', {action: 'essayer', adresse: (await abonnement())?.endpoint}); $('#dit-alertes').textContent = 'Notification envoyée.'; return x; });
$('#al-retirer').onclick = e => agir(e.target, '#dit-alertes', async () => { const a = await abonnement(); try { return await envoyer('alerte', {action: 'retirer', adresse: a?.endpoint}); } finally { await a?.unsubscribe(); } });
$('#al-seul').onclick = e => agir(e.target, '#dit-alertes', async () => sensible('alerte', {action: 'seul', adresse: (await abonnement())?.endpoint}));

$('#f-confirmer').onsubmit = e => { e.preventDefault(); agir(e.submitter, '#dit-confirmer', async () => {
  const {accord} = await envoyer('confirmer', {mot: $('#i-confirmer').value}), r = repondre; repondre = null; $('#d-confirmer').close(); r?.oui(accord); }); };
$('#c-annuler').onclick = () => $('#d-confirmer').close();
$('#d-confirmer').onclose = () => { $('#i-confirmer').value = ''; repondre?.non(new Error('')); repondre = null; };

$('#f-entrer').onsubmit = e => { e.preventDefault(); agir(e.submitter, '#dit-entrer', async () => { await envoyer('entrer', {mot: $('#i-mot').value}); $('#i-mot').value = ''; await relire(); if (location.search === '?mesures' && E?.page) location.replace('./'); }); };
$('#f-compte').onsubmit = e => { e.preventDefault(); agir(e.submitter, '#dit-compte', async () => {
  const x = await sensible('connexion', {marque: $('[name=marque]:checked').value, pays: $('#i-pays').value, email: $('#i-email').value, mot_de_passe: $('#i-passe').value, garder: $('#i-garder').checked});
  $('#i-passe').value = ''; saisie = false; return x; }); };
$('#f-code').onsubmit = e => { e.preventDefault(); agir(e.submitter, '#dit-compte', async () => { const x = await envoyer('code', {code: $('#i-code').value}); $('#i-code').value = ''; return x; }); };
$('#f-voiture').onsubmit = e => { e.preventDefault(); agir(e.submitter, '#dit-voiture', async () => {
  const x = await sensible('reglages', {batterie: $('#i-batterie').value, kwh: $('#i-kwh').value, prix_borne: $('#i-prix').value});
  $('#i-prix').value = x.reglages.prix_borne ?? ''; $('#d-corriger').open = false; $('#dit-voiture').textContent = 'Enregistré, recalcul en cours.'; return x; }); };
$('#changer').onclick = () => { saisie = true; montrer(E); $('#i-email').focus(); };
$('#manuel').onclick = e => agir(e.target, '#dit-compte', () => sensible('manuel'));
$('#restaurer').onclick = e => agir(e.target, '#dit-compte', () => sensible('restaurer'));
$('#i-batterie').onchange = batterie;
// La copie gardée par ce navigateur pour les zones sans réseau ; avec `tout`, aussi la maison et les prix notés ici.
async function oublierIci(tout) {
  try { for (const n of await caches.keys()) await caches.delete(n); } catch { /* pas de copie */ }
  if (tout) await abonnement().then(a => a?.unsubscribe()).catch(() => {});
  if (tout) try { localStorage.clear(); sessionStorage.clear(); } catch { /* navigation privée */ }
}
const D = $('#d-sortir');
function demander() {
  const n = E.trajets || 0;
  $('#d-titre').textContent = E.relie ? 'Se déconnecter' : 'Supprimer les trajets';
  $('#d-dit').textContent = E.relie ? `Conserver vos ${pluriel(n, 'trajet')} ? Après suppression, restauration possible pendant 7 jours.` : `${pluriel(n, 'trajet')}, relevés, factures et réglages seront supprimés. Restauration possible pendant 7 jours.`;
  $('#d-garder').hidden = !E.relie; D.showModal();
}
$('#sortir').onclick = $('#purger').onclick = demander;
$('#d-annuler').onclick = () => D.close();
const quitter = (chemin, corps, tout) => e => agir(e.target, '#dit-compte', async () => { D.close(); const x = await sensible(chemin, corps); await oublierIci(tout); saisie = false; provisoire = null; if (tout) E = null; return x; });
$('#d-garder').onclick = quitter('delier', {}, false);
$('#d-effacer').onclick = quitter('effacer', {tout: true}, true);
$('#verrouiller').onclick = async () => { await oublierIci(false); await envoyer('sortir').catch(() => {}); location.reload(); };
// Pays : deviné d'après le fuseau horaire de l'ordinateur, sinon sa langue. Un repli permet de le corriger.
{ const noms = new Intl.DisplayNames(['fr'], {type: 'region'}), fuseau = {'Europe/Paris': 'FR', 'Europe/Brussels': 'BE', 'Europe/Zurich': 'CH', 'Europe/Luxembourg': 'LU', 'Europe/London': 'GB', 'Europe/Berlin': 'DE', 'Europe/Madrid': 'ES', 'Europe/Rome': 'IT', 'Europe/Amsterdam': 'NL', 'Europe/Lisbon': 'PT', 'Europe/Vienna': 'AT'}[Intl.DateTimeFormat().resolvedOptions().timeZone],
    ici = fuseau || (navigator.languages || []).map(l => (l.split('-')[1] || '').toUpperCase()).find(c => c.length === 2);
  const L = 'AT BE BG CH CY CZ DE DK EE ES FI FR GB GR HR HU IE IS IT LT LU LV MT NL NO PL PT RO SE SI SK TR MA TN DZ IL ZA AU NZ JP BR AR CL CO MX UY'.split(' ').map(c => [c, noms.of(c)]).sort((a, b) => a[1].localeCompare(b[1], 'fr'));
  $('#i-pays').append(...L.map(([c, n]) => new Option(n, c))); const nommer = () => { $('#o-pays').textContent = noms.of($('#i-pays').value); };
  $('#i-pays').value = L.some(x => x[0] === ici) ? ici : 'FR'; nommer(); $('#i-pays').onchange = nommer;
  $('.marques').onchange = e => { if (e.target.value === 'vauxhall') { $('#i-pays').value = 'GB'; nommer(); } }; }
for (const [id, quoi] of [['#i-export', 'export'], ['#i-factures', 'factures']]) $(id).onchange = e => { const f = e.target.files[0]; if (f) agir(null, '#dit-fichiers', async () => { e.target.value = ''; const x = await sensible(quoi, await f.text(), true); $('#dit-fichiers').textContent = 'Fichier importé, recalcul en cours.'; return x; }); };

async function relire() {
  const avant = E && E.page;
  try { const r = await fetch(`api/etat${await moi()}`, {cache: 'no-store'}); montrer(await r.json()); } catch { if (E) $('#suite').textContent = 'Le serveur ne répond pas.'; return; }
  if (avant === false && E.page) location.href = './';                  // les premiers trajets sont arrivés
}
relire(); setInterval(() => { if (!document.hidden) relire(); }, 4000);
