// Combien de pneus il reste à monter, et comment les répartir quand il n'y en a pas pour chaque arrêt.
// Le total vient du jeu (telemetrie/stock_pneus.py) ou est réglé ici ; les pneus pluie ne sont pas comptés.
'use strict';

const s_ = (n) => (n > 1 ? 's' : '');
// À la préparation : ce que la course peut monter en tout, départ compris. null : on ne sait pas, donc aucune limite.
function stockPrepa(P) {
  const s = E.prep?.pneus; if (!s) return null; const total = s.regle?.total || s.jeu || null, vu = E.direct?.stock?.circuit === P.circuit ? E.direct.stock : null, avant = s.regle?.avant ?? vu?.avant ?? 0, avant_source = s.regle?.avant != null ? 'toi' : vu?.avant_source ?? null;
  return { total, jeu: s.jeu, avant, avant_source, source: s.regle?.total ? 'toi' : s.jeu ? 'jeu' : null, restants: total && Math.max(0, total - avant), trains: total ? Math.floor(Math.max(0, total - avant) / 4) : null, course: false, montes: 0, complet: true };
}
// Les pleins où monter un train neuf, avec « maxi » trains au plus : le découpage qui perd le moins de temps en tout.
// L : tours de chaque plein ; prix : un changement ; cumul(t) : s perdues en t tours sur un même train ; vie : tours avant une gomme trop usée.
function repartirTrains(L, maxi, prix, cumul, vie) {
  const n = L.length, cout = (i, j) => { let t = 0; for (let k = i; k < j; k++) t += L[k]; return cumul(t) + 30 * Math.max(0, t - vie) + (i ? prix : 0); };
  let V = Array.from({ length: n + 1 }, (_, j) => (j ? [cout(0, j), [0]] : [0, []])), mieux = V[n];
  for (let m = 2; m <= Math.min(maxi, n); m++) {
    V = V.map((_, j) => { let r = [Infinity, []]; for (let i = m - 1; i < j; i++) { const x = V[i][0] + cout(i, j); if (x < r[0]) r = [x, [...V[i][1], i]]; } return r; });
    if (V[n][0] < mieux[0] - 1e-9) mieux = V[n];
  }
  return new Set(mieux[1]);
}

const champPneus = (k, v, nom) => `<label class="hyc seul"><input data-f="pneus-${k}" value="${v ?? ''}" placeholder="?" inputmode="numeric" aria-label="${nom}" autocomplete="off"></label>`;
// Le petit tableau. trains : ce que la stratégie affichée veut monter à partir de maintenant.
function pneusDispo(s, w, veut, libre) {
  if (!s) return '';
  const src = s.source === 'jeu' ? 'donné par le jeu' : s.source === 'toi' ? `réglé par toi${s.jeu && s.jeu !== s.total ? `, le jeu dit ${s.jeu}` : ''}` : '<b class="al">données manquantes</b> : écris-le ici ou dis-le à l\'assistant';
  const manque = s.trains != null && veut > s.trains, L = (nom, v, sous = '', c = '') => `<tr><td class="l">${nom}${sous ? `<span class="sou" style="display:block;white-space:normal">${sous}</span>` : ''}</td>${v[0] === '<' ? `<td>${v}</td>` : td(v, c)}</tr>`;
  const T = [L('Total pour la course', champPneus('total', s.total, 'Pneus disponibles pour la course'), src + (s.source === 'toi' ? ', <button class="lien" data-a="pneus-jeu">effacer</button>' : '')),
    L('Déjà montés avant', champPneus('avant', s.avant, 'Pneus déjà montés avant la course'), s.avant_source === 'toi' ? 'réglé par toi, <button class="lien" data-a="duree-mesure" data-v="avant">reprendre le compte automatique</button>' : s.avant_source ? 'compté en qualification' : 'la qualification se compte toute seule, appli ouverte')];
  if (s.course) T.push(L('Montés depuis le départ', String(s.montes), s.complet ? 'train du départ compris' : 'compte incomplet : appli lancée en cours de course, ajoute les autres au-dessus'));
  T.push(L(s.course ? 'Restent à monter' : 'Pour la course', s.restants == null ? ND : `<b>${s.restants}</b>`, s.trains == null ? '' : `${s.trains} train${s_(s.trains)} complet${s_(s.trains)}${s.restants % 4 ? ` et ${s.restants % 4} pneu${s_(s.restants % 4)}` : ''}${s.course ? '' : ', celui du départ compris'}`));
  if (veut != null) T.push(L('Ta stratégie en monte', `${veut * 4}`, `${veut} train${s_(veut)}${manque ? ', il n\'y en a pas assez' : ''}`, manque ? 'al' : ''));
  return pn(w, 'pneu', 'Pneus disponibles', 'pneus secs, compte par pneu', dt(['<', 'Pneus'], T)
    + (s.trains == null ? '<p class="nt">Sans ce nombre, aucune limite n\'est comptée : la stratégie peut demander plus de trains que tu n\'en as.</p>' : libre || ''), s.source === 'jeu' ? verifier('le total lu dans le jeu n\'a pas encore été comparé à une vraie course') : '');
}
