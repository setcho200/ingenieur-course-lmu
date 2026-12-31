// Les tableaux d'endurance : Créer, Préparer, En direct, Revoir. Les chiffres viennent de ingenieur/tableau.py ;
// seuls les calculs qu'on règle à la main (hypothèses, choix d'arrêt) se font ici. Donnée absente : « n.c. ».
'use strict';
const E = {
  circuits: [], plans: [], i: 0, prep: null, ess: [null, null], sel: null, choix: false, avant: null,
  direct: null, tb: { msg: 0, relais: null, niveau: null, releve: null, neufs: null, pluie: null, cible: null },
  sessions: [], rev: null, revId: null, foc: 0, filtre: null,
  rapide: null, rapideT: null, // la stratégie du mode Course, et la durée choisie à la main
  fiche_v: null, // la voiture dont la fiche est ouverte
  zoom: 0, // « Vitesse sur un tour » : 0 = le tour entier, 1 à 3 = un secteur en grand
  ref: 'meilleur', // à quoi mon dernier tour se compare : 'meilleur' (le mien) ou le nom d'une voiture
  face: 'devant', // la voiture comparée virage par virage : 'devant', 'derriere', ou son identifiant
  onglet: null, assorti: null, mode: 'course', // mode : d'où la page est ouverte (course, courses = endurance, historique)
  fiche: { circuit: '', duree: '', jour: '', depart: '14', voiture: '', pil: [] },
};
const rapide = () => E.mode === 'course'; // le mode Course n'a pas de planning préparé : l'appli en fait un toute seule pour le circuit du moment
const plan = () => (rapide() ? E.rapide : E.plans[E.i]);

