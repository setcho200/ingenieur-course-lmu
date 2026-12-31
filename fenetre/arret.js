// Le prochain arrêt, à la seconde : avec quoi on rentre, ce qu'on règle dans le menu, combien de temps on perd, quoi réparer.
// Les durées viennent du jeu (telemetrie/arret_precis.py). En course la fiche est calculée par l'appli ; à la préparation, par calcul().
'use strict';

// L'essence et l'énergie se remettent ensemble : la plus longue des deux compte. Dès deux arrêts chronométrés en course, c'est la mesure qui parle.
const tempsPlein = (c, plus, litres, plein, energie, S) => (c.arrets_mesures >= 2 || !S ? c.fixe_s + c.plein_s * Math.min(1, plus / plein)
  : Math.max(energie ? S.energie_s * plus : 0, litres > 0.05 ? S.essence_fixe + S.essence_s * litres : 0));
// Le ratio du menu : ce que la voiture brûle vraiment, plus un demi-litre de réserve, arrondi au centième au-dessus.
function ratioPour(brule, niveau, cap) {
  let r = Math.ceil((brule + E.prep.durees.reserve / niveau) * 100 - 1e-6) / 100, limite = false;
  if (cap && r * niveau > cap + 1e-6) { r = Math.floor(cap / niveau * 100 + 1e-6) / 100; limite = r < brule; }
  return { r, litres: r * niveau, limite };
}

const sec1 = (x) => fr(x) + ' s';
const fourchette = (c) => (c.haut_s - c.bas_s < 0.15 ? '' : `entre ${fr(c.bas_s)} et ${fr(c.haut_s)}`);
const chauffeDit = (c) => (c?.regle ? 'donné par toi' : !c || !c.trains ? 'supposé : aucun train neuf encore chronométré'
  : `${fourchette(c) ? fourchette(c) + (c.fautes ? ', fautes comprises' : '') + ' ; ' : ''}rythme retrouvé après ${c.tours} tour${c.tours > 1 ? 's' : ''}${c.sortie_vue ? '' : ', tour de sortie supposé'}`);

// La fiche de l'arrêt n° i de la préparation, au même format que celle du direct (arret_precis.fiche).
function fichePrevue(K, i, P) {
  const a = K.A[i]; if (!a) return null; const S = E.prep.durees, n = a.restants;
  return { tour: a.tour, heure: hh(P.h0, a.tour / K.T * P.T), pilote: a.change ? P.pil[a.d] : null, change_s: a.change ? Math.max(0, a.arret - a.plein_s - a.pneus_s) : 0, essence: K.essence,
    energie_entree: K.essence ? null : a.e0, essence_entree: a.l0, seuil: K.essence ? null : K.seuil, niveau: K.essence ? null : a.mis, a_ratio: !K.essence, ratio: a.ratio?.r, ratio_consomme: K.brule, ratio_limite: a.ratio?.limite,
    litres: K.essence || K.brule ? a.litres : null, pneus: a.neufs, ravitaillement_s: a.plein_s, pneus_s: a.pneus_s, voie_s: K.c.voie_s, froid: a.neufs ? K.froid?.trains || K.froid?.regle ? K.froid : { cout_s: K.cf } : null, reparation_s: 0, arrets_mesures: K.c.arrets_mesures,
    pieces: [['Carrosserie et aéro', S.carrosserie, true], ['Suspension', S.suspension, false]].map(([piece, d, sur]) => ({ piece, duree_s: d, sur, seuil_s: n >= 1 ? d / n : null })), exemple: true, menu: [], note: supposees(P) };
}

