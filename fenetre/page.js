// La coque : le rail, l'accueil, le bandeau de la voix, l'assistant, les panneaux. La page demande l'état à Python et l'affiche.
'use strict';
const ETATS = { demarrage: 'La radio s\'allume...', ecoute: 'Le pilote parle...', comprehension: 'Compris, un instant...', reflexion: 'Je regarde les chiffres...' };
const AFFICHE_MS = 20000;         // rythme auquel le texte des tableaux est gardé, pour vérifier qu'il est réel
const CACHE_MS = 5000;            // fenêtre cachée par le jeu : rythme auquel l'état est relu
const DIRECT_MS = 2000;           // rythme de rafraîchissement du tableau En direct
let etat = null, page = 'accueil', ouvert = null, derniereReponse = '', depuis = 0, parole = false, roulait = false;

const texte = (el, t) => { if (el.textContent !== t) el.textContent = t; };
const cacher = (el, oui) => { if (el.hidden !== oui) el.hidden = oui; };
const abreger = (t) => (t.length <= 260 ? t : t.slice(0, 255).replace(/\s+\S*$/, '') + '…'); // le reste se lit dans « Tout ce qui s'est dit »
const RAIL = [['accueil', 'Accueil', 'maison'], ['solo', 'Courses', 'direct'], ['equipe', 'Endurance et équipe', 'pilote']];
const RAIL_BAS = [['donnees', 'Mes données', 'donnees'], ['reglages', 'Réglages', 'reglages']];
const PAR_MODE = ['direct', 'revoir', 'creer', 'preparer']; // pages ouvertes depuis Courses ou depuis Endurance et équipe
const VUES = { solo: pageSolo, equipe: pageEquipe, reglages: pageReglages, depart: pageDepart, donnees: pageDonnees, creer: pageCreer, preparer: pagePreparer, direct: pageDirect, revoir: pageRevoir };

// ---------------------------------------------------------------- navigation
async function aller(p, mode) { // mode : course (les trois dashboards calculés seuls), solo ou equipe
  if (enModif()) ACT.fini();
  if (etat?.capture && p !== page) pont().agir('volant', 'annuler_bouton', null);
  if (mode) E.mode = mode; else if (p === 'course' || (p === 'direct' && E.mode === 'solo')) { E.mode = 'course'; p = 'direct'; } else if (p === 'preparer') E.mode = solo(E.plans[E.i]) ? 'solo' : 'equipe';
  if (p === 'equipe') [EQ.pas, EQ.vers] = [EQ.vers || 'liste', null]; else EQ.msg = '';
  if (p !== page) $('page').replaceChildren(); // les graphiques de l'ancienne page n'ont plus leurs données : les redessiner bloquait le clic
  page = p; if (etat) ajuster(); R.cle = ''; R.msg = {}; E.sel = E.fiche_v = null; E.choix = false; E.avant = null; souris = null;
  const ici = PAR_MODE.includes(p) ? (E.mode === 'equipe' ? 'equipe' : 'solo') : p, lien = ([k, n, i]) => `<button data-go="${k}" ${k === ici ? 'aria-current="page"' : ''}>${ic(i)}${n}</button>`;
  $('rail').innerHTML = `<img src="icone.svg" alt="suboptimal">${RAIL.map(lien).join('')}<i></i>${RAIL_BAS.map(lien).join('')}<button id="maj-rail" data-a="maj">${ic('maj')}<span role="status"><b></b><small>Rechercher une mise à jour</small></span></button>`; cacher($('rail'), p === 'depart');
  cacher($('accueil'), p !== 'accueil'); cacher($('page'), !VUES[p]);
  const assiste = !!SUGGESTIONS[p]; cacher(document.querySelector('aside'), !assiste); $('app').className = p === 'depart' ? 'seul' : assiste ? 'assiste' : '';
  barreSalon(); E.assorti = E.libre = E.tour = null; if (tourRef()) E.ref = 'meilleur'; $('dashs').dataset.cle = ''; onglets(); if (VUES[p]) rendre(); if (assiste) discussion(); $('page').scrollTop = 0;
  if (PAGES_REGLAGES.includes(p)) await chargerReglages();
  if (p === 'solo' || p === 'equipe') await chargerCourses();
  if (p === 'preparer') await chargerPreparation();
  if (p === 'revoir') await chargerSessions();
  if (p === 'direct') await chargerDirect();
  if (p === 'accueil') await chargerRelief();
  await fournir();
  if (page === p && VUES[p]) rendre(); // on a pu changer de page pendant le chargement
  if (etat) afficher();
}
function rendre() { // redessine la page en gardant le défilement et le bouton actif
  paire = null; const P = $('page'), y = P.scrollTop, a = document.activeElement, dans = a && P.contains(a);
  const cle = dans && (a.dataset.a ? `[data-a="${a.dataset.a}"][data-v="${CSS.escape(a.dataset.v ?? '')}"]` : a.dataset.f ? `[data-f="${a.dataset.f}"]` : a.dataset.k ? `[data-k="${a.dataset.k}"]` : a.id ? '#' + a.id : ''), tableaux = [...P.querySelectorAll('.tl .tw')].map((t) => t.scrollTop), defile = Object.fromEntries(tuiles().map((t) => [t.dataset.k, t.scrollTop]));
  const vy = P.querySelector('.volet')?.scrollTop;
  P.innerHTML = VUES[page]() + ((page === 'direct' || (E.direct && heberge('direct'))) && !enModif() ? volet() : ''); disposer(); P.classList.toggle('sans-vit', !tuileVitesse()); if (vy) { const V = P.querySelector('.volet'); if (V) V.scrollTop = vy; } dessiner(); P.scrollTop = y;
  P.querySelectorAll('.tl .tw').forEach((t, i) => { if (tableaux[i]) t.scrollTop = tableaux[i]; });
  tuiles().forEach((t) => { if (defile[t.dataset.k]) t.scrollTop = defile[t.dataset.k]; });
  if (cle) P.querySelector(cle)?.focus({ preventScroll: true });
}
const enSaisie = () => $('page').contains(document.activeElement) && /^(INPUT|SELECT)$/.test(document.activeElement.tagName);

