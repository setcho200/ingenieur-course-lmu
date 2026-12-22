// La coque : le rail, l'accueil, l'écran de course, l'assistant, les panneaux. La page demande l'état à Python et l'affiche.
'use strict';
const ETATS = { demarrage: 'J’allume la radio...', ecoute: 'Je t’écoute...', comprehension: 'Compris, un instant...', reflexion: 'Je regarde...' };
const REPONSE_VISIBLE_MS = 30000; // la dernière réponse reste lisible une demi-minute, puis l'écran se calme
const DIRECT_MS = 2000;           // rythme de rafraîchissement du tableau En direct
let etat = null, page = 'accueil', ouvert = null, derniereReponse = '', depuis = 0, parole = false, roulait = false, dessinRelief = null;

const texte = (el, t) => { if (el.textContent !== t) el.textContent = t; };
const cacher = (el, oui) => { if (el.hidden !== oui) el.hidden = oui; };
const abreger = (t) => (t.length <= 260 ? t : t.slice(0, 255).replace(/\s+\S*$/, '') + '…'); // le reste se lit dans « Tout ce qui s'est dit »
const RAIL = [['accueil', 'Accueil', 'maison'], ['course', 'En course', 'volant'], ['creer', 'Créer', 'plus'], ['preparer', 'Préparer', 'plan'], ['direct', 'En direct', 'direct'], ['revoir', 'Revoir', 'revoir']];
const VUES = { creer: pageCreer, preparer: pagePreparer, direct: pageDirect, revoir: pageRevoir };

// ---------------------------------------------------------------- navigation
async function aller(p) {
  page = p; E.sel = null; E.choix = false; E.avant = null; souris = null;
  $('rail').innerHTML = RAIL.map(([k, n, i]) => `<button data-go="${k}" ${k === p ? 'aria-current="page"' : ''}>${ic(i)}${n}</button>`).join('') + `<button class="fin" data-ouvrir="reglages">${ic('reglages')}Réglages</button>`;
  cacher($('accueil'), p !== 'accueil'); cacher($('course'), p !== 'course'); cacher($('page'), !VUES[p]);
  const assiste = !!SUGGESTIONS[p]; cacher(document.querySelector('aside'), !assiste); $('app').className = assiste ? 'assiste' : '';
  if (VUES[p]) rendre(); if (assiste) discussion(); $('page').scrollTop = 0;
  if (p === 'preparer') await chargerPreparation();
  if (p === 'revoir') await chargerSessions();
  if (p === 'direct') await chargerDirect();
  if (p === 'accueil' || p === 'course') await chargerRelief();
  if (page === p && VUES[p]) rendre(); // on a pu changer de page pendant le chargement
  if (etat) afficher();
}
function rendre() { // redessine la page en gardant le défilement et le bouton actif
  const P = $('page'), y = P.scrollTop, a = document.activeElement, dans = a && P.contains(a);
  const cle = dans && (a.dataset.a ? `[data-a="${a.dataset.a}"][data-v="${CSS.escape(a.dataset.v ?? '')}"]` : a.dataset.f ? `[data-f="${a.dataset.f}"]` : a.id ? '#' + a.id : ''), tableaux = [...P.querySelectorAll('.tl .tw')].map((t) => t.scrollTop);
  P.innerHTML = VUES[page](); dessiner(); P.scrollTop = y;
  P.querySelectorAll('.tl .tw').forEach((t, i) => { if (tableaux[i]) t.scrollTop = tableaux[i]; });
  if (cle) P.querySelector(cle)?.focus({ preventScroll: true });
}
const enSaisie = () => $('page').contains(document.activeElement) && /^(INPUT|SELECT)$/.test(document.activeElement.tagName);

// ---------------------------------------------------------------- données
async function chargerPreparation() {
  const P = plan(); if (!P) return;
  if (E.prep?.circuit !== P.circuit || E.prep.fraiche !== P.id) { E.prep = null; const p = await pont().preparer(P.circuit, null); if (!p) return; p.fraiche = P.id; E.prep = p; E.ess = [p.essais[0]?.id ?? null, p.essais[1]?.id ?? null]; }
  if (etat?.suivi) E.direct = await pont().direct();
}
async function chargerSessions() {
  E.sessions = await pont().sessions();
  if (!E.sessions.some((s) => s.id === E.revId)) E.revId = (E.sessions.find((s) => s.course) || E.sessions[0])?.id ?? null;
  E.rev = E.revId && await pont().revoir(E.revId);
}
async function chargerDirect() { E.direct = etat?.suivi ? await pont().direct() : null; }
async function chargerRelief() {
  const r = await pont().relief(); dessinRelief = r;
  if (page === 'accueil') $('relief-accueil').innerHTML = r ? relief(r.trace, r.v) : '';
}
const sauver = () => pont().enregistrer_plans(E.plans);

