// Le planning des relais à la souris (ou au doigt). Dans la préparation : attraper un relais pour le mettre ailleurs ou le donner
// à un autre pilote, tirer un bord pour l'allonger. En direct : les arrêts viennent du calcul, on choisit qui monte.
'use strict';
const RL = { geste: null }, CRAN_H = 1 / 12, SEUIL = 5; // on règle à cinq minutes près ; en dessous de SEUIL pixels, c'est un simple appui
const maintenantPlan = (P) => { const d = memeCourse(P); return d?.course && Math.abs(d.duree_h - P.T) < 0.2 ? d.ecoule_h : null; }; // pendant la course préparée : ce qui est roulé ne bouge plus
const figes = (blocs, now) => (now == null ? 0 : blocs.filter((b) => b[1] <= now).length);
const indexPilote = (P, nom) => { const i = P.pil.indexOf(nom); return i >= 0 ? i : P.pil.findIndex((n) => estPilote(P.pil, n, nom)); };

function deplacer(blocs, j, d, milieu, now) { // le relais j passe au pilote d, à l'endroit visé ; les autres se resserrent autour
  const F = figes(blocs, now); if (j < F) return blocs;
  const L = blocs.slice(F), b = L.splice(j - F, 1)[0], base = blocs[F][1], long = b[2] - b[1]; let t = base, i = 0, loin = Infinity;
  for (let k = 0, x = base + long / 2; k <= L.length; k++) { const e = Math.abs(x - milieu); if (e < loin - 1e-9) { loin = e; i = k; } if (k < L.length) x += L[k][2] - L[k][1]; } // la place dont le milieu est le plus près
  L.splice(i, 0, [d, b[1], b[2]]);
  const R = [...blocs.slice(0, F), ...L.map(([q, a, z]) => { const r = [q, t, t + z - a]; t = r[2]; return r; })]; R.at(-1)[2] = blocs.at(-1)[2]; R.place = F + i; return R;
}
function etirer(blocs, j, t, now) { // la limite entre le relais j et le suivant va à l'heure t
  const a = blocs[j], b = blocs[j + 1], mini = Math.min(CRAN_H, (b[2] - a[1]) / 2), v = borne(Math.round(t / CRAN_H) * CRAN_H, Math.max(a[1], now ?? 0) + mini, b[2] - mini);
  return v > b[2] - mini + 1e-6 ? blocs : blocs.map((x, i) => (i === j ? [x[0], x[1], v] : i === j + 1 ? [x[0], v, x[2]] : [...x]));
}
function donner(P, a, z, d) { // de l'heure a à l'heure z, c'est le pilote d ; un reste de moins d'un quart d'heure suit (l'arrêt calculé tombe rarement pile sur le planning)
  for (const b of P.blocs) { if (b[1] < a && a < b[2] && a - b[1] < 0.25) a = b[1]; if (b[1] < z && z < b[2] && b[2] - z < 0.25) z = b[2]; }
  const L = P.blocs.flatMap((b) => [[b[0], b[1], Math.min(b[2], a)], [b[0], Math.max(b[1], z), b[2]]].filter((x) => x[2] - x[1] > 0.01)); L.push([d, Math.max(0, a), Math.min(P.T, z)]);
  P.blocs = L.sort((x, y) => x[1] - y[1]).reduce((R, b) => { const p = R.at(-1); if (p && p[0] === b[0] && (Math.abs(p[2] - a) < 0.01 || Math.abs(p[2] - z) < 0.01)) p[2] = b[2]; else { if (p) b[1] = p[2]; R.push(b); } return R; }, []); // pas de trou, pas de doublon
}
function monter(D, P, j, nom, milieu) { // en direct : la nouvelle suite de pilotes des arrêts prévus, ou null si rien ne change
  const V = D.blocs.map((b, i) => [b, i]).filter(([b]) => b.etat === 'prévu'), fin = (b) => b.b ?? P.T, k = V.findIndex(([, i]) => i === j); if (k < 0) return null;
  const noms = V.map(([b]) => D.pil[b.d]), avant = [...noms], vise = V.findIndex(([b]) => milieu < fin(b)); noms.splice(k, 1); noms.splice(vise < 0 ? V.length - 1 : vise, 0, nom);
  return { V: V.map(([b, i], q) => ({ i, a: b.a, z: fin(b), nom: noms[q], change: noms[q] !== avant[q] })), bouge: noms.some((n, q) => n !== avant[q]) };
}