// ---------------------------------------------------------------- données
async function chargerPreparation() {
  if (rapide()) return chargerRapide();
  const P = plan(); if (!P) return;
  await chargerEssais(P);
  if (courseConnue()) E.direct = await pont().direct();
}
async function chargerRapide() {
  E.direct = courseConnue() ? await pont().direct(false) : null; E.sessions = await pont().sessions();
  const D = E.direct, nom = D?.circuit || E.sessions[0]?.circuit, cle = () => E.circuits.find((c) => c[1] === nom)?.[0];
  if (nom && !cle()) E.circuits = await pont().circuits();
  if (!cle()) { E.rapide = null; return; }
  const T = E.rapideT ?? (D?.course && D.duree_h ? +D.duree_h.toFixed(2) : plansDe(nom).at(-1)?.T ?? 2);
  await chargerEssais({ circuit: cle(), id: 'r' + Date.now() }); if (!E.prep) return; // relus à chaque ouverture : on vient peut-être de rouler
  if (E.rapide?.circuit !== cle() || E.rapide.T !== T) E.rapide = planRapide(cle(), nom, T, D?.h0 ?? 14, D?.pilote || E.prep.essais[0]?.pilote || 'Toi');
  E.rapide.id = E.prep.fraiche;
}
// E.prep.lu : ce qui était rangé à la dernière lecture. Un tour de plus, sur n'importe quelle page, et les essais sont relus.
const perime = () => !!E.prep && E.prep.lu !== etat?.lu;
async function lireEssais(P) { const lu = etat?.lu, p = await pont().preparer(P.circuit, null); if (p) Object.assign(p, { lu, fraiche: P.id }); return p; }
async function chargerEssais(P) {
  if (E.prep?.circuit === P.circuit && E.prep.fraiche === P.id) return perime() ? relireEssais() : null;
  E.prep = null; const p = await lireEssais(P); if (!p) return; E.prep = p; const L = essaisDe(P); E.ess = [L[0]?.id ?? null, L[1]?.id ?? null];
}
async function relireEssais() {
  const P = plan(); if (!P || !E.prep) return; const id = E.prep.fraiche; E.prep.lu = etat?.lu; const p = await lireEssais(P); if (!p || plan() !== P) return;
  p.fraiche = id; const suivre = E.ess[0] === essaisDe(P)[0]?.id; E.prep = p; const L = essaisDe(P);
  if (suivre || !E.ess[0]) E.ess = [L[0]?.id ?? null, L.find((e) => e.id !== L[0]?.id && (e.id === E.ess[1] || !E.ess[1]))?.id ?? L[1]?.id ?? null];
  if (courseConnue()) E.direct = await pont().direct(!rapide());
}
// La course préparée sur le circuit où il roule (sinon celle qui est ouverte), recalculée à chaque tour : l'ingénieur la connaît à la radio.
let confiee = '';
async function confier() {
  const X = etat.essais, ouvert_ = !rapide() && !E.libre && plan(), P = X ? (ouvert_ && nomCircuit(ouvert_.circuit) === X.circuit ? ouvert_ : enduranceDe(X.circuit) ?? plansDe(X.circuit).at(-1)) : page === 'preparer' ? ouvert_ : null;
  if (X?.course || (!X && !P)) return; const cle = JSON.stringify([etat.lu, P]); if (cle === confiee) return; confiee = cle;
  const p = P && await pont().preparer(P.circuit, null); await pont().preparation(p ? P.circuit : null, p ? resumeDe(P, p) : '');
}
async function assortir(P) { // le planning de la course ouverte : ses tuiles peuvent aller sur le dashboard
  if (!P) { E.assorti = null; return; }
  if (P !== E.rapide && P !== E.libre) E.i = E.plans.indexOf(P); await chargerEssais(P); E.assorti = P;
}
async function chargerSessions() {
  E.sessions = await pont().sessions();
  if (!E.sessions.some((s) => s.id === E.revId)) E.revId = ((!rapide() && E.sessions.find((s) => s.course)) || E.sessions[0])?.id ?? null; // Course : ce qu'il vient de rouler
  E.rev = E.revId && await pont().revoir(E.revId);
  if (rapide() && !E.rapide) await chargerRapide();
  E.libre = null; const s = E.sessions.find((x) => x.id === E.revId), P = rapide() ? (nomCircuit(E.rapide?.circuit) === s?.circuit ? E.rapide : null) : s && (planDe(s) || planActif(s.circuit));
  if (P || !s) return assortir(P);
  if (!E.circuits.some((c) => c[1] === s.circuit)) E.circuits = await pont().circuits(); const c = E.circuits.find((x) => x[1] === s.circuit)?.[0]; if (!c) return assortir(null);
  await chargerEssais({ circuit: c, id: 'b' + s.id }); if (E.prep) { E.libre = planRapide(c, s.circuit, 2, 14, E.rev?.pil?.[0] || 'Toi'); E.libre.id = E.prep.fraiche; } E.assorti = E.libre;
}
async function chargerDirect() {
  const D = E.direct = courseConnue() ? await pont().direct(E.mode !== 'course') : null, relais = D && D.circuit + D.blocs.filter((b) => b.etat !== 'prévu').length;
  if (relais !== E.tb.relais) Object.assign(E.tb, { relais, msg: 0, niveau: null, neufs: null, pluie: null, cible: null }); // l'arrêt est fait : les choix repartent du plan
  if (D && rapide() && nomCircuit(E.rapide?.circuit) !== D.circuit) await chargerRapide();
  await assortir(D && (rapide() ? E.rapide : planActif(D.circuit)));
}
async function chargerRelief() {
  const r = await pont().relief();
  if (page === 'accueil') $('relief-accueil').innerHTML = r ? relief(r.trace, r.v) : '';
}
const sauver = () => (rapide() ? null : pont().enregistrer_plans(E.plans));
// Ses valeurs pour ce circuit : le mode Course, qui n'a pas de planning, les retrouve, et l'usure donnée sert au plan en direct.
function garderHyp() {
  const P = plan(), net = (o) => Object.fromEntries(['tour', 'conso', 'usure'].filter((k) => o?.[k] != null).map((k) => [k, o[k]])), v = { hyp: net(P.hyp), hypEau: net(P.hypEau) };
  if (E.prep?.pneus) E.prep.pneus.regle = { ...E.prep.pneus.regle, ...v };
  sauver(); return agir(P.circuit, 'pneus', v);
}