// Le jeu donne souvent le nom complet, le planning seulement le prénom : « Zoé Martin » est Zoé, s'il n'y a qu'une Zoé.
const mots = (n) => (n || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().match(/[a-z0-9]+/g) || [];
const estPilote = (pil, n, jeu) => { const J = mots(jeu), P = pil.filter((p) => mots(p).length && mots(p).every((m) => J.includes(m))); return P.length === 1 && P[0] === n; };

// ================================================================ planning (Préparer et En direct)
const nuit = (h0, T) => { const Z = []; for (let d = -1; d < T / 24 + 1; d++) { const a = 22 - h0 + 24 * d, b = a + 8; if (b > 0 && a < T) Z.push([Math.max(0, a), Math.min(T, b)]); } return Z; };
function planning(o) { // o : {T, h0, pil, blocs: [{d, a, b, fait, trop}], gom, now, pluie, sel, clic, prise : 'plan' ou 'direct' si on peut attraper les relais libres}
  const pc = (t) => (100 * t / o.T).toFixed(2) + '%', saut = [0.25, 0.5, 1, 2, 4, 6].find((x) => o.T / x <= 9) || 6; let axe = '';
  for (let t = 0; t <= o.T + 1e-6; t += saut) axe += `<span style="left:${pc(t)}">${o.h0 == null ? duree(t) : hh(o.h0, t)}</span>`;
  const zone = ([a, b], c) => `<div class="zone ${c}" style="left:${pc(a)};width:${pc(b - a)}"></div>`, N = o.h0 == null ? [] : nuit(o.h0, o.T);
  const lignes = o.pil.map((n, i) => {
    const les = o.blocs.map((b, j) => [b, j]).filter(([b]) => b.d === i), total = les.reduce((s, [b]) => s + b.b - b.a, 0);
    return `<div class="lig" data-nom="${esc(n)}"><div class="qui"><span>${esc(n)}</span><small>${duree(total)}</small></div><div class="cases">${les.map(([b, j]) => {
      const heure = o.h0 == null ? '' : `<span class="co">${hh(o.h0, b.a)}</span><span class="lo">${hh(o.h0, b.a)} à ${hh(o.h0, b.b)}</span>`, nom = `${esc(n)}, ${o.h0 == null ? '' : `de ${hh(o.h0, b.a)} à ${hh(o.h0, b.b)}`}`;
      return `<${o.clic ? 'button data-a="relais" data-v="' + j + '"' : 'div'} data-j="${j}" class="r ${b.fait ? 'fait' : ''} ${b.libre ? 'libre' : ''} ${RL.geste?.pris && RL.geste.tenu === j ? 'tenu' : ''} ${b.trop ? 'trop' : ''} ${o.sel === j ? 'ch' : ''}" style="left:calc(${pc(b.a)} + 1px);width:calc(${pc(b.b - b.a)} - 2px);--k:${coul(i)};display:grid;place-items:center" aria-label="${nom}" title="${nom}">${heure}${b.libre && o.prise === 'plan' ? `${j && b.bordG ? '<s class="bo g"></s>' : ''}${o.blocs[j + 1] ? '<s class="bo d"></s>' : ''}` : ''}</${o.clic ? 'button' : 'div'}>`;
    }).join('')}${o.now != null ? `<div class="now" style="left:${pc(o.now)}"></div>` : ''}</div></div>`;
  }).join('');
  const gom = o.gom?.length ? `<div class="lig gom"><div class="qui"><span>Pneus</span></div><div class="cases">${o.gom.map(([a, b, t]) => `<i style="left:calc(${pc(a)} + 1px);width:calc(${pc(b - a)} - 2px)" title="${t}"><span>${t}</span></i>`).join('')}</div></div>` : '';
  const sous = [...N.map((z) => [(z[0] + z[1]) / 2, 'Nuit', 'var(--doux)']), ...(o.pluie || []).map((z) => [(z[0] + z[1]) / 2, 'Pluie', '#8fcbf5'])];
  return `<div class="plan" ${o.prise ? `data-prise="${o.prise}" data-t="${o.T}"` : ''}><div class="axe">${axe}</div><div class="grille"><div class="piste">${N.map((z) => zone(z, 'nuit')).join('')}${(o.pluie || []).map((z) => zone(z, 'eau')).join('')}</div>${lignes}${gom}</div>${sous.length ? `<div class="leg">${sous.map(([t, n, k]) => `<span style="left:${pc(t)};color:${k}">${n}</span>`).join('')}</div>` : ''}</div>`;
}
const trains = (blocs, T) => { // périodes d'un même train de pneus, d'après les relais
  const g = []; blocs.forEach((b) => { const f = b.b ?? T; if (b.neufs || !g.length) g.push([b.a, f, b]); else g.at(-1)[1] = f; });
  return g.map(([a, b, x], i) => [a, b, x.neufs == null && !i ? 'Train de départ' : `Train ${i + 1}`]);
};

// ================================================================ Créer
function pageCreer() {
  const F = E.fiche, opt = (v, t, c) => `<option value="${esc(v)}" ${String(v) === String(c) ? 'selected' : ''}>${esc(t)}</option>`;
  const choix = (k, l) => `<select id="f-${k}" data-f="${k}"><option value="">À choisir</option>${l.map(([v, t]) => opt(v, t, F[k])).join('')}</select>`;
  const pret = F.circuit && F.duree && F.pil.length;
  return `<div class="large"><h1>Nouvelle endurance</h1><div class="fiche">
    <label for="f-circuit">Circuit</label><div>${choix('circuit', E.circuits.map((c) => [c[0], c[1]]))}</div>
    <label for="f-duree">Durée</label><div>${choix('duree', [1, 2, 3, 4, 6, 8, 10, 12, 24].map((h) => [h, h + (h > 1 ? ' heures' : ' heure')]))}</div>
    <label for="f-jour">Jour</label><div><input id="f-jour" type="date" data-f="jour" value="${esc(F.jour)}"><span class="nd">Facultatif</span></div>
    <label for="f-depart">Départ</label><div>${choix('depart', Array.from({ length: 24 }, (_, h) => [h, h + ' h']))}</div>
    <label for="f-voiture">Voiture</label><div><input id="f-voiture" data-f="voiture" maxlength="40" value="${esc(F.voiture)}" placeholder="Facultatif"></div>
    <label for="nv">Équipe</label><div>${F.pil.map((n, i) => `<button class="bt" data-a="retirer" data-v="${i}" aria-label="Retirer ${esc(n)}">${esc(n)} ×</button>`).join('')}${F.pil.length < 6 ? '<input id="nv" maxlength="16" placeholder="Prénom du pilote"><button class="bt" data-a="ajouter">Ajouter</button>' : ''}</div>
  </div><div class="rang"><button class="go" data-a="creer" ${pret ? '' : 'disabled'}>Calculer les relais</button>${pret ? '' : '<span class="nd">Il faut un circuit, une durée et au moins un pilote.</span>'}</div></div>`;
}
function nouveauPlan(F) {
  const T = +F.duree, n = F.pil.length, c = E.circuits.find((x) => x[0] === F.circuit), R = Math.max(1, Math.round(T / (T > 8 ? 2 : 1.5)));
  const nb = n === 1 ? 1 : Math.max(n, R); // un pilote seul n'a pas de relais à partager
  return { id: 'p' + Date.now(), circuit: F.circuit, nom: `${T} heures, ${c[1]}`, T, jour: F.jour, h0: +F.depart || 0, voiture: F.voiture.trim(), pil: [...F.pil],
    blocs: Array.from({ length: nb }, (_, i) => [i % n, T * i / nb, T * (i + 1) / nb]), hyp: {}, strat: 0 };
}

const DUREES = [1 / 3, 0.5, 0.75, 1, 1.5, 2, 3, 4, 6, 8, 10, 12, 24];
// Le plan du mode Course : un seul pilote, un relais par plein, d'après les essais de ce circuit.
function planRapide(circuit, nom, T, h0, pilote) {
  const P = { id: 'r' + Date.now(), circuit, nom, T, jour: '', h0, voiture: '', pil: [pilote], blocs: [[0, 0, T]], hyp: { ...E.prep.pneus?.regle?.hyp }, hypEau: { ...E.prep.pneus?.regle?.hypEau }, strat: 0, incomplet: true };
  decouper(P); return P;
}
function decouper(P) { // un relais par plein, dès que le temps au tour et l'énergie sont connus
  const K = P.incomplet && calcul(P); if (!K) return; const F = K.F, NT = F.at(-1).z; P.incomplet = false; P.blocs = F.map((f) => [0, P.T * f.a / NT, P.T * f.z / NT]);
}

// ================================================================ Préparer
const duel = () => { const C = E.prep?.comparaison; return C ? { C, B: C.dernier, A: E.ref === 'meilleur' ? C.meilleur : C.rivaux.find((r) => r.cle === E.ref) || null } : {}; }; // mon dernier tour (B) face à la référence choisie (A)
const refs = () => { const r = E.prep.comparaison.rivaux.find((x) => x.cle === E.ref); return E.ref === 'meilleur' ? ['ton meilleur tour', 'Ton meilleur'] : [`le meilleur tour de la n° ${esc(r?.num || '?')}, ${esc(r?.nom || '')}`, `N° ${esc(r?.num || '?')}, ${esc(r?.nom || '')}`]; };
function vitesse() { // la comparaison se fait toute seule, à chaque tour bouclé
  if (E.ref !== 'meilleur' && !E.prep?.comparaison?.rivaux.some((r) => r.cle === E.ref)) E.ref = 'meilleur'; // cette voiture n'est plus là
  const { C, A, B } = duel(), choix = !C ? '' : `<span class="lg">Comparer à</span>${choixVoiture('ref', C.rivaux.map((r) => ({ cle: r.cle, p: r.place, num: r.num, nom: r.nom, plus: tps(r.temps, 3) })), E.ref, [['meilleur', 'Ton meilleur tour' + (C.meilleur ? `, ${tps(C.meilleur.temps, 3)}` : '')]])}`;
  if (!C) return pn(24, 'direct', 'Vitesse sur un tour', 'ton dernier tour, comparé tout seul', manque('Fais un tour complet : il sera comparé à ton meilleur tour ou à la voiture que tu veux.'), '', true);
  const e = A && B.temps - A.temps, quand = E.ref === 'meilleur' && A?.date ? `, le ${jour(A.date)}` : '';
  const piste = C.mouille ? 'sous la pluie' : 'au sec', nomme = C.mouille ? `, ${piste}` : '';
  const dit = !A ? `aucun autre tour ${piste} de toi : choisis une voiture, ou refais un tour` : `ton dernier (${tps(B.temps, 3)}) face à ${refs()[0]}${quand}${nomme} (${tps(A.temps, 3)}) : <b class="${e > 0 ? 'ro' : 'mo'}">${sg(e, 3)} s</b>`;
  const zoom = C.bornes[0] && C.bornes[1] ? segments('zoom', [['0', 'Tour entier'], ['1', 'Secteur 1'], ['2', 'Secteur 2'], ['3', 'Secteur 3']], String(E.zoom)) : '';
  return pn(16, 'direct', 'Vitesse sur un tour', dit, `<div class="lig2">${choix}${zoom}</div>` + gf('p-vitesse', 420, 'Vitesse le long du tour'), lg(KE[0], `Dernier tour, n° ${B.tour}`) + (A ? lg(KE[1], refs()[1]) + lg('#ffb45e', 'Temps perdu') : ''), true)
    + pn(8, 'piste', 'Plan du circuit', A ? `<span style="color:${KE[0]}">vert</span> : tu vas plus vite, <span style="color:${KE[1]}">bleu</span> : ${E.ref === 'meilleur' ? 'ton meilleur tour va' : 'la voiture choisie va'} plus vite` : 'plus c\'est clair, plus tu vas vite', C.trace ? gf('p-plan', 400, 'Plan du circuit') : manque('Le tracé s\'enregistre au premier tour complet.'), '', true);
}
// Sec et pluie ne se mélangent jamais : la page montre l'une des deux pistes, avec ses essais, sa droite d'usure et ses réglages.
const auMouille = (P) => P?.piste === 'pluie';
const essaisDe = (P) => (auMouille(P) ? E.prep?.essais_pluie : E.prep?.essais) || [];
const usureDe = (P) => (auMouille(P) ? E.prep?.usure_pluie : E.prep?.usure);
const reglagesDe = (P, k) => (auMouille(P) && k !== 'max' ? (P.hypEau ??= {}) : P.hyp);
const essai = (k) => [...(E.prep?.essais || []), ...(E.prep?.essais_pluie || [])].find((e) => e.id === E.ess[k]);
const relaisDe = (e) => `${jour(e.date)}, relais ${e.relais}`; // « 30/12 à 15 h 33, relais 2 » : le vrai nom d'un essai, partout où il est dessiné
const nomsEssais = (A, B) => [A, B].map((e) => e && esc(relaisDe(e) + (A && B && A.pilote !== B.pilote ? `, ${e.pilote}` : '')));
const sansQualif = (L) => (L.some((e) => !e.qualif) ? L.filter((e) => !e.qualif) : L); // réservoir vide, tour à fond : ne dit rien de la course, sauf si on n'a que ça
const utiles = (P) => { const L = essaisDe(P), r = L.find((e) => !e.simulation) || L[0]; return sansQualif(L.filter((e) => e.voiture === r.voiture && !!e.simulation === !!r.simulation)); }; // la voiture du dernier essai, jamais mêlée à une autre ni à la fausse course
function mesures(P) { // ce que les essais disent sur cette piste, ou null
  const k = usureDe(P)?.k ?? 0.03, L = utiles(P), conso = L.filter((e) => e.conso), eu = L.filter((e) => e.usure);
  const der = (R, v) => { let n = 0, s = 0; for (const e of R) { const k = Math.min(e.l.length, 45 - n); if (k <= 0) break; s += v(e) * k; n += k; } return n ? s / n : null; }; // d'après les 45 derniers tours propres : ce qu'il roule aujourd'hui compte, pas une vieille séance
  return { n: Math.min(45, L.reduce((s, e) => s + e.l.length, 0)), tour: der(L, (e) => e.moyen), conso: der(conso, (e) => e.conso),
    usure: usureDe(P)?.pente ?? null, gomme: der(eu, (e) => e.usure), ratio: der(L.filter((e) => e.ratio), (e) => e.ratio),
    litres: der(L, (e) => moy(e.l.map(([, t, x]) => (t - x) / k))), age: der(L, (e) => moy(e.l.map((x) => x[0]))) }; // la voiture de ces tours : son essence et l'âge de ses pneus
}
function hypotheses(P) { // [valeur, d'où elle vient, la mesure]
  const eau = auMouille(P), m = mesures(P), d = memeCourse(P)?.age_pneus, h = (k) => reglagesDe(P, k)[k], vu = d?.source === 'course' && !!d.mouille === eau; if (vu) m.usure = d.pente; // la course en cours a mesuré l'usure : la même pente partout
  const v = (k, defaut = null, dit = 'données manquantes') => (h(k) != null ? [h(k), 'à la main', m[k]] : m[k] != null ? [m[k], k !== 'usure' ? `mesuré sur ${m.n} tours${utiles(P)[0].qualif ? ' de qualification seulement' : ''}` : !m[k] ? 'aucune perte vue' : vu ? 'mesuré en course' : 'mesuré'] : [defaut, dit]);
  return { tour: v('tour'), conso: v('conso'), usure: v('usure'), max: v('max', Math.min(14, P.T), 'réglage de départ'), gomme: m.gomme, ratio: m.ratio, litres: h('tour') == null ? m.litres : null, age: h('tour') == null ? m.age : null };
}
// Ce qu'il faut au plan, et que ni les essais ni l'utilisateur n'ont donné.
const NOMS_H = { tour: 'le temps au tour', conso: 'l\'énergie par tour', usure: 'l\'usure des pneus' };
const manquants = (H, L = ['tour', 'conso']) => L.filter((k) => H[k][0] == null).map((k) => NOMS_H[k]);
const donner = (P) => { const L = manquants(hypotheses(P)), le = L.length > 1 ? 'les' : 'la'; return `Il manque ${L.join(' et ')}.<br>Roule au moins trois tours propres ${auMouille(P) ? 'sous la pluie' : 'au sec'}, écris ${L.length > 1 ? 'ces valeurs' : 'cette valeur'} dans Hypothèses, ou donne-${le} à l'assistant de droite.`; };
// Les durées d'un arrêt pour ce circuit : [valeur, d'où elle vient, est-ce sûr]. Données à la main, sinon mesurées, sinon supposées, et on le dit.
const CHANGE_S = 30;
const reglesDe = (D) => (D ? D.cout?.regle : E.prep?.pneus?.regle) || {};
const changeS = (D) => reglesDe(D).change_s ?? CHANGE_S;
const DUREES_N = { voie_s: 'voie des stands', pneus_s: 'quatre pneus', change_s: 'changement de pilote', froid_s: 'pneus froids' };
const direSupposees = (L) => (L.length ? `<p class="nt al">Supposé, jamais mesuré : ${L.map(([k, v]) => `${DUREES_N[k]} ${fr(v).replace(',0', '')} s`).join(', ')}. Donne la vraie valeur dans Hypothèses ou à l'assistant.</p>` : '');
const supposees = (P) => direSupposees(Object.entries(durees(P)).filter(([k, d]) => !d[2] && (k !== 'change_s' || P.pil.length > 1)).map(([k, d]) => [k, d[0]]));
const supposeesDirect = (D) => { const c = D.cout; if (!c) return ''; const r = c.regle || {}; return direSupposees([...(r.voie_s || c.voie_connue || c.voie_mesuree ? [] : [['voie_s', c.voie_s]]), ...(r.pneus_s || c.arrets_mesures ? [] : [['pneus_s', c.pneus_s]])]) + (D.course && !D.age_pneus?.source ? '<p class="nt al">Usure pas encore mesurée : le choix entre pneus neufs et gardés est provisoire.</p>' : ''); };
function durees(P) {
  const r = reglesDe(), c = E.prep.cout, f = E.prep.chauffe?.[auMouille(P) ? 'pluie' : 'sec'], x = (k, v, dit) => (r[k] != null ? [r[k], 'à la main', true] : [v, dit || 'supposé, jamais mesuré', !!dit]);
  return { voie_s: x('voie_s', c.voie_s, c.voie_mesuree ? 'mesuré en course' : c.voie_connue || c.arrets_mesures ? 'chronométré sur ce circuit' : ''), pneus_s: x('pneus_s', c.pneus_s, c.arrets_mesures ? 'mesuré en course' : ''),
    change_s: x('change_s', CHANGE_S), froid_s: x('froid_s', f?.cout_s ?? E.prep.froid_defaut, f?.trains ? 'chronométré' : '') };
}
const PLEINS = ['Pneus neufs à chaque arrêt', 'Un train pour deux pleins', 'Un train pour trois pleins'];
// Tout le plan : chaque relais d'essence avec son poids et l'âge de ses pneus, chaque arrêt avec ce qu'on y remet et sa durée.
function calcul(P) { // null tant que le temps au tour ou l'énergie manquent
  const H = hypotheses(P); if (manquants(H).length) return null;
  const [lap, conso, deg] = [H.tour[0], H.conso[0], H.usure[0] ?? 0], U = utiles(P)[0] || (E.prep.essais || [])[0], essence = U?.energie === false, plein = essence ? U.plein || 100 : 100, S = E.prep.durees, k = usureDe(P)?.k ?? 0.03;
  const du = durees(P), c = { ...E.prep.cout, voie_s: du.voie_s[0], pneus_s: du.pneus_s[0] }, aut = Math.max(1, Math.floor(plein / conso - (essence ? 0 : S.marge))), unite = essence ? ' L' : ' %', cap = U?.capacite || null, brule = essence ? null : H.ratio, froid = E.prep.chauffe?.[auMouille(P) ? 'pluie' : 'sec'], cf = du.froid_s[0];
  const niveau = (L) => Math.min(plein, Math.ceil((L + S.marge) * conso - 1e-6)), litresPar = essence ? 1 : brule ?? S.ratio;
  let NT = Math.max(1, Math.floor(P.T * 3600 / lap)), F = [], A = [], moyen = lap;
  const S_ = auMouille(P) ? null : stockPrepa(P), dispo = S_?.trains ?? null, vie = H.gomme ? 70 / H.gomme : 1e9; // les pneus pluie ne sont pas comptés
  const tous = (n) => (j) => j % n === 0, mieux = () => { const G = repartirTrains(F.map((f) => f.L), Math.max(1, dispo), ...(H.usure[0] == null ? [0, 1] : [c.pneus_s + cf, deg]), vie); return (j) => G.has(j); };
  const choisir = (R) => (R[P.strat] && !R[P.strat].manque ? P.strat : dispo == null ? 0 : 3); // une stratégie qui veut plus de trains qu'il n'y en a cède la place à la meilleure répartition
  const toutes = () => [...PLEINS.map((nom, i) => ({ nom, ...pose(tous(i + 1)) })), ...(dispo == null ? [] : [{ nom: `${Math.max(1, dispo)} train${dispo > 1 ? 's' : ''} au plus, ${H.usure[0] == null ? 'répartis également' : 'au meilleur moment'}`, ...pose(mieux()) }])].map((x) => ({ ...x, manque: dispo != null && x.tr > Math.max(1, dispo) }));
  const pose = (monte) => { // les arrêts, si monte(j) dit où mettre un train neuf
    let age = 0, st = 0, use = 0, tr = 0, fr_ = 0, maxi = 0, roule = 0; const R = [];
    F.forEach((f, j) => {
      const neufs = monte(j); if (neufs) { age = 0; tr++; }
      const mis = niveau(f.L), r = brule ? ratioPour(brule, mis, cap) : null, l = r ? r.litres : mis * litresPar;
      if (j) {
        const v = F[j - 1], avant = R.at(-1) || F[0].depart, e0 = Math.max(0, avant.mis - v.L * conso), l0 = Math.max(0, avant.litres - v.L * conso * litresPar);
        const change = v.d !== f.d, plus = Math.max(0, mis - e0), pl = tempsPlein(c, plus, Math.max(0, l - l0), plein, !essence, S), pneus = neufs ? c.pneus_s : 0, arret = change ? Math.max(pl + pneus, du.change_s[0]) : pl + pneus;
        R.push({ tour: f.a, d: f.d, change, e0, l0, mis: Math.max(mis, e0), litres: Math.max(l, l0), ratio: r, neufs, plein_s: pl, pneus_s: pneus, arret, perdu: c.voie_s + arret + (neufs ? cf : 0), restants: F.at(-1).z - f.a });
        st += c.voie_s + arret; if (neufs) fr_ += cf;
      } else f.depart = { mis, litres: l, ratio: r };
      const dep = j ? R.at(-1) : f.depart, lm = dep.litres - conso * litresPar * (f.L + 1) / 2, am = age + (f.L + 1) / 2; // la voiture au milieu du relais
      use += deg * am * f.L; roule += f.L * (H.litres == null ? lap : lap + k * (lm - H.litres) + deg * (am - H.age)); age += f.L; maxi = Math.max(maxi, age);
    });
    return { R, st, use, tr, froid: fr_, maxi, roule, tot: st + use + fr_, g: H.gomme == null ? null : Math.max(0, 100 - H.gomme * maxi) };
  };
  for (let q = 0; q < 6; q++) {
    F = []; P.blocs.forEach(([d, x, y]) => { const a = Math.round(x / P.T * NT), z = Math.round(y / P.T * NT), n = Math.max(1, Math.ceil((z - a) / aut - 0.01)); for (let k = 0; k < n; k++) { const i = a + Math.round((z - a) * k / n), j = a + Math.round((z - a) * (k + 1) / n); if (j > i) F.push({ d, a: i, z: j, L: j - i }); } });
    if (!F.length) F = [{ d: P.blocs[0][0], a: 0, z: 1, L: 1 }];
    const R = toutes(), x = R[choisir(R)]; moyen = x.roule / F.at(-1).z; NT = Math.max(1, Math.floor((P.T * 3600 - x.st - x.froid) / moyen));
  }
  const R = toutes(), strat = choisir(R); A = R[strat].R;
  const bons = R.filter((x) => !x.manque && (x.g == null || x.g > 30)), mini = Math.min(...(bons.length ? bons : R.filter((x) => !x.manque)).map((x) => x.tot)), gom = [];
  F.forEach((f, i) => { if (!i || A[i - 1].neufs) gom.push([f.a, f.z]); else gom.at(-1)[1] = f.z; });
  const T = F.at(-1).z, allege = k * conso * litresPar, pleinType = tempsPlein(c, plein, plein * litresPar, plein, !essence, S);
  return { H, NT, T, aut, F, R, A, strat, stock: S_, mini, unite, plein, conso, moyen, allege, froid: reglesDe().froid_s != null ? { cout_s: cf, regle: true } : froid, cf, du, sansUsure: H.usure[0] == null, brule, cap, essence, seuil: (2 + S.marge) * conso, type: c.voie_s + (A.length ? moy(A.map((a) => a.plein_s)) : pleinType), c,
    gom: gom.map(([a, z], i) => [a / T * P.T, z / T * P.T, `Train ${i + 1}, ${z - a} t`]) };
}
function pagePreparer() {
  const P = plan();
  if (!P && rapide()) return E.sessions.length ? vide('Je charge tes essais...') : `<div class="gr">${pn(24, 'plan', 'Stratégie et essais', '', manque('Roule trois tours sur un circuit : ta stratégie, tes essais et l\'usure de tes pneus s\'affichent ici.'), '', true)}</div>`;
  if (!P) return `<div class="gr">${pn(24, 'plan', 'Préparer', '', vide('Aucune endurance préparée pour l\'instant.<br><br><button class="go" data-go="creer">Créer une endurance</button>'), '', true)}</div>`;
  if (!E.prep) return vide('Je charge tes essais...');
  if (rapide()) decouper(P);
  const K = calcul(P), H = hypotheses(P), L = essaisDe(P), eau = auMouille(P), piste = eau ? 'sous la pluie' : 'au sec', usu = usureDe(P), h = P.pil.map((_, i) => P.blocs.filter((b) => b[0] === i).reduce((s, b) => s + b[2] - b[1], 0)), s = E.sel, A = essai(0), B = essai(1), [nA, nB] = nomsEssais(A, B);
  const outils = s != null && P.blocs[s] ? (E.choix ? P.pil.map((n, i) => (i === P.blocs[s][0] ? '' : `<button class="bt" data-a="pilote" data-v="${i}">${esc(n)}</button>`)).join('') + '<button class="bt" data-a="retour">Retour</button>'
    : `${P.pil.length > 1 ? '<button class="bt" data-a="changer">Changer de pilote</button>' : ''}<button class="bt" data-a="couper">Couper en deux</button>${P.blocs[s + 1] ? '<button class="bt" data-a="allonger" data-v="-0.25">− 15 min</button><button class="bt" data-a="allonger" data-v="0.25">+ 15 min</button><button class="bt" data-a="fusionner">Réunir avec le suivant</button>' : ''}`)
    : '<span class="lg">Attrape un relais pour le déplacer ou changer de pilote, un bord pour l\'allonger</span>';
  const relais = !K ? [] : P.blocs.map((b, i) => { const a = Math.round(b[1] / P.T * K.NT) + 1, z = Math.round(b[2] / P.T * K.NT); return `<tr tabindex="0" data-a="relais" data-v="${i}" class="${s === i ? 'on' : ''}">${td(i + 1)}${quiT(b[0], P.pil[b[0]])}${td(hh(P.h0, b[1]))}${td(hh(P.h0, b[2]))}${td(deA(a, z))}${td(z - a + 1)}${td(Math.max(1, Math.ceil((z - a + 1) / K.aut - 0.01)))}${td(nuit(P.h0, P.T).some((n) => b[1] < n[1] - 0.01 && b[2] > n[0] + 0.01) ? 'Nuit' : 'Jour', 'l')}</tr>`; });
  // Réglé à la main : la mesure reste affichée à côté, un appui la reprend.
  const reglage = (nom, k, d, f, u = '') => `<div><span>${nom}<span class="sou">${H[k][1]}${reglagesDe(P, k)[k] == null ? '' : `, <button class="lien" data-a="mesure" data-v="${k}">${H[k][2] == null ? 'effacer' : `reprendre ${f(H[k][2])}${u}`}</button>`}</span></span><div class="sg"><button class="bt" data-a="h-${k}" data-v="-${d}" aria-label="${nom} : moins" ${H[k][0] == null ? 'disabled' : ''}>−</button><label class="hyc"><input data-f="h-${k}" value="${H[k][0] == null ? '' : f(H[k][0])}" placeholder="?" inputmode="decimal" aria-label="${nom}" autocomplete="off">${u ? `<i>${u}</i>` : ''}</label><button class="bt" data-a="h-${k}" data-v="${d}" aria-label="${nom} : plus" ${H[k][0] == null ? 'disabled' : ''}>+</button></div></div>`;
  const du = durees(P), reglageD = (nom, k) => `<div><span>${nom}<span class="sou ${du[k][2] ? '' : 'al'}">${du[k][1]}${reglesDe()[k] == null ? '' : `, <button class="lien" data-a="duree-mesure" data-v="${k}">effacer</button>`}</span></span><label class="hyc un"><input data-f="pneus-${k}" value="${fr(du[k][0]).replace(',0', '')}" inputmode="decimal" aria-label="${nom}, en secondes" autocomplete="off"><i> s</i></label></div>`;
  const parPil = P.pil.map((n, d) => { const v = sansQualif(L).filter((e) => estPilote(P.pil, n, e.pilote)).flatMap((e) => e.l.map((x) => x[1])), m = v.length ? moy(v) : null; return { n, d, v, m, r: v.length > 1 ? Math.sqrt(moy(v.map((x) => (x - m) ** 2))) : null }; });
  const etat = (x) => (x > H.max[0] + 0.01 ? ['fa', 'Trop'] : x < 0.01 ? ['st', 'Aucun'] : ['', 'OK']);
  const M = L.length ? { m: Math.min(...L.map((e) => e.moyen)), s: [0, 1, 2].map((i) => Math.min(...L.filter((e) => e.secteurs).map((e) => e.secteurs[i]))), c: Math.min(...L.filter((e) => e.conso).map((e) => e.conso)), u: Math.min(...L.filter((e) => e.usure).map((e) => e.usure)) } : null;
  const cel = (v, m, f, x) => (v == null ? td(null) : `<td ${v - m < 0.005 ? 'class="bst"' : chaud(v - m, x)}>${f(v)}</td>`), ref = (a, b, f) => (a == null || b == null ? td(null) : td(f(b - a)));
  const essais = L.length ? pn(15, 'compare', 'Essais', 'touche deux essais pour les comparer', `<div class="tl">${dt(['<Date', '<Pilote', 'Tours', 'Piste', 'Tour moyen', 'Écart', 'Meilleur', 'S1', 'S2', 'S3', 'Énergie', 'Usure'], L.map((e) => `<tr tabindex="0" data-a="essai" data-v="${esc(e.id)}" class="${E.ess.includes(e.id) ? 'on' : ''}"><td class="l">${jour(e.date)}${e.qualif ? ' <span class="sou">qualification</span>' : ''}</td><td class="l nom" title="${esc(e.pilote)}">${esc(e.pilote)}</td>${td(e.l.length)}${td(e.piste, '').replace('</td>', e.piste == null ? '</td>' : ' °C</td>')}${td(tps(e.moyen, 2), e.moyen === M.m ? 'bst' : '')}${td(e.moyen === M.m ? 'réf.' : sg(e.moyen - M.m, 2))}${td(tps(e.meilleur, 2))}${[0, 1, 2].map((i) => cel(e.secteurs?.[i], M.s[i], (x) => fr(x, 2), M.s[i] * 0.008)).join('')}${cel(e.conso, M.c, (x) => fr(x, 2) + (e.energie ? ' %' : ' L'), M.c * 0.06)}${cel(e.usure, M.u, (x) => fr(x, 2) + ' %', M.u * 0.3)}</tr>`), 'd6')}</div><p class="nt">Un essai = un relais d'au moins trois tours normaux ${piste}, sans les tours de sortie, d'entrée, de chauffe ni les fautes, enregistré tout seul quand tu roules. Énergie et usure par tour.</p>`, '', true)
    + pn(9, 'compare', 'Comparaison', A && B ? 'les deux essais choisis dans le tableau' : '', A && B ? dt(['<', ...[nA, nB].map((x) => x.replace(', ', '<br>')), 'Écart'], [
      ['Tour moyen', td(tps(A.moyen, 2)), td(tps(B.moyen, 2)), td(sg(B.moyen - A.moyen, 2) + ' s')], ...(K ? [[`Sur ${K.NT} tours`, td('réf.'), td(''), td(sg((B.moyen - A.moyen) * K.NT, 0) + ' s')]] : []),
      ...(!K ? [] : [['Énergie par tour', td(A.conso && fr(A.conso, 2) + K.unite), td(B.conso && fr(B.conso, 2) + K.unite), ref(A.conso, B.conso, (x) => sg(x, 2))],
      ['Tours par plein', td(A.conso && Math.floor(K.plein / A.conso)), td(B.conso && Math.floor(K.plein / B.conso)), ref(A.conso && Math.floor(K.plein / A.conso), B.conso && Math.floor(K.plein / B.conso), (x) => sg(x, 0))],
      ['Pneus après 2 pleins', td(A.usure && Math.max(0, Math.round(100 - A.usure * K.aut * 2)) + ' %'), td(B.usure && Math.max(0, Math.round(100 - B.usure * K.aut * 2)) + ' %'), ref(A.usure, B.usure, (x) => sg(-x * K.aut * 2, 0) + ' pts')]]),
    ].map(([n, ...r]) => `<tr><td class="l" style="color:var(--doux)">${n}</td>${r.join('')}</tr>`), 'd6') : vide('Touche deux essais dans le tableau.'), '', true)
    + (A ? pn(8, 'courbe', 'Tour par tour', `temps de chaque tour normal des deux essais choisis, ${piste}`, gf('p-essais', 240, 'Temps au tour des essais choisis') + `<div class="lig2">${lg(KE[0], nA)}${B ? lg(KE[1], nB) : ''}</div>`) : '')
    + tops(E.prep.tops, 16, `les plus rapides sur ce circuit, toutes sessions, ${esc(L[0].voiture || '')}`, true)
    : pn(24, 'compare', 'Essais', '', manque(eau ? 'Aucun essai sous la pluie sur ce circuit.<br>Le sec ne sert jamais à deviner la pluie : roule au moins trois tours propres sur piste mouillée.' : 'Aucun essai enregistré sur ce circuit.<br>Laisse l\'appli ouverte pendant tes essais et roule au moins trois tours propres : ils apparaîtront ici, et les hypothèses se régleront toutes seules.'), '', true);
  return kp([[`Départ ${hh(P.h0, 0)}`, esc(P.nom), '', 'ti'], ...(rapide() ? [] : [['Jour', `<input type="date" data-f="quand" value="${esc(P.jour || '')}" aria-label="Jour de la course">`]]), ['Durée', rapide() ? `<select data-f="duree-rapide" aria-label="Durée de la course">${[...new Set([...DUREES, P.T])].sort((a, b) => a - b).map((x) => `<option value="${x}" ${x === P.T ? 'selected' : ''}>${duree(x)}</option>`).join('')}</select>` : P.T + ' h'], ['Tours prévus', su(K?.NT)], ['Arrêts', su(K && K.F.length - 1)], ['Autonomie', su(K?.aut), K ? 'tours' : ''], ['Énergie par tour', su(H.conso[0], (x) => fr(x, 2) + (K?.unite || ' %'))], ['Tour moyen visé', su(H.tour[0], tps)], ['Au stand', su(K && mmss(K.R[K.strat].st))], ...(h.length > 1 ? [['Écart de volant', duree(Math.max(...h) - Math.min(...h))]] : [])])
    + `<div class="gr">${pn(5, 'eclair', 'Hypothèses', 'suivent tes tours', `<div class="lig2 pist">${segments('piste', [['sec', 'Piste sèche'], ['pluie', 'Sous la pluie']], eau ? 'pluie' : 'sec')}</div><div class="hy">${reglage('Tour moyen', 'tour', 0.2, (x) => tps(x))}${reglage('Énergie par tour', 'conso', 0.05, (x) => fr(x, 2), K?.unite || ' %')}${reglage('Usure des pneus, par tour', 'usure', 0.002, (x) => fr(x, 3), ' s')}${reglage('Volant maximum', 'max', 0.5, duree)}${reglageD('Voie des stands, sans l\'arrêt', 'voie_s')}${reglageD('Changer quatre pneus', 'pneus_s')}${reglageD('Changer de pilote', 'change_s')}${reglageD('Un train neuf à chauffer', 'froid_s')}</div>${!K ? '' : `<div class="kvs">${K.essence ? '' : `<div>Essence brûlée pour 1 %<b>${su(K.brule, (x) => fr(x, 3) + ' L')}</b></div>`}<div>La voiture s'allège<b>${K.essence || K.brule ? sg(-K.allege, 3) + ' s par tour' : ND}</b></div><div>Usure et poids ensemble<b>${K.sansUsure || !(K.essence || K.brule) ? ND : sg(H.usure[0] - K.allege, 3) + ' s par tour'}</b></div><div>Arrêt type, sans les pneus<b>${Math.round(K.type)} s</b></div></div><p class="nt">Pneus froids : ${chauffeDit(K.froid)}. Poids de l'essence : ${fr(usu?.k ?? 0.03, 3)} s par litre, supposé.</p>`}`)}
    ${pn(12, 'pneu', 'Stratégies de pneus', `temps perdu sur toute la course, ${piste}`, !K ? manque(donner(P)) : (K.sansUsure ? `<p class="nt al">Données manquantes : l'usure des pneus. Sans elle, impossible de dire quelle stratégie est la meilleure. Roule douze tours propres, ou donne-la.</p>` : '') + dt(['<Stratégie', 'Trains', 'Au stand', 'Pneus froids', 'À l\'usure', 'Total', 'Gomme mini', 'Écart'], K.R.map((x, i) => { const use = x.g != null && x.g <= 30; return `<tr ${x.manque ? '' : `tabindex="0" data-a="strat" data-v="${i}"`} class="${i === K.strat ? 'on' : ''}"><td class="l"><b>${x.nom}</b><br><span class="sou">${x.maxi} tours au plus par train</span></td>${td(x.tr, x.manque ? 'al' : '')}${td(mmss(x.st))}${td(mmss(x.froid))}${K.sansUsure ? td(null) + td(null) : `${td(mmss(x.use))}<td><b>${mmss(x.tot)}</b></td>`}${td(x.g == null ? null : Math.round(x.g) + ' %', use ? 'al' : '')}${x.manque ? td('pas assez de pneus', 'al') : use ? td('trop usés', 'al') : K.sansUsure ? td(null) : td(x.tot - K.mini < 0.5 ? 'meilleure' : '+' + mmss(x.tot - K.mini), x.tot - K.mini < 0.5 ? 'bst' : 'ro')}</tr>`; }), 'd6') + '<p class="nt">Touche une ligne pour l\'appliquer au planning. Gomme mini : ce qui reste au pire moment, d\'après tes essais. Sous 30 %, la stratégie est écartée (seuil choisi par l\'appli, à confirmer en piste).</p>', '', true)}
    ${pneusDispo(stockPrepa(P), 7, eau || !K ? null : K.R[K.strat].tr)}
    ${pn(7, 'pilote', 'Pilotes', 'essais et temps de volant', dt(['<Pilote', 'Moyen', 'Régularité', 'Volant', '<Limite'], parPil.map((p) => `<tr>${quiT(p.d, p.n)}${td(p.m && tps(p.m, 2))}${td(p.r && '± ' + fr(p.r, 2))}${td(duree(h[p.d]))}<td class="l"><span class="tg ${etat(h[p.d])[0]}">${etat(h[p.d])[1]}</span></td></tr>`), 'd6') + (parPil.some((p) => p.v.length > 4) ? gf('p-box', 74, 'Dispersion des temps par pilote') + '<p class="nt">Temps des tours propres de tes essais. Boîte : la moitié des tours, trait blanc : le milieu.</p>' : '<p class="nt">Données manquantes : les temps se remplissent quand le prénom est le même que dans le jeu.</p>'))}
    ${pn(13, 'plan', 'Planning des relais', '', planning({ T: P.T, h0: P.h0, pil: P.pil, sel: s, clic: true, prise: 'plan', now: maintenantPlan(P), gom: K?.gom, pluie: pluiePrevue(P), blocs: P.blocs.map((b, i, L) => { const now = maintenantPlan(P), f = figes(L, now); return { d: b[0], a: b[1], b: b[2], trop: h[b[0]] > H.max[0] + 0.01, fait: now != null && b[2] <= now, libre: i >= f || (i === f - 1 && b[2] > now), bordG: i >= f }; }) }), outils + (E.avant ? '<button class="bt" data-a="annuler">Annuler</button>' : ''), true)}
    ${K ? prochainArret(K, P, 11) : pn(11, 'stand', 'Prochain arrêt', '', manque(donner(P)))}
    ${K ? chaqueArret(K, P, 24) : pn(24, 'liste', 'À chaque arrêt', '', manque(donner(P)), '', true)}
    ${pn(9, 'liste', 'Feuille de relais', `${P.blocs.length} relais`, K ? dt(['N°', '<Pilote', 'Début', 'Fin', 'Tours', 'Total', 'Pleins', '<'], relais) : manque(donner(P)), rapide() ? '' : '<button class="bt" data-a="supprimer">Supprimer cette endurance</button>', true)}
    ${essais}
    ${vitesse()}
    ${!K || K.sansUsure ? pn(12, 'pneu', 'Âge des pneus', 'temps perdu en vieillissant', manque(!K ? donner(P) : 'Il faut douze tours propres sur des pneus d\'âges différents.<br>Roule, ou donne l\'usure par tour dans Hypothèses ou à l\'assistant.')) : pn(12, 'pneu', 'Âge des pneus', `temps perdu en vieillissant, sur un ${K.strat ? 'train' : 'relais'} de ${K.R[K.strat].maxi} tours${usu?.ecartes ? `, ${usu.ecartes} tour${usu.ecartes > 1 ? 's' : ''} anormal${usu.ecartes > 1 ? 'aux' : ''} écarté${usu.ecartes > 1 ? 's' : ''}` : ''}`, gf('p-age', 200, 'Temps perdu selon l\'âge des pneus') + (usu?.tours ? essenceEgale(nuage(usu, H.usure[0]).essence) : ''))}
    ${pn(12, 'pluie', 'Météo de la course', memeCourse(P) && !E.direct.course ? 'session en cours' : '', memeCourse(P)?.meteo.dementie != null ? dementi(memeCourse(P).meteo) : memeCourse(P)?.meteo.previsions.length && E.direct.duree_h ? gf('p-meteo', 200, 'Risque de pluie prévu') + '<p class="nt">Cinq moments seulement : c\'est tout ce que le jeu donne.</p>' : manque('Le jeu donne la prévision une fois la session ouverte.<br>Lance le suivi, elle s\'affichera ici.'), memeCourse(P) ? verifier('la prévision du jeu n\'a pas encore été comparée à une vraie course') : '')}</div>`;
}
const memeCourse = (P) => (E.direct && (E.direct.course || rapide()) && E.circuits.find((c) => c[0] === P.circuit)?.[1] === E.direct.circuit ? E.direct : null);
// Il a plu alors que le jeu annonçait sec : sa prévision ne vaut plus rien, on le dit au lieu d'afficher ses pourcentages.
const fiable = (M) => (M.dementie == null ? M.previsions : []);
const dementi = (M) => vide(`Prévision du jeu pas fiable dans cette session : il annonçait ${Math.round(M.dementie)} % de risque et il a plu.`);
const zonesPluie = (previsions, T) => { // les moments pluvieux qui se suivent ne font qu'une zone
  const Z = []; previsions.filter((v) => (v[1] || 0) >= 50).forEach((v) => { const a = v[0] * T, b = (v[0] + 0.2) * T; if (Z.length && a - Z.at(-1)[1] < 0.01) Z.at(-1)[1] = b; else Z.push([a, b]); }); return Z;
};
const pluiePrevue = (P) => { const d = memeCourse(P); return d?.course ? zonesPluie(fiable(d.meteo), P.T) : []; };
function resumeDe(P, prep) { const avant = E.prep; E.prep = prep; try { return resumePreparer(P); } finally { E.prep = avant; } } // le même, pour une course qui n'est pas à l'écran
function resumePreparer(P = plan()) { // ce que l'assistant de la page et l'ingénieur à la radio reçoivent
  if (!P || !E.prep) return ''; const K = calcul(P), H = hypotheses(P), L = essaisDe(P), du = durees(P), dit = (k, f) => (H[k][0] == null ? 'DONNÉE MANQUANTE' : `${f(H[k][0])} (${H[k][1]})`), s_u = (n, k) => `${n} ${fr(du[k][0])} s (${du[k][1]})`;
  const trous = [...manquants(H, ['tour', 'conso', 'usure']), ...(auMouille(P) || stockPrepa(P)?.total ? [] : ['le nombre de pneus de la course'])];
  return [`Piste choisie pour ce plan : ${auMouille(P) ? 'pluie' : 'sèche'}.`,
    `Course : ${P.nom}, départ ${hh(P.h0, 0)}, voiture ${P.voiture || 'n.c.'}, pilotes ${P.pil.join(', ')}.`,
    `Hypothèses : tour moyen ${dit('tour', tps)}, énergie par tour ${dit('conso', (x) => fr(x, 2) + (K?.unite || ' %'))}, usure en secondes perdues par tour de pneu ${dit('usure', (x) => fr(x, 3))}, volant maximum par pilote ${dit('max', duree)}.`,
    `Durées : ${s_u('voie des stands', 'voie_s')}, ${s_u('quatre pneus', 'pneus_s')}, ${s_u('changement de pilote', 'change_s')}, ${s_u('pneus froids', 'froid_s')}.`,
    trous.length ? `DONNÉES MANQUANTES : ${trous.join(', ')}. ${K ? '' : 'Aucun calcul de tours, d\'arrêts ni de stratégie n\'est possible sans le temps au tour et l\'énergie. '}Il peut prendre la piste, les écrire dans la page ou te les donner.` : '',
    ...(!K ? [] : [`Calcul : ${K.NT} tours, ${K.F.length - 1} arrêts, ${K.aut} tours par plein, arrêt type ${Math.round(K.type)} s sans pneus.`,
    `À chaque arrêt : ` + K.A.map((a, i) => `${i + 1}. fin du tour ${a.tour}, rentre avec ${fr(K.essence ? a.l0 : a.e0)}${K.unite}, mettre ${Math.round(a.mis)}${K.unite}${a.ratio ? `, ratio ${fr(a.ratio.r, 2)} (${Math.round(a.litres)} L)` : ''}, pneus ${a.neufs ? 'neufs' : 'gardés'}, ${P.pil[a.d]} au volant, ${Math.round(a.arret)} s immobile, ${Math.round(a.perdu)} s perdues`).join(' ; ') + '.']),
    'Relais : ' + P.blocs.map((b, i) => `${i + 1}. ${P.pil[b[0]]} de ${hh(P.h0, b[1])} à ${hh(P.h0, b[2])} (${duree(b[2] - b[1])})`).join(' ; ') + '. Nuit de 22 h à 6 h.',
    ...(!K ? [] : ['Stratégies de pneus : ' + K.R.map((x, i) => `${x.nom}${i === K.strat ? ' (choisie)' : ''} : ${x.tr} trains${x.manque ? ' (IMPOSSIBLE, pas assez de pneus)' : ''}, ${K.sansUsure ? 'total inconnu, usure manquante' : mmss(x.tot) + ' perdues'}, gomme mini ${x.g == null ? 'n.c.' : Math.round(x.g) + ' %'}`).join(' ; ') + '.']),
    stockPrepa(P)?.total ? ((S) => `Pneus secs pour la course : ${S.restants}, soit ${S.trains} trains, celui du départ compris (total ${S.total}, ${S.source === 'jeu' ? 'donné par le jeu' : 'réglé par le pilote'} ; ${S.avant} montés avant la course).`)(stockPrepa(P)) : 'Nombre de pneus disponibles pour la course : inconnu.',
    L.length ? 'Essais : ' + L.slice(0, 12).map((e) => `${e.pilote} ${jour(e.date)}${e.qualif ? ' (qualification)' : ''}, ${e.l.length} tours, moyenne ${tps(e.moyen, 2)}, meilleur ${tps(e.meilleur, 2)}, énergie ${e.conso ?? 'n.c.'} par tour, usure ${e.usure ?? 'n.c.'} % par tour, piste ${e.piste ?? 'n.c.'} °C`).join(' ; ') + '.' : 'Aucun essai enregistré sur ce circuit.'].filter(Boolean).join('\n');
}

// ================================================================ En direct
const reste = (D, n) => Math.max(0, D.carburant.reste - (n + 1 - D.f) * D.carburant.conso); // à l'arrivée au stand, n tours après celui-ci
function arret(D, releve, neufs) {
  const c = D.cout, a = D.course ? D.plan.arrets?.[0] : { dans_tours: 0 }; if (!c || !a || D.carburant.reste == null || !D.carburant.conso) return null;
  const plein = D.carburant.plein || 100, niveau = niveauVise(D), ajout = Math.max(0, niveau - reste(D, a.dans_tours)) / plein;
  const e_ = D.carburant.energie, travail = tempsPlein(c, ajout * plein, ajout * plein * (e_ ? D.prochain?.ratio_consomme ?? D.durees?.ratio ?? 1.18 : 1), plein, e_, D.durees) + (neufs ? c.pneus_s : 0), immobile = releve ? Math.max(travail, changeS(D)) : travail, perte = c.voie_s + immobile;
  return { ajout: ajout * plein, immobile, perte, place: !D.course ? null : D.position + D.classement.filter((v) => !v.moi && v.tours === 0 && v.g > 0 && v.g < perte).length };
}
const cibleDepart = (D) => { const n = D.plan.arrets?.[0]?.dans_tours; return n != null ? n + 1 : !D.course && D.carburant.autonomie >= 1 ? Math.floor(D.carburant.autonomie) : null; }; // tours à tenir proposés
const niveauVise = (D) => { const a = D.plan.arrets?.[0], plein = D.carburant.plein || 100; return E.tb.niveau ?? (a?.plein ? plein : (D.carburant.energie ? a?.niveau_energie_pct : a?.niveau_essence_l)) ?? plein; };
const choixArret = (D) => ({ // ce qui est réglé à la main, sinon ce que prévoient le plan et le planning
  releve: E.tb.releve ?? (releveur(D) ? 1 : 0), pluie: E.tb.pluie ?? (D.meteo.mouille || (D.meteo.monte === 'pluie' && !D.meteo.avis) ? '1' : '0'),
  neufs: E.tb.neufs ?? (D.meteo.avis || D.plan.arrets?.[0]?.pneus ? 1 : 0) });
const releveur = (D) => { const b = D.blocs.find((x) => x.etat === 'prévu'); return b && D.pil[b.d] !== D.pilote ? b : null; }; // le relais suivant, si un autre pilote monte
// Les quatre arrêts possibles, avec ce qu'ils coûtent « au final » : l'arrêt, puis les tours jusqu'à l'arrivée avec ces pneus.
function optionsArret(D) {
  const c = choixArret(D), e = D.age_pneus?.source ? D.plan.arrets?.[0]?.pneus_ecart_s : null, // sans usure connue, ce chiffre serait inventé
     bonne = (D.meteo.monte === 'pluie') === (c.pluie === '1'); // la gomme montée va-t-elle à la piste ?
  const L = [[0, 0], [1, 0], [0, 1], [1, 1]].map(([p, q]) => ({ p, q, x: arret(D, p, q), choisi: c.releve === p && c.neufs === q })); if (!L[0].x) return null;
  L.forEach((o) => { o.final = e == null || c.pluie === '1' || !bonne ? null : o.x.perte + (o.q ? 0 : D.cout.pneus_s - e); });
  const mini = Math.min(...L.map((o) => o.final ?? 1e9));
  L.forEach((o) => { o.pneus = o.q ? (c.pluie === '1' ? 'Pluie' : 'Neufs') : 'Gardés'; o.ecart = o.final == null ? null : o.final - mini; o.refus = !o.q && !bonne ? (c.pluie === '1' ? 'pas sous la pluie' : 'pas sur le sec') : o.q && c.pluie === '0' && D.stock?.trains === 0 ? 'plus de train neuf' : ''; });
  return L;
}
const chronoTxt = (v) => (v[3] == null ? null : sg(v[3], 3) + ' s'); // essais : son meilleur tour moins le mien
const PRESSION = { psi: (x) => fr(x / 6.894757, 1) + ' psi', bar: (x) => fr(x / 100, 2) + ' bar' };
const ecartTxt = (v) => (v == null ? null : v[2] ? `${Math.abs(v[2])} tour${Math.abs(v[2]) > 1 ? 's' : ''}` : v[1] == null ? null : fr(Math.abs(v[1])) + ' s');
// Le même dashboard, prêt avant le départ : chaque tuile dit ce qu'elle montrera.
const ATTENTE = [[14, 'plan', 'Relais', 'Ton relais et tes prochains arrêts'], [10, 'liste', 'Bilan des relais', 'Chaque relais fini, ses temps et sa conso'], [9, 'courbe', 'Temps au tour', 'Tes tours face à la voiture de devant'], [10, 'podium', 'Classement', 'Écarts, énergie et arrêts de ta classe'], [5, 'piste', 'Piste', 'Les voitures sur le circuit'], [11, 'compare', 'Face à ton rival', 'Où tu gagnes et où tu perds, virage par virage'],
  [8, 'stand', 'Prochain arrêt', 'Énergie, ratio et temps perdu'], [8, 'stand', 'Arrêt au stand', 'Ce que coûte chaque type d\'arrêt'], [5, 'eclair', 'Énergie', 'Ce qu\'il te reste et combien de tours'], [6, 'pneu', 'Pneus', 'Usure et température des quatre roues'], [5, 'pluie', 'Météo', 'La prévision du jeu'], [8, 'pneu', 'Âge des pneus', 'Ce que l\'usure te coûte : changer ou garder'], [16, 'courbe', 'Tour par tour', 'Tes huit derniers tours, secteur par secteur'], [12, 'compare', 'Ce que prépare ton rival', 'Son plan, lu par l\'IA dans ses chiffres'], [12, 'direct', 'Dans trois tours', 'L\'écart avec lui, et sa marge'], [12, 'direct', 'Ta situation', 'Ta course résumée par l\'IA, et le choix à faire'],
  [12, 'courbe', 'Toi ou la piste', 'Si tu ralentis : est-ce toi, ou tout le monde ?'], [12, 'piste', 'Où ça passe', 'Les virages où les voitures se dépassent'], [12, 'revoir', 'Ton dernier relais', 'Le bilan de chaque relais, par l\'IA'], [24, 'courbe', 'Mes meilleurs tours', 'Tes dix tours les plus rapides, un par ligne, sec et pluie à part'], [24, 'jour', 'Journal', 'Ce qui vient de se passer']];
const pageAttente = () => kp([['Données manquantes', 'Prends la piste', '', 'ti'], ...['Position', 'Tour', 'Reste', 'Dernier tour', 'Meilleur', 'Devant', 'Derrière', 'Arrêt dans', 'Énergie', 'Piste'].map((n) => [n, '<span class="att">–</span>'])])
  + `<div class="gr">${ATTENTE.map(([w, i, n, t]) => pn(w, i, n, '', `<div class="vd prt">${t}</div>`)).join('')}</div>`;
// Les pilotes déjà vus, puis ceux du planning qui n'ont pas encore de relais : on peut leur en donner un.
const pilotesDirect = (D) => { const P = D.equipe && !rapide() && plan(); return P ? [...D.pil, ...P.pil.filter((n) => !D.pil.some((x) => x === n || estPilote(P.pil, n, x)))] : D.pil; };
function pageDirect() {
  const D = E.direct;
  if (!D) return pageAttente();
  const C = D.carburant, U = C.energie ? ' %' : ' L', ages = D.course || D.classement.some((v) => !v.moi && v.age != null), mini = Math.min(...D.classement.map((v) => v.m || 1e9)), a0 = D.plan.arrets?.[0], n = a0?.dans_tours, T = (D.course && D.duree_h) || Math.max(D.ecoule_h, ...D.blocs.map((b) => b.b || 0)), t = E.tb, fini = (b) => b.b ?? T;
  const pn_ = D.pneus, prochain = releveur(D), options = optionsArret(D), sel = options?.find((o) => o.choisi).x, gain = D.age_pneus?.source ? a0?.pneus_ecart_s : null, relaisPlus = !D.equipe ? (D.course ? `prévus d'après ${C.energie ? 'l\'énergie' : 'l\'essence'} et les pneus` : `relais en cours jusqu'à la panne ${C.energie ? 'd\'énergie' : 'd\'essence'}`) : D.equipe.inconnu ? `${esc(D.pilote)} n'est pas dans ton planning` : D.duree_h && Math.abs(D.equipe.T - D.duree_h) > 0.1 ? `attention : planning de ${duree(D.equipe.T)}, course de ${duree(D.duree_h)}` : 'attrape un relais prévu pour changer qui monte';
  const pneu = (nom, p) => (p.u == null ? '' : `<div class="${p.creve || p.u < 40 ? 'us' : ''}"><svg viewBox="0 0 30 62" aria-hidden="true"><rect x="1" y="1" width="28" height="60" rx="6" fill="#14302b" stroke="#3a6b5f"/>${[0, 1, 2].map((i) => [i, p.c || null]).map(([i, v]) => `<rect x="${3 + i * 8.2}" y="${4 + 54 * (1 - p.u / 100)}" width="7.4" height="${54 * p.u / 100}" fill="${v == null ? '#3a6b5f' : p.o && v >= p.o + 12 ? '#ffb45e' : p.o && v < p.o - 15 ? '#4f86a8' : '#35b887'}"/>`).join('')}</svg><span>${nom}</span><b>${p.creve ? 'Crevé' : Math.round(p.u) + ' %'}<small>${su(p.k, PRESSION[D.pression] || ((x) => Math.round(x) + ' kPa'))}</small></b><span>${p.c ? Math.round(p.c) + ' °C' : ND}, frein ${su(p.f)}</span></div>`);
  const cible = t.cible ?? cibleDepart(D), dispo = C.reste != null && cible ? C.reste / Math.max(0.2, cible - D.f) : null, eco = dispo && C.conso ? (1 - dispo / C.conso) * 100 : null;
  const conseil = eco == null ? '' : eco < 0.5 ? 'Au rythme actuel, ça passe.' : `Il faut ${fr(dispo, 2)}${U} par tour, soit ${Math.round(eco)} % de moins. ${eco > 12 ? 'Trop pour garder ce rythme.' : 'Faisable en levant le pied plus tôt.'}`;
  return kp([[`${D.heure ? D.heure.replace(':', ' h ') + ', ' : ''}${esc(D.classe)}`, D.circuit.length > 20 ? `<span class="long">${esc(D.circuit)}</span>` : esc(D.circuit), '', 'ti'], ['Position', su(D.position, (p) => 'P' + p), '', 'ps'], [D.course && D.tour_arrivee ? `Tour, sur ${D.tour_arrivee}` : 'Tour', D.tour], ['Reste', D.duree_h ? duree(Math.max(0, D.duree_h - D.ecoule_h)) : su(D.tours_restants, (x) => Math.ceil(x) + ' tours')], ['Dernier tour', su(D.dernier, tps)], ['Meilleur', su(D.meilleur, tps)], [`Devant${D.devant ? `, n° ${esc(D.devant[0])}` : ''}`, D.devant ? su(D.course ? ecartTxt(D.devant) : chronoTxt(D.devant)) : 'Personne'], [`Derrière${D.derriere ? `, n° ${esc(D.derriere[0])}` : ''}`, D.derriere ? su(D.course ? ecartTxt(D.derriere) : chronoTxt(D.derriere)) : 'Personne', '', D.derriere?.[1] != null && !D.derriere[2] && D.derriere[1] < 2 ? 'av' : ''], !D.course ? ['Autonomie', su(C.autonomie, (x) => fr(x)), C.autonomie == null ? '' : 'tours', 'ac'] : ['Arrêt dans', n == null ? (D.course && D.plan.arrets && !D.plan.infaisable ? 'Aucun' : ND) : n <= 0 ? 'Ce tour' : n, n > 0 ? (n > 1 ? 'tours' : 'tour') : '', 'ac'], [C.energie ? 'Énergie' : 'Essence', su(C.reste, (x) => Math.round(x) + U)], [D.meteo.pluie ? `Pluie, ${D.meteo.pluie} %` : 'Piste', su(D.meteo.piste, (x) => Math.round(x) + ' °C')], ...(D.fige_s > 5 ? [['Jeu en pause', mmss(D.fige_s), '', 'av']] : [])])
    + `<div class="gr">${pn(14, 'plan', 'Relais', relaisPlus, planning({ T, h0: D.h0, pil: pilotesDirect(D), prise: 'direct', now: D.ecoule_h, blocs: D.blocs.map((b) => ({ d: b.d, a: b.a, b: fini(b), fait: b.etat === 'fini', libre: b.etat === 'prévu' && !!D.equipe && !rapide() })), gom: trains(D.blocs, T), pluie: zonesPluie(fiable(D.meteo), T) }), `${D.pil.length > 1 ? verifier('le nom donné par le jeu après un changement de pilote') : ''}${prochain ? `<span class="lg"><b style="color:var(--encre)">${esc(D.pil[prochain.d])}</b> monte ${D.h0 == null ? '' : 'à ' + hh(D.h0, prochain.a)}</span>` : ''}`, true)}
    ${pn(10, 'liste', 'Bilan des relais', D.course ? 'faits et prévus' : 'tous tes relais de la session', `<div class="tl">${dt(['<Pilote', 'Tours', '<Pneus', 'Moyen', 'Meilleur', C.energie ? 'Énergie' : 'Essence', '<État'], D.blocs.map((b) => { const r = D.relais.find((x) => x.num === b.num), e = b.etat; return `<tr class="${e === 'en piste' ? 'moi' : ''}">${quiT(b.d, D.pil[b.d])}${td(b.z ? deA(b.de, b.z) : `${b.de} à la fin`)}${td(b.neufs == null ? null : b.neufs ? 'Neufs' : 'Gardés', 'l')}${e === 'prévu' ? '<td></td><td></td><td></td>' : td(r?.moyen && tps(r.moyen, 2)) + td(r?.meilleur && tps(r.meilleur, 2)) + td(r?.conso && fr(r.conso, 2) + U)}<td class="l"><span class="tg ${e === 'prévu' ? 'st' : e === 'fini' ? 'eau' : ''}">${e === 'prévu' ? 'Prévu' : e === 'fini' ? 'Fini' : 'En piste'}</span></td></tr>`; }))}</div>`, '', true)}
    ${pn(9, 'courbe', 'Temps au tour', D.tours.length ? 'un point par tour, trait : moyenne de trois tours' : '', D.tours.length > 1 ? gf('l-tours', 210, 'Temps au tour') : manque('Il faut deux tours complets.'), D.pil.filter((_, i) => D.tours.some((x) => x.d === i)).map((p) => lg(coul(D.pil.indexOf(p)), esc(p))).join('') + voisins(D).map((v) => lg('#8aa39b', `n° ${esc(v.num)}${D.course ? '' : ', meilleur tour'}${v.p > D.position ? ' (pointillés)' : ''}`)).join(''), true)}
    ${pn(10, 'podium', 'Classement', esc(D.classe) + (D.course ? ', touche une ligne pour sa fiche' : ', écart entre meilleurs tours'), `<div class="tl">${dt(['P', 'N°', '<Voiture', ...(D.course ? ['Écart'] : ['Meilleur', 'Écart']), 'Dernier', C.energie ? 'Énergie' : 'Essence', D.course ? 'Arrêt dans' : 'Autonomie', 'Pneus', ...(D.course ? ['Arrêts'] : [])].filter((x) => x !== 'Pneus' || ages), D.classement.map((v) => `<tr class="${v.moi ? 'moi' : ''} ${E.fiche_v === v.id ? 'on' : ''}" ${v.inf ? `tabindex="0" data-a="voiture" data-v="${v.id}" title="Voir sa fiche"` : ''}>${td(v.p)}<td><span class="nm">${esc(v.num || '–')}</span></td><td class="l nom vo${D.course || !ages ? '' : ' et'}" title="${esc(v.nom)}">${esc(v.moi ? 'Nous' : v.nom)}</td>${D.course ? '' : td(v.m && tps(v.m, 3), v.m && v.m === mini ? 'bst' : '')}${v.moi ? td('') : !D.course ? td(v.c == null ? null : sg(v.c, 3), v.c < 0 ? 'ro' : 'mo') : v.moi ? td('') : v.tours ? td(`${sg(v.tours, 0)} tour${Math.abs(v.tours) > 1 ? 's' : ''}`, v.tours < 0 ? 'ro' : 'mo') : td(v.g == null ? null : sg(v.g), v.g < 0 ? 'ro' : 'mo')}${td(v.s && tps(v.s))}${td(v.e == null ? null : Math.round(v.e) + ' %')}${v.stand ? td('au stand', 'al') : td(D.course ? dansTxt(v, D) : v.arret == null ? null : `${v.moi ? '' : '≈ '}${Math.floor(v.arret)} t`)}${ages ? td(v.age == null ? null : v.age + ' t') : ''}${D.course ? td(v.x) : ''}</tr>`))}</div>`, '', true)}
    ${pn(5, 'piste', 'Piste', D.trace ? 'numéros des virages en jaune, places des voitures dans les ronds' : '', (D.trace ? gf('l-carte', 230, 'Plan du circuit avec la position des voitures') : manque('Le tracé s\'enregistre pendant ton premier tour complet.')) + dt(['<', '<N°', 'Meilleur', 'Nous', 'Écart'], D.secteurs_classe.map(([b, num, moi], i) => `<tr><td class="l"><span class="sct" style="--k:${SECT[i]}">S${i + 1}</span></td><td class="l"><span class="nm">${esc(num || '–')}</span></td>${td(b && fr(b, 3))}${td(moi && fr(moi, 3))}${td(b && moi ? sg(moi - b, 3) : null, 'ro')}</tr>`)))}
    ${faceRival(D)}${D.course ? prochainsArrets(D) : ''}${cachees(D)}
    ${carteArret(D.prochain && { ...D.prochain, note: supposeesDirect(D) }, 8, D.course && D.plan.arrets && !D.plan.arrets.length ? '' : 'Il faut un tour complet pour calculer l\'arrêt.')}
    ${pn(8, 'stand', 'Arrêt au stand', sel ? `ton choix : ${Math.round(sel.perte)} s perdues${D.course ? `, sortie P${sel.place}` : ' si tu rentres à la fin de ce tour'}` : '', !sel ? (D.course && D.plan.arrets && !n && n !== 0 ? vide('Plus d\'arrêt prévu.') : manque(D.course ? 'Il faut deux ou trois tours propres pour calculer l\'arrêt.' : 'Il faut un tour complet pour calculer l\'arrêt.')) : dt(['<Pilote', '<Pneus', 'Immobile', 'Total', ...(D.course ? ['Sortie', 'Au final'] : [C.energie ? 'Énergie remise' : 'Essence remise'])], options.map((o) => `<tr tabindex="0" data-a="arret" data-v="${o.p}${o.q}" class="${o.choisi ? 'on' : ''}"><td class="l">${o.p ? (prochain ? `${esc(D.pil[prochain.d])} monte` : 'Un autre monte') : 'Le même reste'}</td><td class="l">${o.pneus}</td>${td(Math.round(o.x.immobile) + ' s')}<td><b>${Math.round(o.x.perte)} s</b></td>${!D.course ? td('+' + Math.round(o.x.ajout) + U) : td('P' + o.x.place) + (o.refus ? td(o.refus, 'al') : o.ecart == null ? td(null) : td(o.ecart < 0.5 ? 'réf.' : '+' + fr(o.ecart) + ' s', o.ecart < 0.5 ? 'bst' : 'ro'))}</tr>`), 'd6')
      + `<p class="nt">Total : ${Math.round(D.cout.voie_s)} s de voie des stands comprises${D.cout.arrets_mesures ? `, d'après ${D.cout.arrets_mesures} arrêts mesurés` : D.cout.regle?.voie_s ? ', donnée par toi' : D.cout.voie_connue ? ', chronométrée sur ce circuit' : ', supposée : donne-la si tu la connais'}. Quatre pneus : ${Math.round(D.cout.pneus_s)} s${D.cout.regle?.pneus_s ? ', donné par toi' : D.cout.arrets_mesures ? '' : ', supposé'}.${options.every((o) => o.final == null) && !D.age_pneus?.source ? ' Au final : données manquantes, l\'usure des pneus n\'est pas encore mesurée.' : ''} ${options[0].final == null ? '' : `Au final : jusqu'à l'arrivée, mettre des pneus neufs ici ${gain > 0 ? 'coûte' : 'rapporte'} ${fr(Math.abs(gain))} s${D.plan.limites ? ', en comptant que ce train manquera plus tard' : ''}.`}</p><div class="lig2"><span class="lg">Remplir jusqu'à</span>${compteur('niveau', 5, Math.round(niveauVise(D)) + U, 'Niveau visé')}<span class="lg">Pneus</span>${segments('pluie', [['0', 'Secs'], ['1', 'Pluie']], choixArret(D).pluie)}<span class="lg">Changer de pilote prend au moins</span>${compteur('change', 5, changeS(D) + ' s', 'Durée du changement')}${D.cout.regle?.change_s ? '' : '<span class="lg al">supposé</span>'}</div>`
      + (!D.course ? '' : `<div class="pie"><span>Au plus tôt<b>${D.fenetre?.au_plus_tot ? 'tour ' + D.fenetre.au_plus_tot : ND}</b></span><span class="ac">Conseillé<b>tour ${a0.tour}</b></span><span>Au plus tard<b>${D.fenetre?.au_plus_tard ? 'tour ' + D.fenetre.au_plus_tard : ND}</b></span></div>`), sel && D.course ? verifier('la durée d\'un changement de pilote') : '', true)}
    ${pn(5, 'eclair', C.energie ? 'Énergie' : 'Essence', su(C.conso, (x) => 'ce qu\'il te reste, pointillé : prévu à ' + fr(x, 2) + U + ' par tour'), (C.reste != null && C.conso ? gf('l-energie', 130, 'Énergie restante et projection') : manque('Il faut un tour complet.')) + (cible ? `<div class="lig2"><span class="lg">Tenir</span>${compteur('cible', 1, `${cible} tour${cible > 1 ? 's' : ''}`, 'Tours à tenir')}</div><p class="nt" style="min-height:2.7em">${conseil}</p>` : '') + `<div class="kvs"><div>Autonomie<b>${su(C.autonomie, (x) => fr(x) + ' tours')}</b></div>${D.course ? `<div>Arrêts restants<b>${D.plan.arrets && !D.plan.infaisable ? D.plan.arrets.length : ND}</b></div><div>Dernier plein<b>${su(dernierPlein(D))}</b></div>` : `<div>Un plein tient<b>${C.plein && C.conso ? Math.floor(C.plein / C.conso) + ' tours' : ND}</b></div><div>Dernier tour<b>${su(C.conso_derniers?.at?.(-1), (x) => fr(x, 2) + U)}</b></div>`}</div>`)}
    ${pn(6, 'pneu', 'Pneus', su(pn_.age, (x) => `${x} tour${x > 1 ? 's' : ''}`) + (pn_.compose ? `, ${esc(pn_.compose)}` : ''), pn_.roues[0].u == null ? manque('Usure pas encore lue.') : `<div class="pnx">${['Avant gauche', 'Avant droit', 'Arrière gauche', 'Arrière droit'].map((x, i) => pneu(x, pn_.roues[i])).join('')}</div>${D.usure.length > 1 ? gf('l-usure', 90, 'Usure de chaque pneu et projection') : ''}`)}
    ${pneusDispo(D.stock, 6, D.course && D.plan.arrets && D.meteo.monte !== 'pluie' ? D.plan.arrets.filter((a) => a.pneus).length : null, D.plan.limites ? '<p class="nt">Pas assez de trains pour chaque arrêt : ils vont là où ils rapportent le plus.</p>' : '')}
    ${pn(5, 'pluie', 'Météo', '', D.meteo.dementie != null ? dementi(D.meteo) : D.meteo.previsions.length && D.duree_h ? gf('meteo', 150, 'Risque de pluie prévu') + '<p class="nt">Cinq moments : c\'est tout ce que le jeu donne.</p>' : manque('Pas de prévision reçue du jeu.'), D.course ? verifier('la prévision comparée à la pluie réelle') : '')}
    ${agePneus(D)}${pn(16, 'courbe', 'Tour par tour', 'huit derniers tours', chrono(D.tours.slice(-8).reverse(), D), legendeChrono, true)}
    ${D.age_pneus ? topsDe(D, 14, 'de cette session') : ''}${pn(D.age_pneus ? 10 : 8, 'jour', 'Journal', '', dt(['<Heure', '<Événement'], D.journal.slice(0, 9).map(([h, x]) => `<tr><td class="l" style="width:76px;color:var(--doux)">${D.h0 == null ? duree(h) : hh(D.h0, h)}</td><td class="l lib">${esc(x)}</td></tr>`)), '', true)}${D.age_pneus ? '' : topsDe(D, 24, 'de cette session')}</div>`;
}
// Mes derniers tours lancés face à ceux d'une voiture de ma classe, morceau de piste par morceau de piste (telemetrie/face_a_face.py).
function leRival(D) {
  const F = D.face, suit = E.face === 'devant' || E.face === 'derriere', id = !F ? null : !suit ? E.face : F[E.face] ?? F[E.face === 'devant' ? 'derriere' : 'devant'], v = id != null && D.classement.find((x) => String(x.id) === String(id));
  return v ? { ...F.v[v.id], v, z: F.z, cote: F.devant === v.id ? 'devant' : F.derriere === v.id ? 'derrière' : '' } : null;
}
function choixRival(D) { // le même choix pour tous les tableaux qui parlent d'une voiture
  const R = leRival(D), autres = D.classement.filter((v) => !v.moi);
  return !autres.length ? '' : '<span class="lg">Voiture</span>' + choixVoiture('face', autres.map((v) => ({ cle: String(v.id), p: v.p, num: v.num, nom: v.nom })), E.face, [['devant', 'La voiture devant'], ['derriere', 'La voiture derrière'], ...(R || !D.face || E.face === 'devant' || E.face === 'derriere' ? [] : [[E.face, 'Voiture partie']])]);
}
function faceRival(D) {
  const R = leRival(D), autres = D.classement.filter((v) => !v.moi);
  const corps = !autres.length ? vide('Personne d\'autre dans ta classe.') : !D.trace || !D.face ? manque('Le tracé s\'enregistre pendant ton premier tour complet.') : !R ? vide('Cette voiture n\'est plus dans la session.') : !R.g ? manque('Il faut trois tours lancés de chacun, sans arrêt et sur la même piste, sèche ou mouillée.')
    : `<p class="fdit">${esc(R.dit)}</p>${gf('l-face', 300, 'Temps gagné et perdu face au rival à chaque endroit du circuit')}<p class="nt">Tes ${R.n[0]} derniers tours lancés face à ses ${R.n[1]}, en secondes par tour. En gris : pas d'écart net.</p>`;
  return pn(11, 'compare', 'Face à ton rival', R ? `n° ${esc(R.v.num || '–')} ${esc(R.v.nom)}${R.cote ? ', ' + R.cote : ''}` : '', `<div class="lig2">${choixRival(D)}${lg(FACE[0], 'tu gagnes')}${lg(FACE[1], 'tu perds')}</div>${corps}`);
}
// Le circuit coupé en morceaux (virages, lignes droites). quoi(i) : [couleur du trait, valeur à écrire, couleur de la valeur], ou null si rien à dire.
function carteMorceaux(P, Z, w, h, quoi) {
  const N = P.length, f = planCircuit(P, w, h, 46), T = P.map((_, i) => f(i)), pris = [], Q = Z.map((_, i) => quoi(i));
  const trait = (a, b) => 'M' + Array.from({ length: b - a + 1 }, (_, q) => f(a + q).map((v) => v.toFixed(1)).join(' ')).join('L');
  const loin = (x, y) => Math.min(...T.map((p) => Math.hypot((p[0] - x) * 0.6, p[1] - y))); // l'étiquette est plus large que haute
  const piste = Z.map(([a, b], i) => `<path d="${trait(Math.round(a * N), Math.round(b * N))}" fill="none" stroke="${Q[i] ? Q[i][0] : FACE[2]}" stroke-width="${Q[i] ? 8 : 5}" stroke-linejoin="round"/>`);
  const bouts = Z.map(([a]) => { const i = a * N, p = f(i), q = f(i + 2), l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1, u = -(q[1] - p[1]) / l * 6, v = (q[0] - p[0]) / l * 6; return `<path d="M${(p[0] - u).toFixed(1)} ${(p[1] - v).toFixed(1)}L${(p[0] + u).toFixed(1)} ${(p[1] + v).toFixed(1)}" stroke="#0b1c1a" stroke-width="3"/>`; });
  const textes = Z.map(([a, b, num], i) => [i, a, b, num]).filter(([i, , , num]) => Q[i] || num).sort((x, y) => !!Q[y[0]] - !!Q[x[0]]).map(([i, a, b, num]) => {
    const p = f((a + b) / 2 * N), net = !!Q[i]; let top = null; // autour du milieu du morceau : l'endroit le plus dégagé, le plus près possible
    for (let d = 24; d <= 60; d += 9) for (let t = 0; t < 16; t++) {
      const x = p[0] + Math.cos(t * Math.PI / 8) * d * 1.25, y = p[1] + Math.sin(t * Math.PI / 8) * d; if (x < 26 || x > w - 26 || y < 16 || y > h - 16) continue;
      const note = Math.min(loin(x, y), 20) - d * 0.25 - (pris.some((q) => Math.abs(q[0] - x) < 54 && Math.abs(q[1] - y) < 31) ? 50 : 0); if (!top || note > top[0]) top = [note, x, y];
    }
    if (!top) return ''; const [, x, y] = top; pris.push([x, y]);
    return (num ? `<text class="vir" x="${x.toFixed(1)}" y="${(y + (net ? -3 : 4)).toFixed(1)}" text-anchor="middle"${net ? '' : ' style="font-weight:500;fill:#a9cfc0"'}>${esc(num)}</text>` : '') + (net ? `<text class="vir" x="${x.toFixed(1)}" y="${(y + (num ? 13 : 5)).toFixed(1)}" text-anchor="middle" style="fill:${Q[i][2]};font-size:14px">${Q[i][1]}</text>` : '');
  });
  return { f, svg: piste.join('') + bouts.join('') + '<!--points-->' + textes.join('') };
}
const FACE = ['#35e08a', '#ffb45e', '#4a7469'];
// Garder ou changer au prochain arrêt : ce que l'âge des pneus coûterait jusqu'à l'arrivée, face au temps du changement.
function verdictPneus(D) {
  const a = D.course && D.plan.arrets?.[0], e = a?.pneus_ecart_s, U = D.age_pneus; if (!a || e == null || !U?.source || !D.cout || D.meteo.mouille || D.meteo.avis) return null;
  const changer = Math.round(D.cout.pneus_s + U.changer), garder = Math.max(0, Math.round(D.cout.pneus_s + U.changer - e)), net = Math.abs(e) < 3;
  return { tour: a.tour, garder, changer, dit: a.pneus_uses ? 'Change : ils seront trop usés' : net ? 'Égalité, à toi de voir' : e < 0 ? `Change : ${garder - changer} s gagnées` : D.plan.limites ? 'Garde : ce train servira mieux plus tard' : `Garde : ${changer - garder} s gagnées`, bon: !net || a.pneus_uses };
}
function agePneus(D) {
  const U = D.age_pneus; if (!U) return ''; if (!U.source) return pn(8, 'pneu', 'Âge des pneus', 'temps perdu en vieillissant', manque('Il faut six tours propres pour mesurer l\'usure.<br>Roule, ou donne-la à l\'assistant de droite.')); const v = verdictPneus(D);
  const d = U.source === 'course' ? `temps perdu en vieillissant, calé sur ${U.tours} tours roulés` : U.source === 'essais' ? 'temps perdu en vieillissant, d\'après tes essais, se cale en roulant' : 'temps perdu en vieillissant, donné par toi, se cale dès six tours propres';
  return pn(8, 'pneu', 'Âge des pneus', d, gf('d-age', 190, 'Temps perdu selon l\'âge des pneus') + (U.g?.flat().length ? essenceEgale(nuage(U, U.pente).essence) : '') + `<div class="kvs"><div>Chaque tour d'âge<b>${sg(U.pente, 3)} s</b></div>${v ? `<div>Les garder au tour ${v.tour}<b>${v.garder} s perdues</b></div><div>Les changer<b>${v.changer} s perdues</b></div><div>Verdict<b class="${v.bon ? 'mo' : ''}">${v.dit}</b></div>` : D.course ? '<div>Prochain arrêt<b>pas de choix à faire</b></div>' : ''}</div>`);
}
// Les tours posés autour de la droite : chaque séance part de son propre rythme, à essence égale (la quantité moyenne de ces tours).
function nuage(U, g) {
  const T = (U?.g || []).flat(), es = moy(T.map((p) => p[2]).filter((x) => x != null)) || 0, pts = [], bases = [];
  (U?.g || []).forEach((L) => { if (!L.length) return; const C = L.map(([a, t, c]) => [a, t - U.k * ((c ?? es) - es), t]), b = moy(C.map((p) => p[1] - g * p[0])); C.forEach(([a, x, t]) => { pts.push([a, x - b, t]); bases.push(b); }); });
  return { pts, t0: bases.length ? moy(bases) : null, essence: es };
}
const essenceEgale = (essence) => `<p class="nt">À gauche, les secondes perdues. À droite, le temps au tour${essence ? ` avec ${Math.round(essence)} L à bord` : ''}. Passe sur un point pour son vrai chrono.</p>`;
function droite(w, h, n, { g, X, pts, aut, t0 }) { // la perte selon l'âge : pleine là où il a roulé, pointillée au-delà
  const vus = pts.filter((p) => p[0] <= X), haut = Math.max(0.6, g * X * 1.1, ...vus.map((p) => p[1])), bas = Math.min(0, ...vus.map((p) => p[1])), vu = Math.min(X, Math.max(0, ...vus.map((p) => p[0]))), yt = pas(bas, haut, 4);
  const c = cadre(w, h, { x: [0, X], y: [bas * 1.1, haut * 1.05], mr: t0 ? 54 : 10, yt: yt.map((v) => [v, sg(v)]), xt: pas(0, X, 6).map((v) => [v, v + ' t']) });
  GS[n] = { c, tip: (x) => { const a = Math.round(x), R = pts.filter((p) => p[0] === a && p[2]).slice(0, 4); return `<b>Pneus de ${a} tours</b><br>${sg(g * x, 2)} s par tour${t0 ? `, soit ${tps(t0 + g * x)}` : ''}${R.length ? `<br>Roulé : ${R.map((p) => tps(p[2], 3)).join(', ')}` : ''}${x > vu ? '<br>prévu, jamais roulé' : ''}`; } };
  return c.s + (t0 ? yt.map((v) => T_(w - 2, c.Y(v) + 4, tps(t0 + v), 'end')).join('') : '') + [1, 2, 3].filter((k) => aut && k * aut < X - 0.5).map((k) => vertical(c, k * aut, '#7a9c91', '3 3') + T_(c.X(k * aut) - 4, c.mt + 11, 'plein ' + k, 'end')).join('') + vus.map((p) => `<circle cx="${c.X(p[0]).toFixed(1)}" cy="${c.Y(p[1]).toFixed(1)}" r="2.4" fill="#a9cfc0" fill-opacity=".7"/>`).join('') + ligne(c, [[0, 0], [vu, g * vu]], KE[0], { e: 3 }) + ligne(c, [[vu, g * vu], [X, g * X]], KE[0], { t: '5 4' });
}
function resumeDirect() { // ce que la page montre en plus de l'analyse : le planning de l'équipe et le tableau des arrêts
  const D = E.direct; if (!D) return ''; const O = optionsArret(D), a = D.plan.arrets?.[0], h = (t) => (D.h0 == null ? 'à ' + duree(t) + ' de course' : 'à ' + hh(D.h0, t));
  return [`Au volant : ${D.pilote}. Relais ${D.equipe ? '(pilotes du planning de l\'équipe)' : '(aucun planning d\'équipe : le pilote suivant n\'est pas connu)'} : ` + D.blocs.map((b) => `${D.pil[b.d]}, tours ${b.z ? deA(b.de, b.z) : b.de + ' à la fin'}, ${b.etat}, début ${h(b.a)}`).join(' ; ') + '.',
    O && !a ? 'Essais, si on rentre à la fin de ce tour : ' + O.map((o) => `pneus ${o.pneus.toLowerCase()}${o.p ? ' et autre pilote' : ''} ${Math.round(o.x.perte)} s perdues`).join(' ; ') + '. En essais, les écarts affichés comparent les meilleurs tours.' : O ? `Arrêt conseillé tour ${a.tour}, remplir jusqu'à ${Math.round(niveauVise(D))}${D.carburant.energie ? ' %' : ' L'}. Options affichées : ` + O.map((o) => `${o.p ? 'autre pilote' : 'même pilote'}, pneus ${o.pneus.toLowerCase()} : ${Math.round(o.x.perte)} s au stand, sortie P${o.x.place}, ${o.refus || (o.ecart == null ? 'coût final n.c.' : o.ecart < 0.5 ? 'meilleure au final' : `+${fr(o.ecart)} s au final`)}${o.choisi ? ' (choix affiché)' : ''}`).join(' ; ') + `. Durée d'un changement de pilote : ${changeS(D)} s, ${D.cout.regle?.change_s ? 'donnée à la main' : 'supposée'}.` + (!D.age_pneus?.source ? ' Usure des pneus : DONNÉE MANQUANTE.' : ` Usure des pneus : ${fr(D.age_pneus.pente, 3)} s perdues par tour d'âge (${D.age_pneus.source === 'course' ? 'mesurée en course' : D.age_pneus.source === 'essais' ? 'des essais' : 'donnée à la main'}).`) + (verdictPneus(D) ? ` Au tour ${a.tour}, garder les pneus ferait perdre ${verdictPneus(D).garder} s d'ici l'arrivée, les changer ${verdictPneus(D).changer} s. ${verdictPneus(D).dit}.` : '') : 'Pas de calcul d\'arrêt affiché.',
    ...(leRival(D)?.g ? [((R) => `Virage par virage face à la n° ${R.v.num} (${R.v.nom}${R.cote ? ', ' + R.cote : ''}) : ${R.dit} Écarts nets en secondes par tour, positif = le pilote gagne : ` + (R.z.map((z, i) => R.g[i] != null && `${z[3]} ${sg(R.g[i], 2)}`).filter(Boolean).join(', ') || 'aucun') + '.')(leRival(D))] : []), ...resumeCachees(D)].join('\n');
}
const voisins = (D) => (D.course ? D.classement.filter((v) => v.l?.length > 2)
  : D.tours.length ? D.classement.filter((v) => v.m && Math.abs(v.p - D.position) === 1).map((v) => ({ ...v, l: [[D.tours[0].n, v.m], [D.tours.at(-1).n, v.m]] })) : []); // essais : leurs tours n'ont pas les mêmes numéros, on trace leur meilleur
