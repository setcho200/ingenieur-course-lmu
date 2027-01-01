// Regarder n'importe lequel de mes tours : le choisir dans « Vitesse sur un tour », ou le toucher dans un tableau ou un graphique.
// E.tour : le tour regardé (rien = le dernier roulé) ; E.ref : à quoi on le compare ('meilleur', une voiture, ou « t: » et un tour).
// Un tour se nomme « date de la séance|numéro ». Sa courbe est demandée à Python la première fois, puis gardée dans E.traces.
'use strict';
const idTour = (date, n) => (date && n != null ? `${date}|${n}` : '');
// Tous mes tours dont la courbe existe, rangés par nom : {id, n, temps, eau, bon, note, qui, date}. bon : peut être un record.
const aVoir = () => { const P = E.prep; return !P ? new Map() : P.index ??= new Map((P.a_voir || []).flatMap((s) => s.tours.map(([n, temps, eau, bon, note, qui]) => [idTour(s.date, n), { id: idTour(s.date, n), n, temps, eau, bon, note, qui, date: s.date }]))); };
const plusProche = (L, f) => L.reduce((m, l) => (m == null || f(l) < f(m) ? l : m), null);
const plusVite = (L) => plusProche(L, (l) => l.temps);
const seance = (d) => { const s = (E.prep?.a_voir || []).find((x) => x.date === d); return jour(d) + (s ? ', ' + s.type.replace(/ 1$/, '') : ''); };
const tourRef = () => (E.ref.startsWith('t:') ? E.ref.slice(2) : '');