const VERDICT = { 'réparer': ['fa', 'Réparer'], laisser: ['', 'Laisser'], gratuit: ['', 'Gratuit'], 'à mesurer': ['tr', 'À mesurer'] };
function reparer(f) {
  if (!f.pieces.length) return '<p class="nt">Voiture intacte : rien à réparer.</p>';
  return dt(['<Réparer', ...(f.exemple ? [] : ['Dégâts']), 'Durée', 'Rentable dès', ...(f.exemple ? [] : ['<'])], f.pieces.map((p) => `<tr><td class="l">${p.piece}</td>${f.exemple ? '' : td(p.degat)}${td((p.sur ? '' : '≈ ') + Math.round(p.duree_s) + ' s')}${td(p.seuil_s == null || p.duree_s < 0.5 ? null : fr(p.seuil_s, 2) + ' s/tour')}${f.exemple ? '' : `<td class="l"><span class="tg ${VERDICT[p.verdict][0]}">${VERDICT[p.verdict][1]}</span></td>`}</tr>`), 'd6')
    + (f.exemple ? '<p class="nt">Si tu casses : ne répare que si la pièce te coûte plus que ça à chaque tour, jusqu\'à l\'arrivée.</p>'
      : f.pieces.some((p) => p.verdict === 'à mesurer') ? '<p class="nt">Il faut un ou deux tours abîmé pour mesurer ce que ça te coûte.</p>' : '');
}
function carteArret(f, w, titre = '') {
  if (!f) return pn(w, 'stand', 'Prochain arrêt', '', titre ? manque(titre) : vide('Plus d\'arrêt prévu.'));
  const c = f.froid, immobile = [['Plein', f.ravitaillement_s], ['Pneus', f.pneus ? f.pneus_s : 0], ['Réparation', f.reparation_s], [`Attente du pilote`, f.change_s]].filter(([, v]) => v > 0.05);
  const total = f.ravitaillement_s == null ? null : immobile.reduce((s, [, v]) => s + v, 0) + f.voie_s + (c && f.pneus ? c.cout_s : 0), un = f.niveau != null;
  const regle = [...(un ? [['Énergie', Math.round(f.niveau) + ' %']] : []), ...(f.a_ratio ? [['Ratio carburant', su(f.ratio, (x) => fr(x, 2)), f.litres == null ? 'roule trois tours pour le mesurer' : `${Math.round(f.litres)} L à bord`]] : [['Essence', su(f.litres, (x) => Math.round(x) + ' L')]]), ['Pneus', f.pneus ? 'Neufs' : 'Gardés']];
  const ligneT = ([n, v, plus]) => `<tr><td class="l">${n}${plus ? `<span class="sou" style="display:block;white-space:normal">${plus}</span>` : ''}</td>${td(sec1(v))}</tr>`;
  return pn(w, 'stand', 'Prochain arrêt', f.essais ? 'si tu rentres à la fin de ce tour' : `fin du tour ${f.tour}${f.heure ? `, vers ${f.heure}` : ''}${f.pilote ? `, ${esc(f.pilote)} monte` : ''}`,
    `<div class="mets">${regle.map(([n, v, s]) => `<div><span>${n}</span><b>${v}</b>${s ? `<span>${s}</span>` : ''}</div>`).join('')}</div>`
    + f.menu.map(([n, a, b]) => `<p class="nt al">Menu du jeu : ${n.toLowerCase()} sur ${a}, mets ${b}.</p>`).join('')
    + (f.ratio_limite ? '<p class="nt al">Réservoir plein : l\'essence finira avant l\'énergie.</p>' : '')
    + `<div class="kvs">${un ? `<div>Tu rentres avec<b>${su(f.energie_entree, (x) => fr(x) + ' %')}${f.essence_entree == null || (f.a_ratio && !f.ratio) ? '' : `, ${fr(f.essence_entree)} L`}</b></div>` : `<div>Tu rentres avec<b>${su(f.essence_entree, (x) => fr(x) + ' L')}</b></div>`}${f.seuil && !f.essais ? `<div>Rentre si tu passes la ligne avec moins de<b>${fr(f.seuil)} %</b></div>` : ''}${f.ratio_consomme ? `<div>La voiture brûle, pour 1 % d'énergie<b>${fr(f.ratio_consomme, 3)} L</b></div>` : ''}</div>`
    + `<div class="deux${f.exemple ? '' : ' un'}"><div>` + (total == null ? '' : dt(['<Temps perdu', ''], [...immobile.map(ligneT), ligneT(['Voie des stands', f.voie_s]), ...(c && f.pneus ? [ligneT(['Pneus froids', c.cout_s, chauffeDit(c)])] : []), `<tr class="moi"><td class="l"><b>Total</b></td><td><b>${sec1(total)}</b></td></tr>`], 'd6'))
    + `</div><div>${reparer(f)}</div></div>` + (f.note || ''), f.arrets_mesures ? '' : verifier('durées lues dans le menu du jeu ; quatre pneus et changement de pilote pas encore chronométrés en vrai'));
}
// Préparation : le relais choisi au planning, sinon le premier arrêt. Pendant la course, le vrai.
function prochainArret(K, P, w) {
  if (!K.A.length && !memeCourse(P)?.course) return pn(w, 'stand', 'Prochain arrêt', '', vide('Aucun arrêt : un seul plein suffit.'));
  const D = memeCourse(P); if (D?.course && D.prochain !== undefined) return carteArret(D.prochain && { ...D.prochain, note: supposeesDirect(D) }, w);
  const debut = E.sel != null && P.blocs[E.sel] ? P.blocs[E.sel][1] / P.T * K.T : 0;
  const i = E.sel ? K.A.findIndex((a) => a.tour >= debut - 1) : 0;
  return carteArret(fichePrevue(K, Math.max(0, i), P), w);
}
const pleinsMini = (K) => Math.max(1, Math.ceil(K.T / K.aut - 1e-6));
// Les relais recoupés pour finir avec le moins d'arrêts possible : même ordre de pilotes, chaque relais fait un nombre entier de pleins.
function calerPleins(P) {
  for (let q = 0; q < 3; q++) { // moins d'arrêts, donc un ou deux tours de plus : on recompte
    const K = calcul(P); if (!K) return; const n = pleinsMini(K), B = P.blocs.length;
    P.blocs = P.blocs.map(([d], i) => [d, P.T * Math.round(n * i / B) / n, P.T * Math.round(n * (i + 1) / B) / n]).filter((b) => b[2] - b[1] > 1e-6);
  }
}
// Tout ce qu'on met dans la voiture, arrêt par arrêt.
function chaqueArret(K, P, w) {
  const u = K.unite, s0 = K.F[0].depart, r = (x) => (x ? fr(x.r, 2) : null);
  const lig = (n, tour, h, e, m, x, l, pneus, qui, imm, perdu) => `<tr>${td(n)}${td(tour)}${td(h)}${td(e)}<td><b>${m}</b></td>${K.essence ? '' : td(r(x), x?.limite ? 'al' : '')}${K.essence ? '' : td(l == null ? null : Math.round(l) + ' L')}${td(pneus, 'l')}${qui}${td(imm)}${td(perdu)}</tr>`;
  const L = [lig('Départ', '', hh(P.h0, 0), '', Math.round(s0.mis) + u, s0.ratio, K.brule ? s0.litres : null, 'Neufs', quiT(K.F[0].d, P.pil[K.F[0].d]), '', ''),
    ...K.A.map((a, i) => lig(i + 1, a.tour, hh(P.h0, a.tour / K.T * P.T), fr(K.essence ? a.l0 : a.e0) + u, Math.round(a.mis) + u, a.ratio, K.brule ? a.litres : null, a.neufs ? 'Neufs' : 'Gardés', quiT(a.d, P.pil[a.d]), Math.round(a.arret) + ' s', Math.round(a.perdu) + ' s'))];
  const mini = pleinsMini(K) - 1, trop = K.A.length - mini, gain = trop > 0 ? trop * (K.c.voie_s + (K.strat ? 0 : K.c.pneus_s + K.cf)) : 0; // chaque arrêt de trop : la voie des stands, les pneus et leur chauffe, l'énergie à remettre reste la même
  return pn(w, 'liste', 'À chaque arrêt', 'ce que tu règles dans le menu des stands', `<div class="tl">${dt(['Arrêt', 'Fin du tour', 'Heure', 'Rentre avec', K.essence ? 'Essence' : 'Énergie', ...(K.essence ? [] : ['Ratio', 'Essence']), '<Pneus', '<Au volant', 'Immobile', 'Perdu'], L)}</div><p class="nt">Énergie et essence : le niveau à afficher dans le menu, pas ce qu'on ajoute. Perdu : voie des stands et pneus froids compris.${K.brule || K.essence ? '' : ' Ratio : roule trois tours propres sur cette piste pour le mesurer.'}</p>${supposees(P)}`, trop > 0 ? `<span class="lg">${mini} arrêt${mini > 1 ? 's' : ''} suffi${mini > 1 ? 'sent' : 't'} : environ ${mmss(gain)} à gagner</span><button class="bt" data-a="caler">Caler les relais sur les pleins</button>` : '', true);
}
