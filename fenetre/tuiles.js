// « Modifier mon dashboard » : déplacer, agrandir, réduire, masquer les tuiles de Préparer, En direct et Revoir.
// Une disposition = {nom de la tuile: {x, y, w, h, off}} : x et w en colonnes (24 en tout), y et h en crans de 20 px.
// Tant que rien n'est modifié, la page garde sa disposition d'origine (style.css). Rangé par Python, une fois par page.
'use strict';
const COLS = 24, CRAN = 20, W_MINI = 4, H_MINI = 6, ESPACE = 8;
const TU = { pages: {}, avant: null, origine: null, geste: null }; // avant : la disposition à l'ouverture du mode modification, pour « Annuler » ; origine : la disposition d'origine mesurée
const enModif = () => TU.avant !== null;
const grille = () => $('page').querySelector('.gr');
const tuiles = () => [...$('page').querySelectorAll('.gr>.pn[data-k]')];
const croise = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

// Range les tuiles sans qu'elles se touchent : celle qu'on tient garde sa place, les autres descendent, puis tout remonte.
function ranger(D, noms, tenue) {
  const ordre = noms.filter((k) => !D[k].off).sort((a, b) => D[a].y - D[b].y || D[a].x - D[b].x), mis = [];
  if (tenue && !D[tenue].off) { ordre.splice(ordre.indexOf(tenue), 1); mis.push(D[tenue]); }
  for (const k of ordre) { const t = D[k]; for (let c; (c = mis.find((m) => croise(m, t)));) t.y = c.y + c.h; mis.push(t); }
  mis.sort((a, b) => a.y - b.y || a.x - b.x).forEach((t, i) => { while (t.y > 0 && !mis.slice(0, i).some((m) => croise(m, { ...t, y: t.y - 1 }))) t.y--; });
  return D;
}
function mesurer() { // la disposition d'origine, telle qu'elle est à l'écran
  const g = grille().getBoundingClientRect(), pas = (g.width - ESPACE) / COLS, D = {};
  tuiles().forEach((e) => { const r = e.getBoundingClientRect(), w = Math.round((r.width + ESPACE) / pas), x = Math.round((r.left - g.left - ESPACE) / pas); D[e.dataset.k] = { x: borne(x, 0, COLS - w), y: Math.round((r.top - g.top - ESPACE) / CRAN), w, h: Math.ceil((r.height + ESPACE) / CRAN) }; });
  return ranger(D, Object.keys(D));
}
function disposer() { // applique la disposition choisie à la page qui vient d'être dessinée
  const g = grille(), D = TU.pages[page], T = tuiles(); if (!g) return;
  $('scene').classList.toggle('modif', enModif()); g.classList.toggle('perso', !!D && T.length > 1); barreModif();
  if (!D || T.length < 2) return;
  T.filter((e) => !D[e.dataset.k]).forEach((e) => { // une tuile jamais vue (un essai vient d'arriver...) : en bas, à sa taille normale
    const w = +e.style.getPropertyValue('--w'); e.style.gridColumn = 'span ' + w; e.style.alignSelf = 'start';
    D[e.dataset.k] = { x: 0, y: Math.max(0, ...Object.values(D).map((t) => t.y + t.h)), w, h: Math.max(H_MINI, Math.ceil((e.scrollHeight + ESPACE + 2) / CRAN)) }; e.style.alignSelf = '';
  });
  poser(ranger(cloner(D), T.map((e) => e.dataset.k)));
  if (enModif()) T.forEach((e) => {
    e.tabIndex = 0; e.setAttribute('aria-label', `${e.dataset.k} : flèches pour déplacer, Maj et flèches pour la taille, Suppr pour masquer`); [...e.children].forEach((c) => { c.inert = true; });
    e.insertAdjacentHTML('beforeend', `<button class="bt oter" data-a="masquer" data-v="${esc(e.dataset.k)}" tabindex="-1">Masquer</button><i class="coin" title="Tire pour changer la taille"></i>`);
  });
}
function poser(D) { tuiles().forEach((e) => { const t = D[e.dataset.k]; cacher(e, !!t.off); if (!t.off) { e.style.gridColumn = `${t.x + 1} / span ${t.w}`; e.style.gridRow = `${t.y + 1} / span ${t.h}`; } }); }
function barreModif() {
  cacher($('modif'), !enModif()); document.querySelector('[data-a=modifier]')?.toggleAttribute('disabled', enModif() || tuiles().length < 2);
  if (!enModif()) return;
  const D = TU.pages[page], la = tuiles().map((e) => e.dataset.k), off = la.filter((k) => D[k]?.off);
  $('masquees').innerHTML = off.length ? '<span class="lg">Remettre</span>' + off.map((k) => `<button class="bt" data-a="remettre" data-v="${esc(k)}">+ ${esc(k)}</button>`).join('') : '';
}
const presentes = () => ranger(cloner(TU.pages[page]), tuiles().map((e) => e.dataset.k)); // la disposition telle qu'elle est affichée
const garderDisposition = () => pont().enregistrer_disposition(page, TU.pages[page] ?? null);
function changer(k, f, tenue = k) { // un changement complet : calculé sur les tuiles présentes, gardé, redessiné
  const D = TU.pages[page] = presentes(); f(D[k]); ranger(D, tuiles().map((e) => e.dataset.k), tenue); garderDisposition(); rendre();
}
function mesurerOrigine() { TU.pages[page] = mesurer(); TU.origine = JSON.stringify(TU.pages[page]); }
function finirModif() { // rien n'a changé : la page garde sa disposition d'origine, qui s'adapte à l'écran
  if (TU.origine && JSON.stringify(TU.pages[page]) === TU.origine) delete TU.pages[page];
  TU.avant = TU.origine = TU.geste = null;
}
const ACT_TUILES = {
  modifier() { if (tuiles().length < 2 || enModif()) return; TU.avant = { d: TU.pages[page] ? cloner(TU.pages[page]) : null }; if (!TU.pages[page]) mesurerOrigine(); rendre(); $('fini').focus(); },
  fini() { finirModif(); garderDisposition(); rendre(); },
  'annuler-modif'() { const d = TU.avant.d; TU.origine = null; finirModif(); if (d) TU.pages[page] = d; else delete TU.pages[page]; garderDisposition(); rendre(); },
  origine() { delete TU.pages[page]; const a = TU.avant; TU.avant = null; rendre(); TU.avant = a; mesurerOrigine(); garderDisposition(); rendre(); },
  masquer(k) { changer(k, (t) => { t.off = true; }, null); },
  remettre(k) { changer(k, (t) => { delete t.off; t.y = Math.round($('page').scrollTop / CRAN); }); },
};

