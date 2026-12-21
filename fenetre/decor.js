// Le décor : ciel selon l'heure du jeu, arc de la course, grande roue, pins, piste, voiture, phare.
// Rien ne bouge tout seul : le dessin n'est refait que si quelque chose change (le jeu garde la carte graphique).
'use strict';
const Decor = (() => {
  const svg = document.getElementById('decor'), plateau = document.getElementById('plateau');
  let L = 1280, H = 800, dernier = '';

  // Suite de nombres toujours identique : les étoiles et les pins ne changent pas de place d'un dessin à l'autre.
  const hasard = (graine) => () => ((graine = (graine * 16807) % 2147483647) - 1) / 2147483646;

  // ciel (haut, milieu, bas, horizon), colline, bois lointain, bois proche, piste, sol, étoiles, trait de la roue, texte
  const NUIT = ['#05202b', '#0b4a55', '#2b8580', '#f39a6b', '#0d4f58', '#0a3a44', '#062a33', '#0c252d', '#04161c', 1, '#8fc5b8', '#fff1cf'];
  const AUBE = ['#1d3560', '#7a4a78', '#e88a78', '#ffd9a0', '#5b4470', '#3a2f58', '#231f42', '#2a2440', '#130f26', .25, '#f3c6b0', '#fff1cf'];
  const JOUR = ['#0d5f78', '#1f8a97', '#63b5a4', '#ffdf9e', '#1f6f63', '#145449', '#0c3d37', '#2a3b40', '#0a2426', 0, '#d9f0e2', '#fff1cf'];
  const SOIR = ['#c8413f', '#f2794f', '#ffc077', '#ffe0a0', '#8a3a4e', '#4a2140', '#2b1530', '#3b2238', '#1a0c20', 0, '#5a2747', '#2a0f1e'];
  const HEURES = [[0, NUIT], [5, NUIT], [6.7, AUBE], [8.5, JOUR], [17.5, JOUR], [20, SOIR], [22, NUIT], [24, NUIT]];

  const rgb = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
  const melange = (a, b, t) => typeof a === 'number' ? a + (b - a) * t
    : '#' + rgb(a).map((x, i) => Math.round(x + (rgb(b)[i] - x) * t).toString(16).padStart(2, '0')).join('');
  function palette(h) {
    const i = HEURES.findIndex(([x], k) => k && h <= x);
    const [h0, p0] = HEURES[i - 1], [h1, p1] = HEURES[i], t = (h - h0) / (h1 - h0);
    return p0.map((a, k) => k === 11 ? (t < .5 ? a : p1[k]) : melange(a, p1[k], t)); // le texte ne passe jamais par du gris
  }

  function pins(y, couleur, n, hMin, hMax, r) {
    let d = '';
    for (let k = 0; k < n; k++) {
      const x = -20 + (L + 40) * k / n + r() * 28 - 14, h = hMin + r() * (hMax - hMin), w = h * .34;
      const f = (v) => v.toFixed(0);
      d += `M${f(x - w)} ${y}L${f(x - w * .35)} ${f(y - h * .45)}L${f(x - w * .62)} ${f(y - h * .45)}L${f(x)} ${f(y - h)}L${f(x + w * .62)} ${f(y - h * .45)}L${f(x + w * .35)} ${f(y - h * .45)}L${f(x + w)} ${y}Z`;
    }
    return `<path d="${d}" fill="${couleur}"/>`;
  }

  function roue(cx, cy, r, trait) {
    const pts = Array.from({ length: 16 }, (_, a) => [cx + r * Math.cos(a * Math.PI / 8), cy + r * Math.sin(a * Math.PI / 8)]);
    return `<g stroke="${trait}" fill="none"><circle cx="${cx}" cy="${cy}" r="${r}" stroke-width="5"/><circle cx="${cx}" cy="${cy}" r="${r * .8}" stroke-width="2"/>
      <path stroke-width="2" d="${pts.map(([x, y]) => `M${cx} ${cy}L${x} ${y}`).join('')}"/><path stroke-width="8" d="M${cx} ${cy}L${cx - 50} ${cy + r + 70}M${cx} ${cy}L${cx + 50} ${cy + r + 70}"/></g>`
      + pts.map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="7" fill="${['#ffd766', '#ff8d6b', '#fff1cf'][i % 3]}"/>`).join('');
  }

  const jante = (x) => `<circle cx="${x}" cy="642" r="31" fill="#061318"/><circle cx="${x}" cy="642" r="20" fill="#c9d3d0"/>
    <path d="${[0, 1, 2, 3, 4, 5, 6].map((a) => `M${x} 642L${x + 19 * Math.cos(a * Math.PI / 3.5)} ${642 + 19 * Math.sin(a * Math.PI / 3.5)}`).join('')}" stroke="#4d6468" stroke-width="4"/><circle cx="${x}" cy="642" r="5" fill="#061318"/>`;
  const voiture = (numero, allume, freine) => `<ellipse cx="268" cy="674" rx="232" ry="8" fill="#030d11" opacity=".8"/>
    <path d="M52 566L104 562L106 570L54 575Z" fill="#0a222a"/><path d="M50 558L62 558L66 606L52 606Z" fill="#b8331f"/>
    <path d="M92 592L104 560L236 553L236 592Z" fill="#b8331f"/>
    <path d="M54 658L50 612C54 596 76 590 104 588C160 584 188 556 246 551C292 548 326 562 352 588C372 578 402 576 428 588C462 602 482 622 488 646L486 660Z" fill="#f2583a"/>
    <path d="M54 658L51 628C160 636 330 640 487 640L486 660Z" fill="#b8331f"/>
    <path d="M104 588C160 584 188 556 246 551C292 548 326 562 352 588C326 570 292 557 250 560C200 564 170 590 104 593Z" fill="#ff8d6b"/>
    <path d="M232 566C276 560 312 570 336 590L238 594C230 586 228 576 232 566Z" fill="#08232c"/><path d="M268 565L276 592" stroke="#f2583a" stroke-width="5"/><path d="M292 570C308 575 320 582 330 590L310 591Z" fill="#2c6470"/>
    <path d="M84 642A39 39 0 0 1 162 642Z" fill="#08181d"/><path d="M349 642A39 39 0 0 1 427 642Z" fill="#08181d"/>
    <path d="M160 662L350 662L352 652L162 652Z" fill="#0a222a"/>
    ${numero ? `<circle cx="206" cy="617" r="23" fill="#fff1cf"/><text x="206" y="626" text-anchor="middle" font-size="${numero.length > 2 ? 21 : 27}" font-weight="700" fill="#0a222a">${numero}</text>` : ''}
    <path d="M50 612L62 607L62 622L51 624Z" fill="${freine ? '#ff2f1f' : '#ffd0c0'}"/>
    <path d="M440 597L470 614L474 624L444 612Z" fill="${allume ? '#fffbe6' : '#5a2a2a'}"/>${jante(123)}${jante(388)}`;

  // Où en est la course : un arc, plein derrière la lune (ou le soleil), pointillé devant.
  function arc(fraction, heure, p, nuit) {
    const cx = L / 2, rx = Math.min(540, L / 2 - 90), base = 350, ry = 235, d = `M${cx - rx} ${base}A${rx} ${ry} 0 0 1 ${cx + rx} ${base}`;
    const a = Math.PI * (1 - fraction), x = cx + rx * Math.cos(a), y = base - ry * Math.sin(a), pas = 24, plein = [];
    for (let k = 0; k <= 60; k++) { const b = Math.PI * (1 - fraction * k / 60); plein.push(`${(cx + rx * Math.cos(b)).toFixed(1)} ${(base - ry * Math.sin(b)).toFixed(1)}`); }
    let points = '';
    for (let k = 1; k < pas; k += 2) {
      const b = Math.PI * (1 - k / pas), px = cx + rx * Math.cos(b), py = base - ry * Math.sin(b);
      if (Math.hypot(px - x, py - y) > 62) points += `<circle cx="${px}" cy="${py}" r="6" fill="${p[11]}" opacity="${k / pas < fraction ? 1 : .4}"/>`;
    }
    return `<path d="${d}" fill="none" stroke="${p[11]}" opacity=".4" stroke-width="4" stroke-dasharray="2 12" stroke-linecap="round"/>
      <path d="M${plein.join('L')}" fill="none" stroke="${p[11]}" stroke-width="5"/>${points}
      <circle cx="${x}" cy="${y}" r="54" fill="${nuit ? '#fff1cf' : '#ffd766'}"/>
      ${nuit ? `<path d="M${x - 30} ${y - 45}A54 54 0 0 0 ${x - 30} ${y + 45}A72 72 0 0 1 ${x - 30} ${y - 45}Z" fill="#e2cfa2"/>` : ''}
      <text x="${x}" y="${y + 10}" text-anchor="middle" font-size="27" font-weight="700" fill="#0a222a">${heure}</text>`;
  }

  // La guirlande : une ampoule par chose à vérifier.
  const hauteur = (x) => 140 + 110 * (1 - ((x - L / 2) / (L / 2)) ** 2);
  const places = (n) => Array.from({ length: n }, (_, i) => { const x = L * (i + .7) / (n + .4); return [x, hauteur(x)]; });
  const guirlande = (lampes) => `<path d="M0 140Q${L / 2} 360 ${L} 140" fill="none" stroke="#3a1a2a" stroke-width="5"/>`
    + places(lampes.length).map(([x, y], i) => `<path d="M${x} ${y}v22" stroke="#3a1a2a" stroke-width="4"/>
      <circle cx="${x}" cy="${y + 44}" r="24" fill="${lampes[i].ok ? '#ffe48a' : lampes[i].attente ? '#c98a5a' : '#7a3348'}" stroke="#3a1a2a" stroke-width="4"/>`).join('');

  // v : {heure (décimale), texteHeure, fraction, numero, phare, ecoute, lampes (avant de rouler) ou null}
  function dessiner(v) {
    const cle = JSON.stringify([v, L, H]);
    if (cle === dernier) return;
    dernier = cle;
    const p = palette(v.heure), r = hasard(77), bas = H - 800, nuit = p[9] > .5;
    let etoiles = '';
    if (p[9] > .05) for (let k = 0; k < 80; k++) etoiles += `<circle cx="${(r() * L).toFixed(0)}" cy="${(r() * (340 + bas)).toFixed(0)}" r="${(1 + r() * 1.3).toFixed(1)}"/>`;
    let vibreur = '';
    for (let x = -32, k = 0; x < L + 32; x += 32, k++) vibreur += `<path d="M${x} 632h32l-6 10h-32Z" fill="${k % 2 ? '#f2583a' : '#fff1cf'}"/>`;
    const r2 = hasard(11);
    svg.innerHTML = `<defs><linearGradient id="ciel" x1="0" y1="0" x2="0" y2="1"><stop stop-color="${p[0]}"/><stop offset=".5" stop-color="${p[1]}"/><stop offset=".8" stop-color="${p[2]}"/><stop offset="1" stop-color="${p[3]}"/></linearGradient></defs>
      <rect width="${L}" height="${620 + bas}" fill="url(#ciel)"/><g fill="#d8efe6" opacity="${p[9]}">${etoiles}</g>
      ${v.lampes ? guirlande(v.lampes) : v.fraction == null ? '' : arc(v.fraction, v.texteHeure, p, nuit)}
      <g transform="translate(0 ${bas})">
      ${v.lampes ? '<circle cx="250" cy="452" r="86" fill="#fff1cf"/>' : ''}
      <path d="M0 478C${L * .12} 430 ${L * .23} 452 ${L * .37} 470C${L * .52} 492 ${L * .64} 440 ${L * .78} 452C${L * .88} 460 ${L * .94} 440 ${L} 428V640H0Z" fill="${p[4]}"/>
      ${roue(L - 280, 440, 66, p[10])}
      ${pins(545, p[5], Math.round(L / 28), 40, 84, r2)}<rect y="540" width="${L}" height="110" fill="${p[5]}"/>
      ${pins(622, p[6], Math.round(L / 43), 40, 74, r2)}<rect y="616" width="${L}" height="30" fill="${p[6]}"/>
      <rect y="636" width="${L}" height="80" fill="${p[7]}"/>${vibreur}<rect y="700" width="${L}" height="100" fill="${p[8]}"/>
      ${v.phare ? `<path d="M462 606L${L} 322V704L466 622Z" fill="#ffe48a"/>` : ''}
      ${voiture(v.numero, v.phare || v.veilleuse, v.ecoute)}</g>`;
    plateau.style.setProperty('--ciel', p[11]); // couleur du texte posé sur le ciel
  }

  function taille() {
    const e = Math.min(innerHeight / 800, innerWidth / 1180);
    L = Math.round(innerWidth / e); H = Math.round(innerHeight / e);
    plateau.style.width = L + 'px'; plateau.style.height = H + 'px'; plateau.style.transform = `scale(${e})`;
    svg.setAttribute('viewBox', `0 0 ${L} ${H}`); svg.setAttribute('width', L); svg.setAttribute('height', H);
  }
  taille();
  return { dessiner, taille, places };
})();
