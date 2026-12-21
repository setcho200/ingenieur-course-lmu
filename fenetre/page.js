// La page demande l'état à Python (Pont.etat) et l'affiche. Aucun calcul de course ici.
'use strict';
const $ = (id) => document.getElementById(id);
const pont = () => window.pywebview.api;
const ETATS = { demarrage: 'J’allume la radio...', ecoute: 'Je t’écoute...', comprehension: 'Compris, un instant...', reflexion: 'Je regarde...' };
const REPONSE_VISIBLE_MS = 30000; // la dernière réponse reste lisible une demi-minute, puis le phare s'éteint
let e = null, ouvert = null, derniereReponse = '', depuis = 0, parole = false;

const texte = (el, t) => { if (el.textContent !== t) el.textContent = t; };
const cacher = (el, oui) => { if (el.hidden !== oui) el.hidden = oui; };
// Le phare porte environ 230 signes ; un débrief plus long se lit en entier avec le bouton « Radio ».
const abreger = (t) => t.length <= 230 ? t : t.slice(0, 225).replace(/\s+\S*$/, '') + '…';
const enHeure = (t) => { const [h, m] = t.split(':').map(Number); return h + m / 60; };

function afficher() {
  const roule = e.radio !== 'arret';
  for (const [id, oui] of [['preparer', roule], ['pied-preparer', roule], ['course', !roule], ['pied-course', !roule]]) cacher($(id), oui);
  roule ? enCourse() : avantDeRouler();
}

function avantDeRouler() {
  Decor.dessiner({ heure: 20, lampes: e.lampes.map(({ ok, attente }) => ({ ok, attente })), numero: '', veilleuse: !e.manque });
  const attente = e.lampes.some((l) => l.attente), m = e.capture ? { titre: 'Appuie sur ton volant.', aide: 'Le bouton que tu veux, je le retiens.' } : e.manque;
  texte($('titre'), m ? m.titre : attente ? 'Je vérifie tout.' : 'Tout est prêt.');
  texte($('aide'), m ? m.aide : attente ? '' : 'Je suis à la radio dès que tu roules.');
  texte($('tour'), '');
  cacher($('regler'), !(m && m.bouton));
  if (m && m.bouton) { texte($('regler'), m.bouton); $('regler').onclick = () => agir(m.cle, m.action); }
  $('rouler').classList.toggle('second', !!m);
  texte($('rouler'), m ? 'Rouler quand même' : 'Prendre la piste');
  const zone = $('lampes'), places = Decor.places(e.lampes.length);
  if (!zone.children.length) {
    for (const l of e.lampes) {
      const b = document.createElement('button');
      b.textContent = l.nom; b.onclick = () => ouvrir(l.cle); zone.append(b);
    }
  }
  e.lampes.forEach((l, i) => {
    const b = zone.children[i];
    b.style.left = places[i][0] + 'px'; b.style.top = places[i][1] + 18 + 'px';
    b.setAttribute('aria-label', `${l.nom} : ${l.ok ? 'prêt' : l.attente ? 'vérification' : 'à régler'}. ${l.texte}`);
    b.title = l.texte;
  });
}

function enCourse() {
  const c = e.course, dit = e.erreur || e.reponse;
  if (dit !== derniereReponse) { derniereReponse = dit; depuis = Date.now(); }
  const phare = !!dit && !['ecoute', 'comprehension', 'demarrage'].includes(e.radio) && (e.radio === 'parle' || Date.now() - depuis < REPONSE_VISIBLE_MS);
  const maintenant = new Date(), heure = c ? c.heure : `${maintenant.getHours()}:${String(maintenant.getMinutes()).padStart(2, '0')}`;
  Decor.dessiner({ heure: enHeure(heure), texteHeure: heure.replace(/^0/, '').replace(':', ' h '), fraction: c ? c.fraction : null,
    numero: c ? c.numero : '', phare, ecoute: e.radio === 'ecoute' });
  cacher($('faisceau'), !phare);
  texte($('qui'), e.erreur ? 'Problème' : e.qui);
  texte($('reponse'), abreger(dit));
  $('reponse').className = dit.length > 170 ? 'long' : dit.length > 85 ? 'moyen' : '';
  texte($('question'), ETATS[e.radio] && !phare ? ETATS[e.radio] : e.question ? `« ${e.question} »` : '');
  if (c) {
    const t = `Tour ${c.tour}`;
    if ($('tour').dataset.t !== t + c.reste) {
      $('tour').dataset.t = t + c.reste;
      const b = document.createElement('b'); b.textContent = t;
      $('tour').replaceChildren(b, c.reste);
    }
  } else { $('tour').dataset.t = ''; texte($('tour'), e.radio === 'demarrage' ? '' : 'Pas encore en piste'); }
  const cle = JSON.stringify(c && c.chiffres);
  if ($('chiffres').dataset.cle !== cle) {
    $('chiffres').dataset.cle = cle;
    $('chiffres').replaceChildren(...(c ? c.chiffres : []).map(([nom, valeur]) => {
      const d = document.createElement('div'), dt = document.createElement('dt'), dd = document.createElement('dd');
      dt.textContent = nom; dd.textContent = valeur; d.append(dt, dd); return d;
    }));
  }
  $('parler').classList.toggle('ouvert', e.radio === 'ecoute');
  texte($('parler'), e.radio === 'ecoute' ? 'Écoute...' : 'Parler');
  $('parler').disabled = e.radio === 'demarrage';
}