// ---------------------------------------------------------------- boutons des tableaux
const cloner = (x) => JSON.parse(JSON.stringify(x));
function modifier(f) { const P = plan(), avant = cloner(P); if (f(P) === false) return; E.avant = avant; E.choix = false; sauver(); rendre(); }
const DUREES_D = { voie_s: [5, 180], pneus_s: [1, 120], froid_s: [0.1, 30] }; // les mêmes que stock_pneus.LIMITES
const BORNES = { tour: [40, 600], conso: [0.3, 40], usure: [0, 1], max: [0.5, 24] };
const regler = (k) => (v) => { const P = plan(), d = +v; if (hypotheses(P)[k][0] == null) return; reglagesDe(P, k)[k] = +borne(hypotheses(P)[k][0] + d, ...BORNES[k]).toFixed(4); garderHyp(); rendre(); };
// Le nombre de pneus vaut pour ce circuit : la préparation et la course en cours lisent le même.
const circuitRegle = () => (page === 'direct' && E.direct?.stock ? E.direct.stock.circuit : plan()?.circuit);
async function reglerPneus(valeurs) {
  const D = E.direct, c = circuitRegle(); if (!c) return;
  await agir(c, 'pneus', valeurs);
  if (E.prep?.circuit === c) E.prep.pneus = (await pont().preparer(c, null))?.pneus ?? E.prep.pneus;
  if (D) E.direct = await pont().direct(E.mode !== 'course');
  rendre();
}
const ACT = {
  ...ACT_TUILES, ...ACT_COURSES, ...ACT_VOITURE, ...ACT_REGLAGES, ...ACT_EQUIPE,
  creer() { E.plans.push(nouveauPlan(E.fiche)); E.i = E.plans.length - 1; sauver(); if (E.mode === 'equipe') versEtape('pilotes', plan().id); else aller('preparer'); },
  moment(v) { if (page === v) ACT.dashboard(v); else { TU.vues[v] = v; if (v === 'revoir') { E.revId = E.rev = E.filtre = null; E.foc = 0; } aller(v, 'course'); } },
  relais(v) { E.sel = E.sel === +v ? null : +v; E.choix = false; rendre(); },
  changer() { E.choix = true; rendre(); }, retour() { E.choix = false; rendre(); },
  pilote(v) { modifier((P) => { P.blocs[E.sel][0] = +v; }); },
  couper() { modifier((P) => { const [d, a, b] = P.blocs[E.sel], m = (a + b) / 2; P.blocs.splice(E.sel, 1, [d, a, m], [d, m, b]); }); },
  allonger(v) { modifier((P) => { const a = P.blocs[E.sel], b = P.blocs[E.sel + 1], t = a[2] + +v; if (t - a[1] < 0.2 || b[2] - t < 0.2) return false; a[2] = b[1] = t; }); },
  fusionner() { modifier((P) => { P.blocs[E.sel][2] = P.blocs[E.sel + 1][2]; P.blocs.splice(E.sel + 1, 1); }); },
  annuler() { if (rapide()) E.rapide = E.avant; else E.plans[E.i] = E.avant; E.avant = null; E.sel = null; sauver(); rendre(); },
  async supprimer(v, b) { // un deuxième appui confirme : le planning ne revient pas
    if (b.dataset.sur !== '1') { b.dataset.sur = '1'; b.textContent = 'Appuie encore pour confirmer'; return; }
    E.plans.splice(E.i, 1); E.i = Math.max(0, E.plans.length - 1); await sauver(); if (eq()?.salle) await relirePlans(); aller(E.mode);
  },
  'h-tour': regler('tour'), 'h-conso': regler('conso'), 'h-usure': regler('usure'), 'h-max': regler('max'),
  caler() { modifier((P) => { return calerPleins(P); }); E.sel = null; rendre(); },
  piste(v) { plan().piste = v; const L = essaisDe(plan()); E.ess = [L[0]?.id ?? null, L[1]?.id ?? null]; sauver(); rendre(); },
  mesure(v) { delete reglagesDe(plan(), v)[v]; garderHyp(); rendre(); },
  strat(v) { modifier((P) => { P.strat = +v; }); },
  'trains-tous'() { modifier((P) => { delete P.trains; }); },
  'pneus-jeu'() { reglerPneus({ total: null }); },
  'duree-mesure'(k) { reglerPneus({ [k]: null }); },
  zoom(v) { E.zoom = +v; rendre(); },
  essai(v) { // les deux essais choisis s'ouvrent aussi dans « Vitesse sur un tour », par leur meilleur tour
    if (E.ess.includes(v)) return; E.ess = [E.ess[1], v]; const [a, b] = [essai(0), essai(1)].map((e) => e && meilleurDe(e));
    if (a && b) { E.tour = a; E.ref = 't:' + b; } else if (b) { E.tour = b; E.ref = 'meilleur'; } rendre();
  },
  tour(v) { toucherTour(v); },
  async suivre() { await pont().suivre(); if (page !== 'direct' && page !== 'preparer') aller('direct'); },
  async rouler() { $('lancer').disabled = $('rouler').disabled = true; await pont().rouler(); await lire(); $('lancer').disabled = $('rouler').disabled = false; },
  maj() { const M = MAJ[etat.maj.etape], quoi = M ? M[3] : 'chercher_maj'; if (quoi) { majClic = Date.now(); agir('appli', quoi); } },
  'regler-manque'() { if (etat.manque) ouvrir(etat.manque.cle); },
  dire() { E.tb.msg++; afficher(); },
  arret(v) { E.tb.neufs = +v; rendre(); },
  niveau(v) { E.tb.niveau = borne(Math.round(niveauVise(E.direct)) + +v, 5, Math.round(E.direct.carburant.plein || 100)); rendre(); },
  pluie(v) { E.tb.pluie = v; rendre(); },
  cible(v) { E.tb.cible = borne((E.tb.cible ?? cibleDepart(E.direct)) + +v, 1, 60); rendre(); },
  perte(v) { E.foc = +v; rendre(); },
  filtre(v) { E.filtre = v === '' ? null : +v; rendre(); },
};
document.addEventListener('click', (ev) => {
  const b = ev.target.closest('[data-go],[data-a],[data-ouvrir],[data-dem],[data-rep]'); if (!b) return enModif() ? null : toucherGraphique(ev);
  const d = b.dataset;
  if (d.go) aller(d.go); else if (d.ouvrir) ouvrir(d.ouvrir); else if (d.dem) demander(d.dem); else if (d.rep) repondre(d.rep === '1'); else ACT[d.a]?.(d.v, b);
});
$('page').addEventListener('keydown', (ev) => {
  if ((ev.key === 'Enter' || ev.key === ' ') && ev.target.matches('tr[data-a]')) { ev.preventDefault(); ev.target.click(); }
  if (ev.key === 'Enter' && ev.target.id === 'nv') ACT['pilote-plus']();
  if (ev.key === 'Enter' && ev.target.id === 'eq-nom') ACT['eq-nommer']();
  if (ev.key === 'Enter' && ev.target.id === 'eq-code') ACT['eq-rejoindre']();
  if (ev.key === 'Enter' && ev.target.dataset.f?.match(/^(h|pneus)-/)) ev.target.blur(); // « change » part tout seul
});
$('page').addEventListener('input', (ev) => { if (ev.target.id === 'eq-nom') EQ.nom = ev.target.value; if (ev.target.id === 'eq-code') EQ.lien = ev.target.value; }); // la page peut se redessiner sans perdre ce qui est tapé
$('page').addEventListener('change', async (ev) => {
  const f = ev.target.dataset.f, v = ev.target.value; if (!f) return;
  if (f === 'eq-salle') { ev.target.blur(); agirEquipe('ouvrir', v); return; }
  if (f === 'ref' || f === 'tour') { ev.target.blur(); if (f === 'tour') montrer(v || null, tourRef() === v ? 'meilleur' : E.ref); else montrer(E.tour, v); return; }
  if (f === 'duree-rapide') { E.rapideT = +v; E.sel = E.avant = null; chargerRapide().then(rendre); return; }
  if (f.startsWith('pneus-')) { const k = f.slice(6), n = k in DUREES_D ? parseFloat(v.replace(',', '.')) : parseInt(v, 10); ev.target.blur(); await reglerPneus({ [k]: Number.isFinite(n) ? borne(n, ...(DUREES_D[k] || [0, 200])) : null }); return; }
  if (f.startsWith('h-')) { // une hypothèse écrite à la main : 1:25,7 ; 85,7 ; 2,45 ; 3 h 30
    const k = f.slice(2), m = /^\D*(\d+(?:[.,]\d+)?)\s*(?:[:hH]\s*(\d+(?:[.,]\d+)?)?)?/.exec(v), n = (x) => +String(x).replace(',', '.'), P = plan();
    if (m) { const x = m[2] ? n(m[1]) * (k === 'max' ? 1 : 60) + n(m[2]) / (k === 'max' ? 60 : 1) : n(m[1]); reglagesDe(P, k)[k] = +borne(x, ...BORNES[k]).toFixed(4); garderHyp(); }
    ev.target.blur(); rendre(); return;
  }
  if (f === 'quand') { plan().jour = v; sauver(); return; }
  E.fiche[f] = v; if (ev.target.tagName === 'SELECT') rendre();
});
$('page').addEventListener('pointermove', (ev) => { souris = { clientX: ev.clientX, clientY: ev.clientY }; survol(souris); });
$('page').addEventListener('pointerleave', () => { souris = null; survol({ clientX: -1, clientY: -1 }); });