// La courbe d'un tour : {v, t}, null tant qu'elle arrive, false s'il n'en reste rien.
function charger(id) {
  if (E.traces[id] !== undefined) return Promise.resolve(E.traces[id]);
  E.traces[id] = null; const [date, n] = id.split('|');
  return pont().courbe(date, +n).catch(() => null).then((r) => { E.traces[id] = r || false; if (E.attend && VUES[page] && !enSaisie() && !TU.geste) rendre(); });
}
function avecCourbe(l) {
  const C = E.prep.comparaison, deja = C && [C.dernier, C.meilleur].find((x) => x && idTour(x.date || C.date, x.tour) === l.id), c = E.traces[l.id];
  if (c === undefined) charger(l.id);
  return { ...l, tour: l.n, ...(c || deja || { manque: c === false ? 'perdue' : 'arrive' }) };
}
// Les deux tours affichés : B, celui qu'on regarde, et A, celui auquel on le compare. C : le circuit.
let paire = null; // calculée une fois par dessin de la page
const duel = () => (paire ??= choisir());
function choisir() {
  const P = E.prep, M = aVoir(), C = P?.comparaison, la = page === 'revoir' ? E.rev?.date : '';
  if (E.tourDe !== la) { E.tourDe = la; E.tour = null; if (tourRef()) E.ref = 'meilleur'; } // une autre séance à l'écran : on repart de son meilleur tour
  if (!P || (!C && !M.size)) return {};
  if (!M.has(E.tour)) E.tour = null;
  const L = [...M.values()], dernier = C && (M.get(idTour(C.date, C.dernier.tour)) || { ...C.dernier, n: C.dernier.tour, eau: C.mouille, date: C.date, seul: true });
  const dici = la && plusVite(L.filter((l) => l.date === la && l.bon)), b = M.get(E.tour) || dici || dernier || L[0], B = b.seul ? b : avecCourbe(b);
  const rivaux = C && !!C.mouille === b.eau ? C.rivaux : [], autres = L.filter((l) => l.eau === b.eau && l.id !== b.id);
  if (tourRef() ? !autres.some((l) => l.id === tourRef()) : E.ref !== 'meilleur' && !rivaux.some((r) => r.cle === E.ref)) E.ref = 'meilleur'; // ce tour ou cette voiture ne va plus avec le tour regardé
  const rival = rivaux.find((r) => r.cle === E.ref), a = M.get(tourRef()) || plusVite(autres.filter((l) => l.bon)), ancien = C && b.seul && C.meilleur;
  const A = rival || (a ? avecCourbe(a) : ancien ? { ...ancien, n: ancien.tour, date: ancien.date || C.date } : null);
  return { C: { longueur: C?.longueur || P.longueur, trace: C?.trace || P.trace, bornes: C?.trace ? C.bornes : P.bornes, numeros: C?.trace ? C.numeros : P.numeros }, B, A, b, rival, rivaux, autres, dernier, dici, L };
}
const nomTour = (l, autre) => `tour ${l.n}` + (autre && autre.date === l.date ? '' : ` du ${jour(l.date)}`) + (new Set([...aVoir().values()].map((x) => x.qui)).size > 1 && l.qui ? `, ${esc(l.qui)}` : '');
const majuscule = (t) => t[0].toUpperCase() + t.slice(1);
function noms(D) { // [celui qu'on regarde, celui auquel on le compare], avec leurs vrais noms partout
  const { A, B, rival } = D; return [nomTour(B, A && !rival ? A : null), !A ? '' : rival ? `n° ${esc(rival.num || '?')}, ${esc(rival.nom || '')}` : nomTour(A, B)].map(majuscule);
}
function choixTour(champ, D, choisi, debut, L, voitures) { // mes dix meilleurs, puis chaque séance tour par tour, puis les voitures de la classe
  let pris = debut.some(([k]) => k === choisi); const val = (l) => (champ === 'ref' ? 't:' : '') + l.id;
  const opt = (v, t) => { const s = !pris && v === choisi; pris ||= s; return `<option value="${esc(v)}" ${s ? 'selected' : ''}>${esc(t)}</option>`; }, groupe = (nom, O) => (O.length ? `<optgroup label="${esc(nom)}">${O.join('')}</optgroup>` : '');
  const plus = (l) => `${tps(l.temps, 3)}${l.eau ? ', pluie' : ''}${l.note && l.note !== 'Pluie' ? ', ' + (l.note === 'Jaune' ? 'drapeau jaune' : l.note.toLowerCase()) : ''}`, S = new Map(); L.forEach((l) => { if (!S.has(l.date)) S.set(l.date, []); S.get(l.date).push(l); });
  const dix = L.filter((l) => l.bon && l.eau === D.b.eau).sort((a, b) => a.temps - b.temps).slice(0, 10), tete_ = debut.map(([k, t]) => `<option value="${esc(k)}" ${k === choisi ? 'selected' : ''}>${esc(t)}</option>`).join('');
  return `<select data-f="${champ}" aria-label="${champ === 'ref' ? 'À quoi le comparer' : 'Le tour à regarder'}">${tete_}${groupe('Tes meilleurs tours', dix.map((l) => opt(val(l), `${plus(l)}, tour ${l.n} du ${jour(l.date)}`)))}${[...S].map(([d, T]) => groupe(seance(d), T.map((l) => opt(val(l), `Tour ${l.n}, ${plus(l)}`)))).join('')}${groupe('Les voitures de ta classe', voitures.map((r) => opt(r.cle, [r.place && 'P' + r.place, 'n° ' + (r.num || '?'), r.nom, tps(r.temps, 3)].filter(Boolean).join(', '))))}</select>`;
}
function vitesse() {
  const D = duel(), { C, A, B, b, rival } = D, titre = 'Vitesse sur un tour'; E.attend = !!(A?.manque || B?.manque);
  if (!C) return pn(24, 'direct', titre, 'choisis un tour et compare-le', manque('Fais un tour complet : il sera comparé à ton meilleur tour, à un autre de tes tours ou à la voiture que tu veux.'), '', true);
  const meilleur = plusVite(D.autres.filter((l) => l.bon)), auto = D.dici ? `Le meilleur tour de cette séance, ${tps(D.dici.temps, 3)}` : D.dernier ? `Ton dernier tour, ${tps(D.dernier.temps, 3)}` : `Ton tour le plus récent, ${tps(D.L[0].temps, 3)}`;
  const choix = `${lg(KE[0], 'Tour')}${choixTour('tour', D, E.tour || '', [['', auto]], D.L, [])}${lg(KE[1], 'Comparer à')}${choixTour('ref', D, E.ref, [['meilleur', meilleur ? `${meilleur.temps > b.temps ? 'Ton meilleur autre tour' : 'Ton meilleur tour'}, ${tps(meilleur.temps, 3)}` : A && !rival ? `Ton meilleur tour, ${tps(A.temps, 3)}` : 'Ton meilleur tour']], D.autres, D.rivaux)}`;
  const attente = (q) => `<div class="vd" style="height:420px">${q === 'perdue' ? 'La courbe de ce tour n\'a pas été gardée.<br>Choisis-en un autre.' : 'Je relis ce tour...'}</div>`;
  const q = [B.manque, A?.manque], m = q.includes('perdue') ? 'perdue' : q.find(Boolean), N = noms(D), e = A && B.temps - A.temps, piste = b.eau ? 'sous la pluie' : 'au sec';
  const dit = !A ? `aucun autre tour ${piste} à comparer` : `${N[0]} (${tps(B.temps, 3)}) face ${rival ? 'à la ' : 'au '}${N[1][0].toLowerCase() + N[1].slice(1)} (${tps(A.temps, 3)}), ${piste} : <b class="${e > 0 ? 'ro' : 'mo'}">${sg(e, 3)} s</b>`;
  const zoom = C.bornes[0] && C.bornes[1] ? segments('zoom', [['0', 'Tour entier'], ['1', 'Secteur 1'], ['2', 'Secteur 2'], ['3', 'Secteur 3']], String(E.zoom)) : '';
  return pn(16, 'direct', titre, dit, `<div class="lig2 choix">${choix}${zoom}</div>` + (m ? attente(m) : gf('p-vitesse', 420, 'Vitesse le long du tour')), m ? '' : lg(KE[0], N[0]) + (A ? lg(KE[1], N[1]) + lg('#ffb45e', 'Temps perdu') : ''), true)
    + pn(8, 'piste', 'Plan du circuit', m ? '' : A ? `<span style="color:${KE[0]}">vert</span> : ${N[0][0].toLowerCase() + N[0].slice(1)} plus rapide, <span style="color:${KE[1]}">bleu</span> : ${rival ? 'la ' : ''}${N[1][0].toLowerCase() + N[1].slice(1)} plus rapide` : 'plus c\'est clair, plus tu vas vite', m ? attente(m) : C.trace ? gf('p-plan', 400, 'Plan du circuit') : manque('Le tracé du circuit arrive après un tour complet.'));
}

