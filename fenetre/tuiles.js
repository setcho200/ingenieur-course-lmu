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
// Chaque dashboard peut montrer les tuiles des deux autres : leur nom commence alors par celui de leur page d'origine.
const VENUES = { preparer: ['Préparation : ', 'De la préparation'], direct: ['Direct : ', 'Du direct'], revoir: ['Bilan : ', 'Du bilan'] };
const venue = (k) => Object.keys(VENUES).find((p) => k.startsWith(VENUES[p][0]));
// Le dashboard de chaque page tant qu'on n'y a pas touché, rangé comme l'utilisateur a rangé sa Préparation : l'essentiel d'abord,
// en pleine largeur ; dessous, ce qu'on règle, côte à côte ; puis un grand tableau sur toute la largeur et des paires qui se répondent
// (14 et 10, 16 et 8, 10 et 14). Pas de trou, tous les bords alignés. Une ligne = une rangée, avec la largeur de chaque tuile sur 24.
// Une tuile sans données ne laisse pas de trou : ses voisines de rangée prennent la place. Une tuile oubliée ici se range à la fin.
const DEFAUT = {
  direct: [
    ['Relais', 24],
    ['Classement', 15], ['Piste', 9],
    ['Énergie', 7], ['Pneus disponibles', 6], ['Prochain arrêt', 11],
    ['Prochains arrêts', 24],
    ['Arrêt au stand', 14], ['Pneus', 10],
    ['Bilan des relais', 24],
    ['Âge des pneus', 14], ['Météo', 10],
    ['Face à ton rival', 12], ['Temps au tour', 12],
    ['Tour par tour', 13], ['Mes meilleurs tours', 11],
    ['Préparation : Vitesse sur un tour', 16], ['Préparation : Plan du circuit', 8],
    ['Préparation : Hypothèses', 7], ['Préparation : Tour par tour', 17],
    ['Préparation : Stratégies de pneus', 24],
    ['Préparation : Essais', 14], ['Préparation : Comparaison', 10],
    ['Journal', 24]],
  preparer: [
    ['Planning des relais', 24],
    ['Hypothèses', 7], ['Pneus disponibles', 6], ['Prochain arrêt', 11],
    ['À chaque arrêt', 24],
    ['Pilotes', 8], ['Stratégies de pneus', 16],
    ['Feuille de relais', 24],
    ['Âge des pneus', 14], ['Météo de la course', 10],
    ['Essais', 14], ['Comparaison', 10],
    ['Tour par tour', 10], ['Mes meilleurs tours', 14],
    ['Vitesse sur un tour', 16], ['Plan du circuit', 8],
    ['Bilan : Écarts et temps au tour', 24],
    ['Bilan : Relais', 14], ['Bilan : Arrêts', 10],
    ['Bilan : Pilotes', 24],
    ['Bilan : Dispersion', 12], ['Bilan : Énergie', 12]],
  revoir: [
    ['Écarts et temps au tour', 24],
    ['Relais', 14], ['Arrêts', 10],
    ['Temps perdu', 24],
    ['Pilotes', 24],
    ['Dispersion', 12], ['Énergie', 12],
    ['Préparation : Vitesse sur un tour', 16], ['Préparation : Plan du circuit', 8],
    ['Préparation : Âge des pneus', 10], ['Mes meilleurs tours', 14],
    ['Tour par tour', 24]],
};
// Un dashboard se range tout seul (chaque tuile porte « auto ») tant qu'on n'a déplacé ni agrandi aucune tuile à la main :
// on ajoute, on enlève, les rangées se referment. Dès qu'on en prend une à la souris, la disposition devient celle de l'utilisateur.
const seul = (D) => !!D && Object.values(D).every((t) => t.off || t.auto);
function defaut() { // les tuiles à ranger toutes seules, dans l'ordre, ou null si l'utilisateur les a placées lui-même
  const D = TU.pages[vue()], P = perso(); if (!D) return P ? null : DEFAUT[page]; if (!seul(D)) return null;
  const connues = new Set(DEFAUT[page].map(([k]) => k));
  return [...DEFAUT[page].filter(([k]) => (D[k] ? !D[k].off : !P)), ...Object.entries(D).filter(([k, t]) => !t.off && !connues.has(k)).map(([k, t]) => [k, t.w])];
}
const heberge = (p) => page !== p && !!MOMENTS[page] && (defaut() ? defaut().some(([k]) => venue(k) === p) : Object.entries(TU.pages[vue()] || {}).some(([k, t]) => !t.off && venue(k) === p));
// Les données des autres pages sont-elles là, et parlent-elles bien de la course affichée ?
const strict = () => !!defaut() && !enModif();
const prete = (p) => (p === 'preparer' ? !!(E.assorti && E.prep) && (page !== 'revoir' || !strict() || E.rev?.circuit === nomCircuit(plan()?.circuit)) : p === 'direct' ? !strict() || !!E.direct : !!E.rev && (!strict() || E.sessions.find((s) => s.date === E.rev.date)?.circuit === nomCircuit(plan()?.circuit)));
function arranger(T) { // range les tuiles rangée par rangée ; chaque rangée va d'un bord à l'autre
  const g = grille(), L = defaut(), D = TU.pages[vue()], reste = new Map(T.map((e) => [e.dataset.k, e])); let R = [], s = 0;
  const poserRang = () => { let x = 0; R.forEach(([e, w], i) => { const v = i === R.length - 1 ? 24 - x : Math.round(w * 24 / s); x += v; e.style.setProperty('--w', v); e.classList.toggle('lar', v > 12); g.append(e); }); R = []; s = 0; };
  const oubliees = T.filter((e) => !venue(e.dataset.k) && !D?.[e.dataset.k] && !L.some(([k]) => k === e.dataset.k)).map((e) => [e.dataset.k, +e.style.getPropertyValue('--w')]);
  for (const [k, w] of [...L, ...oubliees]) { const e = reste.get(k); if (!e) continue; if (s + w > 24) poserRang(); R.push([e, w]); s += w; }
  poserRang(); T.forEach((e) => cacher(e, !!D?.[e.dataset.k]?.off));
}
async function fournir() { // les données des tuiles venues d'un autre dashboard
  if (MOMENTS[page] && page !== 'revoir' && (!E.rev || page === 'preparer') && (enModif() || heberge('revoir'))) { if (!E.sessions.length) E.sessions = await pont().sessions(); const c = nomCircuit(plan()?.circuit), id = (page === 'preparer' ? E.sessions.find((s) => s.circuit === c) : E.sessions.find((s) => s.id === E.revId) || E.sessions[0])?.id; E.rev = id ? await pont().revoir(id) : null; }
  if (MOMENTS[page] && page !== 'direct' && courseConnue() && !E.direct && (enModif() || heberge('direct'))) E.direct = await pont().direct(!rapide());
}
const echelle = () => { const g = grille(); return g.getBoundingClientRect().width / g.offsetWidth || 1; }; // la page réduite (ajuster) : pixels de l'écran pour un pixel de la page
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
  const z = echelle(), lu = (e) => { const r = e.getBoundingClientRect(); return { left: r.left / z, top: r.top / z, width: r.width / z, height: r.height / z }; }, g = lu(grille()), pas = (g.width - ESPACE) / COLS, D = {};
  tuiles().filter((e) => !e.hidden).forEach((e) => { const r = lu(e), w = Math.round((r.width + ESPACE) / pas), x = Math.round((r.left - g.left - ESPACE) / pas); D[e.dataset.k] = { x: borne(x, 0, COLS - w), y: Math.round((r.top - g.top - ESPACE) / CRAN), w, h: Math.ceil((r.height + ESPACE) / CRAN) }; });
  return ranger(D, Object.keys(D));
}
// Garde sur la page les tuiles du dashboard ouvert, y ajoute celles qui viennent de la préparation, et note les autres.
function composer() {
  const g = grille(), D = TU.pages[vue()], P = perso(), T = tuiles(); TU.dispo = []; TU.plein = T.length > 1; if (!TU.plein) return;
  for (const p of Object.keys(VENUES)) if (p !== page && prete(p) && (enModif() || heberge(p))) {
    const t = document.createElement('template'); t.innerHTML = VUES[p]();
    t.content.querySelectorAll('.gr>.pn').forEach((e) => { e.dataset.k = VENUES[p][0] + e.dataset.k; g.append(e); });
  }
  tuiles().forEach((e) => { const k = e.dataset.k; if (!D?.[k] && (P || venue(k)) && !defaut()?.some(([x]) => x === k)) { TU.dispo.push([k, +e.style.getPropertyValue('--w')]); e.remove(); } });
  if (defaut()) { arranger(tuiles()); if (!document.documentElement.classList.contains('grand')) tuiles().filter((e) => [...e.querySelectorAll('.tw')].some((t) => t.scrollWidth > t.clientWidth + 1)).forEach((e) => e.classList.add('lar')); } // petite fenêtre : un tableau trop serré prend toute la largeur
  if (P && !tuiles().some((e) => !e.hidden)) g.innerHTML = `<div class="vd" style="grid-column:1/-1">${enModif() ? 'Ton dashboard est vide.<br>Touche une tuile dans la liste au-dessus pour la poser ici.' : 'Les tuiles de ce dashboard n\'ont rien à montrer pour cette course.'}</div>`;
}
function disposer() { // applique la disposition choisie à la page qui vient d'être dessinée
  const g = grille(); onglets(); if (!g || !MOMENTS[page]) return; composer();
  const D = TU.pages[vue()], T = tuiles();
  $('scene').classList.toggle('modif', enModif()); g.classList.toggle('perso', !!D && TU.plein && !seul(D)); barreModif();
  if (!D || !TU.plein) return;
  if (seul(D)) { TU.neuve = null; if (enModif()) poignees(T); return; }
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
    const S_ = D[{ 'Prochains arrêts': 'Classement', 'Âge des pneus': 'Pneus' }[e.dataset.k]], sous = S_ && !S_.off ? S_ : null; // arrivée après coup sur un dashboard déjà réglé : bien en vue, sous le classement
    D[e.dataset.k] = { x: 0, y: sous ? sous.y + sous.h : Math.max(0, ...Object.values(D).map((t) => t.y + t.h)), w, h: Math.max(H_MINI, Math.ceil((e.scrollHeight + ESPACE + 2) / CRAN)) }; if (sous) { const n = D[e.dataset.k]; Object.values(D).forEach((t) => { if (t !== n && t !== sous && t.y >= n.y) t.y += n.h; }); } e.style.alignSelf = '';
  });
  poser(ranger(cloner(D), T.map((e) => e.dataset.k)));
  if (enModif()) poignees(T);
}
function poignees(T) { // de quoi prendre, agrandir et enlever chaque tuile
  T.forEach((e) => {
    e.tabIndex = 0; e.setAttribute('aria-label', `${e.dataset.k} : flèches pour déplacer, Maj et flèches pour la taille, Suppr pour enlever`); [...e.children].forEach((c) => { c.inert = true; });
    e.insertAdjacentHTML('beforeend', `<button class="bt oter" data-a="masquer" data-v="${esc(e.dataset.k)}" tabindex="-1">Enlever</button><i class="coin" title="Tire pour changer la taille"></i>`);
  });
}
function poser(D) { tuiles().forEach((e) => { const t = D[e.dataset.k]; cacher(e, !!t.off); if (!t.off) { e.style.gridColumn = `${t.x + 1} / span ${t.w}`; e.style.gridRow = `${t.y + 1} / span ${t.h}`; } }); }
function barreModif() {
  cacher($('modif'), !enModif()); document.querySelector('[data-a=modifier]')?.toggleAttribute('disabled', enModif() || pasPret()); document.querySelector('[data-a=nouveau-dash]')?.toggleAttribute('disabled', enModif() || pasPret());
  if (!enModif()) return;
  const D = TU.pages[vue()], la = tuiles().map((e) => e.dataset.k), off = la.filter((k) => D[k]?.off);
  const libres = [...off, ...TU.dispo.map(([k]) => k)], ici = libres.filter((k) => !venue(k));
  const groupe = (nom, L) => (L.length ? `<div><span class="lg">${nom}</span>${L.map((k) => `<button class="bt" data-a="remettre" data-v="${esc(k)}">+ ${esc(venue(k) ? k.slice(VENUES[venue(k)][0].length) : k)}</button>`).join('')}</div>` : '');
  $('masquees').innerHTML = groupe('Ajouter', ici) + Object.keys(VENUES).map((p) => groupe(VENUES[p][1], libres.filter((k) => venue(k) === p))).join('');
  const P = perso(); cacher($('nom-dash'), !P); cacher($('jeter-dash'), !P || !!TU.avant.neuf); cacher($('retour-origine'), !!P); cacher($('tout-oter'), !P || !la.length); cacher($('ranger-dash'), !P || seul(D)); if (P && document.activeElement !== $('nom-dash')) $('nom-dash').value = P.nom;
}
function presentes() { // la disposition telle qu'elle est affichée, avec des places fixes
  const D = TU.pages[vue()], T = tuiles().filter((e) => !e.hidden); if (!seul(D)) return ranger(cloner(D), tuiles().map((e) => e.dataset.k));
  const M = mesurer(), L = defaut(); let bas = 0;
  for (const [k, w] of L) { if (M[k]) bas = Math.max(bas, M[k].y + M[k].h); else if (perso()) M[k] = { x: 0, y: bas, w, h: 14 }; } // pas encore de données (une course pas partie...) : sa place l'attend
  for (const [k, t] of Object.entries(D)) if (t.off) M[k] = { x: t.x, y: t.y, w: t.w, h: t.h, off: true };
  return ranger(M, T.map((e) => e.dataset.k));
}
const garderDisposition = () => pont().enregistrer_disposition(vue(), TU.pages[vue()] ?? null);
function changer(k, f, tenue = k) { // un changement complet : calculé sur les tuiles présentes, gardé, redessiné
  const D = TU.pages[vue()] = presentes(); f(D[k]); ranger(D, tuiles().map((e) => e.dataset.k), tenue); garderDisposition(); rendre();
}
const autos = (D) => Object.fromEntries(Object.entries(D).map(([k, t]) => [k, { ...t, auto: true }]));
function mesurerOrigine() { TU.pages[vue()] = autos(mesurer()); TU.origine = JSON.stringify(TU.pages[vue()]); }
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
  const attend = page === 'direct' && !E.direct, regle = !perso() && !!TU.pages[vue()], cle = JSON.stringify([page, vue(), L, enModif(), E.mode, attend, regle]); if (z.dataset.cle === cle) return; z.dataset.cle = cle;
  const f = enModif() ? 'disabled' : '';
  const [hub, retour] = E.mode === 'equipe' ? ['equipe', 'Endurance et équipe'] : ['solo', 'Courses'];
  z.innerHTML = `<button class="bt" data-go="${hub}">‹ ${retour}</button><span class="tg ${attend || page === 'revoir' ? 'st' : page === 'direct' ? '' : 'eau'}">${attend ? 'En attente' : rapide() && page === 'preparer' ? 'Ta stratégie' : rapide() && page === 'revoir' ? 'Dernière session' : MOMENTS[page][0]}</span>`
    + `<div class="ong">${L.map(([id, n, a = 'dashboard']) => `<button data-a="${a}" data-v="${id}" ${id === vue() ? 'aria-current="page"' : ''} ${f}>${esc(n)}</button>`).join('')}</div>`
    + `<button class="bt" data-a="nouveau-dash" ${f}>+ Nouveau dashboard</button>${regle && !enModif() ? '<button class="bt fin" data-a="complet" title="Tous les tableaux, rangés par thème. Ta disposition actuelle reste dans un onglet.">Voir le dashboard complet</button>' : ''}<button class="bt ${regle && !enModif() ? '' : 'fin'}" data-a="modifier" ${f}>Modifier mon dashboard</button>`;
}
const garderPerso = () => pont().enregistrer_dashboards(TU.perso);
function jeter(id) { TU.perso = TU.perso.filter((d) => d.id !== id); delete TU.pages[id]; delete TU.vues[page]; pont().enregistrer_disposition(id, null); garderPerso(); }