// ---------------------------------------------------------------- assistant de la page
const SUGGESTIONS = {
  preparer: ['Équilibre le temps de volant', 'Quelle stratégie de pneus ?', 'Et si l\'énergie monte de 5 % ?'],
  direct: ['On s\'arrête quand ?', 'On garde les pneus ?', 'Qui menace notre place ?'],
  revoir: ['Où a-t-on perdu le plus ?', 'Qui a été le plus régulier ?', 'Quoi travailler en premier ?'],
};
const TITRES = { preparer: ['Stratège, préparation', 'Il voit ton planning, tes hypothèses et tes essais.'], direct: ['Stratège, en direct', 'Il voit la course telle qu\'elle est à l\'instant.'], revoir: ['Stratège, retour de course', 'Il voit la session affichée.'] };
const fils = { preparer: [], direct: [], revoir: [] }; // {q: 'u' | 'a' | 'p', t, fait, action}
let attendue = null; // demande en cours : {id, page, m}
const proposition = (a) => { // ce que l'assistant propose, en clair, ou null s'il ne colle pas au planning
  const P = plan(); if (!P && !a.donnees) return null;
  if (a.echange) { const [i, j] = a.echange.map((x) => P.blocs[x - 1]); return i && j ? `Échanger les relais ${a.echange[0]} (${P.pil[i[0]]}) et ${a.echange[1]} (${P.pil[j[0]]})` : null; }
  if (a.pilote) { const b = P.blocs[a.pilote[0] - 1]; return b && P.pil.includes(a.pilote[1]) ? `Mettre ${a.pilote[1]} sur le relais ${a.pilote[0]}, à la place de ${P.pil[b[0]]}` : null; }
  if (a.donnees) return donnable(a.donnees) ? 'Régler : ' + direDonnees(a.donnees) : null;
  const K = E.prep && calcul(P), x = a.arrets ?? a.strategie ?? a.trains;
  if (a.arrets != null) return K && planCale(P, x + 1) ? `Refaire le planning avec ${x} arrêt${s_(x)}` : null;
  if (a.strategie != null) return K?.R[x - 1] && !K.R[x - 1].manque ? `Prendre la stratégie « ${K.R[x - 1].nom} »` : null;
  if (a.trains != null) return K && !auMouille(P) ? `Monter ${x} train${s_(x)} de pneus au plus` : null;
  if (a.relais) return planDonne(P, a.relais) ? 'Nouveau planning : ' + a.relais.map(([n, h]) => `${n} ${duree(h)}`).join(', ') : null;
  const n = { tour: ['Tour moyen', (v) => tps(v)], conso: ['Énergie par tour', (v) => fr(v, 2)], usure: ['Usure par tour', (v) => fr(v, 3) + ' s'] };
  return 'Régler : ' + Object.entries(a.hypothese).map(([k, v]) => `${n[k][0]} ${n[k][1](v)}`).join(', ');
};
// Un planning entier, [pilote, heures] : il doit couvrir la course, à un quart d'heure près.
function planDonne(P, L) {
  const S = L.reduce((s, [, h]) => s + h, 0); if (Math.abs(S - P.T) > 0.25 || L.some(([n]) => !P.pil.includes(n))) return null;
  let t = 0; return L.map(([n, h]) => { const a = t; t += h * P.T / S; return [P.pil.indexOf(n), a, t]; });
}
function appliquer(a) {
  if (a.donnees) return void donner_(a.donnees).then((r) => { const m = fils[page].findLast((x) => x.action === a); if (m) { m.retour = r; discussion(); } });
  modifier((P) => {
    if (a.echange) { const [i, j] = a.echange; [P.blocs[i - 1][0], P.blocs[j - 1][0]] = [P.blocs[j - 1][0], P.blocs[i - 1][0]]; }
    else if (a.arrets != null) P.blocs = planCale(P, a.arrets + 1).P.blocs;
    else if (a.strategie != null) P.strat = a.strategie - 1;
    else if (a.trains != null) { P.trains = a.trains; P.strat = 3; }
    else if (a.relais) P.blocs = planDonne(P, a.relais);
    else if (a.pilote) P.blocs[a.pilote[0] - 1][0] = P.pil.indexOf(a.pilote[1]);
    else Object.entries(a.hypothese).forEach(([k, v]) => { reglagesDe(P, k)[k] = v; });
  });
  if (a.arrets != null || a.relais) E.sel = null;
  if (a.hypothese) garderHyp();
}
// Ce que l'utilisateur vient de donner à l'assistant : l'écran change aussitôt. Renvoie ce qu'il y avait avant, pour « Annuler ».
const DONNEES = { tour: ['Tour moyen', (v) => tps(v)], conso: ['Énergie par tour', (v) => fr(v, 2)], usure: ['Usure par tour', (v) => fr(v, 3) + ' s'], max: ['Volant maximum', (v) => duree(v)],
  total: ['Pneus pour la course', String], avant: ['Pneus montés avant la course', String], voie_s: ['Voie des stands', (v) => fr(v) + ' s'], pneus_s: ['Changer quatre pneus', (v) => fr(v) + ' s'], froid_s: ['Pneus froids', (v) => fr(v) + ' s'] };
