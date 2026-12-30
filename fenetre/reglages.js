// Réglages, Départ (premier lancement) et Mes données. Python décrit chaque carte (Pont.reglages) : son état, ses menus,
// ses champs, ses boutons. La page les dessine, tous de la même façon, et renvoie chaque geste à Pont.agir.
'use strict';
const R = { cartes: null, donnees: null, cle: '', msg: {}, aide: {}, etape: 0, vers: null, prochain: 0 };
const REGLAGES_MS = 500;
const PAGES_REGLAGES = ['reglages', 'depart', 'donnees'];
const ICONES = { claude: 'direct', volant: 'plus', micro: 'pilote', voix: 'courbe', jeu: 'podium', ingenieur: 'pilote', appli: 'reglages', donnees: 'donnees' };
const ETAPES = [['claude', 'Ton IA'], ['volant', 'Tes touches'], ['micro', 'Ton micro'], ['voix', 'Sa voix'], ['jeu', 'Le jeu'], ['ingenieur', 'Ton ingénieur']];
const ETATS_CONTROLE = { ok: 'Bien lu', souci: 'Mal lu', attente: 'Pas encore', absent: 'Non reçu' };

const badge = (c) => (c.lampe ? `<span class="tg ${c.ok ? '' : c.attente ? 'st' : 'tr'}">${c.ok ? 'Prêt' : c.attente ? 'Je vérifie' : 'À régler'}</span>` : '');
const optionsR = (choix, v) => choix.map(([x, t]) => `<option value="${esc(x)}" ${x === v ? 'selected' : ''}>${esc(t)}</option>`).join('');
function controleR() { // autodiagnostic de la télémétrie : une phrase, puis une ligne par famille de données
  const c = etat?.controle; if (!c) return '';
  return `<div class="ctl ${c.etat}"><p role="status">${esc(c.phrase)}</p><dl>${c.lignes.map((l) => `<div class="${l.etat}"><dt>${esc(l.nom)}</dt><dd><b>${ETATS_CONTROLE[l.etat]}</b>${esc(l.lu)}</dd></div>`).join('')}</dl></div>`;
}
function carteR(c) {
  const k = c.cle, id = (a) => `r-${k}-${a.replace('.', '-')}`, bouton = ([a, t]) => `<button class="bt" data-a="reg" data-v="${k}|${a}">${esc(t)}</button>`;
  const liaisons = (c.liaisons || []).map(([quoi, nom, choisi, note]) => {
    const attend = etat?.capture === quoi;
    return `<div class="lgr"><span>${esc(nom)}${note ? `<small>${note}</small>` : ''}</span><div class="lie" data-appui="${quoi}">${attend ? '<b class="att">Appuie sur un bouton du volant ou une touche</b><button class="bt" data-a="reg" data-v="volant|annuler_bouton">Annuler</button>'
      : `<b class="${choisi ? 'nmb' : 'nd'}">${esc(choisi || 'Aucun')}</b><button class="bt" data-a="reg" data-v="volant|choisir_bouton|${quoi}">${choisi ? 'Changer' : 'Choisir'}</button>${choisi ? `<button class="bt" data-a="reg" data-v="volant|effacer_bouton|${quoi}">Oublier</button>` : ''}`}</div></div>`;
  }).join('');
  const menus = c.menus.map(([a, nom, v, choix, note]) => `<div class="lgr"><label for="${id(a)}">${esc(nom)}${note ? `<small>${esc(note)}</small>` : ''}</label><select id="${id(a)}" data-r="${k}|${a}">${optionsR(choix, v)}</select></div>`).join('');
  // Une clé : champ masqué, jamais réaffiché ; elle part seulement vers Python, qui l'enregistre sur ce PC.
  const champs = (c.champs || []).map(([a, nom, indice, t, v]) => `<div class="lgr"><label for="${id(a)}">${esc(nom)}</label><div class="ch"><input id="${id(a)}" data-c="${k}|${a}" type="${v == null ? 'password' : 'text'}" autocomplete="off" spellcheck="false" placeholder="${esc(indice)}" value="${esc(v ?? '')}"><button class="bt" data-a="reg-champ" data-v="${id(a)}">${esc(t)}</button></div></div>`).join('');
  const aide = c.aide ? `<details data-k="${k}" ${R.aide[k] ? 'open' : ''}><summary>${esc(c.aide_titre || 'Comment faire ?')}</summary><p>${esc(c.aide)}</p></details>` : '';
  return `<section class="pn reg" id="r-${k}">${tete(ICONES[k], esc(c.titre), '', badge(c))}${c.texte ? `<p class="txt" role="status">${esc(c.texte)}</p>` : ''}${R.msg[k] ? `<p class="txt mal" role="alert">${esc(R.msg[k])}</p>` : ''}${k === 'micro' ? '<div class="niv" aria-hidden="true"><i></i></div>' : ''}${liaisons}${champs}${menus}${c.boutons.length ? `<div class="btx">${c.boutons.map(bouton).join('')}</div>` : ''}${aide}${k === 'jeu' ? controleR() : ''}</section>`;
}
const pageReglages = () => (R.cartes ? `<div class="regl"><div>${['claude', 'micro', 'jeu', 'appli'].map((k) => carteR(R.cartes.find((c) => c.cle === k))).join('')}</div><div>${['volant', 'voix', 'ingenieur'].map((k) => carteR(R.cartes.find((c) => c.cle === k))).join('')}</div></div>` : vide('Je lis tes réglages...'));
const pageDonnees = () => (R.donnees ? `<div class="regl une"><div>${carteR({ cle: 'donnees', ...R.donnees })}</div></div>` : '');
function pageDepart() { // premier lancement : une chose à la fois, dans l'ordre
  if (!R.cartes) return vide('Je prépare ton réglage...');
  const n = R.etape, dernier = n === ETAPES.length - 1, carte = (k) => R.cartes.find((c) => c.cle === k);
  return `<div class="large dep"><img src="logo.svg" alt="suboptimal"><h1>On règle ton poste avant de rouler</h1>
    <div class="etp"><ol>${ETAPES.map(([k, t], i) => { const c = carte(k); return `<li><button data-a="etape" data-v="${i}" ${i === n ? 'aria-current="step"' : ''}><b>${i + 1}</b><span>${t}<small class="${c.lampe && !c.ok && !c.attente ? 'man' : ''}">${!c.lampe ? 'Comme tu veux' : c.ok ? 'Prêt' : c.attente ? 'Je vérifie' : 'À régler'}</small></span></button></li>`; }).join('')}</ol>
    <div>${carteR(carte(ETAPES[n][0]))}<div class="rang"><button class="go" data-a="etape" data-v="${dernier ? 'fin' : n + 1}">${dernier ? 'C\'est bon, on y va' : 'Suivant'}</button>${n ? `<button class="bt" data-a="etape" data-v="${n - 1}">Retour</button>` : ''}${dernier ? '' : '<button class="sec" data-a="etape" data-v="fin">Je réglerai plus tard</button>'}</div></div></div>
    <p class="nd">Tout reste modifiable dans Réglages.</p></div>`;
}

