// La fiche d'une voiture, ouverte en touchant sa ligne au classement : la mienne avec tout ce que le jeu en dit, une autre avec ses stats face aux miennes.
'use strict';
const pct = (x, n = 0) => su(x, (v) => fr(v, n) + ' %');
const casesV = (L) => `<div class="cv">${L.filter(Boolean).map(([n, v, x]) => `<div><span>${n}</span><b>${su(v)}</b>${x ? `<small>${x}</small>` : ''}</div>`).join('')}</div>`;
const partie = (t, c) => `<h3>${t}</h3>${c}`;
function volet() {
  const D = E.direct, v = E.fiche_v != null && D?.classement.find((x) => x.id === E.fiche_v); if (!v?.inf) return '';
  const I = v.inf, moi = D.classement.find((x) => x.moi), M = moi.inf, C = D.carburant, en = C.energie, U = en ? ' %' : ' L', roues = ['Avant gauche', 'Avant droit', 'Arrière gauche', 'Arrière droit'];
  const ecart = v.moi ? null : !D.course ? su(v.c, (x) => `${sg(x, 3)} s`) : v.tours ? `${sg(v.tours, 0)} tour${Math.abs(v.tours) > 1 ? 's' : ''}` : su(v.g, (x) => `${fr(Math.abs(x))} s`);
  const ou = v.moi ? '' : !D.course ? 'au meilleur tour' : (v.tours || v.g) < 0 ? 'devant nous' : 'derrière nous';
  const secteurs = v.moi ? dt(['<', 'S1', 'S2', 'S3', 'Tour'], [['Meilleurs secteurs', v.sec], ['Meilleur tour', I.ms], ['Dernier tour', I.ds]].map(([n, s]) => `<tr><td class="l">${n}</td>${[0, 1, 2].map((i) => td(s?.[i] && fr(s[i], 3))).join('')}${td(s?.every?.((x) => x) ? tps(s.reduce((a, b) => a + b, 0), 3) : null)}</tr>`), 'd6')
    : dt(['<', '<Lui', '<Nous', 'Écart'].map((x) => x.replace('<Lui', 'Lui').replace('<Nous', 'Nous')), [['S1', v.sec?.[0], moi.sec?.[0], 3], ['S2', v.sec?.[1], moi.sec?.[1], 3], ['S3', v.sec?.[2], moi.sec?.[2], 3], ['Meilleur tour', v.m, moi.m, 0], ['Moyenne, 5 tours', I.m5, M.m5, 0], ['Vitesse de pointe', I.vm, M.vm, 1]].map(([n, a, b, t]) => {
      const f = (x) => (t === 3 ? fr(x, 3) : t ? `${Math.round(x)} km/h` : tps(x, 3)), e = a != null && b != null ? a - b : null; return `<tr><td class="l">${n}</td>${td(a && f(a))}${td(b && f(b))}${td(e == null ? null : sg(e, t === 1 ? 0 : 3), !e || Math.abs(e) < 0.0005 ? '' : (t === 1 ? e > 0 : e < 0) ? 'ro' : 'mo')}</tr>`; }), 'd6') + '<p class="nt">En rouge, il est plus rapide que nous.</p>';
  const Q = D.course && prevuDe(v, D), dit = (t, q) => { const d = q == null && v.prevu?.derniers?.find((x) => x[0] === t); return d ? pneusTxt(d[2], d[3] === 'calcul') : pneusTxt(q); };
  const p = D.pneus, pneus = v.moi && p.roues[0].u != null ? dt(['<Roue', 'Reste', 'Par tour', 'Cœur', 'Pression', 'Frein'], p.roues.map((r, i) => `<tr><td class="l">${roues[i]}</td>${td(r.creve ? 'Crevé' : Math.round(r.u) + ' %', r.creve || r.u < 40 ? 'al' : '')}${td(r.par_tour == null ? null : fr(r.par_tour, 2) + ' %')}${td(r.c ? Math.round(r.c) + ' °C' : null)}${td(r.k == null ? null : (PRESSION[D.pression] || ((x) => Math.round(x) + ' kPa'))(r.k))}${td(r.f == null ? null : Math.round(r.f) + ' °C')}</tr>`), 'd6')
    : I.us ? dt(roues.map((r) => r.replace('Avant ', 'Av. ').replace('Arrière ', 'Arr. ')), [`<tr>${I.us.map((x) => td(x == null ? null : Math.round(x) + ' %', x != null && x < 40 ? 'al' : '')).join('')}</tr>`], 'd6') : '';
  const X = v.moi && D.moi, etat = !v.moi ? casesV([['Carrosserie', I.de == null ? null : I.de ? 'Touchée' : 'Intacte'], ['Crevaisons', I.cr], ['Pénalités', I.pe]])
    : X && casesV([['Carrosserie', X.carrosserie.length ? 'Touchée' : 'Intacte', esc(X.carrosserie.join(', '))], ['Aérodynamique', X.aero == null ? null : X.aero ? pct(X.aero) + ' abîmée' : 'Intacte'], ['Suspension', X.suspension == null ? null : X.suspension ? pct(X.suspension) + ' abîmée' : 'Intacte'], ['Réparation', X.reparation == null ? null : X.reparation ? mmss(X.reparation) : 'Aucune'], ['Pénalités', I.pe], ['Limites de piste', X.limites == null ? null : fr(X.limites, X.limites % 1 ? 1 : 0), X.limites_max ? `pénalité à ${X.limites_max}` : ''], ['Eau', su(X.eau, (x) => Math.round(x) + ' °C')], ['Huile', su(X.huile, (x) => Math.round(x) + ' °C')]]);
  return `<section class="volet" aria-label="Fiche de la voiture"><header><span class="nm">${esc(v.num || '–')}</span><h2>${v.moi ? 'Notre voiture' : esc(v.nom)}</h2><button class="bt" data-a="voiture" data-v="${v.id}" aria-label="Fermer la fiche">Fermer</button></header>
    <p class="nd">${[v.moi ? v.nom : '', I.pi, I.eq].filter(Boolean).map(esc).join(' · ')}</p>
    ${casesV([['Position', 'P' + v.p], v.moi ? null : ['Écart', ecart, ou], ['Dernier tour', v.s && tps(v.s, 3)], ['Meilleur tour', v.m && tps(v.m, 3)], v.moi ? ['Moyenne, 5 tours', I.m5 && tps(I.m5, 3)] : null, v.moi ? ['Vitesse de pointe', su(I.vm, (x) => Math.round(x) + ' km/h')] : null, ['Tours', I.to], ['Arrêts', v.x, v.stand ? 'au stand' : '']])}
    ${Q ? partie('Prochain arrêt probable', casesV([['Dans', dansTxt(v, D)], ['Pneus', auBout(Q, D) ? null : pneusTxt(Q.pneus)], ['Place après', auBout(Q, D) ? null : su(Q.sortie, (x) => 'P' + x)], ['Arrêts restants', Q.restants]])) : ''}
    ${partie(en ? 'Énergie' : 'Essence', casesV([['Reste', v.moi ? su(C.reste, (x) => fr(x) + U) : pct(v.e)], X?.litres != null && en ? ['Essence', fr(X.litres) + ' L'] : null, ['Par tour', v.moi ? su(C.conso, (x) => fr(x, 2) + U) : pct(I.co, 2)], ['Autonomie', su(v.arret, (x) => fr(x) + ' tours')], D.course ? ['Arrêt au plus tard', su(Q?.tard, (x) => 'tour ' + x)] : null]))}
    ${partie('Pneus', casesV([['Gomme', I.go ? esc(I.go) : null], ['Âge', su(v.age, (x) => `${x} tour${x > 1 ? 's' : ''}`)]]) + pneus)}
    ${partie(v.moi ? 'Secteurs' : 'Face à nous', secteurs)}
    ${I.h?.length > 1 ? partie('Derniers tours', gf('v-tours', 170, 'Derniers tours') + (v.moi ? '' : `<p>${lg(KE[1], `N° ${esc(v.num || '–')}`)} ${lg(KE[0], 'Nous')}</p>`)) : ''}
    ${etat ? partie('État', etat) : ''}
    ${X ? partie('Réglages au volant', casesV([['Antipatinage', X.tc], ['ABS', X.abs], ['Freins avant', pct(X.frein_av, 1)], ['Cartographie', X.carto], ['Barre avant', X.barre_av], ['Barre arrière', X.barre_ar]])) : ''}
    ${I.ar?.length ? partie('Arrêts mesurés', dt(['Tour', 'À l\'arrêt', 'Voie des stands', '<Pneus'], I.ar.map(([t, a, b, q]) => `<tr>${td(t)}${td(a == null ? null : Math.round(a) + ' s')}${td(b == null ? null : Math.round(b) + ' s')}${td(dit(t, q), 'l')}</tr>`), 'd6')) : ''}
  </section>`;
}
G['v-tours'] = (w, h, n) => {
  const D = E.direct, v = D.classement.find((x) => x.id === E.fiche_v), moi = D.classement.find((x) => x.moi), L = v.inf.h.filter((x) => !x[2]), N = v.moi ? [] : moi.inf.h.filter((x) => !x[2]), t = [...L, ...N]; if (!t.length) return T_(w / 2, h / 2, 'n.c.');
  const y = echelleTemps(t.map((x) => x[1])), x = [Math.min(...t.map((q) => q[0])) - 0.5, Math.max(...t.map((q) => q[0])) + 0.5], c = cadre(w, h, { x, y, ml: 56, yt: pas(...y, 4).map((q) => [q, tps(q)]), xt: pas(...x, 6).filter(Number.isInteger).map((q) => [q, q]) }), k = v.moi ? KE[0] : KE[1], dans = (P) => P.filter((q) => q[1] <= y[1]);
  GS[n] = { c, tip: (q) => { const i = Math.round(q), a = L.find((z) => z[0] === i), b = N.find((z) => z[0] === i); return (a || b) && `<b>Tour ${i}</b>${a ? `<br>${v.moi ? 'Nous' : 'N° ' + esc(v.num)} ${tps(a[1], 3)}` : ''}${b ? `<br>Nous ${tps(b[1], 3)}` : ''}`; } };
  const trace = (P, q) => ligne(c, P, q, { e: 2 }) + P.map((z) => `<circle cx="${c.X(z[0]).toFixed(1)}" cy="${c.Y(z[1]).toFixed(1)}" r="3" fill="${q}"/>`).join('');
  return c.s + trace(dans(N), KE[0]) + trace(dans(L), k);
};
const ACT_VOITURE = { voiture(v) { E.fiche_v = E.fiche_v === +v ? null : +v; rendre(); } };
addEventListener('keydown', (ev) => { if (ev.key === 'Escape' && E.fiche_v != null && page === 'direct' && !RL.geste) { E.fiche_v = null; rendre(); } });