function lieu(g, ev) { // où est la souris sur le planning : l'heure, et la ligne (le pilote)
  const S = document.querySelector(g.ou), L = [...S.querySelectorAll('.lig[data-nom]')], c = L[0].querySelector('.cases').getBoundingClientRect(), d = L.map((l) => { const r = l.getBoundingClientRect(); return Math.abs(ev.clientY - (r.top + r.bottom) / 2); });
  return { t: (ev.clientX - c.left) / c.width * g.T, ligne: d.indexOf(Math.min(...d)), noms: L.map((l) => l.dataset.nom) };
}
function etiquetteGeste(g, ev, t) {
  g.bulle ??= document.body.appendChild(Object.assign(document.createElement('div'), { className: 'bulle' })); g.bulle.innerHTML = t;
  const z = +document.documentElement.style.zoom || 1; g.bulle.style.left = Math.min(ev.clientX / z + 14, innerWidth / z - g.bulle.offsetWidth - 8) + 'px'; g.bulle.style.top = (ev.clientY / z + 18) + 'px';
}
const direRelais = (P, b, K) => `<b>${esc(P.pil[b[0]])}</b> ${hh(P.h0, b[1])} à ${hh(P.h0, b[2])}<br>${duree(b[2] - b[1])}, ${Math.max(1, Math.round((b[2] - b[1]) / P.T * K.NT))} tours`;
const remplacer = (P) => { if (rapide()) E.rapide = P; else E.plans[E.i] = P; };

$('page').addEventListener('pointerdown', (ev) => {
  const r = ev.target.closest('.plan[data-prise] .r.libre'); if (!r || ev.button || enModif() || RL.geste) return;
  const S = r.closest('.plan'), bord = ev.target.closest('.bo'), P = plan(), j = +r.dataset.j; if (!P) return;
  RL.geste = { type: S.dataset.prise, ou: `.plan[data-prise="${S.dataset.prise}"]`, T: +S.dataset.t, j, bord: bord ? (bord.classList.contains('g') ? j - 1 : j) : null, x: ev.clientX, y: ev.clientY, id: ev.pointerId, P: cloner(P), D: E.direct && cloner(E.direct), now: maintenantPlan(P), pris: false };
  RL.geste.saisie = lieu(RL.geste, ev).t;
});
$('page').addEventListener('pointermove', (ev) => {
  const g = RL.geste; if (!g || ev.pointerId !== g.id) return;
  if (!g.pris) { if (Math.hypot(ev.clientX - g.x, ev.clientY - g.y) < SEUIL) return; g.pris = true; $('page').setPointerCapture(g.id); E.sel = null; E.choix = false; }
  ev.preventDefault(); const l = lieu(g, ev), P = cloner(g.P);
  if (g.type === 'direct') {
    const b = g.D.blocs[g.j], nom = l.noms[l.ligne]; if (indexPilote(P, nom) < 0) { etiquetteGeste(g, ev, `${esc(nom)} n'est pas dans ton planning`); g.M = null; return; }
    g.M = monter(g.D, g.P, g.j, nom, l.t); etiquetteGeste(g, ev, `<b>${esc(nom)}</b> monte ${g.D.h0 == null ? '' : `à ${hh(g.D.h0, g.M.V.find((v) => l.t < v.z)?.a ?? b.a)}`}`);
    const cle = JSON.stringify(g.M.V.map((v) => v.nom)); if (cle === g.cle) return; g.cle = cle;
    E.direct = cloner(g.D); g.M.V.forEach((v) => { let d = E.direct.pil.indexOf(v.nom); if (d < 0) d = E.direct.pil.push(v.nom) - 1; E.direct.blocs[v.i].d = d; });
  } else {
    if (g.bord != null) P.blocs = etirer(g.P.blocs, g.bord, l.t, g.now);
    else { const b = g.P.blocs[g.j]; P.blocs = deplacer(g.P.blocs, g.j, l.ligne, (b[1] + b[2]) / 2 + l.t - g.saisie, g.now); g.tenu = P.blocs.place; }
    const cle = JSON.stringify(P.blocs), K = calcul(P);
    etiquetteGeste(g, ev, g.bord != null ? direRelais(P, P.blocs[g.bord], K) + '<br>' + direRelais(P, P.blocs[g.bord + 1], K) : direRelais(P, P.blocs[g.tenu ?? g.j], K));
    if (cle === g.cle) return; g.cle = cle; remplacer(P);
  }
  if (!g.image) g.image = requestAnimationFrame(() => { g.image = 0; if (RL.geste === g) rendre(); }); // tout est recalculé pendant le geste
});
function lacher(garder) {
  const g = RL.geste; if (!g) return; RL.geste = null; g.bulle?.remove(); if (!g.pris) return;
  if (g.type === 'direct') {
    if (garder && g.M?.bouge) { E.avant = g.P; const P = cloner(g.P); g.M.V.filter((v) => v.change).forEach((v) => donner(P, v.a, v.z, indexPilote(P, v.nom))); remplacer(P); sauver(); } else E.direct = g.D;
    prochainDirect = 0; rendre(); return;
  }
  if (!garder || JSON.stringify(plan().blocs) === JSON.stringify(g.P.blocs)) remplacer(g.P); else { delete plan().blocs.place; E.avant = g.P; sauver(); }
  rendre();
}
$('page').addEventListener('pointerup', () => lacher(true));
$('page').addEventListener('pointercancel', () => lacher(false));
addEventListener('keydown', (ev) => { if (ev.key === 'Escape' && RL.geste) lacher(false); });
