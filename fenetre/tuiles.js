// Les dashboards d'une course : celui d'origine et ceux que l'utilisateur crée, avec les tuiles qu'il choisit.
// « Modifier mon dashboard » : déplacer, agrandir, réduire, ajouter, enlever des tuiles.
// Une disposition = {nom de la tuile: {x, y, w, h, off}} : x et w en colonnes (24 en tout), y et h en crans de 20 px.
// Tant que rien n'est modifié, la page garde sa disposition d'origine (style.css). Rangé par Python, par dashboard.
'use strict';
const COLS = 24, CRAN = 20, W_MINI = 4, H_MINI = 6, ESPACE = 8;
const TU = { pages: {}, perso: [], vues: {}, dispo: [], neuve: null, avant: null, origine: null, geste: null }; // avant : la disposition à l'ouverture du mode modification, pour « Annuler » ; origine : la disposition d'origine mesurée
const MOMENTS = { preparer: ['À venir', 'Préparation'], direct: ['En cours', 'Direct'], revoir: ['Passée', 'Bilan'] };
const COURSE = { direct: 'Direct', preparer: 'Stratégie et essais', revoir: 'Bilan' }; // les trois dashboards du mode Course
const vue = () => TU.vues[page] || page;                     // le dashboard ouvert : « direct », ou « d123 » pour un dashboard créé
const perso = () => TU.perso.find((d) => d.id === vue());
const VENU = 'Préparation : ';                               // une tuile de la préparation posée sur le direct ou le bilan
const pasPret = () => !TU.plein || (page === 'direct' && !E.direct);  // sans chiffres, les tuiles n'ont pas leur vraie taille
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
// Garde sur la page les tuiles du dashboard ouvert, y ajoute celles qui viennent de la préparation, et note les autres.
function composer() {
  const g = grille(), D = TU.pages[vue()], P = perso(), T = tuiles(); TU.dispo = []; TU.plein = T.length > 1; if (!TU.plein) return;
  if (page !== 'preparer' && E.assorti && E.prep && (enModif() || Object.keys(D || {}).some((k) => k.startsWith(VENU)))) {
    const t = document.createElement('template'); t.innerHTML = VUES.preparer();
    t.content.querySelectorAll('.gr>.pn').forEach((e) => { e.dataset.k = VENU + e.dataset.k; g.append(e); });
  }
  tuiles().forEach((e) => { const k = e.dataset.k; if (!D?.[k] && (P || k.startsWith(VENU))) { TU.dispo.push([k, +e.style.getPropertyValue('--w')]); e.remove(); } });
  if (P && !tuiles().length) g.innerHTML = `<div class="vd" style="grid-column:1/-1">${enModif() ? 'Ton dashboard est vide.<br>Touche une tuile dans la liste au-dessus pour la poser ici.' : 'Les tuiles de ce dashboard n\'ont rien à montrer pour cette course.'}</div>`;
}
function disposer() { // applique la disposition choisie à la page qui vient d'être dessinée
  const g = grille(); onglets(); if (!g || !MOMENTS[page]) return; composer();
  const D = TU.pages[vue()], T = tuiles();
  $('scene').classList.toggle('modif', enModif()); g.classList.toggle('perso', !!D && TU.plein); barreModif();
  if (!D || !TU.plein) return;
  const neuve = T.find((e) => e.dataset.k === TU.neuve); TU.neuve = null;
  if (neuve) { // ajoutée : à sa hauteur normale, dans le premier trou assez large
    const t = D[neuve.dataset.k], autres = T.map((e) => D[e.dataset.k]).filter((o) => o !== t && !o.off), liste = neuve.querySelector('.tl .tw');
    neuve.style.gridColumn = 'span ' + t.w; neuve.style.alignSelf = 'start';
    t.h = borne(Math.ceil((neuve.scrollHeight + (liste ? liste.scrollHeight - liste.clientHeight : 0) + ESPACE + 2) / CRAN), H_MINI, 24); neuve.style.alignSelf = '';
    for (t.x = t.y = 0; autres.some((o) => croise(o, t));) if (++t.x + t.w > COLS) { t.x = 0; t.y++; }
    garderDisposition();
  }
  T.filter((e) => !D[e.dataset.k]).forEach((e) => { // une tuile jamais vue (un essai vient d'arriver...) : en bas, à sa taille normale
    const w = +e.style.getPropertyValue('--w'); e.style.gridColumn = 'span ' + w; e.style.alignSelf = 'start';
    const S_ = D[{ 'Prochains arrêts': 'Classement', 'Âge des pneus': 'Pneus', 'Face à ton rival': 'Piste' }[e.dataset.k]], sous = S_ && !S_.off ? S_ : null; // arrivée après coup sur un dashboard déjà réglé : bien en vue, sous le classement
    D[e.dataset.k] = { x: 0, y: sous ? sous.y + sous.h : Math.max(0, ...Object.values(D).map((t) => t.y + t.h)), w, h: Math.max(H_MINI, Math.ceil((e.scrollHeight + ESPACE + 2) / CRAN)) }; if (sous) { const n = D[e.dataset.k]; Object.values(D).forEach((t) => { if (t !== n && t !== sous && t.y >= n.y) t.y += n.h; }); } e.style.alignSelf = '';
  });
  poser(ranger(cloner(D), T.map((e) => e.dataset.k)));
  if (enModif()) T.forEach((e) => {
    e.tabIndex = 0; e.setAttribute('aria-label', `${e.dataset.k} : flèches pour déplacer, Maj et flèches pour la taille, Suppr pour enlever`); [...e.children].forEach((c) => { c.inert = true; });
    e.insertAdjacentHTML('beforeend', `<button class="bt oter" data-a="masquer" data-v="${esc(e.dataset.k)}" tabindex="-1">Enlever</button><i class="coin" title="Tire pour changer la taille"></i>`);
  });
}
function poser(D) { tuiles().forEach((e) => { const t = D[e.dataset.k]; cacher(e, !!t.off); if (!t.off) { e.style.gridColumn = `${t.x + 1} / span ${t.w}`; e.style.gridRow = `${t.y + 1} / span ${t.h}`; } }); }
function barreModif() {
  cacher($('modif'), !enModif()); document.querySelector('[data-a=modifier]')?.toggleAttribute('disabled', enModif() || pasPret()); document.querySelector('[data-a=nouveau-dash]')?.toggleAttribute('disabled', enModif() || pasPret());
  if (!enModif()) return;
  const D = TU.pages[vue()], la = tuiles().map((e) => e.dataset.k), off = la.filter((k) => D[k]?.off);
  const libres = [...off, ...TU.dispo.map(([k]) => k)], ici = libres.filter((k) => !k.startsWith(VENU)), venues = libres.filter((k) => k.startsWith(VENU));
  const groupe = (nom, L) => (L.length ? `<div><span class="lg">${nom}</span>${L.map((k) => `<button class="bt" data-a="remettre" data-v="${esc(k)}">+ ${esc(k.replace(VENU, ''))}</button>`).join('')}</div>` : '');
  $('masquees').innerHTML = groupe('Ajouter une tuile', ici) + groupe('Venant de la préparation', venues);
  const P = perso(); cacher($('nom-dash'), !P); cacher($('jeter-dash'), !P || !!TU.avant.neuf); cacher($('retour-origine'), !!P); if (P && document.activeElement !== $('nom-dash')) $('nom-dash').value = P.nom;
}
const presentes = () => ranger(cloner(TU.pages[vue()]), tuiles().map((e) => e.dataset.k)); // la disposition telle qu'elle est affichée
const garderDisposition = () => pont().enregistrer_disposition(vue(), TU.pages[vue()] ?? null);
function changer(k, f, tenue = k) { // un changement complet : calculé sur les tuiles présentes, gardé, redessiné
  const D = TU.pages[vue()] = presentes(); f(D[k]); ranger(D, tuiles().map((e) => e.dataset.k), tenue); garderDisposition(); rendre();
}
function mesurerOrigine() { TU.pages[vue()] = mesurer(); TU.origine = JSON.stringify(TU.pages[vue()]); }
function finirModif() { // rien n'a changé : la page garde sa disposition d'origine, qui s'adapte à l'écran
  $('jeter-dash').dataset.sur = ''; $('jeter-dash').textContent = 'Supprimer ce dashboard';
  if (TU.origine && JSON.stringify(TU.pages[vue()]) === TU.origine) delete TU.pages[vue()];
  TU.avant = TU.origine = TU.geste = null;
}
// ---------------------------------------------------------------- les dashboards de la course ouverte
function onglets() {
  const z = $('dashs'), siens = TU.perso.filter((d) => d.page === page).map((d) => [d.id, d.nom]);
  const L = rapide() ? Object.entries(COURSE).flatMap(([p, n]) => (p === page ? [[p, n, 'moment'], ...siens] : [[p, n, 'moment']])) : [[page, MOMENTS[page]?.[1]], ...siens];
  cacher(z, !MOMENTS[page]); if (z.hidden) return;
  const attend = page === 'direct' && !E.direct, cle = JSON.stringify([page, vue(), L, enModif(), E.mode, attend]); if (z.dataset.cle === cle) return; z.dataset.cle = cle;
  const f = enModif() ? 'disabled' : '';
  const retour = { courses: 'Endurance', historique: 'Historique' }[E.mode];
  z.innerHTML = `${retour ? `<button class="bt" data-go="${E.mode}">‹ ${retour}</button>` : ''}<span class="tg ${attend || page === 'revoir' ? 'st' : page === 'direct' ? '' : 'eau'}">${attend ? 'En attente' : rapide() && page === 'preparer' ? 'Ta stratégie' : rapide() && page === 'revoir' ? 'Dernière session' : MOMENTS[page][0]}</span>`
    + `<div class="ong">${L.map(([id, n, a = 'dashboard']) => `<button data-a="${a}" data-v="${id}" ${id === vue() ? 'aria-current="page"' : ''} ${f}>${esc(n)}</button>`).join('')}</div>`
    + `<button class="bt" data-a="nouveau-dash" ${f}>+ Nouveau dashboard</button><button class="bt fin" data-a="modifier" ${f}>Modifier mon dashboard</button>`;
}
const garderPerso = () => pont().enregistrer_dashboards(TU.perso);
function jeter(id) { TU.perso = TU.perso.filter((d) => d.id !== id); delete TU.pages[id]; delete TU.vues[page]; pont().enregistrer_disposition(id, null); garderPerso(); }

