// La coque : le rail, l'accueil, le bandeau de la voix, l'assistant, les panneaux. La page demande l'état à Python et l'affiche.
'use strict';
const ETATS = { demarrage: 'La radio s\'allume...', ecoute: 'Le pilote parle...', comprehension: 'Compris, un instant...', reflexion: 'Je regarde les chiffres...' };
const AFFICHE_MS = 20000;         // rythme auquel le texte des tableaux est gardé, pour vérifier qu'il est réel
const DIRECT_MS = 2000;           // rythme de rafraîchissement du tableau En direct
let etat = null, page = 'accueil', ouvert = null, derniereReponse = '', depuis = 0, parole = false, roulait = false;

const texte = (el, t) => { if (el.textContent !== t) el.textContent = t; };
const cacher = (el, oui) => { if (el.hidden !== oui) el.hidden = oui; };
const abreger = (t) => (t.length <= 260 ? t : t.slice(0, 255).replace(/\s+\S*$/, '') + '…'); // le reste se lit dans « Tout ce qui s'est dit »
const RAIL = [['accueil', 'Accueil', 'maison'], ['courses', 'Courses', 'plan'], ['equipe', 'Équipe', 'pilote']];
const VUES = { courses: pageCourses, creer: pageCreer, preparer: pagePreparer, direct: pageDirect, revoir: pageRevoir, equipe: pageEquipe };

// ---------------------------------------------------------------- navigation
async function aller(p) {
  if (enModif()) ACT.fini();
  page = p; E.sel = null; E.choix = false; E.avant = null; souris = null;
  $('rail').innerHTML = RAIL.map(([k, n, i]) => `<button data-go="${k}" ${k === (p === 'accueil' || p === 'equipe' ? p : 'courses') ? 'aria-current="page"' : ''}>${ic(i)}${n}</button>`).join('') + `<button class="fin" data-ouvrir="donnees">${ic('donnees')}Mes données</button><button data-ouvrir="reglages">${ic('reglages')}Réglages</button>`;
  cacher($('accueil'), p !== 'accueil'); cacher($('page'), !VUES[p]);
  const assiste = !!SUGGESTIONS[p]; cacher(document.querySelector('aside'), !assiste); $('app').className = assiste ? 'assiste' : '';
  E.assorti = null; $('dashs').dataset.cle = ''; onglets(); if (VUES[p]) rendre(); if (assiste) discussion(); $('page').scrollTop = 0;
  if (p === 'courses') await chargerCourses();
  if (p === 'preparer') await chargerPreparation();
  if (p === 'revoir') await chargerSessions();
  if (p === 'direct') await chargerDirect();
  if (p === 'accueil') await chargerRelief();
  if (page === p && VUES[p]) rendre(); // on a pu changer de page pendant le chargement
  if (etat) afficher();
}
function rendre() { // redessine la page en gardant le défilement et le bouton actif
  const P = $('page'), y = P.scrollTop, a = document.activeElement, dans = a && P.contains(a);
  const cle = dans && (a.dataset.a ? `[data-a="${a.dataset.a}"][data-v="${CSS.escape(a.dataset.v ?? '')}"]` : a.dataset.f ? `[data-f="${a.dataset.f}"]` : a.dataset.k ? `[data-k="${a.dataset.k}"]` : a.id ? '#' + a.id : ''), tableaux = [...P.querySelectorAll('.tl .tw')].map((t) => t.scrollTop), defile = Object.fromEntries(tuiles().map((t) => [t.dataset.k, t.scrollTop]));
  P.innerHTML = VUES[page](); disposer(); dessiner(); P.scrollTop = y;
  P.querySelectorAll('.tl .tw').forEach((t, i) => { if (tableaux[i]) t.scrollTop = tableaux[i]; });
  tuiles().forEach((t) => { if (defile[t.dataset.k]) t.scrollTop = defile[t.dataset.k]; });
  if (cle) P.querySelector(cle)?.focus({ preventScroll: true });
}
const enSaisie = () => $('page').contains(document.activeElement) && /^(INPUT|SELECT)$/.test(document.activeElement.tagName);