// ---------------------------------------------------------------- toucher un tour
// Une ligne de tableau qui ouvre ce tour. La barre à gauche a la couleur de sa courbe.
function ligneTour(date, n, c = '') {
  const id = idTour(date, n); if (!aVoir().has(id)) return `<tr class="${c}">`;
  const { B, A } = duel(); return `<tr tabindex="0" data-a="tour" data-v="${esc(id)}" class="${c} ${B?.id === id ? 'vu-b' : A?.id === id ? 'vu-a' : ''}">`;
}
const toucher = '<span class="toucher">touche un tour pour le voir, un deuxième pour comparer</span>';
const meilleurDe = (e) => { const k = e.l.reduce((m, x, i) => (x[1] < e.l[m][1] ? i : m), 0), id = idTour(e.date, e.nums?.[k]); return aVoir().has(id) ? id : ''; };
const tuileVitesse = () => $('page').querySelector('.pn[data-k$="Vitesse sur un tour"]:not([hidden])');
async function montrer(tour, ref, ligne) { // un peu d'attente pour arriver d'un coup avec la courbe ; si elle tarde, la tuile le dit
  E.tour = tour; E.ref = ref; const ids = [tour, tourRef()].filter(Boolean);
  await Promise.race([Promise.all(ids.map(charger)), new Promise((r) => { setTimeout(r, 150); })]); rendre();
  const t = tuileVitesse(), P = $('page'); if (!t || !ligne) return;
  const z = echelle(), r = t.getBoundingClientRect(), p = P.getBoundingClientRect(), l = [...P.querySelectorAll('[data-a=tour]')].find((x) => x.dataset.v === ligne)?.getBoundingClientRect();
  const bas = r.bottom - p.bottom + 12, haut = r.top - p.top - 12, d = bas > 0 ? Math.min(bas, haut) : haut < 0 ? haut : 0; // juste ce qu'il faut, sans perdre la ligne touchée : il va peut-être en toucher une deuxième
  const garde = !l ? d : d > 0 ? Math.min(d, Math.max(0, l.top - p.top - 60)) : Math.max(d, Math.min(0, l.bottom - p.bottom + 60)); if (Math.abs(garde) > 4) P.scrollBy({ top: garde / z, behavior: 'smooth' });
}
function toucherTour(id) { // le premier se regarde, le deuxième s'y compare ; retoucher un tour choisi l'enlève
  const M = aVoir(), l = M.get(id), ref = tourRef(); if (!l || !tuileVitesse()) return;
  if (id === E.tour) return montrer(ref || null, 'meilleur', id);
  if (id === ref) return montrer(E.tour, 'meilleur', id);
  if (!E.tour || M.get(E.tour)?.eau !== l.eau) return montrer(id, tourRef() ? 'meilleur' : E.ref, id);
  return montrer(E.tour, 't:' + id, id);
}
function toucherGraphique(ev) { // un point d'un graphique des tours
  const g = ev.target.closest('.gf'), S = g && GS[g.dataset.g]; if (!S?.clic) return;
  const R = g.getBoundingClientRect(), c = S.c, v = c.x[0] + ((ev.clientX - R.left) * g.clientWidth / R.width - c.ml) / (g.clientWidth - c.ml - c.mr) * (c.x[1] - c.x[0]);
  const id = S.clic(v, (ev.clientY - R.top) * g.clientWidth / R.width); if (id) toucherTour(id);
}