const dernierPlein = (D) => { const a = D.plan.arrets?.at(-1); return a ? `${a.plein ? 'plein' : D.carburant.energie ? su(a.niveau_energie_pct, (x) => 'jusqu\'à ' + x + ' %') : su(a.niveau_essence_l, (x) => 'jusqu\'à ' + x + ' L')}, tour ${a.tour}` : null; };

// ================================================================ tour par tour
// Mes meilleurs tours, un par ligne, jusqu'à dix ; le sec et la pluie ne se mélangent jamais. G : [au sec, sous la pluie]
function tops(G_, w, quoi, dates) {
  const deux = new Set(G_.flat().map((l) => l.qui)).size > 1, en = G_.flat().some((l) => l.e != null), n = 9 + dates + deux;
  const lignes = G_.flatMap((L, i) => (L.length ? [`<tr class="grp"><td colspan="${n}"><span class="tg ${i ? 'eau' : ''}">${i ? 'Sous la pluie' : 'Au sec'}</span><small>${L.length > 1 ? `${L.length} meilleurs tours` : 'un seul tour'}</small></td></tr>`, ...L.map((l, k) => `<tr>${td(k + 1)}${dates ? td(jour(l.date), 'l') : ''}${deux ? `<td class="l nom">${esc(l.qui)}</td>` : ''}${td(l.n)}<td class="${k ? '' : 'pb'}"><b>${tps(l.s, 3)}</b></td>${td(k ? sg(l.s - L[0].s, 3) : 'réf.')}${[0, 1, 2].map((j) => (l.sec ? `<td class="${l.sec[j] <= Math.min(...L.filter((x) => x.sec).map((x) => x.sec[j])) ? 'pb' : ''}">${fr(l.sec[j], 3)}</td>` : td(null))).join('')}${td(l.age == null ? null : l.age + ' t')}${td(en ? su(l.e, (x) => Math.round(x) + ' %') : su(l.l, (x) => Math.round(x) + ' L'))}</tr>`)] : []));
  return pn(w, 'courbe', 'Mes meilleurs tours', quoi, lignes.length ? `<div class="tl dix">${dt(['', ...(dates ? ['<Date'] : []), ...(deux ? ['<Pilote'] : []), 'Tour', 'Temps', 'Écart', 'S1', 'S2', 'S3', 'Pneus', en ? 'Énergie' : 'Essence'], lignes)}</div>` : manque('Aucun tour complet pour l\'instant.'), lignes.length ? '<span class="lg" style="--k:#1b8a4e"><i class="h"></i>le meilleur des dix</span>' : '', true);
}
const topsDe = (S, w, quoi) => (S.tops ? tops(S.tops, w, quoi, false) : ''); // un équipier en 0.13.3 ne les envoie pas
const legendeChrono = '<span class="lg" style="--k:#6a2bd1"><i class="h"></i>meilleur de tous</span><span class="lg" style="--k:#1b8a4e"><i class="h"></i>meilleur du pilote</span>';
const CLASSES = { Pluie: 'eau', Trafic: 'tr', Jaune: 'tr', Stand: 'st', Sortie: 'st', Invalidé: 'fa', '': '' };
function chrono(L, S, grouper) { // S : {pil, h0, meilleurs, relais}
  const M = S.meilleurs, R = []; let g = null;
  if (!L.length) return manque('Aucun tour complet pour l\'instant.');
  L.forEach((l) => {
    if (grouper && l.rel !== g) { g = l.rel; const r = S.relais.find((x) => x.num === g); R.push(`<tr class="grp"><td colspan="11"><i class="pt" style="--k:${coul(l.d)}"></i>Relais ${g}, ${esc(S.pil[l.d])}<small>tours ${deA(r.de, r.a)}${r.moyen ? `, moyenne ${tps(r.moyen, 2)}, meilleur ${tps(r.meilleur, 2)}` : ''}</small></td></tr>`); }
    const p = M.pil[l.d], top = !!M.tous && l.ok && l.s <= M.tous.t + 0.0005, cl = (v, i) => (!l.ok || !M.tous ? '' : v <= M.tous.s[i] ? 'vb' : p && v <= p.s[i] ? 'pb' : '');
    R.push(`<tr class="${top ? 'bes' : ''}">${td(l.n)}${quiT(l.d, S.pil[l.d])}${td(S.h0 == null ? duree(l.h) : hh(S.h0, l.h))}${l.sec ? l.sec.map((v, i) => `<td class="${cl(v, i)}">${fr(v, 3)}</td>`).join('') : td(null).repeat(3)}<td class="${top ? 'vb' : l.ok && p && l.s <= p.t + 0.0005 ? 'pb' : ''}"><b>${tps(l.s, 3)}</b></td>${top ? td('meilleur', 'mo') : td(M.tous && sg(l.s - M.tous.t, 3), 'ro')}<td><span class="tg ${CLASSES[l.note] ?? ''}">${l.note || 'Propre'}</span></td>${td(l.e != null ? Math.round(l.e) + ' %' : l.l != null ? Math.round(l.l) + ' L' : null)}${td(l.age == null ? null : l.age + ' t')}</tr>`);
  });
  const id = M.tous && moy(M.tous.s) * 3;
  if (M.tous) R.push(`<tr class="idl"><td></td><td class="l">Tour idéal</td><td></td>${M.tous.s.map((v) => td(fr(v, 3))).join('')}${td(tps(id, 3))}${td(sg(id - M.tous.t, 3))}<td></td><td></td><td></td></tr>`);
  return dt(['Tour', '<Pilote', 'Heure', 'S1', 'S2', 'S3', 'Temps', 'Écart', 'Type', S.energie ?? S.carburant.energie ? 'Énergie' : 'Essence', 'Pneus'], R);
}