// ---------------------------------------------------------------- données
async function chargerPreparation() {
  const P = plan(); if (!P) return;
  await chargerEssais(P);
  if (courseConnue()) E.direct = await pont().direct();
}
async function chargerEssais(P) {
  if (E.prep?.circuit !== P.circuit || E.prep.fraiche !== P.id) { E.prep = null; const p = await pont().preparer(P.circuit, null); if (!p) return; p.fraiche = P.id; E.prep = p; E.ess = [p.essais[0]?.id ?? null, p.essais[1]?.id ?? null]; }
}
async function assortir(P) { // le planning de la course ouverte : ses tuiles peuvent aller sur le dashboard
  if (!P) { E.assorti = null; return; }
  E.i = E.plans.indexOf(P); await chargerEssais(P); E.assorti = P;
}
async function chargerSessions() {
  E.sessions = await pont().sessions();
  if (!E.sessions.some((s) => s.id === E.revId)) E.revId = (E.sessions.find((s) => s.course) || E.sessions[0])?.id ?? null;
  E.rev = E.revId && await pont().revoir(E.revId);
  const s = E.sessions.find((x) => x.id === E.revId); await assortir(s && (planDe(s) || plansDe(s.circuit).at(-1)));
}
async function chargerDirect() {
  const D = E.direct = courseConnue() ? await pont().direct() : null, relais = D && D.circuit + D.blocs.filter((b) => b.etat !== 'prévu').length;
  if (relais !== E.tb.relais) Object.assign(E.tb, { relais, msg: 0, niveau: null, releve: null, neufs: null, pluie: null, cible: null }); // l'arrêt est fait : les choix repartent du plan
  await assortir(D && plansDe(D.circuit).at(-1));
}
async function chargerRelief() {
  const r = await pont().relief();
  if (page === 'accueil') $('relief-accueil').innerHTML = r ? relief(r.trace, r.v) : '';
}
const sauver = () => pont().enregistrer_plans(E.plans);