// ---------------------------------------------------------------- panneau (une lampe, les réglages, la radio)
async function agir(cle, action, valeur) {
  const erreur = await pont().agir(cle, action, valeur ?? null);
  if (action === 'choisir_bouton') $('panneau').close();
  await lire();
  if ($('panneau').open) await remplir();
  if (erreur) { if (!$('panneau').open) await ouvrir(cle); texte($('p-texte'), erreur); }
}

async function ouvrir(cle) { ouvert = cle; await remplir(); if (!$('panneau').open) $('panneau').showModal(); }

async function remplir() {
  const radio = ouvert === 'journal';
  const p = radio ? { titre: 'À la radio', texte: '', menus: [], boutons: [] } : await pont().panneau(ouvert);
  if (!p) return;
  texte($('p-titre'), p.titre); texte($('p-texte'), p.texte);
  cacher($('p-aide'), !p.aide); $('p-aide').querySelector('p').textContent = p.aide || '';
  $('p-menus').replaceChildren(...p.menus.map(([action, nom, valeur, choix]) => {
    const l = document.createElement('label'), s = document.createElement('select');
    s.append(...choix.map(([v, t]) => new Option(t, v, false, v === valeur)));
    s.onchange = () => ouvert === 'reglages' ? agir('reglages', 'reglage', [...action.split('.'), s.value]) : agir(ouvert, action, s.value);
    l.append(nom, s); return l;
  }));
  $('p-boutons').replaceChildren(...p.boutons.map(([action, nom]) => {
    const b = document.createElement('button'); b.textContent = nom; b.onclick = () => agir(ouvert, action); return b;
  }));
  cacher($('p-journal'), !radio);
  if (radio) {
    const noms = { pilote: 'Toi', inge: 'Ingénieur', annonce: 'Ingénieur', strategie: 'Stratège', annonce_strategie: 'Stratège', erreur: 'Problème', info: 'Appli' };
    $('p-journal').replaceChildren(...(await pont().journal()).reverse().map(([h, genre, t]) => {
      const li = document.createElement('li'), b = document.createElement('b');
      li.className = genre; b.textContent = `${noms[genre] || genre} `; li.append(b, t); li.title = h; return li;
    }));
  }
}

// ---------------------------------------------------------------- parler : bouton à l'écran ou barre d'espace
function parler(oui) { if (oui !== parole) { parole = oui; pont().parler(oui); } }
$('parler').addEventListener('pointerdown', (ev) => { $('parler').setPointerCapture(ev.pointerId); parler(true); });
for (const fin of ['pointerup', 'pointercancel']) $('parler').addEventListener(fin, () => parler(false));
addEventListener('keydown', (ev) => {
  if (ev.code !== 'Space' || !e || e.radio === 'arret' || $('panneau').open) return;
  ev.preventDefault(); parler(true);
});
addEventListener('keyup', (ev) => { if (ev.code === 'Space' && parole) { ev.preventDefault(); parler(false); } });
addEventListener('blur', () => parler(false)); // fenêtre quittée touche enfoncée : on ne laisse pas la radio ouverte

$('rouler').onclick = async () => { $('rouler').disabled = true; await pont().rouler(); await lire(); $('rouler').disabled = false; };
$('arreter').onclick = async () => { await pont().arreter(); lire(); };
$('ouvrir-reglages').onclick = () => ouvrir('reglages');
$('ouvrir-journal').onclick = () => ouvrir('journal');
$('p-fermer').onclick = () => $('panneau').close();

async function lire() {
  e = await pont().etat();
  afficher();
  if ($('panneau').open && e.lampes.some((l) => l.cle === ouvert)) texte($('p-texte'), e.lampes.find((l) => l.cle === ouvert).texte);
}
async function boucle() {
  try { if (!document.hidden) await lire(); } catch (err) { console.error(err); }
  setTimeout(boucle, 150);
}
addEventListener('resize', () => { Decor.taille(); if (e) afficher(); });
window.pywebview?.api?.etat ? boucle() : addEventListener('pywebviewready', boucle, { once: true });