const surPlan = (d) => Object.keys(d).some((k) => k in BORNES);
const direDonnees = (d, P = plan()) => Object.entries(d).filter(([k]) => k !== 'piste').map(([k, v]) => `${DONNEES[k][0]}${k in BORNES && k !== 'max' ? ((d.piste || P?.piste) === 'pluie' ? ' sous la pluie' : ' au sec') : ''} : ${v == null ? 'effacé' : DONNEES[k][1](v)}`).join(', ');
async function donner_(d) {
  const P = plan(), eau = (d.piste || P?.piste) === 'pluie', regles = {}, avant = {}, connus = reglesDe(page === 'direct' ? E.direct : null);
  for (const [k, v] of Object.entries(d)) {
    if (k === 'piste') continue;
    if (k in BORNES) { const R_ = k === 'max' || !eau ? P.hyp : (P.hypEau ??= {}); avant[k] = R_[k] ?? null; if (v == null) delete R_[k]; else R_[k] = v; } else { avant[k] = connus[k] ?? null; regles[k] = v; }
  }
  if (surPlan(d)) { avant.piste = eau ? 'pluie' : 'sec'; if ((P.piste === 'pluie') !== eau) { P.piste = avant.piste; const L = essaisDe(P); E.ess = [L[0]?.id ?? null, L[1]?.id ?? null]; } await garderHyp(); }
  if (Object.keys(regles).length) await reglerPneus(regles); else rendre();
  return { d: avant, plan: surPlan(d) ? P.id : null, circuit: circuitRegle() };
}
const donnable = (d) => (surPlan(d) ? !!plan() && !!E.prep : !!circuitRegle());
async function noter(F, action) { // dit par l'utilisateur : fait tout de suite ; sinon l'assistant propose
  const m = { q: 'p', t: direDonnees(action.donnees), fait: 'C\'est à l\'écran.' }; m.retour = await donner_(action.donnees); F.push(m); discussion();
}
async function annulerDonnees(m) {
  const r = m.retour; m.retour = null;
  if (r.circuit !== circuitRegle() || (r.plan && r.plan !== plan()?.id)) m.fait = 'Rouvre cette course pour l\'annuler à la main.'; else { await donner_(r.d); m.fait = 'Annulé.'; }
  discussion();
}
function discussion() {
  const F = fils[page], z = $('fil'); [$('ti').textContent, $('vu').textContent] = TITRES[page];
  z.replaceChildren(...(F.length ? F : [{ q: 'a', t: page === 'revoir' ? 'Pose-moi une question sur ce que tu vois.' : 'Pose-moi une question, ou donne-moi une donnée qui manque : ton nombre de pneus, ton temps au tour, ton énergie par tour... Je la mets à l\'écran.' }]).map((m) => {
    const e = document.createElement('div');
    if (m.q === 'p') { e.className = 'p' + (m.fait ? ' fini' : ''); const b = document.createElement('b'); b.textContent = m.t; e.append(b); if (m.fait) { e.append(m.fait); if (m.retour) { const x = document.createElement('button'); x.textContent = 'Annuler'; x.onclick = () => annulerDonnees(m); e.append(' ', x); } } else for (const [t, v] of [['Appliquer', '1'], ['Non merci', '0']]) { const x = document.createElement('button'); x.textContent = t; x.dataset.rep = v; e.append(x); } }
    else { e.className = m.q === 'u' ? 'u' : m.rate ? 'err' : ''; e.textContent = m.t || 'Je regarde...'; }
    return e;
  }));
  z.scrollTop = z.scrollHeight;
  $('sug').replaceChildren(...SUGGESTIONS[page].map((t) => { const b = document.createElement('button'); b.type = 'button'; b.className = 'bt'; b.textContent = t; b.dataset.dem = t; b.disabled = !!attendue; return b; }));
}
async function demander(q) {
  if (attendue || !fils[page]) return;
  const p = page, F = fils[p]; F.forEach((m) => { if (m.q === 'p' && !m.fait) m.fait = 'Laissé de côté.'; });
  const avant = F.filter((x) => x.t && x.q !== 'p').slice(-4).map((x) => `${x.q === 'u' ? 'Lui' : 'Toi'} : ${x.t}`).join('\n'), m = { q: 'a', t: '' }; F.push({ q: 'u', t: q }, m); attendue = { id: -1, page: p, m }; discussion();
  const id = await pont().demander(p, q, (p === 'preparer' ? resumePreparer() : p === 'direct' ? resumeDirect() : '') + (avant ? '\n\nVOS DERNIERS MESSAGES :\n' + avant : ''));
  if (id == null) { m.t = 'Je finis déjà une autre réponse. Redemande dans un instant.'; attendue = null; discussion(); } else attendue.id = id;
}
function suivreReponse() {
  const d = etat.demande; if (!attendue || !d || d.id !== attendue.id) return;
  const { m, page: p } = attendue, change = m.t !== d.texte || d.fini; m.t = d.texte; m.rate = d.erreur;
  if (d.fini) { attendue = null; const la = page === p, t = d.action && la && proposition(d.action); if (d.action?.donnees && !t) fils[p].push({ q: 'a', rate: true, t: 'Je n\'ai rien changé : ouvre d\'abord la course concernée, puis redis-le-moi.' }); else if (t && d.dite) noter(fils[p], d.action); else if (t) fils[p].push({ q: 'p', t, action: d.action }); else if (d.action && la) fils[p].push({ q: 'a', rate: true, t: 'Je n\'ai rien changé : ce plan n\'est pas possible avec ton autonomie, tes pneus ou la durée de la course.' }); }
  if (change && page === p) discussion();
}
function repondre(oui) { const m = fils[page].find((x) => x.q === 'p' && !x.fait); if (!m) return; m.fait = oui ? 'C\'est fait.' : 'Laissé de côté.'; if (oui && proposition(m.action)) appliquer(m.action); discussion(); }
$('nom-dash').addEventListener('input', () => { const P = perso(); if (P) { P.nom = $('nom-dash').value.trim() || 'Mon dashboard'; garderPerso(); onglets(); } });
$('poser').addEventListener('submit', (ev) => { ev.preventDefault(); const q = $('q').value.trim(); if (q && !attendue) { $('q').value = ''; demander(q); } });