// Les prochains arrêts probables de toute la classe, sur la même échelle de tours : qui s'arrête avant nous, avec quels pneus, et où il ressort.
const decalage = (v, D) => (v.moi || v.inf?.to == null ? 0 : D.tour - 1 - v.inf.to); // chaque voiture compte ses propres tours : on ramène tout aux nôtres
function prevuDe(v, D) {
  const q = v.prevu || (v.inf?.at ? { tour: v.inf.at, tard: v.inf.at } : null), P = v.moi && D.plan.arrets; // pour nous, le plan de course prime : la même réponse partout
  if (P && !D.plan.infaisable) return { ...q, tour: P[0]?.tour, tot: D.fenetre?.au_plus_tot, tard: D.fenetre?.au_plus_tard, pneus: P[0] && !!P[0].pneus, restants: P.length };
  const e = decalage(v, D); return q && { ...q, ...Object.fromEntries(['tot', 'tour', 'tard'].map((k) => [k, q[k] && q[k] + e])) };
}
const auBout = (q, D) => !!q && ((D.tour_arrivee && q.tour >= D.tour_arrivee) || q.restants === 0);
const dansTxt = (v, D) => { const q = prevuDe(v, D); return auBout(q, D) ? 'va au bout' : q?.tour ? (q.tour <= D.tour ? 'ce tour' : `${v.moi ? '' : '≈ '}${q.tour - D.tour} t`) : null; }; // la même réponse au classement et dans la frise
const pneusTxt = (q, calcul) => (q == null ? null : `${q ? 'Neufs' : 'Gardés'}${calcul ? ' <span class="sou" title="Déduit du temps passé à l\'arrêt">déduit</span>' : ''}`);
function prochainsArrets(D) {
  const L = D.classement.map((v) => [v, prevuDe(v, D)]), fin = D.tour_arrivee, X0 = D.tour, X1 = Math.max(X0 + 6, Math.min(fin ? fin + 0.5 : Infinity, Math.max(...L.map(([, q]) => q?.tard || q?.tour || 0)) + 1.5)), px = (t) => borne((t - X0) / (X1 - X0) * 100, 0, 100).toFixed(2) + '%';
  const reperes = pas(X0, X1, 8).filter(Number.isInteger), nous = L.find(([v]) => v.moi)?.[1]?.tour;
  if (!L.some(([, q]) => q?.tour)) return pn(24, 'stand', 'Prochains arrêts', 'de toute la classe', (L.every(([v, q]) => v.stand || auBout(q, D)) ? vide('Plus aucun arrêt prévu : toute la classe va au bout.') : manque('Il faut deux ou trois tours pour estimer les arrêts de chacun.')), '', true);
  const frise = (v, q) => { const bout = !q?.tour || auBout(q, D); return `<div class="fr">${reperes.map((t) => `<i class="re" style="left:${px(t)}"></i>`).join('')}${nous && !v.moi && nous < X1 ? `<i class="nous" style="left:${px(nous)}"></i>` : ''}${bout ? '' : `${q.tot && q.tard > q.tot ? `<i class="fen" style="left:${px(q.tot)};width:calc(${px(q.tard)} - ${px(q.tot)})"></i>` : ''}<b class="${v.moi ? 'moi' : ''}" style="left:${px(q.tour)}">${q.tour}</b>`}</div>`; };
  return pn(24, 'stand', 'Prochains arrêts', 'probables, de toute la classe', `<div class="tl">${dt(['P', 'N°', '<Voiture', `<<div class="fr ech">${reperes.map((t) => `<span style="left:${px(t)}">${t === X0 ? 'Tour ' + t : t}</span>`).join('')}</div>`, 'Prochain', '<Pneus', 'Place après', 'Restants', 'Dernier arrêt', '<Pneus montés'], L.map(([v, q]) => {
    const der = q?.derniers?.at?.(-1) || (v.inf?.ar?.length ? (([t, a, , p]) => [t, a, p, 'vu'])(v.inf.ar.at(-1)) : null), bout = auBout(q, D);
    return `<tr class="${v.moi ? 'moi' : ''} ${E.fiche_v === v.id ? 'on' : ''}" ${v.inf ? `tabindex="0" data-a="voiture" data-v="${v.id}"` : ''}>${td(v.p)}<td><span class="nm">${esc(v.num || '–')}</span></td><td class="l nom vo" title="${esc(v.nom)}">${esc(v.moi ? 'Nous' : v.nom)}</td><td class="l frc">${frise(v, q)}</td>${v.stand ? td('au stand', 'al') : td(dansTxt(v, D))}${bout ? '<td></td><td></td>' : td(pneusTxt(q?.pneus), 'l') + td(q?.sortie && 'P' + q.sortie)}${td(q?.restants)}${der ? td(`tour ${der[0]}${der[1] == null ? '' : `, ${Math.round(der[1])} s`}`) + td(pneusTxt(der[2], der[3] === 'calcul'), 'l') : td('aucun') + '<td></td>'}</tr>`;
  }), 'arr')}</div><p class="nt">Le chiffre est le tour d'arrêt le plus probable, d'après l'énergie qui reste à chacun. La barre va du plus tôt au plus tard, le trait vert est notre arrêt. Tout est compté dans nos tours. Place après : la sienne un tour après l\'arrêt.</p>`, lg('#c8ff5a', 'Nous'), true);
}
