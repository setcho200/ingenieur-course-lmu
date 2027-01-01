// Outils communs : mise en forme des chiffres, morceaux d'écran, moteur de graphiques. Aucune donnée ici.
'use strict';
const $ = (id) => document.getElementById(id);
const pont = () => window.pywebview.api;
const COUL = ['#2fc08a', '#dcae38', '#7c9cf5', '#e0709f', '#5cc7d6'], SECT = ['#3aa0ff', '#b678ff', '#19c3a6'], KE = ['#c8ff5a', '#8fcbf5'];
const coul = (d) => COUL[d % COUL.length];
// Tout texte venu du jeu (noms de pilotes, de voitures) passe par esc : n'importe qui peut choisir son nom en ligne.
const esc = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => '&#' + c.charCodeAt(0) + ';');
const ND = '<span class="nd" title="Données manquantes">n.c.</span>';
const mix = (a, b, t) => a.map((q, i) => Math.round(q + (b[i] - q) * t)); // entre deux couleurs
const su = (x, f = (v) => v) => (x == null || Number.isNaN(x) ? ND : f(x));
const fr = (x, n = 1) => x.toFixed(n).replace('.', ',');
const sg = (x, n = 1) => { const t = fr(Math.abs(x), n); return (/[1-9]/.test(t) ? (x > 0 ? '+' : '−') : '') + t; };
const tps = (s, n = 1) => { const v = +s.toFixed(n), m = Math.floor(v / 60); return m + ':' + (v - m * 60).toFixed(n).padStart(n ? 3 + n : 2, '0').replace('.', ','); };
const mmss = (s) => { const t = Math.round(s); return t < 60 ? t + ' s' : Math.floor(t / 60) + ' min ' + String(t % 60).padStart(2, '0'); };
const hh = (h0, t) => { const m = ((Math.round((h0 + t) * 60) % 1440) + 1440) % 1440; return Math.floor(m / 60) + ' h ' + String(m % 60).padStart(2, '0'); };
const duree = (d) => { const m = Math.round(d * 60); return Math.floor(m / 60) + ' h' + (m % 60 ? ' ' + String(m % 60).padStart(2, '0') : ''); };
const jour = (d) => { const m = /^(\d+)-(\d+)-(\d+) (\d+):(\d+)/.exec(d || ''); return m ? `${+m[3]}/${m[2]} à ${+m[4]} h ${m[5]}` : ''; };
const deA = (a, b) => (a === b ? String(a) : `${a} à ${b}`);
const moy = (a) => a.reduce((s, x) => s + x, 0) / a.length;
const borne = (x, a, b) => Math.min(b, Math.max(a, x));
const quant = (a, q) => { const s = [...a].sort((x, y) => x - y), i = (s.length - 1) * q, k = Math.floor(i); return s[k] + (s[Math.min(k + 1, s.length - 1)] - s[k]) * (i - k); };
const pas = (min, max, n) => { // graduations rondes : 1, 2 ou 5 fois une puissance de 10
  const b = (max - min) / n, p = 10 ** Math.floor(Math.log10(b)), k = [1, 2, 5, 10].find((x) => x * p >= b) * p, r = [];
  for (let v = Math.ceil(min / k - 1e-9) * k; v <= max + 1e-9; v += k) r.push(+v.toFixed(6));
  return r;
};