const ACT_TUILES = {
  dashboard(id) { TU.vues[page] = id; $('page').scrollTop = 0; rendre(); const p = page; fournir().then(() => page === p && vue() === id && rendre()); },
  'nouveau-dash'() { // déjà rangé, avec tous les tableaux de la page, ouvert en modification : on enlève ce qu'on ne veut pas
    if (enModif() || pasPret()) return; const id = 'd' + Date.now(), pris = TU.perso.map((d) => d.nom); let n = 1; while (pris.includes('Mon dashboard' + (n > 1 ? ' ' + n : ''))) n++;
    TU.perso.push({ id, nom: 'Mon dashboard' + (n > 1 ? ' ' + n : ''), page }); TU.vues[page] = id; TU.pages[id] = autos(Object.fromEntries(DEFAUT[page].map(([k, w], i) => [k, { x: 0, y: i * H_MINI, w, h: H_MINI }]))); TU.avant = { d: null, neuf: true }; garderPerso(); $('page').scrollTop = 0; rendre(); fournir().then(() => enModif() && rendre()); $('nom-dash').focus(); $('nom-dash').select();
  },
  'ranger-dash'() { TU.pages[vue()] = autos(presentes()); garderDisposition(); $('page').scrollTop = 0; rendre(); },
  'tout-oter'() { TU.pages[vue()] = {}; garderDisposition(); $('page').scrollTop = 0; rendre(); },
  complet() { // il avait déjà rangé cette page à sa façon : sa disposition devient un onglet à lui, la page montre tout
    const id = 'd' + Date.now(), pris = TU.perso.map((d) => d.nom); let n = 1; while (pris.includes('Ma disposition' + (n > 1 ? ' ' + n : ''))) n++;
    TU.perso.push({ id, nom: 'Ma disposition' + (n > 1 ? ' ' + n : ''), page }); TU.pages[id] = Object.fromEntries(Object.entries(TU.pages[page]).filter(([, t]) => !t.off)); delete TU.pages[page];
    garderPerso(); pont().enregistrer_disposition(id, TU.pages[id]); pont().enregistrer_disposition(page, null); $('page').scrollTop = 0; rendre(); fournir().then(rendre);
  },
  'jeter-dash'(v, b) { if (b.dataset.sur !== '1') { b.dataset.sur = '1'; b.textContent = 'Appuie encore pour confirmer'; return; } jeter(vue()); TU.avant = TU.origine = null; b.dataset.sur = ''; b.textContent = 'Supprimer ce dashboard'; rendre(); },
  modifier() { if (pasPret() || enModif()) return; TU.avant = { d: TU.pages[vue()] ? cloner(TU.pages[vue()]) : null }; if (!TU.pages[vue()]) mesurerOrigine(); rendre(); fournir().then(() => enModif() && rendre()); $('fini').focus(); },
  fini() { const id = vue(), vide_ = perso() && !Object.keys(TU.pages[id] || {}).length; finirModif(); if (vide_) jeter(id); else garderDisposition(); rendre(); },
  'annuler-modif'() { if (TU.avant.neuf) { TU.avant = null; jeter(vue()); return rendre(); } const d = TU.avant.d; TU.origine = null; finirModif(); if (d) TU.pages[vue()] = d; else delete TU.pages[vue()]; garderDisposition(); rendre(); },
  origine() { delete TU.pages[vue()]; const a = TU.avant; TU.avant = null; rendre(); TU.avant = a; mesurerOrigine(); garderDisposition(); rendre(); },
  masquer(k) {
    if (seul(TU.pages[vue()])) { const D = TU.pages[vue()]; if (perso()) delete D[k]; else D[k] = { ...D[k], off: true }; garderDisposition(); return rendre(); }
    if (!perso() && !venue(k)) return changer(k, (t) => { t.off = true; }, null);
    const D = TU.pages[vue()] = presentes(); delete D[k]; ranger(D, tuiles().map((e) => e.dataset.k).filter((x) => x !== k)); garderDisposition(); rendre();
  },
  remettre(k) {
    const libre = TU.dispo.find((d) => d[0] === k), D = TU.pages[vue()];
    if (seul(D)) { D[k] = { x: 0, y: 0, w: DEFAUT[page].find(([x]) => x === k)?.[1] ?? libre?.[1] ?? D[k].w, h: H_MINI, auto: true }; garderDisposition(); rendre(); $('page').querySelector(`[data-k="${CSS.escape(k)}"]`)?.scrollIntoView({ block: 'nearest' }); return; }
    if (libre) { D[k] = { x: 0, y: 0, w: libre[1], h: H_MINI }; TU.neuve = k; rendre(); $('page').querySelector(`[data-k="${CSS.escape(k)}"]`)?.scrollIntoView({ block: 'nearest' }); return; }
    changer(k, (t) => { delete t.off; t.y = Math.round($('page').scrollTop / CRAN); });
  },
};