// ---------------------------------------------------------------- accueil et bandeau de la voix
function afficher() {
  const roule = etat.radio !== 'arret';
  if (roule !== roulait) { roulait = roule; if (roule && page === 'accueil') aller('course'); }
  annoncerMaj(roule);
  if (page === 'accueil') avantDeRouler(roule);
  bandeau(roule);
  suivreReponse(); vivants();
  ajuster();
}
const nTours = (n) => `${n} tour${n > 1 ? 's' : ''} propre${n > 1 ? 's' : ''}`;
function phraseEssais(e) { // ce que l'appli garde pendant qu'il roule, et ce qu'elle savait déjà
  if (!e) return 'J\'enregistre tout seul dès que tu roules.';
  const avant = e.avant ? ` Je connaissais déjà ${nTours(e.avant)} ici avec cette voiture.` : '';
  return e.course ? `Course à ${e.circuit}.${e.avant ? ` Je m'appuie sur ${nTours(e.avant)} déjà roulés ici.` : ' Aucun essai enregistré ici avec cette voiture.'}`
    : `J'enregistre à ${e.circuit} : ${nTours(e.tours)}${e.tours ? ', gardé' + (e.tours > 1 ? 's' : '') + ' pour la course' : ' pour l\'instant'}.${avant}`;
}
// La mise à jour : un bouton en bas du rail, sur toutes les pages. Orange dès qu'une nouvelle version existe.
const MAJ = { // étape : [bouton du rail, phrase de l'accueil, bouton de l'accueil, action]
  attente: ['Version # : ferme LMU', 'est sortie. Ferme LMU et la radio, je la télécharge.', 'Réessayer', 'chercher_maj'],
  telechargement: ['Version # : % %', 'se télécharge : % %.', '', ''],
  echec: ['Version # : réessayer', 'est sortie, mais le téléchargement a échoué.', 'Réessayer', 'chercher_maj'],
  prete: ['Redémarrer pour la version #', 'est prête. L\'appli se ferme, se met à jour et se rouvre.', 'Redémarrer maintenant', 'installer_maj'],
  ratee: ['Installer la version #', 'n\'a pas pu s\'installer toute seule.', 'Réessayer', 'installer_maj'],
  a_la_main: ['Télécharger la version #', 'est sortie.', 'Télécharger', 'page_maj'],
};
const MAJ_CHERCHE_MS = 1000; let majClic = 0; // « Je cherche... » reste lisible même quand la réponse est immédiate
function annoncerMaj(roule) {
  const m = etat.maj, M = MAJ[m.etape], mots = (t) => t.replace('#', m.version).replace('%', m.pct), b = $('maj-rail');
  const cherche = !M && (m.etape === 'recherche' || Date.now() - majClic < MAJ_CHERCHE_MS), ok = !M && !cherche && m.etape === 'a_jour';
  if (b) {
    b.classList.toggle('neuf', !!M); b.classList.toggle('ok', ok);
    texte(b.querySelector('b'), M ? mots(M[0]) : cherche ? 'Je cherche...' : ok ? `À jour ${etat.version}` : m.etape === 'hors_ligne' ? 'Pas de réponse' : `Version ${etat.version}`);
    cacher(b.querySelector('small'), !!M || cherche);
  }
  const dit = M ? `La version ${m.version} ${mots(M[1])}` : `${m.faite ? 'Mise à jour faite. ' : ''}Version ${etat.version}${ok ? ', tu es à jour.' : m.etape === 'hors_ligne' ? '. Impossible de vérifier s\'il y en a une plus récente.' : '.'}`;
  cacher($('maj'), roule); $('maj').classList.toggle('neuf', !!M); if ($('maj').hidden) return;
  texte($('maj').firstElementChild, dit); const bouton = $('maj').lastElementChild; cacher(bouton, !M?.[2]); texte(bouton, M?.[2] || '');
}
function avantDeRouler(roule) {
  const attente = etat.lampes.some((l) => l.attente), m = etat.capture ? { titre: 'Appuie sur ton volant.', aide: 'Ou sur une touche du clavier. Je la retiens.' } : etat.manque;
  texte($('titre'), roule ? 'Je suis à la radio.' : m ? m.titre : attente ? 'Je vérifie tout.' : 'Je suis prêt.');
  texte($('aide'), roule ? '' : m ? m.aide : attente ? '' : 'Je te parle dès que tu roules.');
  cacher($('regler'), roule || !(m && m.bouton));
  if (m && m.bouton) { texte($('regler'), m.bouton); $('regler').onclick = () => (m.action === 'ouvrir' ? ouvrir(m.cle) : agir(m.cle, m.action)); }
  $('rouler').className = m && !roule ? 'sec' : 'go'; texte($('rouler'), roule ? 'Voir la course en direct' : m ? 'Rouler quand même' : 'Prendre la piste');
  cacher($('suivre'), roule); texte($('suivre'), etat.suivi ? 'Arrêter de suivre' : 'Suivre sans la voix');
  cacher($('essais'), !etat.suivi); if (etat.suivi) texte($('essais'), phraseEssais(etat.essais));
  const cle = JSON.stringify(etat.lampes); if ($('lampes').dataset.cle === cle) return; $('lampes').dataset.cle = cle;
  const actif = document.activeElement?.dataset?.ouvrir;
  $('lampes').innerHTML = etat.lampes.map((l) => `<button data-ouvrir="${l.cle}" class="${l.ok ? '' : l.attente ? 'a' : 'n'}" title="${esc(l.texte)}"><b>${esc(l.nom)}</b><span>${l.ok ? 'Prêt' : l.attente ? 'Je vérifie' : 'À régler'}</span><small>${esc(l.texte)}</small></button>`).join('');
  if (actif) $('lampes').querySelector(`[data-ouvrir="${actif}"]`)?.focus();
}
// En haut d'En direct, pour celui qui regarde l'écran : le pilote, lui, n'a que la voix. Radio allumée, le bandeau montre
// ce que l'ingénieur vient de lui dire ; radio éteinte, une phrase qu'un équipier peut lui dire lui-même.
const ilYa = (ms) => { const s = Math.floor(ms / 10000) * 10; return s < 10 ? 'à l\'instant' : s < 60 ? `il y a ${s} s` : `il y a ${Math.floor(s / 60)} min`; };
function suitPlan() { // Préparation : ce que ses tours changent au plan affiché
  const X = etat.essais, P = plan(), la = P && nomCircuit(P.circuit);
  if (!X) return 'Prends la piste quand tu veux, même avant la course : ton ingénieur te répond et tes tours mettent ce plan à jour.';
  if (la && la !== X.circuit) return `Tu roules à ${X.circuit}. Ce plan est pour ${la} : il ne bouge pas.`;
  if (X.course) return 'Course en cours. Le plan suit tes tours.';
  if (X.qualif) return 'Qualification : tes tours rapides ne changent pas le plan de course.';
  return `${X.tours ? nTours(X.tours) + ' dans cette session' : 'Je suis tes tours'}. Le plan se recalcule tout seul, dès trois tours propres dans un relais.`;
}
function bandeau(roule) {
  const D = E.direct, V = !roule && !etat.erreur && !D?.source?.moi && D?.voix, prepa = page === 'preparer'; // la radio de l'équipier qui conduit
  if (V && page !== 'preparer') {
    cacher($('voix'), page !== 'direct'); texte($('qui'), V.qui || 'Ingénieur'); texte($('quand'), ilYa((V.age + (eq()?.source?.age || 0)) * 1000)); texte($('question'), V.question ? `« ${V.question} »` : ''); texte($('dit'), abreger(V.dit));
    for (const b of ['suivante', 'parler', 'ouvrir-journal', 'arreter', 'regler-manque', 'suivre-ici', 'lancer']) cacher($(b), true); derniereReponse = ''; return;
  }
  const dit = etat.erreur || etat.reponse, phrases = (!roule && !prepa && D?.dire) || [];
  if (dit !== derniereReponse) { derniereReponse = dit; depuis = Date.now(); }
  cacher($('voix'), !(prepa || page === 'direct') || enModif()); if ($('voix').hidden) return;
  const voix = roule || !!etat.erreur, occupe = ETATS[etat.radio], parle = voix && dit && !occupe, m = !roule && !D && etat.manque;
  texte($('qui'), !voix ? (phrases.length ? 'À dire au pilote' : m ? 'Avant de rouler' : prepa ? 'Préparation' : 'Prêt') : parle ? (etat.erreur ? 'Problème' : etat.qui || 'Ingénieur') : 'À la radio');
  texte($('quand'), parle ? ilYa(Date.now() - depuis) : '');
  texte($('question'), roule && etat.question ? `« ${etat.question} »` : roule && prepa ? suitPlan() : '');
  texte($('dit'), !voix ? (phrases[E.tb.msg % phrases.length] ?? (!prepa && !D && eq()?.salle && !etat.suivi ? 'Personne de l\'équipe n\'est en piste. La course apparaît ici dès que l\'un de vous roule.' : m ? `${m.titre} ${m.aide}` : prepa ? suitPlan() : etat.suivi ? 'J\'écoute le jeu. Les chiffres arrivent dès que ta voiture est en piste.' : 'Lance la radio, puis prends la piste. Tout se remplit tout seul.')) : parle ? abreger(dit) : occupe || 'Prêt. Le pilote parle avec le bouton de son volant.');
  cacher($('suivante'), voix || phrases.length < 2); cacher($('regler-manque'), !m); cacher($('suivre-ici'), roule || etat.suivi || (prepa && !plan())); cacher($('lancer'), roule);
  $('parler').classList.toggle('on', etat.radio === 'ecoute'); texte($('parler'), etat.radio === 'ecoute' ? 'J’écoute...' : 'Parler');
  cacher($('parler'), !roule); $('parler').disabled = etat.radio === 'demarrage'; cacher($('ouvrir-journal'), !roule); cacher($('arreter'), !roule);
}