// ---------------------------------------------------------------- boutons des tableaux
const cloner = (x) => JSON.parse(JSON.stringify(x));
function modifier(f) { const P = plan(), avant = cloner(P); if (f(P) === false) return; E.avant = avant; E.choix = false; sauver(); rendre(); }
const regler = (k, min, max) => (v) => { const P = plan(), d = +v; P.hyp[k] = +borne(hypotheses(P)[k][0] + d, min, max).toFixed(4); sauver(); rendre(); };
const ACT = {
  ...ACT_TUILES, ...ACT_COURSES, ...ACT_EQUIPE,
  retirer(v) { E.fiche.pil.splice(+v, 1); rendre(); },
  ajouter() { const n = $('nv').value.trim(); if (n && !E.fiche.pil.includes(n)) E.fiche.pil.push(n); rendre(); $('nv')?.focus(); },
  creer() { E.plans.push(nouveauPlan(E.fiche)); E.i = E.plans.length - 1; sauver(); aller('preparer'); },
  relais(v) { E.sel = E.sel === +v ? null : +v; E.choix = false; rendre(); },
  changer() { E.choix = true; rendre(); }, retour() { E.choix = false; rendre(); },
  pilote(v) { modifier((P) => { P.blocs[E.sel][0] = +v; }); },
  couper() { modifier((P) => { const [d, a, b] = P.blocs[E.sel], m = (a + b) / 2; P.blocs.splice(E.sel, 1, [d, a, m], [d, m, b]); }); },
  allonger(v) { modifier((P) => { const a = P.blocs[E.sel], b = P.blocs[E.sel + 1], t = a[2] + +v; if (t - a[1] < 0.2 || b[2] - t < 0.2) return false; a[2] = b[1] = t; }); },
  fusionner() { modifier((P) => { P.blocs[E.sel][2] = P.blocs[E.sel + 1][2]; P.blocs.splice(E.sel + 1, 1); }); },
  annuler() { E.plans[E.i] = E.avant; E.avant = null; E.sel = null; sauver(); rendre(); },
  async supprimer(v, b) { // un deuxième appui confirme : le planning ne revient pas
    if (b.dataset.sur !== '1') { b.dataset.sur = '1'; b.textContent = 'Appuie encore pour confirmer'; return; }
    E.plans.splice(E.i, 1); E.i = Math.max(0, E.plans.length - 1); await sauver(); E.onglet = 'venir'; aller('courses');
  },
  'h-tour': regler('tour', 40, 600), 'h-conso': regler('conso', 0.3, 40), 'h-usure': regler('usure', 0, 1), 'h-max': regler('max', 0.5, 24),
  strat(v) { modifier((P) => { P.strat = +v; }); },
  essai(v) { if (E.ess.includes(v)) return; E.ess = [E.ess[1], v]; rendre(); },
  async suivre() { await pont().suivre(); if (page !== 'direct') aller('direct'); },
  dire() { E.tb.msg++; afficher(); },
  arret(v) { E.tb.releve = +v[0]; E.tb.neufs = +v[1]; rendre(); },
  niveau(v) { E.tb.niveau = borne(Math.round(niveauVise(E.direct)) + +v, 5, Math.round(E.direct.carburant.plein || 100)); rendre(); },
  change(v) { E.tb.change = borne(E.tb.change + +v, 0, 120); rendre(); },
  pluie(v) { E.tb.pluie = v; rendre(); },
  cible(v) { const n = E.direct.plan.arrets?.[0]?.dans_tours; E.tb.cible = borne((E.tb.cible ?? n + 1) + +v, 1, 60); rendre(); },
  perte(v) { E.foc = +v; rendre(); },
  filtre(v) { E.filtre = v === '' ? null : +v; rendre(); },
};
document.addEventListener('click', (ev) => {
  const b = ev.target.closest('[data-go],[data-a],[data-ouvrir],[data-dem],[data-rep]'); if (!b) return;
  const d = b.dataset;
  if (d.go) aller(d.go); else if (d.ouvrir) ouvrir(d.ouvrir); else if (d.dem) demander(d.dem); else if (d.rep) repondre(d.rep === '1'); else ACT[d.a]?.(d.v, b);
});
$('page').addEventListener('keydown', (ev) => {
  if ((ev.key === 'Enter' || ev.key === ' ') && ev.target.matches('tr[data-a]')) { ev.preventDefault(); ev.target.click(); }
  if (ev.key === 'Enter' && ev.target.id === 'nv') ACT.ajouter();
  if (ev.key === 'Enter' && ev.target.id === 'eq-nom') ACT.eq('creer');
  if (ev.key === 'Enter' && ev.target.id === 'eq-code') ACT.eq('rejoindre');
});
$('page').addEventListener('change', async (ev) => {
  const f = ev.target.dataset.f, v = ev.target.value; if (!f) return;
  if (f === 'eq-salle') { ev.target.blur(); agirEquipe('ouvrir', v); return; }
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
  const P = plan(); if (!P) return null;
  if (a.echange) { const [i, j] = a.echange.map((x) => P.blocs[x - 1]); return i && j ? `Échanger les relais ${a.echange[0]} (${P.pil[i[0]]}) et ${a.echange[1]} (${P.pil[j[0]]})` : null; }
  if (a.pilote) { const b = P.blocs[a.pilote[0] - 1]; return b && P.pil.includes(a.pilote[1]) ? `Mettre ${a.pilote[1]} sur le relais ${a.pilote[0]}, à la place de ${P.pil[b[0]]}` : null; }
  const n = { tour: ['Tour moyen', (v) => tps(v)], conso: ['Énergie par tour', (v) => fr(v, 2)], usure: ['Usure par tour', (v) => fr(v, 3) + ' s'] };
  return 'Régler : ' + Object.entries(a.hypothese).map(([k, v]) => `${n[k][0]} ${n[k][1](v)}`).join(', ');
};
function appliquer(a) {
  modifier((P) => {
    if (a.echange) { const [i, j] = a.echange; [P.blocs[i - 1][0], P.blocs[j - 1][0]] = [P.blocs[j - 1][0], P.blocs[i - 1][0]]; }
    else if (a.pilote) P.blocs[a.pilote[0] - 1][0] = P.pil.indexOf(a.pilote[1]);
    else Object.assign(P.hyp, a.hypothese);
  });
}
function discussion() {
  const F = fils[page], z = $('fil'); [$('ti').textContent, $('vu').textContent] = TITRES[page];
  z.replaceChildren(...(F.length ? F : [{ q: 'a', t: 'Pose-moi une question sur ce que tu vois.' }]).map((m) => {
    const e = document.createElement('div');
    if (m.q === 'p') { e.className = 'p' + (m.fait ? ' fini' : ''); const b = document.createElement('b'); b.textContent = m.t; e.append(b); if (m.fait) e.append(m.fait); else for (const [t, v] of [['Appliquer', '1'], ['Non merci', '0']]) { const x = document.createElement('button'); x.textContent = t; x.dataset.rep = v; e.append(x); } }
    else { e.className = m.q === 'u' ? 'u' : m.rate ? 'err' : ''; e.textContent = m.t || 'Je regarde...'; }
    return e;
  }));
  z.scrollTop = z.scrollHeight;
  $('sug').replaceChildren(...SUGGESTIONS[page].map((t) => { const b = document.createElement('button'); b.type = 'button'; b.className = 'bt'; b.textContent = t; b.dataset.dem = t; b.disabled = !!attendue; return b; }));
}
async function demander(q) {
  if (attendue || !fils[page]) return;
  const p = page, F = fils[p]; F.forEach((m) => { if (m.q === 'p' && !m.fait) m.fait = 'Laissé de côté.'; });
  const m = { q: 'a', t: '' }; F.push({ q: 'u', t: q }, m); attendue = { id: -1, page: p, m }; discussion();
  const id = await pont().demander(p, q, p === 'preparer' ? resumePreparer() : p === 'direct' ? resumeDirect() : '');
  if (id == null) { m.t = 'Je finis déjà une autre réponse. Redemande dans un instant.'; attendue = null; discussion(); } else attendue.id = id;
}
function suivreReponse() {
  const d = etat.demande; if (!attendue || !d || d.id !== attendue.id) return;
  const { m, page: p } = attendue, change = m.t !== d.texte || d.fini; m.t = d.texte; m.rate = d.erreur;
  if (d.fini) { attendue = null; const t = d.action && proposition(d.action); if (t) fils[p].push({ q: 'p', t, action: d.action }); }
  if (change && page === p) discussion();
}
function repondre(oui) { const m = fils[page].find((x) => x.q === 'p' && !x.fait); if (!m) return; m.fait = oui ? 'C\'est fait.' : 'Laissé de côté.'; if (oui && proposition(m.action)) appliquer(m.action); discussion(); }
$('nom-dash').addEventListener('input', () => { const P = perso(); if (P) { P.nom = $('nom-dash').value.trim() || 'Mon dashboard'; garderPerso(); onglets(); } });
$('poser').addEventListener('submit', (ev) => { ev.preventDefault(); const q = $('q').value.trim(); if (q && !attendue) { $('q').value = ''; demander(q); } });

// ---------------------------------------------------------------- accueil et bandeau de la voix
function afficher() {
  const roule = etat.radio !== 'arret';
  if (roule !== roulait) { roulait = roule; if (roule && page === 'accueil') aller('direct'); }
  if (page === 'accueil') avantDeRouler(roule);
  bandeau(roule);
  suivreReponse();
}
const nTours = (n) => `${n} tour${n > 1 ? 's' : ''} propre${n > 1 ? 's' : ''}`;
function phraseEssais(e) { // ce que l'appli garde pendant qu'il roule, et ce qu'elle savait déjà
  if (!e) return 'J\'enregistre tout seul dès que tu roules.';
  const avant = e.avant ? ` Je connaissais déjà ${nTours(e.avant)} ici avec cette voiture.` : '';
  return e.course ? `Course à ${e.circuit}.${e.avant ? ` Je m'appuie sur ${nTours(e.avant)} déjà roulés ici.` : ' Aucun essai enregistré ici avec cette voiture.'}`
    : `J'enregistre à ${e.circuit} : ${nTours(e.tours)}${e.tours ? ', gardé' + (e.tours > 1 ? 's' : '') + ' pour la course' : ' pour l\'instant'}.${avant}`;
}
function avantDeRouler(roule) {
  const attente = etat.lampes.some((l) => l.attente), m = etat.capture ? { titre: 'Appuie sur ton volant.', aide: 'Le bouton que tu veux, je le retiens.' } : etat.manque;
  texte($('titre'), roule ? 'Je suis à la radio.' : m ? m.titre : attente ? 'Je vérifie tout.' : 'Je suis prêt.');
  texte($('aide'), roule ? '' : m ? m.aide : attente ? '' : 'Je te parle dès que tu roules.');
  cacher($('regler'), roule || !(m && m.bouton));
  if (m && m.bouton) { texte($('regler'), m.bouton); $('regler').onclick = () => (m.action === 'ouvrir' ? ouvrir(m.cle) : agir(m.cle, m.action)); }
  $('rouler').className = m && !roule ? 'sec' : 'go'; texte($('rouler'), roule ? 'Voir la course en direct' : m ? 'Rouler quand même' : 'Prendre la piste');
  cacher($('suivre'), roule); texte($('suivre'), etat.suivi ? 'Arrêter d\'enregistrer' : 'Enregistrer sans la voix');
  cacher($('essais'), !etat.suivi); if (etat.suivi) texte($('essais'), phraseEssais(etat.essais));
  const cle = JSON.stringify(etat.lampes); if ($('lampes').dataset.cle === cle) return; $('lampes').dataset.cle = cle;
  const actif = document.activeElement?.dataset?.ouvrir;
  $('lampes').innerHTML = etat.lampes.map((l) => `<button data-ouvrir="${l.cle}" class="${l.ok ? '' : l.attente ? 'a' : 'n'}" title="${esc(l.texte)}"><b>${esc(l.nom)}</b><span>${l.ok ? 'Prêt' : l.attente ? 'Je vérifie' : 'À régler'}</span><small>${esc(l.texte)}</small></button>`).join('');
  if (actif) $('lampes').querySelector(`[data-ouvrir="${actif}"]`)?.focus();
}
// En haut d'En direct, pour celui qui regarde l'écran : le pilote, lui, n'a que la voix. Radio allumée, le bandeau montre
// ce que l'ingénieur vient de lui dire ; radio éteinte, une phrase qu'un équipier peut lui dire lui-même.
const ilYa = (ms) => { const s = Math.floor(ms / 10000) * 10; return s < 10 ? 'à l\'instant' : s < 60 ? `il y a ${s} s` : `il y a ${Math.floor(s / 60)} min`; };
function bandeau(roule) {
  const D = E.direct, V = !roule && !etat.erreur && !D?.source?.moi && D?.voix; // la radio de l'équipier qui conduit
  if (V) {
    cacher($('voix'), page !== 'direct'); texte($('qui'), V.qui || 'Ingénieur'); texte($('quand'), ilYa((V.age + (eq()?.source?.age || 0)) * 1000)); texte($('question'), V.question ? `« ${V.question} »` : ''); texte($('dit'), abreger(V.dit));
    for (const b of ['suivante', 'parler', 'ouvrir-journal', 'arreter']) cacher($(b), true); derniereReponse = ''; return;
  }
  const dit = etat.erreur || etat.reponse, phrases = (!roule && D?.dire) || [];
  if (dit !== derniereReponse) { derniereReponse = dit; depuis = Date.now(); }
  cacher($('voix'), page !== 'direct' || !(roule || etat.erreur || phrases.length)); if ($('voix').hidden) return;
  const voix = roule || !!etat.erreur, occupe = ETATS[etat.radio], parle = voix && dit && !occupe;
  texte($('qui'), !voix ? 'À dire au pilote' : parle ? (etat.erreur ? 'Problème' : etat.qui || 'Ingénieur') : 'À la radio');
  texte($('quand'), parle ? ilYa(Date.now() - depuis) : '');
  texte($('question'), roule && etat.question ? `« ${etat.question} »` : '');
  texte($('dit'), !voix ? phrases[E.tb.msg % phrases.length] : parle ? abreger(dit) : occupe || 'Prêt. Le pilote parle avec le bouton de son volant.');
  cacher($('suivante'), voix || phrases.length < 2);
  $('parler').classList.toggle('on', etat.radio === 'ecoute'); texte($('parler'), etat.radio === 'ecoute' ? 'J’écoute...' : 'Parler');
  cacher($('parler'), !roule); $('parler').disabled = etat.radio === 'demarrage'; cacher($('ouvrir-journal'), !roule); cacher($('arreter'), !roule);
}

// ---------------------------------------------------------------- panneau (une lampe, les réglages, la radio)
async function agir(cle, action, valeur) {
  const erreur = await pont().agir(cle, action, valeur ?? null);
  if (action === 'choisir_bouton') $('panneau').close();
  await lire();
  if ($('panneau').open) await remplir();
  if (erreur) { if (!$('panneau').open) await ouvrir(cle); texte($('p-texte'), erreur); }
}
async function ouvrir(cle) { ouvert = cle; await remplir(); if (!$('panneau').open) $('panneau').showModal(); }
async function remplir() {
  const radio = ouvert === 'journal', p = radio ? { titre: 'À la radio', texte: '', menus: [], boutons: [] } : await pont().panneau(ouvert);
  if (!p) return;
  texte($('p-titre'), p.titre); texte($('p-texte'), p.texte);
  cacher($('p-aide'), !p.aide); $('p-aide').querySelector('p').textContent = p.aide || '';
  $('p-aide').querySelector('summary').textContent = p.aide_titre || "Le jeu n'envoie rien ?";
  $('p-menus').replaceChildren(...p.menus.map(([action, nom, valeur, choix]) => {
    const l = document.createElement('label'), s = document.createElement('select');
    s.append(...choix.map(([v, t]) => new Option(t, v, false, v === valeur)));
    s.onchange = () => (ouvert === 'reglages' ? agir('reglages', 'reglage', [...action.split('.'), s.value]) : agir(ouvert, action, s.value));
    l.append(nom, s); return l;
  }));
  $('p-champs').replaceChildren(...(p.champs || []).map(([action, nom, indice, bouton]) => {
    // Une clé API : champ masqué, jamais réaffiché ; elle part seulement vers Python, qui l'enregistre sur ce PC.
    const l = document.createElement('label'), c = document.createElement('input'), b = document.createElement('button');
    c.type = 'password'; c.autocomplete = 'off'; c.spellcheck = false; c.placeholder = indice;
    b.className = 'bt'; b.textContent = bouton;
    const envoyer = () => { if (c.value.trim()) { const v = c.value; c.value = ''; agir(ouvert, action, v); } };
    b.onclick = envoyer; c.onkeydown = (e) => { if (e.key === 'Enter') envoyer(); };
    l.append(nom, c, b); return l;
  }));
  $('p-boutons').replaceChildren(...p.boutons.map(([action, nom]) => { const b = document.createElement('button'); b.className = 'bt'; b.textContent = nom; b.onclick = () => agir(ouvert, action); return b; }));
  controle();
  cacher($('p-journal'), !radio);
  if (radio) {
    const noms = { pilote: 'Toi', inge: 'Ingénieur', annonce: 'Ingénieur', strategie: 'Stratège', annonce_strategie: 'Stratège', erreur: 'Problème', info: 'Appli' };
    $('p-journal').replaceChildren(...(await pont().journal()).reverse().map(([h, genre, t]) => { const li = document.createElement('li'), b = document.createElement('b'); li.className = genre; b.textContent = `${noms[genre] || genre} `; li.append(b, t); li.title = h; return li; }));
  }
}

// Autodiagnostic de la télémétrie, dans le panneau du jeu : une phrase, puis une ligne par famille de données.
const ETATS_CONTROLE = { ok: 'Bien lu', souci: 'Mal lu', attente: 'Pas encore', absent: 'Non reçu' };
let controleTournait = false, exportVu = null;
function controle() {
  const c = ouvert === 'jeu' ? etat?.controle : null, P = $('p-controle');
  cacher(P, !c); if (!c) return;
  texte(P.querySelector('p'), c.phrase); P.className = c.etat;
  const cle = JSON.stringify(c.lignes); if (P.dataset.cle === cle) return; P.dataset.cle = cle;
  P.querySelector('dl').innerHTML = c.lignes.map((l) => `<div class="${l.etat}"><dt>${esc(l.nom)}</dt><dd><b>${ETATS_CONTROLE[l.etat]}</b>${esc(l.lu)}</dd></div>`).join('');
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

$('rouler').onclick = async () => { if (etat?.radio !== 'arret') return aller('direct'); $('rouler').disabled = true; $('rouler').blur(); await pont().rouler(); await lire(); $('rouler').disabled = false; };
$('suivre').onclick = async () => { if (etat?.suivi) { await pont().ne_plus_suivre(); lire(); } else ACT.suivre(); };
$('arreter').onclick = async () => { await pont().arreter(); lire(); };
$('ouvrir-journal').onclick = () => ouvrir('journal');
$('p-fermer').onclick = () => $('panneau').close();

async function lire() {
  etat = await pont().etat();
  afficher();
  if ($('panneau').open && etat.lampes.some((l) => l.cle === ouvert)) texte($('p-texte'), etat.lampes.find((l) => l.cle === ouvert).texte);
  if (etat.export !== exportVu) { exportVu = etat.export; if ($('panneau').open && ouvert === 'donnees') await remplir(); }
  if ($('panneau').open && ouvert === 'jeu') {
    const tourne = !!etat.controle?.en_cours; controle();
    if (controleTournait && !tourne) await remplir(); // il a fini tout seul : le bouton redevient « Vérifier »
    controleTournait = tourne;
  }
}
// Garde ce que l'utilisateur lit : le texte de chaque tuile, tel qu'il est à l'écran. Python le range dans le carnet.
let prochainAffiche = 0, dejaAffiche = '';
function garderAffichage() {
  if (!MOMENTS[page] || Date.now() < prochainAffiche || enModif() || TU.geste) return;
  const bandeau = $('page').querySelector('.kp'), T = Object.fromEntries(tuiles().filter((e) => !e.hidden).map((e) => [e.dataset.k, e.innerText]));
  if (!bandeau) return;
  T.bandeau = bandeau.innerText;
  const cle = page + JSON.stringify(T); if (cle === dejaAffiche) return;
  prochainAffiche = Date.now() + AFFICHE_MS; dejaAffiche = cle;
  pont().affiche(page, vue(), page === 'direct' ? E.direct?.lu ?? null : null, T);
}

let prochainDirect = 0;
async function boucle() {
  try {
    if (!document.hidden) {
      await lire(); await suivreEquipe();
      const p = page; if ((p === 'direct' || (p === 'courses' && E.onglet === 'cours')) && Date.now() > prochainDirect && !enSaisie() && !TU.geste) { prochainDirect = Date.now() + DIRECT_MS; await (p === 'direct' ? chargerDirect() : chargerCourses()); if (page === p && !TU.geste) { rendre(); garderAffichage(); } }
      else if (page !== 'direct') garderAffichage();
    } else if (page === 'direct' && etat?.suivi && Date.now() > prochainAffiche && !enModif()) { // fenêtre cachée par le jeu : on garde quand même ce qu'elle montrerait
      await chargerDirect(); if (page === 'direct') { rendre(); garderAffichage(); }
    }
  } catch (err) { console.error(err); }
  setTimeout(boucle, 150);
}
let redim; addEventListener('resize', () => { clearTimeout(redim); redim = setTimeout(dessiner, 80); });
async function demarrer() {
  [E.circuits, E.plans, TU.pages, TU.perso] = [await pont().circuits(), await pont().plans(), await pont().dispositions(), await pont().dashboards()]; E.i = Math.max(0, E.plans.length - 1);
  await aller('accueil'); boucle();
  document.fonts?.ready.then(dessiner);
}
window.pywebview?.api?.etat ? demarrer() : addEventListener('pywebviewready', demarrer, { once: true });