// ================================================================ Revoir
function pageRevoir() {
  const R = E.rev;
  if (!E.sessions.length) return `<div class="gr">${pn(24, 'revoir', 'Revoir', '', vide('Aucune session enregistrée.<br>Chaque session roulée avec l\'appli allumée apparaîtra ici, tour par tour.'), '', true)}</div>`;
  if (!R) return vide('Je charge la session...');
  const U = R.energie ? ' %' : ' L', F = R.pertes[E.foc] || R.pertes[0], prem = R.pertes.slice(0, 6), autres = R.pertes.slice(6).reduce((s, p) => s + p.s, 0), pmax = Math.max(1, ...R.pertes.map((p) => p.s)), h = (n) => { const l = R.tours.find((x) => x.n >= n); return l ? (R.h0 == null ? duree(l.h) : hh(R.h0, l.h)) : ''; };
  const best = R.meilleurs.tous && R.tours.find((l) => l.ok && l.s <= R.meilleurs.tous.t + 0.0005), T = R.tours, V = R.cible, face = V && `la n° ${esc(V.num)} (P${V.rang})`, mi = (f) => Math.min(...R.pilotes.map(f).filter((x) => x != null)), c = (v, m, f, x) => (v == null ? td(null) : `<td ${v - m < 0.004 && R.pil.length > 1 ? 'class="bst"' : chaud(v - m, x)}>${f(v)}</td>`);
  const rapide = (R.meilleurs.tous?.t || 100) * 0.006, vus = T.filter((l) => E.filtre == null || l.d === E.filtre), perdu = R.pertes.reduce((s, p) => s + p.s, 0);
  const comptes = R.final == null ? '' : `<tr><td></td><td class="l" colspan="2">Le reste : rythme et stratégie</td><td class="l"><i class="bar ${R.final - perdu < 0 ? 'n' : ''}" style="width:${Math.min(100, Math.abs(R.final - perdu) / pmax * 100)}%"></i></td><td class="${R.final - perdu < 0 ? 'mo' : 'al'}">${sg(R.final - perdu)} s</td></tr><tr class="tot"><td></td><td class="l" colspan="3">Écart final avec ${face}</td><td>${sg(R.final)} s</td></tr>`;
  return kp([[`${esc(R.type)}, ${jour(R.date)}`, esc(R.circuit), '', 'ti'], [R.terminee || !R.course ? 'Résultat' : 'Dernière place vue', su(R.position, (p) => 'P' + p), R.course && R.depart ? `parti P${R.depart}` : '', 'ps'], ...(V && R.final != null ? [[`Écart avec la n° ${esc(V.num)}`, mmss(Math.abs(R.final)), V.devant ? 'derrière' : 'devant']] : []), ...(R.sans_erreur ? [['Sans tes erreurs', 'P' + R.sans_erreur, 'possible', 'ac']] : []), ['Tours', T.length], ['Meilleur tour', best ? tps(best.s) : ND, best && R.pil.length > 1 ? esc(R.pil[best.d]) : ''], ['Tour moyen, propre', su(R.moyen, tps)], [`${R.arrets.length} arrêt${R.arrets.length > 1 ? 's' : ''}`, mmss(R.arrets.reduce((s, a) => s + a.voie, 0))]])
    + `${R.entiere ? '' : '<p class="avis">Session incomplète : l\'appli a été lancée en cours de route, les tours d\'avant manquent.</p>'}<div class="gr">
    <section class="pn lar" data-k="Écarts et temps au tour" style="--w:${R.course ? 16 : 24}">${R.ecart.length > 1 ? tete('podium', `Écart avec ${face}`, 'vers le bas : on perd du temps', R.pil.map((n, d) => lg(coul(d), esc(n))).join('')) + gf('r-ecart', 185, 'Écart au fil de la course') : ''}${tete('courbe', 'Temps au tour', 'un point par tour, trait : moyenne de trois tours. Point vide : trafic, stand, drapeau ou pluie. Triangle : hors échelle')}${gf('r-tours', 185, 'Temps de chaque tour par pilote')}</section>
    ${R.course ? pn(8, 'jour', 'Temps perdu', `${mmss(perdu)} en tout`, R.pertes.length ? dt(['<Heure', '<Cause', '<Pilote', '<', 'Perte'], prem.map((p, i) => `<tr tabindex="0" data-a="perte" data-v="${i}" class="${p === F ? 'on' : ''}"><td class="l">${h(p.n)}</td><td class="l lib">${p.titre}</td>${quiT(p.d, R.pil[p.d])}<td class="l" style="width:20%"><i class="bar" style="width:${p.s / pmax * 100}%"></i></td><td class="al">${fr(p.s)} s</td></tr>`).concat(autres ? `<tr><td></td><td class="l" colspan="3">Autres petites pertes</td><td class="al">${fr(autres)} s</td></tr>` : '', comptes), 'd6') + (F ? `<div style="margin-top:12px"><b>${F.titre}</b><p class="nt">Tour ${F.n}${F.fin > F.n ? ' à ' + F.fin : ''}. ${F.detail}</p></div>` : '') : vide('Rien à signaler : aucun tour lent, aucun arrêt trop long.'), '', true) : ''}
    ${pn(15, 'plan', 'Relais', V ? `écart avec ${face}, arrêt compris` : '', dt(['N°', '<Pilote', 'Tours', '<Pneus', 'Moyen', 'Meilleur', 'Régularité', R.energie ? 'Énergie' : 'Essence', ...(V ? ['Au début', 'À la fin', 'Bilan'] : [])], R.relais.map((r) => { const b = r.g0 == null || r.g1 == null ? null : r.g1 - r.g0; return `<tr>${td(r.num)}${quiT(r.d, R.pil[r.d])}${td(deA(r.de, r.a))}${td(r.neufs == null ? null : r.neufs ? 'Neufs' : 'Gardés', 'l')}${td(r.moyen && tps(r.moyen, 2))}${td(r.meilleur && tps(r.meilleur, 2))}${td(r.regularite == null ? null : '± ' + fr(r.regularite, 2))}${td(r.conso && fr(r.conso, 2) + U)}${V ? td(r.g0 == null ? null : sg(r.g0) + ' s') + td(r.g1 == null ? null : sg(r.g1) + ' s') + `<td class="${b > 5 ? 'al' : b < 0 ? 'mo' : ''}"><b>${b == null ? ND : sg(b) + ' s'}</b></td>` : ''}</tr>`; }), 'd6') + (V ? '<p class="nt">Écart positif : on est derrière. Il saute quand l\'une des deux voitures s\'arrête.</p>' : ''), verifier('qui conduisait, quand un coéquipier roule'), true)}
    ${pn(9, 'stand', 'Arrêts', 'prévu et réel', R.arrets.length ? dt(['Tour', '<Repart avec', '<Pneus', 'Remis', 'Immobile', 'Prévu', 'Écart', 'Voie'], R.arrets.map((a) => { const e = a.prevu == null ? null : a.immobile - a.prevu; return `<tr>${td(a.tour)}${a.d == null ? td(null, 'l') : quiT(a.d, R.pil[a.d])}${td(a.neufs == null ? null : a.neufs ? 'Neufs' : 'Gardés', 'l')}${td(a.plein == null ? null : Math.round(a.plein) + ' %')}<td><b>${Math.round(a.immobile)} s</b></td>${td(a.prevu == null ? null : Math.round(a.prevu) + ' s')}${td(e == null ? null : sg(e, 0), e > 3 ? 'ro' : '')}${td(Math.round(a.voie) + ' s')}</tr>`; }), 'd6') + '<p class="nt">Prévu : d\'après tous les arrêts de la classe, pour le même plein. Voie : de l\'entrée à la sortie des stands.</p>' : vide('Aucun arrêt pendant cette session.'), '', true)}
    ${pn(13, 'pilote', 'Pilotes', 'tours propres', dt(['<Pilote', 'Tours', 'Moyen', 'Meilleur', 'S1', 'S2', 'S3', 'Régularité', R.energie ? 'Énergie' : 'Essence'], R.pilotes.map((p, d) => `<tr>${quiT(d, R.pil[d])}${td(p.n)}${c(p.m, mi((x) => x.m), (x) => tps(x, 2), rapide)}${c(p.b, mi((x) => x.b), (x) => tps(x, 2), rapide)}${[0, 1, 2].map((i) => c(p.s?.[i], mi((x) => x.s?.[i]), (x) => fr(x, 2), rapide / 2)).join('')}${c(p.r, mi((x) => x.r), (x) => '± ' + fr(x, 2), 0.5)}${c(p.c, mi((x) => x.c), (x) => fr(x, 2) + U, 0.3)}</tr>`), 'd6')
      + (R.noms_virages.length ? tete('piste', 'Perte par virage', 'secondes par tour, contre les meilleurs passages') + dt(['<Pilote', ...R.noms_virages.map((v) => esc(v.replace(/^virage (\d+), /, '').replace(/^virage /, 'V').replace(/^(petit) .*/, '$1'))), 'Total'], R.virages.map((v, d) => `<tr>${quiT(d, R.pil[d])}${v.map((x) => (x == null ? td(null) : `<td ${chaud(x, 0.4)}>${fr(x, 2)}</td>`)).join('')}<td><b>${v.every((x) => x == null) ? ND : fr(v.reduce((s, x) => s + (x || 0), 0), 2)}</b></td></tr>`), 'd6 vir') : ''), verifier('les tours des coéquipiers'), true)}
    ${pn(6, 'pilote', 'Dispersion', 'temps des tours propres. Boîte : la moitié des tours, trait blanc : le milieu', R.pilotes.some((p) => p.v.length > 4) ? gf('r-box', 190, 'Dispersion des temps par pilote') : vide('Il faut au moins cinq tours propres.'))}
    ${pn(5, 'eclair', R.energie ? 'Énergie' : 'Essence', 'restante, par tour', gf('r-energie', 190, 'Énergie restante au fil de la session'))}
    ${topsDe(R, 24, 'de cette session')}
    ${pn(24, 'courbe', 'Tour par tour', `${vus.length} tours`, `<div class="tl">${chrono(vus, R, true)}</div>`, legendeChrono + (R.pil.length > 1 ? segments('filtre', [['', 'Tous'], ...R.pil.map((n, i) => [String(i), esc(n)])], E.filtre == null ? '' : String(E.filtre)) : ''), true)}</div>`;
}