// ---------------------------------------------------------------- fenêtre par-dessus la page : la radio, ou ce que l'ingénieur reçoit
async function remplir() {
  const recu = ouvert === 'recu'; texte($('p-titre'), recu ? 'Ce que l\'ingénieur reçoit' : 'À la radio');
  const noms = { pilote: 'Toi', inge: 'Ingénieur', annonce: 'Ingénieur', strategie: 'Stratège', annonce_strategie: 'Stratège', erreur: 'Problème', info: 'Appli' };
  const L = recu ? await pont().recu() : (await pont().journal()).reverse(), li = (c, nom, t) => `<li class="${c}"><b>${esc(nom)} </b>${esc(t)}</li>`;
  const html = !L ? '<li class="info">Je ne suis aucune course. Prends la piste, puis reviens ici.</li>' : recu ? L.map((r) => li(r.alerte ? 'erreur' : '', r.titre, '\n' + r.lignes.join('\n'))).join('')
    : L.map(([, genre, t]) => li(genre, noms[genre] || genre, t)).join('') || '<li class="info">Personne n\'a encore parlé.</li>';
  if ($('p-journal').dataset.cle !== html) { $('p-journal').dataset.cle = html; $('p-journal').innerHTML = html; }
}

// ---------------------------------------------------------------- parler : bouton à l'écran ou barre d'espace
function parler(oui) { if (oui !== parole) { parole = oui; pont().parler(oui); } }
$('parler').addEventListener('pointerdown', (ev) => { $('parler').setPointerCapture(ev.pointerId); parler(true); });
for (const fin of ['pointerup', 'pointercancel']) $('parler').addEventListener(fin, () => parler(false));
const ecrit = (el) => /^(INPUT|SELECT|TEXTAREA|BUTTON|SUMMARY|TR)$/.test(el.tagName) && el.id !== 'parler';
addEventListener('keydown', (ev) => {
  if (ev.code !== 'Space' || !etat || etat.radio === 'arret' || $('panneau').open || ecrit(ev.target)) return;
  ev.preventDefault(); parler(true);
});
addEventListener('keyup', (ev) => { if (ev.code === 'Space' && parole) { ev.preventDefault(); parler(false); } });
addEventListener('blur', () => parler(false)); // fenêtre quittée touche enfoncée : on ne laisse pas la radio ouverte