// ---------------------------------------------------------------- morceaux d'écran
const IC = { maj: 'M20 11a8 8 0 0 0-14.5-4M4 13a8 8 0 0 0 14.5 4M5 3v4h4M19 21v-4h-4', donnees: 'M12 4v11M7 10l5 5 5-5M4 20h16', maison: 'M3 11l9-8 9 8M6 9v11h12V9', plus: 'M12 5v14M5 12h14', plan: 'M3 6h11M8 12h12M4 18h9', direct: 'M3 12h4l3-8 4 16 3-8h4', revoir: 'M4 12a8 8 0 1 0 3-6.2M4 4v4h4M12 8v5l3 2', jour: 'M12 7v5l4 2M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18', courbe: 'M3 20h18M4 15l5-6 4 4 7-8', liste: 'M4 6h16M4 12h16M4 18h16', pneu: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8', eclair: 'M13 2L5 14h6l-1 8 8-12h-6z', pluie: 'M7 15a4 4 0 0 1 0-8 5 5 0 0 1 10 1 3.5 3.5 0 0 1 0 7M8 18l-1 3M13 18l-1 3', piste: 'M6 20c-5-4 0-8 4-8s4-8 8-8 4 7 0 9-3 7-12 7', stand: 'M5 21V4h14l-3 4 3 4H5', podium: 'M7 4h10v5a5 5 0 0 1-10 0zM12 14v4M8 21h8', compare: 'M8 4v16M16 4v16M4 8l4-4 4 4M12 16l4 4 4-4', pilote: 'M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8M4 21c1-5 4-7 8-7s7 2 8 7', tuiles: 'M3 3h8v11H3zM14 3h7v6h-7zM14 12h7v9h-7zM3 17h8v4H3z', reglages: 'M4 7h10M18 7h2M14 4v6M4 17h2M10 17h10M10 14v6' };
const ic = (n) => `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="${IC[n]}"/></svg>`;
const kp = (l) => `<div class="kp">${l.map(([n, v, s, c]) => `<div class="${c || ''}"><span>${n}</span><b>${v}${s ? `<small>${s}</small>` : ''}</b></div>`).join('')}</div>`;
// Une carte : largeur sur 24, icône, titre, précision, contenu ; droite = légende ou boutons, large = toute la ligne sur petit écran
const tete = (icone, titre, plus = '', droite = '') => `<header>${ic(icone)}<h2>${titre}</h2>${plus ? `<span>${plus}</span>` : ''}${droite ? `<div class="c">${droite}</div>` : ''}</header>`;
// Son titre est aussi son nom dans la disposition choisie (tuiles.js) : Essence et Énergie sont la même carte.
const pn = (w, icone, titre, plus, corps, droite = '', large = false) => `<section class="pn ${large ? 'lar' : ''}" data-k="${titre === 'Essence' ? 'Énergie' : titre}" style="--w:${w}">${tete(icone, titre, plus, droite)}${corps}</section>`;
const vide = (t) => `<div class="vd">${t}</div>`;
// Rien de mesuré ni de donné : on le dit, avec ce qu'il faut faire. Jamais un chiffre à la place.
const manque = (t) => vide(`<span><b>Données manquantes</b><br>${t}</span>`);
const gf = (n, h, t) => `<div class="gf" data-g="${n}" data-t="${esc(t)}" style="--h:${h}px"></div>`;
const lg = (k, t) => `<span class="lg" style="--k:${k}"><i></i>${t}</span>`;
const verifier = (t) => `<em class="av_" title="${esc(t)}">à vérifier en jeu</em>`;
const dt = (t, l, c = '') => `<div class="tw"><table class="dt ${c}"><thead><tr>${t.map((x) => (x[0] === '<' ? `<th class="l">${x.slice(1)}</th>` : `<th>${x}</th>`)).join('')}</tr></thead><tbody>${l.join('')}</tbody></table></div>`;
const td = (x, c = '') => `<td class="${c}">${su(x)}</td>`;
const quiT = (d, n) => `<td class="l nom" title="${esc(n)}"><i class="pt" style="--k:${coul(d)}"></i>${esc(n)}</td>`;
const chaud = (v, m) => `style="background:rgba(255,150,60,${(borne(v / m, 0, 1) * 0.62).toFixed(2)})"`;
const compteur = (a, d, v, nom) => `<div class="sg"><button class="bt" data-a="${a}" data-v="-${d}" aria-label="${nom} : moins">−</button><output>${v}</output><button class="bt" data-a="${a}" data-v="${d}" aria-label="${nom} : plus">+</button></div>`;
// Choisir une voiture, partout pareil. V : [{cle, p, num, nom, plus}] ; debut : les choix d'avant les voitures, [[valeur, texte]].
const choixVoiture = (champ, V, choisie, debut = []) => `<select data-f="${champ}" aria-label="Voiture à comparer">${debut.map(([k, x]) => `<option value="${esc(k)}" ${k === choisie ? 'selected' : ''}>${esc(x)}</option>`).join('')}${V.length ? `<optgroup label="Une voiture de la classe">${V.map((v) => `<option value="${esc(v.cle)}" ${String(v.cle) === choisie ? 'selected' : ''}>${esc([v.p && 'P' + v.p, 'n° ' + (v.num || '?'), v.nom, v.plus].filter(Boolean).join(', '))}</option>`).join('')}</optgroup>` : ''}</select>`;
const segments = (a, o, v) => `<div class="sg">${o.map(([k, x]) => `<button class="bt" data-a="${a}" data-v="${k}" aria-pressed="${k === v}">${x}</button>`).join('')}</div>`;

// ---------------------------------------------------------------- graphiques : redessinés à la taille réelle de leur case
const GS = {}, G = {}; // GS : ce qu'il faut pour le survol ; G : les dessins, fonction (largeur, hauteur, nom)
const T_ = (x, y, t, a = 'middle', c = '') => `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" text-anchor="${a}" class="${c}">${t}</text>`;
function cadre(w, h, o) {
  const ml = o.ml ?? 46, mr = o.mr ?? 10, mt = o.mt ?? 8, mb = o.mb ?? 20;
  const X = (v) => ml + (v - o.x[0]) / ((o.x[1] - o.x[0]) || 1) * (w - ml - mr);
  const Y = (v) => mt + (o.inv ? v - o.y[0] : o.y[1] - v) / ((o.y[1] - o.y[0]) || 1) * (h - mt - mb);
  let s = (o.yt || []).map(([v, t]) => `<path d="M${ml} ${Y(v).toFixed(1)}H${w - mr}" stroke="#1c3b35"/>${T_(ml - 6, Y(v) + 4, t, 'end')}`).join('');
  s += (o.xt || []).map(([v, t]) => { const bord = X(v) > w - 22; return `<path d="M${X(v).toFixed(1)} ${h - mb}v4" stroke="#3a6b5f"/>${T_(bord ? w - 1 : X(v), h - 5, t, bord ? 'end' : 'middle')}`; }).join('');
  return { X, Y, s: s + `<path d="M${ml} ${h - mb}H${w - mr}" stroke="#3a6b5f"/>`, ml, mr, mt, mb, x: o.x, bas: h - mb };
}
const ligne = (c, p, k, o = {}) => (p.length < 2 ? '' : `<path d="M${p.map((q) => c.X(q[0]).toFixed(1) + ' ' + c.Y(q[1]).toFixed(1)).join('L')}" fill="none" stroke="${k}" stroke-width="${o.e || 2}" stroke-linejoin="round" ${o.t ? `stroke-dasharray="${o.t}"` : ''}/>`);
const vertical = (c, x, k, t = '') => `<path d="M${c.X(x).toFixed(1)} ${c.mt}V${c.bas}" stroke="${k}" ${t ? `stroke-dasharray="${t}"` : ''}/>`;
// moyenne glissante des tours propres, coupée à chaque changement de pilote ou de relais
function glissante(L) {
  const S = []; let c = [];
  for (const l of L) { if (!l.ok || (c.length && l.rel !== c.at(-1).rel)) { if (c.length > 2) S.push(c); c = []; } if (l.ok) c.push(l); }
  if (c.length > 2) S.push(c);
  return S.map((s) => ({ d: s[0].d, p: s.map((l, i) => [l.n, moy(s.slice(Math.max(0, i - 2), i + 3).map((q) => q.s))]) }));
}
const pointsTours = (c, L, haut) => L.map((l) => (l.s > haut ? `<path d="M${c.X(l.n) - 3} ${c.mt + 7}h6l-3-5z" fill="#a9cfc0"/>` : `<circle cx="${c.X(l.n).toFixed(1)}" cy="${c.Y(l.s).toFixed(1)}" r="2.6" fill="${l.ok ? coul(l.d) : 'none'}" stroke="${coul(l.d)}"/>`)).join('');
// échelle des temps au tour : serrée sur les tours propres, les tours très lents deviennent des triangles en haut
const echelleTemps = (v) => { const a = quant(v, 0), b = quant(v, 0.92), m = Math.max(0.4, (b - a) * 0.35); return [a - m, b + m * 1.6]; };
function boites(w, h, g) {
  const tous = g.flatMap((x) => x.v), y = [quant(tous, 0.02), quant(tous, 0.98)], m = Math.max(0.2, (y[1] - y[0]) * 0.12), x = [y[0] - m, y[1] + m];
  const c = cadre(w, h, { x, y: [0, g.length], inv: 1, ml: 78, mr: 62, xt: pas(...x, 4).map((v) => [v, tps(v)]) });
  return c.s + g.map((e, i) => {
    const yy = c.Y(i + 0.5), q = [0.05, 0.25, 0.5, 0.75, 0.95].map((k) => c.X(quant(e.v, k))), H = Math.min(26, (h - 30) / g.length * 0.55);
    return `${T_(c.ml - 8, yy + 4, esc(e.n.slice(0, 10)), 'end', 'f')}<path d="M${q[0]} ${yy}H${q[4]}M${q[0]} ${yy - 5}v10M${q[4]} ${yy - 5}v10" stroke="${e.k}" stroke-width="1.5"/><rect x="${q[1]}" y="${yy - H / 2}" width="${Math.max(1, q[3] - q[1])}" height="${H}" fill="${e.k}" fill-opacity=".35" stroke="${e.k}"/><path d="M${q[2]} ${yy - H / 2}v${H}" stroke="#fff" stroke-width="2.5"/>${T_(w - 2, yy + 4, tps(quant(e.v, 0.5)), 'end', 'f')}`;
  }).join('');
}

// ---------------------------------------------------------------- circuit : points (x, z) enregistrés pendant un tour
// L'angle qui remplit le mieux une case en largeur : le plus grand étalement du tracé devient horizontal.
function tourner(P) {
  const mx = moy(P.map((p) => p[0])), my = moy(P.map((p) => p[1])); let a = 0, b = 0, c = 0;
  for (const [x, y] of P) { a += (x - mx) ** 2; b += (x - mx) * (y - my); c += (y - my) ** 2; }
  const t = -0.5 * Math.atan2(2 * b, a - c), co = Math.cos(t), si = Math.sin(t);
  return P.map(([x, y]) => [(x - mx) * co - (y - my) * si, (x - mx) * si + (y - my) * co]);
}
function planCircuit(P, w, h, m = 28) {
  const R = tourner(P), xs = R.map((p) => p[0]), ys = R.map((p) => p[1]), X0 = Math.min(...xs), X1 = Math.max(...xs), Y0 = Math.min(...ys), Y1 = Math.max(...ys);
  const k = Math.min((w - 2 * m) / (X1 - X0), (h - 2 * m) / (Y1 - Y0)), N = P.length;
  return (i) => { const p = R[((Math.round(i) % N) + N) % N]; return [w / 2 + (p[0] - (X0 + X1) / 2) * k, h / 2 - (p[1] - (Y0 + Y1) / 2) * k]; };
}
// Les numéros de virages, à l'extérieur de chaque courbe. L : [[numéro, part du tour]] ; d : distance à la piste.
function numerosPlan(f, N, L, d = 16) {
  return (L || []).map(([n, x]) => {
    const i = x * N, k = Math.max(3, Math.round(N / 100)), a = f(i - k), p = f(i), b = f(i + k);
    let u = p[0] - (a[0] + b[0]) / 2, v = p[1] - (a[1] + b[1]) / 2, l = Math.hypot(u, v);
    if (l < 0.3) { u = b[1] - a[1]; v = a[0] - b[0]; l = Math.hypot(u, v) || 1; }
    return `<text class="vir" x="${(p[0] + u / l * d).toFixed(1)}" y="${(p[1] + v / l * d + 4).toFixed(1)}" text-anchor="middle">${esc(n)}</text>`;
  }).join('');
}
// Le circuit en relief : plus c'est haut, plus on va vite.
function relief(P, V) {
  if (!P || !V || P.length !== V.length) return '';
  const R = tourner(P), N = R.length, large = Math.max(...R.map((p) => Math.abs(p[0]))), k = 560 / large, haut = Math.max(...V), bas = Math.min(...V);
  const pr = ([x, y], z) => { const v = y * k, d = 1500 / (1500 + v * 0.72); return [x * k * d, -v * 0.6 * d - z * d]; }, H = (v) => 8 + (v - bas) / ((haut - bas) || 1) * 92;
  const w = (p) => p[0].toFixed(1) + ' ' + p[1].toFixed(1), bx = [1e9, -1e9, 1e9, -1e9];
  const murs = R.map((a, i) => {
    const j = (i + 1) % N, d = R[j], A = pr(a, 0), B = pr(d, 0), C = pr(d, H(V[j])), E = pr(a, H(V[i])), nx = Math.abs((B[0] - A[0]) / (Math.hypot(B[0] - A[0], B[1] - A[1]) || 1));
    bx[0] = Math.min(bx[0], A[0]); bx[1] = Math.max(bx[1], A[0]); bx[2] = Math.min(bx[2], E[1]); bx[3] = Math.max(bx[3], A[1]);
    return [(A[1] + B[1]) / 2, `<path d="M${w(A)}L${w(B)}L${w(C)}L${w(E)}Z" fill="rgb(${mix(mix([15, 110, 80], [63, 224, 160], (V[i] - bas) / ((haut - bas) || 1)), [8, 40, 34], 0.35 * (1 - nx))})"/><path d="M${w(E)}L${w(C)}" stroke="#e9fff5" stroke-width="3" stroke-linecap="round"/>`];
  }).sort((a, b) => a[0] - b[0]).map((x) => x[1]).join('');
  return `<svg viewBox="${bx[0] - 30} ${bx[2] - 30} ${bx[1] - bx[0] + 60} ${bx[3] - bx[2] + 60}" role="img" aria-label="Le circuit en relief : plus c'est haut, plus tu vas vite">${murs}</svg>`;
}

function dessiner() {
  document.querySelectorAll('.gf').forEach((e) => {
    const n = e.dataset.g, w = e.clientWidth, h = e.clientHeight; if (w < 20 || h < 20) return;
    GS[n] = null;
    e.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(e.dataset.t)}">${G[n](w, h, n)}</svg><div class="cur"></div><div class="tip"></div>`; e.classList.toggle('clic', !!GS[n]?.clic);
  });
  if (souris) survol(souris);
}
let souris = null; // dernière position de la souris : après un rafraîchissement, l'infobulle revient au même endroit
function survol(ev) {
  document.querySelectorAll('.cur,.tip').forEach((x) => { x.style.display = 'none'; });
  const g = document.elementFromPoint(ev.clientX, ev.clientY)?.closest('.gf'), S = g && GS[g.dataset.g]; if (!S) return;
  const R = g.getBoundingClientRect(), W = g.clientWidth, c = S.c, v = c.x[0] + ((ev.clientX - R.left) * W / R.width - c.ml) / (W - c.ml - c.mr) * (c.x[1] - c.x[0]); // W : la page peut être réduite
  if (v < c.x[0] || v > c.x[1]) return;
  document.querySelectorAll('.gf').forEach((q) => { const s = GS[q.dataset.g]; if (!s || (q !== g && (!S.sy || s.sy !== S.sy))) return; const k = q.querySelector('.cur'); k.style.display = 'block'; k.style.left = s.c.X(v) + 'px'; });
  S.suivre?.(v);
  const t = S.tip?.(v); if (!t) return;
  const b = g.querySelector('.tip'), x = c.X(v); b.innerHTML = t; b.style.display = 'block';
  b.style.left = (x + 12 + b.offsetWidth > W ? x - 12 - b.offsetWidth : x + 12) + 'px';
}