// ================================================================ graphiques
Object.assign(G, {
  'p-vitesse'(w, h, n) { // en haut les deux vitesses, en bas le temps perdu, chacun à l'échelle de ce qu'il montre ; un secteur peut se voir en grand
    const { C, A, B } = duel(), N = B.v.length, km = C.longueur / 1000, [s1, s2] = C.bornes, S = s1 && s2 ? [0, s1, s2, 1] : null, z = S && E.zoom, [f0, f1] = z ? [S[z - 1], S[z]] : [0, 1], X = [f0 * km, f1 * km];
    const temps = (e) => { const t = e.v.map((v) => 1 / Math.max(v, 5)), s = t.reduce((p, q) => p + q, 0); return t.map((x) => x / s * e.temps); }, tb = temps(B), ta = A && temps(A); let d = 0;
    const total = A ? [0, ...tb.map((x, i) => (d += x - ta[i]))] : [], en = (f) => { const u = f * N, i = Math.min(N - 1, Math.floor(u)); return total[i] + (u - i) * (total[i + 1] - total[i]); }; // temps perdu depuis la ligne jusqu'à cet endroit du tour
    const de = (V) => V.map((v, i) => [i / N * km, v]).filter(([x]) => x >= X[0] - km / N && x <= X[1] + km / N), pB = de(B.v), pA = A ? de(A.v) : [], vit = [...pB, ...pA].map((p) => p[1]), marge = (Math.max(...vit) - Math.min(...vit)) * 0.05 + 2;
    const H = A ? Math.round(h * 0.6) : h, y = [Math.max(0, Math.min(...vit) - marge), Math.max(...vit) + marge], xt = pas(...X, 7).map((v) => [v, fr(v, z ? 1 : v % 1 ? 1 : 0) + ' km']), V = C.numeros.filter(([, f]) => f >= f0 && f <= f1);
    const c = cadre(w, H, { x: X, y, ml: 52, mr: 14, mt: 38, ...(A ? { mb: 6 } : { xt }), yt: pas(...y, 5).map((v) => [v, v]) }), i = (x) => borne(Math.round(x / km * N), 0, N - 1);
    const perdu = A ? pB.map(([x]) => [borne(x, ...X), en(borne(x, ...X) / km) - en(f0)]) : [], val = perdu.map((p) => p[1]), bas = Math.min(0, ...val), haut = Math.max(0, ...val), ec = Math.max(0.1, haut - bas), gr = pas(bas, bas + ec, 4), dec = gr[1] - gr[0] < 0.1 ? 2 : gr[1] - gr[0] < 1 ? 1 : 0;
    const e = A && cadre(w, h, { x: X, y: [bas - ec * 0.06, Math.max(haut, bas + ec) + ec * 0.1], ml: 52, mr: 14, mt: H + 26, yt: gr.map((v) => [v, Math.abs(v) < 1e-6 ? '0' : sg(v, dec) + ' s']), xt });
    GS[n] = { c: { ...c, mb: 0 }, sy: 'v', tip: (x) => `<b>${fr(x, 2)} km</b><br>Dernier tour ${Math.round(B.v[i(x)])} km/h` + (A ? `<br>${refs()[1]} ${Math.round(A.v[i(x)])} km/h<br>${((t) => `${t > 0 ? 'Perdu' : 'Gagné'} ${z ? 'dans ce secteur' : 'depuis la ligne'} : ${fr(Math.abs(t), 2)} s`)(en(x / km) - en(f0))}` : ''),
      suivre: (x) => { const r = document.querySelector('.rep'), P = GS['p-plan']?.plan; if (r && P) { const q = P(x / km * P.N); r.setAttribute('cx', q[0]); r.setAttribute('cy', q[1]); } } };
    // en haut : ce que coûte chaque secteur ; entre les deux graphiques : ce que coûte chaque virage, de la moitié de la ligne droite d'avant à la moitié de celle d'après
    const secteurs = !S ? '' : [0, 1, 2].filter((k) => !z || k === z - 1).map((k) => { const a = c.X(S[k] * km), l = c.X(S[k + 1] * km) - a - 2, t = A ? en(S[k + 1]) - en(S[k]) : 0; return `<rect x="${a}" y="0" width="${l}" height="4" fill="${SECT[k]}"/><text class="vir" x="${a + l / 2}" y="18" text-anchor="middle">Secteur ${k + 1}${A ? `<tspan dx="6" fill="${t > 0 ? '#ffb45e' : KE[0]}">${sg(t, 2)} s</tspan>` : ''}</text>`; }).join('');
    const T = C.numeros, cout = A ? T.map(([, f], k) => { const a = k ? (T[k - 1][1] + f) / 2 : 0, b = k < T.length - 1 ? (f + T[k + 1][1]) / 2 : 1; return [f, en(b) - en(a)]; }).filter(([f]) => f >= f0 && f <= f1) : [], pris = [];
    cout.sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])).forEach((q) => { const x = borne(c.X(q[0] * km), 72, w - 34); if (!pris.some((p) => Math.abs(p[0] - x) < 42)) pris.push([x, q[1]]); }); // trop serrés : les plus coûteux d'abord
    const num = []; let der = -99; V.forEach(([nom, f]) => { const x = c.X(f * km); num.push(`<path d="M${x.toFixed(1)} ${c.mt + 2}V${h - 20}" stroke="#23463f" stroke-dasharray="2 4"/>` + (x - der < 13 ? '' : `<text class="vir" x="${x.toFixed(1)}" y="${c.mt - 4}" text-anchor="middle">${esc(nom)}</text>`)); if (x - der >= 13) der = x; });
    return secteurs + c.s + num.join('') + (A ? ligne(c, pA, KE[1], { e: 2 }) : '') + ligne(c, pB, KE[0], { e: 2 })
      + (!A ? '' : e.s + `<path d="M${perdu.map((q) => e.X(q[0]).toFixed(1) + ' ' + e.Y(q[1]).toFixed(1)).join('L')}L${e.X(perdu.at(-1)[0])} ${e.Y(0)}L${e.X(perdu[0][0])} ${e.Y(0)}Z" fill="#ffb45e" fill-opacity=".22"/><path d="M52 ${e.Y(0).toFixed(1)}H${w - 14}" stroke="#7fa79c"/>` + ligne(e, perdu, '#ffb45e', { e: 2.2 })
        + T_(46, H + 18, 'virage', 'end') + pris.map(([x, t]) => `<text class="vir" x="${x.toFixed(1)}" y="${H + 18}" text-anchor="middle" fill="${t > 0.005 ? '#ffb45e' : KE[0]}" style="fill:${t > 0.005 ? '#ffb45e' : KE[0]}">${sg(t, 2)}</text>`).join(''));
  },
  'p-plan'(w, h, n) {
    const { C, A, B } = duel(), P = C.trace, N = P.length, f = planCircuit(P, w, h, 30), bas = Math.min(...B.v), haut = Math.max(...B.v); f.N = N;
    GS[n] = { c: { x: [0, 1], X: () => -99, ml: 0, mr: 0 }, plan: f };
    const g = A && P.map((_, i) => { let s = 0; for (let k = -4; k <= 4; k++) { const j = (i + k + N) % N; s += 1 / Math.max(5, B.v[j]) - 1 / Math.max(5, A.v[j]); } return s; });
    return `<path d="M${P.map((_, i) => f(i).map((v) => v.toFixed(1)).join(' ')).join('L')}Z" fill="none" stroke="#1d3530" stroke-width="13" stroke-linejoin="round"/>` + P.map((_, i) => { const p = f(i), q = f(i + 1); return `<path d="M${p[0].toFixed(1)} ${p[1].toFixed(1)}L${q[0].toFixed(1)} ${q[1].toFixed(1)}" stroke="${!A ? `rgb(${mix([15, 110, 80], [200, 255, 90], (B.v[i] - bas) / ((haut - bas) || 1))})` : g[i] > 0 ? KE[1] : KE[0]}" stroke-width="6" stroke-linecap="round"/>`; }).join('') + numerosPlan(f, N, C.numeros) + '<circle class="rep" r="7" fill="#fff" stroke="#040807" stroke-width="2" cx="-20" cy="-20"/>';
  },
  'p-essais'(w, h, n) {
    const L = [essai(0), essai(1)].filter(Boolean), noms = nomsEssais(essai(0), essai(1)), v = L.flatMap((e) => e.l.map((x) => x[1])), m = Math.max(0.2, (Math.max(...v) - Math.min(...v)) * 0.12), y = [Math.min(...v) - m, Math.max(...v) + m], x = [0.5, Math.max(...L.map((e) => e.l.length)) + 0.5];
    const c = cadre(w, h, { x, y, ml: 56, yt: pas(...y, 4).map((t) => [t, tps(t)]), xt: pas(1, x[1], 6).filter(Number.isInteger).map((t) => [t, t]) });
    GS[n] = { c, tip: (t) => { const k = Math.round(t); return `<b>${k === 1 ? '1er' : k + 'e'} tour propre du relais</b><br>` + L.map((e, i) => `<span style="color:${KE[i]}">${noms[i]}</span> : ${e.l[k - 1] ? tps(e.l[k - 1][1], 3) : 'fini'}`).join('<br>'); } };
    return c.s + L.map((e, j) => ligne(c, e.l.map((t, i) => [i + 1, t[1]]), KE[j]) + e.l.map((t, i) => `<circle cx="${c.X(i + 1)}" cy="${c.Y(t[1])}" r="3.5" fill="${KE[j]}" stroke="#0b1c1a" stroke-width="1.5"/>`).join('')).join('');
  },
  'p-box'(w, h) { return boites(w, h, plan().pil.map((n, d) => ({ n, k: coul(d), v: essaisDe(plan()).filter((e) => estPilote(plan().pil, n, e.pilote)).flatMap((e) => e.l.map((x) => x[1])) })).filter((g) => g.v.length > 4)); },
  'p-age'(w, h, n) {
    const K = calcul(plan()), g = K.H.usure[0] ?? 0; return droite(w, h, n, { g, X: Math.max(2, K.R[K.strat].maxi), aut: K.aut, ...nuage(usureDe(plan()), g) });
  },
  'd-age'(w, h, n) { // jusqu'à la fin du relais en cours
    const D = E.direct, U = D.age_pneus, age = D.pneus.age || 0, fin = D.blocs.find((b) => b.etat === 'en piste')?.z, X = Math.max(4, age + 1, fin ? age + fin - D.tour + 1 : 0);
    return droite(w, h, n, { g: U.pente, X, ...(U.g ? nuage(U, U.pente) : { pts: U.l || [] }) }); // un équipier en 0.13.3 envoie encore l
  },
  // en essais, la prévision est celle de la session en cours
  'p-meteo'(w, h) { return G.meteo(w, h, null, E.direct.course ? plan() : null); },
  meteo(w, h, n, P) {
    const D = E.direct, V = D.meteo.previsions, T = P ? P.T : D.duree_h, h0 = P ? P.h0 : D.h0, c = cadre(w, h, { x: [0, 1], y: [0, 100], ml: 42, mr: 14, yt: [0, 50, 100].map((v) => [v, v + ' %']), xt: V.map((v) => [v[0] + 0.1, h0 == null ? duree(v[0] * T) : w < 330 ? hh(h0, v[0] * T).replace(' h ', ':') : hh(h0, v[0] * T)]) });
    return c.s + V.map((v) => { const x = c.X(v[0]) + 2, l = c.X(v[0] + 0.2) - c.X(v[0]) - 4, y = c.Y(Math.max(v[1] || 0, 1)); return `<rect x="${x}" y="${y}" width="${l}" height="${c.bas - y}" fill="#3d86b8"/>${T_(x + l / 2, Math.max(y - 5, c.mt + 26), v[1] ? v[1] + ' %' : 'Sec', 'middle', 'f')}${T_(x + l / 2, c.mt + 10, v[2] == null ? '' : v[2] + ' °C')}`; }).join('') + (!P ? vertical({ ...c, mt: c.mt + 16 }, Math.min(1, D.ecoule_h / T), '#fff') : '');
  },
  'l-tours'(w, h, n) {
    const D = E.direct, L = D.tours, V = voisins(D), tous = [...L.filter((l) => l.ok).map((l) => l.s), ...V.flatMap((v) => v.l.map((x) => x[1]))], y = echelleTemps(tous.length ? tous : L.map((l) => l.s)), x = [L[0].n - 0.5, L.at(-1).n + 0.5];
    const c = cadre(w, h, { x, y, ml: 52, yt: pas(...y, 4).map((v) => [v, tps(v)]), xt: pas(...x, 6).filter(Number.isInteger).map((v) => [v, v]) }), garde = (p) => p.filter((q) => q[0] >= x[0] && q[0] <= x[1] && q[1] < y[1]);
    GS[n] = { c, tip: (t) => { const l = L.find((q) => q.n === Math.round(t)); return l && `<b>Tour ${l.n}</b> ${esc(D.pil[l.d])}<br>${tps(l.s, 3)}${l.sec ? `<br>S1 ${fr(l.sec[0])}, S2 ${fr(l.sec[1])}, S3 ${fr(l.sec[2])}` : ''}${l.note ? '<br>' + l.note : ''}`; } };
    return c.s + L.filter((l) => l.note === 'Stand').map((l) => vertical(c, l.n, '#7a9c91', '3 3') + T_(c.X(l.n) - 5, c.mt + 12, 'Arrêt', 'end')).join('') + V.map((v) => ligne(c, garde(v.l), '#8aa39b', { e: 1.5, t: v.p > D.position ? '5 4' : '' })).join('') + pointsTours(c, L, y[1]) + glissante(L).map((s) => ligne(c, s.p, coul(s.d), { e: 2.5 })).join('');
  },
  'l-energie'(w, h, n) {
    const D = E.direct, C = D.carburant, U = C.energie ? ' %' : ' L', L = D.tours.slice(-12).map((l) => [l.n, C.energie ? l.e : l.l]).filter((p) => p[1] != null), ici = D.tour - 1 + D.f, vide_ = ici + C.reste / C.conso, a = D.plan.arrets?.[0], x = [L[0]?.[0] ?? ici - 1, Math.max(vide_, ici + (E.tb.cible || 0)) + 1.5];
    const c = cadre(w, h, { x, y: [0, C.plein || Math.max(...L.map((p) => p[1]), C.reste)], ml: 42, yt: [0, 0.5, 1].map((v) => [v * (C.plein || 100), Math.round(v * (C.plein || 100)) + U]), xt: pas(...x, 5).filter(Number.isInteger).map((v) => [v, v]) });
    GS[n] = { c, tip: (t) => { const k = Math.round(t), l = L.find((p) => p[0] === k); return l ? `<b>Fin du tour ${k}</b><br>${Math.round(l[1])}${U} restants` : t > ici ? `<b>Tour ${k}</b><br>${Math.max(0, Math.round(C.reste - (t - ici) * C.conso))}${U} prévus` : ''; } };
    const segs = []; L.forEach((p) => { if (!segs.length || p[1] > segs.at(-1).at(-1)[1] + 0.5) segs.push([]); segs.at(-1).push(p); }); if (segs.length) segs.at(-1).push([ici, C.reste]);
    return c.s + (a ? vertical(c, a.tour, KE[0]) + T_(c.X(a.tour) - 5, c.mt + 12, 'Arrêt', 'end') : '') + segs.map((s) => ligne(c, s, COUL[2], { e: 2.5 })).join('') + ligne(c, [[ici, C.reste], [vide_, 0]], COUL[2], { t: '5 4' }) + (E.tb.cible ? ligne(c, [[ici, C.reste], [D.tour - 1 + E.tb.cible, 0]], '#ffb45e', { t: '2 3' }) : '') + `<circle cx="${c.X(ici)}" cy="${c.Y(C.reste)}" r="4" fill="#fff"/>`;
  },
  'l-usure'(w, h, n) {
    const D = E.direct, U = D.usure, p = D.pneus.roues, fin = U.at(-1)[0], aut = Math.ceil((D.carburant.plein || 100) / (D.carburant.conso || 100)), X = Math.max(fin + 1, D.blocs.find((b) => b.etat === 'en piste')?.z ?? D.tour_arrivee ?? fin + Math.min(aut, 40)), bas = Math.max(0, Math.min(...p.map((r) => r.u - (r.par_tour || 0) * (X - fin))) - 5), noms = ['AvG', 'AvD', 'ArG', 'ArD'], pire = p.reduce((m, r, i) => (r.u < p[m].u ? i : m), 0);
    const c = cadre(w, h, { x: [U[0][0], X], y: [bas, 100], ml: 42, mr: 30, yt: pas(bas, 100, 3).map((v) => [v, v + ' %']), xt: pas(U[0][0], X, 5).filter(Number.isInteger).map((v) => [v, v]) });
    GS[n] = { c, tip: (t) => { const k = Math.round(t), u = U.find((x) => x[0] === k); return `<b>Tour ${k}</b>${k > fin ? ' (prévu)' : ''}<br>` + noms.map((m, i) => `${m} ${Math.round(u ? u[i + 1] : Math.max(0, p[i].u - (p[i].par_tour || 0) * (k - fin)))} %`).join('<br>'); } };
    return c.s + p.map((r, i) => { const k = i === pire ? '#ffb45e' : '#a9cfc0', f = Math.max(0, r.u - (r.par_tour || 0) * (X - fin)); return ligne(c, U.map((x) => [x[0], x[i + 1]]), k, { e: i === pire ? 2.5 : 1.5 }) + ligne(c, [[fin, r.u], [X, f]], k, { e: 1.5, t: '4 4' }) + (i === pire ? T_(c.X(X) + 3, c.Y(f) + 4, noms[i], 'start') : ''); }).join('') + vertical(c, fin, '#eafff4');
  },
  'l-carte'(w, h) {
    const D = E.direct, P = D.trace, N = P.length, f = planCircuit(P, w, h, 28), [s1, s2] = D.bornes, S = s1 && s2 ? [0, Math.round(s1 * N), Math.round(s2 * N), N] : [0, N], trait = (i, j) => 'M' + Array.from({ length: j - i + 1 }, (_, q) => f(i + q).map((v) => v.toFixed(1)).join(' ')).join('L');
    const voit = [...D.classement].sort((a, b) => a.moi - b.moi).map((v) => { const p = f(v.f * N); return v.moi ? `<circle cx="${p[0]}" cy="${p[1]}" r="11" fill="#c8ff5a"/><text x="${p[0]}" y="${p[1] + 4}" text-anchor="middle" style="fill:#0a1a18;font-weight:800">${v.p}</text>` : `<circle cx="${p[0]}" cy="${p[1]}" r="9" fill="#0b1c1a" stroke="#a9cfc0" stroke-width="1.5"/>${T_(p[0], p[1] + 4, v.p, 'middle', 'f')}`; }).join('');
    return S.slice(1).map((e, i) => `<path d="${trait(S[i], e)}" fill="none" stroke="${S.length > 2 ? SECT[i] : '#35b887'}" stroke-width="7" stroke-linejoin="round"/>`).join('') + numerosPlan(f, N, D.numeros) + voit;
  },
  'l-face'(w, h) {
    const D = E.direct, R = leRival(D); if (!R?.g) return '';
    return carteMorceaux(D.trace, R.z, w, h, (i) => (R.g[i] == null ? null : [FACE[R.g[i] > 0 ? 0 : 1], sg(R.g[i], 2), FACE[R.g[i] > 0 ? 0 : 1]])).svg;
  },
  'r-ecart'(w, h, n) {
    const R = E.rev, D = R.ecart, v = D.map((p) => p[1]), m = Math.max(2, (Math.max(...v) - Math.min(...v)) * 0.08), y = [Math.min(0, ...v) - m, Math.max(0, ...v) + m], T = R.tours, x = [T[0].n, T.at(-1).n], F = R.pertes[E.foc] || R.pertes[0], par = Object.fromEntries(D);
    const c = cadre(w, h, { x, y, inv: 1, ml: 58, yt: pas(...y, 4).map((t) => [t, sg(t, 0) + ' s']), xt: pas(...x, 8).filter(Number.isInteger).map((t) => [t, 'T' + t]) });
    GS[n] = { c, sy: 'r', tip: (t) => { const k = Math.round(t), l = T.find((q) => q.n === k); return l && par[k] != null && `<b>Tour ${k}</b> ${esc(R.pil[l.d])}<br>${fr(Math.abs(par[k]))} s ${par[k] >= 0 ? 'derrière' : 'devant'}`; } };
    return c.s + `<path d="M${c.ml} ${c.Y(0)}H${w - c.mr}" stroke="#7a9c91" stroke-dasharray="4 4"/>` + (F ? vertical(c, F.n, '#ffb45e') : '') + R.arrets.map((a) => vertical(c, a.tour + 1, '#7a9c91', '3 3')).join('') + ligne(c, D, '#eafff4') + R.pertes.slice(0, 5).filter((p) => par[p.n] != null).map((p) => `<circle cx="${c.X(p.n)}" cy="${c.Y(par[p.n])}" r="4.5" fill="#ffb45e" stroke="#0b1c1a" stroke-width="1.5"/>`).join('');
  },
  'r-tours'(w, h, n) {
    const R = E.rev, T = R.tours, ok = T.filter((l) => l.ok).map((l) => l.s), y = echelleTemps(ok.length ? ok : T.map((l) => l.s)), x = [T[0].n, T.at(-1).n], F = R.course && (R.pertes[E.foc] || R.pertes[0]);
    const c = cadre(w, h, { x, y, ml: 58, yt: pas(...y, 4).map((v) => [v, tps(v)]), xt: pas(...x, 8).filter(Number.isInteger).map((v) => [v, 'T' + v]) });
    GS[n] = { c, sy: 'r', tip: (t) => { const l = T.find((q) => q.n === Math.round(t)); return l && `<b>Tour ${l.n}</b> ${esc(R.pil[l.d])}<br>${tps(l.s, 3)}${l.note ? '<br>' + l.note : ''}${l.age ? `<br>Pneus de ${l.age} tours` : ''}`; } };
    return c.s + R.arrets.map((a) => vertical(c, a.tour + 1, '#7a9c91', '3 3')).join('') + (F ? vertical(c, F.n, '#ffb45e') : '') + pointsTours(c, T, y[1]) + glissante(T).map((s) => ligne(c, s.p, coul(s.d), { e: 2.5 })).join('');
  },
  'r-box'(w, h) { return boites(w, h, E.rev.pil.map((n, d) => ({ n, k: coul(d), v: E.rev.pilotes[d].v })).filter((g) => g.v.length > 4)); },
  'r-energie'(w, h, n) {
    const R = E.rev, U = R.energie ? ' %' : ' L', L = R.tours.map((l) => [l.n, R.energie ? l.e : l.l, l.d]).filter((p) => p[1] != null); if (!L.length) return T_(w / 2, h / 2, 'n.c.');
    const haut = R.energie ? 100 : Math.max(...L.map((p) => p[1])) * 1.1, c = cadre(w, h, { x: [L[0][0], L.at(-1)[0]], y: [0, haut], ml: 42, yt: [0, 0.5, 1].map((v) => [v * haut, Math.round(v * haut) + U]), xt: pas(L[0][0], L.at(-1)[0], 4).filter(Number.isInteger).map((v) => [v, 'T' + v]) }), S = [];
    L.forEach((p) => { if (!S.length || p[1] > S.at(-1).at(-1)[1] + 0.5 || p[2] !== S.at(-1).at(-1)[2]) S.push([]); S.at(-1).push(p); });
    GS[n] = { c, sy: 'r', tip: (t) => { const l = L.find((p) => p[0] === Math.round(t)); return l && `<b>Fin du tour ${l[0]}</b><br>${Math.round(l[1])}${U}`; } };
    return c.s + S.map((s) => ligne(c, s, coul(s[0][2]), { e: 2.5 })).join('');
  },
});