// ---------------------------------------------------------------- boutons des tableaux
const cloner = (x) => JSON.parse(JSON.stringify(x));
function modifier(f) { const P = plan(), avant = cloner(P); if (f(P) === false) return; E.avant = avant; E.choix = false; sauver(); rendre(); }
const regler = (k, min, max) => (v) => { const P = plan(), d = +v; P.hyp[k] = +borne(hypotheses(P)[k][0] + d, min, max).toFixed(4); sauver(); rendre(); };
const ACT = {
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
    E.plans.splice(E.i, 1); E.i = Math.max(0, E.plans.length - 1); await sauver(); aller('preparer');
  },
  'h-tour': regler('tour', 40, 600), 'h-conso': regler('conso', 0.3, 40), 'h-usure': regler('usure', 0, 1), 'h-max': regler('max', 0.5, 24),
  strat(v) { modifier((P) => { P.strat = +v; }); },
  essai(v) { if (E.ess.includes(v)) return; E.ess = [E.ess[1], v]; rendre(); },
  async suivre() { await pont().suivre(); if (page !== 'direct') aller('direct'); },
  dire() { E.tb.msg++; rendre(); },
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
});
$('page').addEventListener('change', async (ev) => {
  const f = ev.target.dataset.f, v = ev.target.value; if (!f) return;
  if (f === 'plan') { E.i = +v; ev.target.blur(); return aller('preparer'); }
  if (f === 'session') { E.revId = v; E.foc = 0; E.filtre = null; ev.target.blur(); E.rev = await pont().revoir(v); return rendre(); }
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
  const id = await pont().demander(p, q, p === 'preparer' ? resumePreparer() : '');
  if (id == null) { m.t = 'Je finis déjà une autre réponse. Redemande dans un instant.'; attendue = null; discussion(); } else attendue.id = id;
}
function suivreReponse() {
  const d = etat.demande; if (!attendue || !d || d.id !== attendue.id) return;
  const { m, page: p } = attendue, change = m.t !== d.texte || d.fini; m.t = d.texte; m.rate = d.erreur;
  if (d.fini) { attendue = null; const t = d.action && proposition(d.action); if (t) fils[p].push({ q: 'p', t, action: d.action }); }
  if (change && page === p) discussion();
}
function repondre(oui) { const m = fils[page].find((x) => x.q === 'p' && !x.fait); if (!m) return; m.fait = oui ? 'C\'est fait.' : 'Laissé de côté.'; if (oui && proposition(m.action)) appliquer(m.action); discussion(); }
$('poser').addEventListener('submit', (ev) => { ev.preventDefault(); const q = $('q').value.trim(); if (q && !attendue) { $('q').value = ''; demander(q); } });

// ---------------------------------------------------------------- accueil et écran de course
function afficher() {
  const roule = etat.radio !== 'arret';
  if (roule !== roulait) { roulait = roule; if (roule && page === 'accueil') aller('course'); else if (!roule && page === 'course') aller('accueil'); }
  if (page === 'accueil') avantDeRouler(roule); else if (page === 'course') enCourse(roule);
  suivreReponse();
}
function avantDeRouler(roule) {
  const attente = etat.lampes.some((l) => l.attente), m = etat.capture ? { titre: 'Appuie sur ton volant.', aide: 'Le bouton que tu veux, je le retiens.' } : etat.manque;
  texte($('titre'), roule ? 'Je suis à la radio.' : m ? m.titre : attente ? 'Je vérifie tout.' : 'Je suis prêt.');
  texte($('aide'), roule ? '' : m ? m.aide : attente ? '' : 'Je te parle dès que tu roules.');
  cacher($('regler'), roule || !(m && m.bouton));
  if (m && m.bouton) { texte($('regler'), m.bouton); $('regler').onclick = () => agir(m.cle, m.action); }
  $('rouler').className = m && !roule ? 'sec' : 'go'; texte($('rouler'), roule ? 'Voir l’écran de course' : m ? 'Rouler quand même' : 'Prendre la piste');
  cacher($('suivre'), roule); texte($('suivre'), etat.suivi ? 'Arrêter le suivi sans la voix' : 'Suivre la course sans la voix');
  const cle = JSON.stringify(etat.lampes); if ($('lampes').dataset.cle === cle) return; $('lampes').dataset.cle = cle;
  const actif = document.activeElement?.dataset?.ouvrir;
  $('lampes').innerHTML = etat.lampes.map((l) => `<button data-ouvrir="${l.cle}" class="${l.ok ? '' : l.attente ? 'a' : 'n'}" title="${esc(l.texte)}"><b>${esc(l.nom)}</b><span>${l.ok ? 'Prêt' : l.attente ? 'Je vérifie' : 'À régler'}</span><small>${esc(l.texte)}</small></button>`).join('');
  if (actif) $('lampes').querySelector(`[data-ouvrir="${actif}"]`)?.focus();
}
function enCourse(roule) {
  const c = etat.course, dit = etat.erreur || etat.reponse;
  if (dit !== derniereReponse) { derniereReponse = dit; depuis = Date.now(); }
  const visible = !!dit && !['ecoute', 'comprehension', 'demarrage'].includes(etat.radio) && (etat.radio === 'parle' || Date.now() - depuis < REPONSE_VISIBLE_MS);
  const t = visible ? abreger(dit) : ETATS[etat.radio] || (!roule ? 'La radio est éteinte.' : c ? `Tour ${c.tour}` + (c.reste ? `, ${c.reste}` : '') : 'Pas encore en piste');
  texte($('dit'), t); $('dit').className = t.length > 170 ? 'long' : t.length > 85 ? 'moyen' : '';
  texte($('qui'), visible ? (etat.erreur ? 'Problème' : etat.qui) : '');
  texte($('question'), etat.question ? `« ${etat.question} »` : '');
  const f = c ? Math.round(c.f * 100) / 100 : null; // le point avance par centièmes de tour : pas de dessin continu pendant la course
  if (c?.trace && !dessinRelief?.ici) { dessinRelief = { ...dessinRelief, ici: true }; chargerRelief().then(() => { if (dessinRelief) dessinRelief.ici = true; }); }
  const cle = `${f}|${!!dessinRelief?.trace}`; if ($('relief-course').dataset.cle !== cle) { $('relief-course').dataset.cle = cle; $('relief-course').innerHTML = dessinRelief?.trace && c?.trace ? relief(dessinRelief.trace, dessinRelief.v, f) : ''; }
  const ch = JSON.stringify(c && c.chiffres); if ($('chiffres').dataset.cle !== ch) { $('chiffres').dataset.cle = ch; $('chiffres').innerHTML = (c ? c.chiffres : []).map(([n, v]) => `<div><dt>${esc(n)}</dt><dd>${esc(v)}</dd></div>`).join(''); }
  $('parler').classList.toggle('on', etat.radio === 'ecoute'); texte($('parler'), etat.radio === 'ecoute' ? 'J’écoute...' : 'Parler');
  $('parler').disabled = !roule || etat.radio === 'demarrage'; cacher($('arreter'), !roule);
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
  $('p-menus').replaceChildren(...p.menus.map(([action, nom, valeur, choix]) => {
    const l = document.createElement('label'), s = document.createElement('select');
    s.append(...choix.map(([v, t]) => new Option(t, v, false, v === valeur)));
    s.onchange = () => (ouvert === 'reglages' ? agir('reglages', 'reglage', [...action.split('.'), s.value]) : agir(ouvert, action, s.value));
    l.append(nom, s); return l;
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
let controleTournait = false;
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

$('rouler').onclick = async () => { if (etat?.radio !== 'arret') return aller('course'); $('rouler').disabled = true; $('rouler').blur(); await pont().rouler(); await lire(); $('rouler').disabled = false; };
$('suivre').onclick = async () => { if (etat?.suivi) { await pont().ne_plus_suivre(); lire(); } else ACT.suivre(); };
$('arreter').onclick = async () => { await pont().arreter(); lire(); };
$('ouvrir-journal').onclick = () => ouvrir('journal');
$('p-fermer').onclick = () => $('panneau').close();

async function lire() {
  etat = await pont().etat();
  afficher();
  if ($('panneau').open && etat.lampes.some((l) => l.cle === ouvert)) texte($('p-texte'), etat.lampes.find((l) => l.cle === ouvert).texte);
  if ($('panneau').open && ouvert === 'jeu') {
    const tourne = !!etat.controle?.en_cours; controle();
    if (controleTournait && !tourne) await remplir(); // il a fini tout seul : le bouton redevient « Vérifier »
    controleTournait = tourne;
  }
}
let prochainDirect = 0;
async function boucle() {
  try {
    if (!document.hidden) {
      await lire();
      if (page === 'direct' && Date.now() > prochainDirect && !enSaisie()) { prochainDirect = Date.now() + DIRECT_MS; await chargerDirect(); if (page === 'direct') rendre(); }
    }
  } catch (err) { console.error(err); }
  setTimeout(boucle, 150);
}
let redim; addEventListener('resize', () => { clearTimeout(redim); redim = setTimeout(dessiner, 80); });
async function demarrer() {
  [E.circuits, E.plans] = [await pont().circuits(), await pont().plans()]; E.i = Math.max(0, E.plans.length - 1);
  await aller('accueil'); boucle();
  document.fonts?.ready.then(dessiner);
}
window.pywebview?.api?.etat ? demarrer() : addEventListener('pywebviewready', demarrer, { once: true });