async function chargerReglages() {
  if (page === 'donnees') R.donnees = await pont().panneau('donnees'); else R.cartes = await pont().reglages();
}
// Redessine si quelque chose a changé, sans jamais refermer un menu ouvert ni effacer ce qui est en train d'être tapé.
async function suivreReglages(force) {
  if (!PAGES_REGLAGES.includes(page) || (!force && Date.now() < R.prochain)) return;
  R.prochain = Date.now() + REGLAGES_MS; const p = page; await chargerReglages(); if (page !== p) return;
  const cle = JSON.stringify([p, p === 'donnees' ? R.donnees : R.cartes, R.msg, R.etape, etat?.capture, etat?.controle]);
  if (cle === R.cle || (!force && enSaisie())) return;
  R.cle = cle; rendre();
}
function vivants() { // le niveau du micro et les boutons appuyés : bougent sans redessiner la page
  if (page !== 'reglages' && page !== 'depart') return;
  const n = $('page').querySelector('.niv i'); if (n) n.style.width = Math.round(etat.niveau * 100) + '%';
  $('page').querySelectorAll('[data-appui]').forEach((e) => e.classList.toggle('on', !!etat.appui[e.dataset.appui]));
}
async function agir(cle, action, valeur) { // le seul chemin vers Python pour un réglage
  R.msg = {}; const err = await pont().agir(cle, action, valeur ?? null); if (err) R.msg[cle] = err;
  await lire(); if (PAGES_REGLAGES.includes(page)) await suivreReglages(true); else if (err) await ouvrir(cle);
}
async function ouvrir(cle) { // la carte d'une lampe, au bon endroit de la page Réglages
  if (cle === 'journal' || cle === 'recu') { ouvert = cle; await remplir(); if (!$('panneau').open) $('panneau').showModal(); return; }
  await aller('reglages'); const e = $('r-' + cle); if (!e) return; e.scrollIntoView({ block: 'center' }); e.classList.add('vise'); setTimeout(() => $('r-' + cle)?.classList.remove('vise'), 1600);
}
const ACT_REGLAGES = {
  reg(v) {
    const [cle, action, valeur] = v.split('|');
    if (action === 'revoir_depart') { R.etape = 0; aller('depart'); } else if (action === 'voir_recu') ouvrir('recu'); else agir(cle, action, valeur);
  },
  'reg-champ'(id) { const c = $(id), [cle, action] = c.dataset.c.split('|'), v = c.value; if (c.type === 'password') { if (!v.trim()) return; c.value = ''; } c.blur(); agir(cle, action, v); },
  async etape(v) { if (v !== 'fin') { R.etape = +v; $('page').scrollTop = 0; return suivreReglages(true); } await pont().agir('appli', 'regle', true); await lire(); aller('accueil'); },
};
$('page').addEventListener('change', (ev) => {
  const r = ev.target.dataset.r; if (!r) return; const [cle, action] = r.split('|'), v = ev.target.value; ev.target.blur();
  if (action.includes('.')) agir(cle, 'reglage', [...action.split('.'), v]); else agir(cle, action, v);
});
$('page').addEventListener('keydown', (ev) => { if (ev.key === 'Enter' && ev.target.dataset.c) ACT_REGLAGES['reg-champ'](ev.target.id); });
$('page').addEventListener('toggle', (ev) => { if (ev.target.dataset.k) R.aide[ev.target.dataset.k] = ev.target.open; }, true);

// Choisir une touche du clavier : la page la voit, Python la lira ensuite même quand le jeu est devant.
const TOUCHES = { ' ': 'Espace', Control: 'Ctrl', Shift: 'Maj', Alt: 'Alt', AltGraph: 'Alt Gr', Enter: 'Entrée', Tab: 'Tab', Backspace: 'Retour', Delete: 'Suppr', Insert: 'Inser', Home: 'Début', End: 'Fin', PageUp: 'Page haut', PageDown: 'Page bas', CapsLock: 'Verr. maj', ArrowUp: 'Haut', ArrowDown: 'Bas', ArrowLeft: 'Gauche', ArrowRight: 'Droite' };
const nomTouche = (ev) => (ev.code.startsWith('Numpad') ? 'pavé ' : '') + (TOUCHES[ev.key] || (ev.key.length === 1 ? ev.key.toUpperCase() : ev.key));
addEventListener('keydown', async (ev) => {
  if (!etat?.capture) return; ev.preventDefault(); ev.stopImmediatePropagation(); if (ev.repeat) return;
  await pont().touche(ev.keyCode, nomTouche(ev)); await lire(); suivreReglages(true);
}, true);