$('rouler').onclick = () => { if (etat?.radio !== 'arret') return aller('course'); $('rouler').blur(); ACT.rouler(); };
$('suivre').onclick = async () => { if (etat?.suivi) { await pont().ne_plus_suivre(); lire(); } else { E.mode = 'course'; ACT.suivre(); } };
$('arreter').onclick = async () => { await pont().arreter(); lire(); };
$('ouvrir-journal').onclick = () => ouvrir('journal');
$('p-fermer').onclick = () => $('panneau').close();

async function lire() {
  etat = await pont().etat();
  afficher();
  if ($('panneau').open) await remplir();
}
// Garde ce que l'utilisateur lit : le texte de chaque tuile, tel qu'il est à l'écran. Python le range dans le carnet.
let prochainAffiche = 0, dejaAffiche = '';
function garderAffichage() {
  if (!MOMENTS[page] || Date.now() < prochainAffiche || enModif() || TU.geste || RL.geste) return;
  const bandeau = $('page').querySelector('.kp'), T = Object.fromEntries(tuiles().filter((e) => !e.hidden).map((e) => [e.dataset.k, e.innerText]));
  if (!bandeau) return;
  T.bandeau = bandeau.innerText;
  const cle = page + JSON.stringify(T); if (cle === dejaAffiche) return;
  prochainAffiche = Date.now() + AFFICHE_MS; dejaAffiche = cle;
  pont().affiche(page, vue(), page === 'direct' ? E.direct?.lu ?? null : null, T);
}

let prochainDirect = 0, prochainCache = 0;
async function boucle() {
  try {
    if (document.hidden && Date.now() > prochainCache) { prochainCache = Date.now() + CACHE_MS; etat = await pont().etat(); } // le jeu est devant : le plan se recalcule quand même
    await confier();
    if (!document.hidden) {
      await lire(); await suivreEquipe(); await suivreReglages();
      const p = page; if ((p === 'direct' || ((p === 'solo' || p === 'equipe') && (courseConnue() || E.direct) && !document.querySelector('#page [data-sur="1"]'))) && Date.now() > prochainDirect && !enSaisie() && !TU.geste && !RL.geste) { prochainDirect = Date.now() + DIRECT_MS; await (p === 'direct' ? chargerDirect() : chargerCourses()); if (page === p && !TU.geste && !RL.geste) { rendre(); garderAffichage(); } }
      else if (p !== 'direct' && MOMENTS[p] && heberge('direct') && courseConnue() && Date.now() > prochainDirect && !enSaisie() && !TU.geste && !RL.geste && !enModif()) { prochainDirect = Date.now() + DIRECT_MS; const d = await pont().direct(!rapide()); if (page === p && !enSaisie() && !TU.geste && !RL.geste) { E.direct = d; rendre(); } } // des tuiles du direct sur un autre dashboard : elles vivent aussi
      else if (p === 'preparer' && etat.suivi && !enSaisie() && !TU.geste && !RL.geste && !enModif() && perime()) { await relireEssais(); if (page === p && !enSaisie() && !RL.geste) rendre(); } // un tour de plus : tout se met à jour
      else if (page !== 'direct') garderAffichage();
    } else if (page === 'direct' && etat?.suivi && Date.now() > prochainAffiche && !enModif()) { // fenêtre cachée par le jeu : on garde quand même ce qu'elle montrerait
      await chargerDirect(); if (page === 'direct') { rendre(); garderAffichage(); }
    }
  } catch (err) { console.error(err); }
  setTimeout(boucle, 150);
}
// Les dashboards gardent la même disposition (celle d'un grand écran) dès 1500 px de large : tout rapetisse un peu, rien ne passe à la ligne.
const GRAND = 1900, PETIT = 1500;
function ajuster() {
  const t = +etat.taille || 1, l = innerWidth / t, reduit = l < GRAND && l >= PETIT && t <= 1 && !!MOMENTS[page], r = document.documentElement, z = String(reduit ? +(innerWidth / GRAND).toFixed(3) : t);
  const grand = l >= GRAND || reduit; if (r.style.zoom === z && r.classList.contains('grand') === grand) return;
  r.style.zoom = z; r.classList.toggle('grand', grand); dessiner();
}
let redim; addEventListener('resize', () => { clearTimeout(redim); redim = setTimeout(() => { ajuster(); dessiner(); }, 80); });
async function demarrer() {
  [E.circuits, E.plans, TU.pages, TU.perso] = [await pont().circuits(), await pont().plans(), await pont().dispositions(), await pont().dashboards()]; E.i = Math.max(0, E.plans.length - 1);
  etat = await pont().etat(); await aller(etat.regle ? 'accueil' : 'depart'); boucle();
  document.fonts?.ready.then(dessiner);
}
window.pywebview?.api?.etat ? demarrer() : addEventListener('pywebviewready', demarrer, { once: true });