// ---------------------------------------------------------------- à la souris : la tuile suit case par case, les autres s'écartent
$('page').addEventListener('pointerdown', (ev) => {
  const e = ev.target.closest('.pn[data-k]'); if (!enModif() || !e || ev.button || ev.target.closest('.oter')) return;
  ev.preventDefault(); e.focus({ preventScroll: true }); $('page').setPointerCapture(ev.pointerId); e.classList.add('prise');
  TU.geste = { k: e.dataset.k, taille: !!ev.target.closest('.coin'), x: ev.clientX, y0: ev.clientY, haut: $('page').scrollTop, depart: presentes(), D: null };
});
$('page').addEventListener('pointermove', (ev) => {
  const g = TU.geste; if (!g) return; const P = $('page'), b = P.getBoundingClientRect();
  if (ev.clientY > b.bottom - 50 && ev.clientY > g.y0) P.scrollTop += 24; else if (ev.clientY < b.top + 50 && ev.clientY < g.y0) P.scrollTop -= 24;
  const z = echelle(), dx = Math.round((ev.clientX - g.x) / z / ((grille().clientWidth - ESPACE) / COLS)), dy = Math.round(((ev.clientY - g.y0) / z + P.scrollTop - g.haut) / CRAN), t0 = g.depart[g.k], D = cloner(g.depart), t = D[g.k];
  if (g.taille) { t.w = borne(t0.w + dx, W_MINI, COLS - t0.x); t.h = Math.max(H_MINI, t0.h + dy); } else { t.x = borne(t0.x + dx, 0, COLS - t0.w); t.y = Math.max(0, t0.y + dy); }
  const cle = [t.x, t.y, t.w, t.h].join(); if (g.cle === cle) return; g.cle = cle; grille().classList.add('perso');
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