const ACT_TUILES = {
  dashboard(id) { TU.vues[page] = id; $('page').scrollTop = 0; rendre(); },
  'nouveau-dash'() { // vide, ouvert en modification : on y pose les tuiles qu'on veut
    if (enModif() || pasPret()) return; const id = 'd' + Date.now(), pris = TU.perso.map((d) => d.nom); let n = 1; while (pris.includes('Mon dashboard' + (n > 1 ? ' ' + n : ''))) n++;
    TU.perso.push({ id, nom: 'Mon dashboard' + (n > 1 ? ' ' + n : ''), page }); TU.vues[page] = id; TU.pages[id] = {}; TU.avant = { d: null, neuf: true }; garderPerso(); $('page').scrollTop = 0; rendre(); $('nom-dash').focus(); $('nom-dash').select();
  },
  'jeter-dash'(v, b) { if (b.dataset.sur !== '1') { b.dataset.sur = '1'; b.textContent = 'Appuie encore pour confirmer'; return; } jeter(vue()); TU.avant = TU.origine = null; b.dataset.sur = ''; b.textContent = 'Supprimer ce dashboard'; rendre(); },
  modifier() { if (pasPret() || enModif()) return; TU.avant = { d: TU.pages[vue()] ? cloner(TU.pages[vue()]) : null }; if (!TU.pages[vue()]) mesurerOrigine(); rendre(); $('fini').focus(); },
  fini() { const id = vue(), vide_ = perso() && !Object.keys(TU.pages[id] || {}).length; finirModif(); if (vide_) jeter(id); else garderDisposition(); rendre(); },
  'annuler-modif'() { if (TU.avant.neuf) { TU.avant = null; jeter(vue()); return rendre(); } const d = TU.avant.d; TU.origine = null; finirModif(); if (d) TU.pages[vue()] = d; else delete TU.pages[vue()]; garderDisposition(); rendre(); },
  origine() { delete TU.pages[vue()]; const a = TU.avant; TU.avant = null; rendre(); TU.avant = a; mesurerOrigine(); garderDisposition(); rendre(); },
  masquer(k) {
    if (!perso() && !k.startsWith(VENU)) return changer(k, (t) => { t.off = true; }, null);
    const D = TU.pages[vue()] = presentes(); delete D[k]; ranger(D, tuiles().map((e) => e.dataset.k).filter((x) => x !== k)); garderDisposition(); rendre();
  },
  remettre(k) {
    const libre = TU.dispo.find((d) => d[0] === k), D = TU.pages[vue()];
    if (libre) { D[k] = { x: 0, y: 0, w: libre[1], h: H_MINI }; TU.neuve = k; rendre(); $('page').querySelector(`[data-k="${CSS.escape(k)}"]`)?.scrollIntoView({ block: 'nearest' }); return; }
    changer(k, (t) => { delete t.off; t.y = Math.round($('page').scrollTop / CRAN); });
  },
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
for (const fin of ['pointerup', 'pointercancel']) $('page').addEventListener(fin, () => { const g = TU.geste; if (!g) return; TU.geste = null; if (g.D && fin === 'pointerup') { TU.pages[vue()] = g.D; garderDisposition(); } rendre(); });
$('page').addEventListener('keydown', (ev) => { // la même chose au clavier
  const k = ev.target.dataset?.k, d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[ev.key]; if (!enModif() || !k || !(d || ev.key === 'Delete')) return;
  ev.preventDefault(); if (!d) return ACT.masquer(k);
  changer(k, (t) => {
    if (ev.shiftKey) { t.w = borne(t.w + d[0], W_MINI, COLS - t.x); t.h = Math.max(H_MINI, t.h + d[1]); }
    else { t.x = borne(t.x + d[0], 0, COLS - t.w); if (d[1]) { const D = TU.pages[vue()], v = Object.values(D).filter((o) => o !== t && !o.off && o.x < t.x + t.w && t.x < o.x + o.w); const c = d[1] > 0 ? v.filter((o) => o.y >= t.y + t.h).sort((a, b) => a.y - b.y)[0] : v.filter((o) => o.y < t.y).sort((a, b) => b.y - a.y)[0]; if (c) t.y = d[1] > 0 ? c.y + c.h : c.y; } }
  });
});