// ---------------------------------------------------------------- à la souris : la tuile suit case par case, les autres s'écartent
$('page').addEventListener('pointerdown', (ev) => {
  const e = ev.target.closest('.pn[data-k]'); if (!enModif() || !e || ev.button || ev.target.closest('.oter')) return;
  ev.preventDefault(); e.focus({ preventScroll: true }); $('page').setPointerCapture(ev.pointerId); e.classList.add('prise');
  TU.geste = { k: e.dataset.k, taille: !!ev.target.closest('.coin'), x: ev.clientX, y0: ev.clientY, y: ev.clientY + $('page').scrollTop, depart: presentes(), D: null };
});
$('page').addEventListener('pointermove', (ev) => {
  const g = TU.geste; if (!g) return; const P = $('page'), b = P.getBoundingClientRect();
  if (ev.clientY > b.bottom - 50 && ev.clientY > g.y0) P.scrollTop += 24; else if (ev.clientY < b.top + 50 && ev.clientY < g.y0) P.scrollTop -= 24;
  const dx = Math.round((ev.clientX - g.x) / ((grille().clientWidth - ESPACE) / COLS)), dy = Math.round((ev.clientY + P.scrollTop - g.y) / CRAN), t0 = g.depart[g.k], D = cloner(g.depart), t = D[g.k];
  if (g.taille) { t.w = borne(t0.w + dx, W_MINI, COLS - t0.x); t.h = Math.max(H_MINI, t0.h + dy); } else { t.x = borne(t0.x + dx, 0, COLS - t0.w); t.y = Math.max(0, t0.y + dy); }
  const cle = [t.x, t.y, t.w, t.h].join(); if (g.cle === cle) return; g.cle = cle;
  g.D = ranger(D, tuiles().map((e) => e.dataset.k), g.k); poser(g.D); if (g.taille) dessiner();
});
for (const fin of ['pointerup', 'pointercancel']) $('page').addEventListener(fin, () => { const g = TU.geste; if (!g) return; TU.geste = null; if (g.D && fin === 'pointerup') { TU.pages[page] = g.D; garderDisposition(); } rendre(); });
$('page').addEventListener('keydown', (ev) => { // la même chose au clavier
  const k = ev.target.dataset?.k, d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[ev.key]; if (!enModif() || !k || !(d || ev.key === 'Delete')) return;
  ev.preventDefault(); if (!d) return ACT.masquer(k);
  changer(k, (t) => {
    if (ev.shiftKey) { t.w = borne(t.w + d[0], W_MINI, COLS - t.x); t.h = Math.max(H_MINI, t.h + d[1]); }
    else { t.x = borne(t.x + d[0], 0, COLS - t.w); if (d[1]) { const D = TU.pages[page], v = Object.values(D).filter((o) => o !== t && !o.off && o.x < t.x + t.w && t.x < o.x + o.w); const c = d[1] > 0 ? v.filter((o) => o.y >= t.y + t.h).sort((a, b) => a.y - b.y)[0] : v.filter((o) => o.y < t.y).sort((a, b) => b.y - a.y)[0]; if (c) t.y = d[1] > 0 ? c.y + c.h : c.y; } }
  });
});
