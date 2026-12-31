// L'équipe : connexion Discord, invitation, qui est là, l'IA partagée. Le reste (plannings, dashboards, direct) se partage
// tout seul : les autres pages demandent leurs données à Python comme d'habitude.
'use strict';
const EQ = { msg: '', occupe: false, vu: '', version: null, locaux: [], pas: 'liste', vers: null, endu: null, nom: null, lien: '' };
const eq = () => (etat?.equipe?.pret ? etat.equipe : null);
const courseConnue = () => etat?.suivi || eq()?.source;           // ma course, ou celle qu'un équipier m'envoie
const ETATS_Q = { attente: 'En attente', acceptee: 'L\'IA répond...', refusee: 'Pas transmise', annulee: 'Sans réponse' };
const heureDe = (d) => { const x = new Date(d); return `${x.getHours()} h ${String(x.getMinutes()).padStart(2, '0')}`; };

// Un seul chemin, une chose par écran : 1. l'endurance (choisie ou créée), 2. les pilotes, invités par un lien, 3. mon nom
// dans l'équipe, 4. la vue partagée. EQ.pas dit l'écran, EQ.endu l'endurance choisie.
const ETAPES_E = [['liste', 'Endurance'], ['pilotes', 'Pilotes'], ['nom', 'Ton nom'], ['vue', 'Vue partagée']];
const endurances = () => [...E.plans.filter((P) => !solo(P)), ...EQ.locaux.filter((p) => !E.plans.some((x) => x.id === p.id))];
const endu = () => endurances().find((P) => P.id === EQ.endu);
const partagee = (P) => !!eq()?.salle && E.plans.some((x) => x.id === P.id);          // sinon elle n'est que sur ce PC
const moiEquipe = () => eq()?.membres.find((m) => m.moi);
const pretAVoir = (P) => partagee(P) && !!moiEquipe()?.nomme;
function versEtape(pas, id = EQ.endu) { EQ.vers = pas; EQ.endu = id; return aller('equipe', 'equipe'); }
function etapes(ici, P) { // on revient à une étape faite, on n'en saute pas une qui manque
  const n = ETAPES_E.findIndex((x) => x[0] === ici), ouverte = (i) => i !== n && (!i || (P && (i === 1 || (partagee(P) && (i === 2 || pretAVoir(P))))));
  return `<ol class="pas" aria-label="Étapes">${ETAPES_E.map(([k, t], i) => `<li ${i === n ? 'aria-current="step"' : ''} class="${i < n ? 'fait' : ''}"><button data-a="pas" data-v="${k}" ${ouverte(i) ? '' : 'disabled'}><b>${i < n ? '✓' : i + 1}</b>${t}</button></li>`).join('')}</ol>`;
}
const ecran = (ici, P, titre, dit, corps) => { const msg = EQ.msg || etat?.equipe?.erreur; return `<div class="large par">${etapes(ici, P)}<div class="tete"><h1>${titre}</h1><p class="dit">${dit}</p></div>${msg ? `<p class="avis" role="status">${esc(msg)}</p>` : ''}${corps}</div>`; };
const occupe = () => (EQ.occupe ? 'disabled' : '');
const boutonDiscord = (t) => (etat.equipe?.connexion ? '<p class="dit">Termine la connexion dans ton navigateur. Cette page change toute seule ensuite.</p>' : `<div class="rang"><button class="go" data-a="eq" data-v="connecter">Se connecter avec Discord</button><span class="nd">${t}</span></div>`);

function pageEquipe() {
  const P = endu();
  if (EQ.pas === 'reglages' && eq()?.connecte) return ecranReglages();
  if (EQ.pas === 'lien') return ecranLien();
  if (EQ.pas === 'pilotes' && P) return ecranPilotes(P);
  if (EQ.pas === 'nom' && P && partagee(P)) return ecranNom(P);
  EQ.pas = 'liste'; return ecranListe();
}
// 1. Mes endurances : en choisir une, en créer une, ou entrer avec le lien d'un équipier.
function ecranListe() {
  const Q = eq(), L = endurances(), venir = parDate(L.filter((P) => !finie(P) || enCours(P))), sans = jamaisRoulees(L), roulees = E.sessions.filter((s) => s.course && planDe(s) && !solo(planDe(s)));
  const carte = (P) => { const M = Q?.salle ? Q.membres.filter((m) => m.en_ligne && !m.moi && m.salon === P.id) : []; return `<button class="endu" data-a="endurance" data-v="${esc(P.id)}"><b>${esc(P.nom)}</b><span>${P.jour ? `${JOUR(P.jour)}, départ ${hh(P.h0, 0)}` : 'Jour à fixer'}</span><small>${esc(P.pil.join(', '))}</small><em class="${M.length ? 'la' : ''}">${M.length ? `${M.map((m) => esc(m.nom)).join(', ')} ${M.length > 1 ? 'sont' : 'est'} dedans` : partagee(P) ? 'Partagée avec l\'équipe' : 'Sur ce PC seulement'}</em></button>`; };
  return ecran('liste', null, 'Tes endurances', venir.length ? 'Choisis une endurance, ou crées-en une nouvelle.' : 'Crée ta première endurance, ou entre avec le lien d\'un équipier.',
    `<div class="endus">${venir.map(carte).join('')}<button class="endu plus" data-a="nouvelle" data-v="equipe"><b>+ Créer une endurance</b><span>Circuit, durée, jour</span></button><button class="endu plus" data-a="pas" data-v="lien"><b>J'ai reçu un lien</b><span>Rejoindre l'endurance d'un équipier</span></button></div>
    ${E.direct && directEquipe() ? `<div class="gr">${courseEnCours()}</div>` : ''}
    ${roulees.length || sans.length ? `<div class="gr">${roulees.length ? pn(24, 'podium', 'Endurances passées', 'touche une course pour la revoir', dt(TS, roulees.map(ligneS), 'd6'), '', true) : ''}${sans.length ? pn(24, 'plan', 'Préparées, jamais enregistrées', 'le jour est passé, l\'appli n\'a pas roulé avec', dt([...TP, '<Pilotes'], sans.map((P) => ligneP(P, `<td class="l lib">${esc(P.pil.join(', '))}</td>`).replace('ouvrir-plan', 'endurance')), 'd6'), '', true) : ''}</div>` : ''}
    ${Q?.connecte ? `<div class="lig2 compte">${Q.salles.length > 1 ? `<label for="eq-salle" class="lg">Équipe ouverte</label><select id="eq-salle" data-f="eq-salle">${Q.salles.map((x) => `<option value="${esc(x.id)}" ${x.id === Q.salle?.id ? 'selected' : ''}>${esc(x.nom)}</option>`).join('')}</select>` : ''}<button class="bt" data-a="pas" data-v="reglages">Réglages de l'équipe</button></div>` : ''}`);
}
function ecranLien() {
  const Q = eq();
  return ecran('liste', null, 'Rejoindre une endurance', 'Colle le lien que ton équipier t\'a envoyé.', !Q ? '<p class="dit">Le service de l\'équipe n\'est pas encore ouvert.</p>'
    : !Q.connecte ? boutonDiscord('Pas de compte à créer : ton compte Discord suffit. Tu colleras le lien juste après.')
      : `<div class="rang"><input id="eq-code" class="champ" maxlength="300" placeholder="https://..." value="${esc(EQ.lien)}" aria-label="Lien d'invitation" autocomplete="off"><button class="go" data-a="eq-rejoindre" ${occupe()}>Rejoindre</button></div>`);
}
// 2. Les pilotes : ceux qui ont ouvert le lien, et ceux qu'on attend.
function ecranPilotes(P) {
  const Q = eq(), ok = partagee(P), M = ok ? Q.membres : [], attendus = P.pil.filter((n) => !M.some((m) => m.nom === n)), auto = parPartsEgales(P), ici = E.plans.includes(P); // ici : ouverte sur cet écran ; sinon il faut d'abord la partager
  const ligne = (n, tag, dit, b = '') => `<tr><td class="l"><b>${esc(n)}</b></td><td class="l"><span class="tg ${tag}">${dit}</span></td><td>${b}</td></tr>`;
  const L = [...M.map((m) => ligne(m.nom + (m.moi ? ' (toi)' : ''), m.roule ? '' : m.en_ligne ? 'eau' : 'st', m.roule ? 'Au volant' : m.en_ligne ? 'En ligne' : 'Hors ligne', P.pil.includes(m.nom) ? '' : !m.nomme ? `<span class="nd">${m.moi ? 'Tu choisis ton nom à l\'étape suivante' : 'Choisit son nom'}</span>` : P.pil.length < 6 ? `<button class="bt" data-a="pilote-plus" data-v="${esc(m.nom)}">Ajouter aux relais</button>` : 'Sans relais')),
    ...attendus.map((n) => ligne(n, 'st', ok ? 'N\'a pas encore rejoint' : 'Prévu', ici && P.pil.length > 1 && (auto || !P.blocs.some((b) => P.pil[b[0]] === n)) ? `<button class="bt" data-a="pilote-moins" data-v="${esc(n)}" aria-label="Retirer ${esc(n)}">Retirer</button>` : ''))];
  const lien = ok ? lienDe(P) : '';
  const inviter = !Q ? '<p class="dit">Le service de l\'équipe n\'est pas encore ouvert : personne ne peut être invité pour l\'instant.</p>'
    : !Q.connecte ? boutonDiscord('Pas de compte à créer : ton compte Discord suffit.')
      : !ok ? `<div class="rang"><button class="go" data-a="eq" data-v="inviter:${esc(P.id)}" ${occupe()}>Créer le lien d'invitation</button></div>`
        : `<div class="rang"><input class="champ" readonly value="${esc(lien)}" aria-label="Lien d'invitation"><button class="go" data-a="eq-copier" data-v="${esc(lien)}">Copier le lien</button></div><p class="nt grand">Envoie-le à tes équipiers. La page leur dit quoi faire : installer l'appli, puis y coller ce lien. Celui qui l'a voit toutes les endurances de l'équipe.</p>`;
  return ecran('pilotes', P, 'Invite tes pilotes', esc(P.nom) + (P.jour ? `, le ${JOUR(P.jour)}` : ''), `${inviter}
    <div class="gr">${pn(24, 'pilote', 'Pilotes', '', dt(['<Nom', '<État', ''], L, 'd6') + (ici && P.pil.length < 6 ? `<div class="lig2"><input id="nv" maxlength="16" placeholder="Prénom du pilote" aria-label="Prénom du pilote"><button class="bt" data-a="pilote-plus">Ajouter un pilote sans l'appli</button></div>` : ''), '', true)}</div>
    <div class="rang">${ok ? (pretAVoir(P) ? '<button class="go" data-a="pas" data-v="vue">Ouvrir la vue partagée</button>' : '<button class="go" data-a="pas" data-v="nom">Continuer</button>') : ici ? '<button class="sec" data-a="pas" data-v="vue">Ouvrir le plan sans inviter</button>' : ''}</div>`);
}
// 3. Mon nom : celui du planning, pour que mes relais et mes essais soient les miens.
function ecranNom(P) {
  const Q = eq(), m = moiEquipe(), libres = P.pil.filter((n) => !Q.membres.some((x) => !x.moi && x.nom === n));
  return ecran('nom', P, 'Ton nom dans l\'équipe', 'Tes équipiers te verront sous ce nom. Mets celui que tu as dans Le Mans Ultimate : tes essais iront avec tes relais.', `
    <div class="rang"><input id="eq-nom" class="champ" maxlength="16" value="${esc(EQ.nom ?? (m?.nom || '').slice(0, 16))}" aria-label="Ton nom" autocomplete="off"><button class="go" data-a="eq-nommer" ${occupe()}>Ouvrir la vue partagée</button></div>
    ${libres.length ? `<div class="lig2"><span class="nd">Déjà dans le plan :</span>${libres.map((n) => `<button class="bt" data-a="eq-nommer" data-v="${esc(n)}" ${occupe()}>Je suis ${esc(n)}</button>`).join('')}</div>` : ''}`);
}
// À part, pour ne pas charger le chemin : l'IA de l'équipe, les questions posées, le compte.
function ecranReglages() {
  const Q = eq(), S = Q.salle, compte = `<div class="lig2 compte">${S ? '<button class="bt" data-a="eq-sur" data-v="quitter">Quitter cette équipe</button>' : ''}<span class="nd">Discord : ${esc(Q.nom)}</span><button class="bt" data-a="eq" data-v="deconnecter">Se déconnecter</button><button class="bt" data-a="eq-sur" data-v="supprimer_compte">Supprimer mon compte</button></div>`, msg = EQ.msg || Q.erreur;
  const haut = `<div class="tete"><button class="bt" data-a="pas" data-v="liste">‹ Tes endurances</button><h1>Réglages de l'équipe</h1></div>${msg ? `<p class="avis" role="status">${esc(msg)}</p>` : ''}`;
  if (!S) return `<div class="large par">${haut}<p class="dit">Tu n'as pas encore d'équipe : elle se crée quand tu invites un pilote.</p>${compte}</div>`;
  const central = S.central === Q.moi, mode = central ? segments('eq-mode', [['valide', 'Je valide chaque question'], ['seul', 'Moi seul pose les questions']], S.mode) : '';
  const ia = `<p class="nt grand">${S.central ? (central ? 'L\'IA de l\'équipe, c\'est la tienne : tout passe par ce PC, avec ton abonnement ou ta clé.' : `L'IA de l'équipe est sur le PC de ${esc(S.nom_central)}. ${S.mode === 'seul' ? 'Lui seul pose les questions.' : 'Ta question lui arrive, et c\'est lui qui décide de l\'envoyer.'}`) : 'Aucun PC ne porte l\'IA de l\'équipe : personne ne peut lui poser de question.'}</p><div class="lig2">${mode || '<button class="bt" data-a="eq-mode" data-v="valide">Utiliser l\'IA de mon PC</button>'}</div>`;
  const questions = [...Q.questions].reverse().map((q) => `<tr><td class="l">${heureDe(q.posee_le)}</td><td class="l nom">${esc(q.nom)}</td><td class="l lib">${esc(q.texte)}</td><td class="l lib">${q.reponse ? esc(q.reponse) : `<span class="nd">${ETATS_Q[q.etat] || ''}</span>`}</td></tr>`);
  return `<div class="large par">${haut}<div class="gr">${pn(24, 'direct', 'IA de l\'équipe', '', ia, '', true)}
    ${pn(24, 'liste', 'Questions à l\'IA', 'toute l\'équipe voit les mêmes réponses', questions.length ? `<div class="tl">${dt(['<Heure', '<Qui', '<Question', '<Réponse'], questions, 'd6')}</div>` : vide('Aucune question pour l\'instant.'), '', true)}</div>${compte}</div>`;
}
const lienDe = (P) => `${eq().salle.lien}.${P.id}`;

// Les pilotes d'un plan. Tant que personne n'a touché aux relais, ils restent partagés en parts égales ; sinon on n'y touche pas.
const parPartsEgales = (P) => JSON.stringify(P.blocs) === JSON.stringify(partsEgales(P.T, P.pil.length));
function changerPilotes(P, f) { const auto = parPartsEgales(P), noms = P.blocs.map((b) => P.pil[b[0]]); f(P.pil); if (auto) P.blocs = partsEgales(P.T, P.pil.length); else P.blocs.forEach((b, i) => { b[0] = Math.max(0, P.pil.indexOf(noms[i])); }); }
function prendreNom(P, avant, nom) { // mon ancien nom devient le nouveau, dans tous les plans de l'équipe ; ici, je suis toujours dans le plan
  for (const X of E.plans) { if (solo(X)) continue; const i = X.pil.indexOf(avant); if (i >= 0 && avant !== nom && !X.pil.includes(nom)) X.pil[i] = nom; }
  const vide = P.pil.indexOf('Toi'); if (vide >= 0 && !P.pil.includes(nom)) P.pil[vide] = nom; // créée avant de se connecter
  if (!P.pil.includes(nom) && P.pil.length < 6) changerPilotes(P, (L) => L.push(nom));
}
async function relirePlans() { [E.plans, EQ.locaux] = [await pont().plans(), await pont().plans_locaux()]; }
async function garderEndurance() {
  const e = await sauver(); if (e) EQ.msg = e; rendre();
}
// En haut de l'endurance ouverte : qui regarde ce tableau en ce moment. Les autres PC savent ainsi dans quel salon je suis.
const salonOuvert = () => (E.mode === 'equipe' && ['preparer', 'direct', 'revoir'].includes(page) && eq()?.salle && !solo(plan()) ? plan()?.id ?? null : null);
function barreSalon() {
  const Q = eq(), id = salonOuvert(), z = $('salon'), dit = JSON.stringify([Q?.salle?.id, id]);
  if (Q?.salle && EQ.salon !== dit) { EQ.salon = dit; pont().equipe('salon', id); }
  cacher(z, !id || enModif()); if (z.hidden) { z.dataset.cle = ''; return; }
  const M = Q.membres.filter((m) => m.moi || (m.en_ligne && m.salon === id)), autre = page === 'preparer' ? (courseConnue() ? ['direct', 'Voir le direct'] : null) : page === 'direct' ? ['preparer', 'Voir le plan'] : null, cle = JSON.stringify([id, M.map((m) => m.nom), autre]);
  if (z.dataset.cle === cle) return; z.dataset.cle = cle;
  z.innerHTML = `<b>Vue partagée</b><span>${M.map((m) => `<em><i class="pt"></i>${esc(m.nom)}${m.moi ? ' (toi)' : ''}</em>`).join('')}</span><small>Tout le monde voit ce tableau. Ce que l'un change, les autres le voient.</small><div>${autre ? `<button class="bt" data-a="salon-page" data-v="${autre[0]}">${autre[1]}</button>` : ''}<button class="bt" data-a="salon-pilotes">Pilotes et invitation</button></div>`;
}
function voirEndurance() { const i = E.plans.findIndex((P) => P.id === EQ.endu); if (i < 0) return versEtape('pilotes'); E.i = i; return aller('preparer', 'equipe'); }
async function agirEquipe(action, valeur) {
  if (EQ.occupe) return 'occupé'; EQ.occupe = true; EQ.msg = '';
  if (page === 'equipe' && !enSaisie()) rendre();
  const r = await pont().equipe(action, valeur ?? null) || null; EQ.occupe = false; EQ.msg = r || ''; await lire();
  if (!r && page === 'equipe') document.activeElement?.blur(); // le champ rempli ne doit plus retenir la page
  if (!r && ['inviter', 'rejoindre', 'ouvrir', 'quitter'].includes(action)) await relirePlans();
  if (page === 'equipe') rendre();
  return r;
}
const ACT_EQUIPE = {
  'salon-page'(v) { aller(v, 'equipe'); },
  'salon-pilotes'() { versEtape('pilotes', plan().id); },
  endurance(id) { const P = endurances().find((x) => x.id === id); if (!P) return; EQ.msg = ''; EQ.nom = null; if (pretAVoir(P)) { EQ.endu = id; voirEndurance(); } else versEtape('pilotes', id); }, // tout est fait : on entre directement
  pas(v) { EQ.msg = ''; EQ.nom = null; if (v === 'vue') voirEndurance(); else versEtape(v); },
  'pilote-plus'(v) { const P = endu(), n = (v ?? $('nv').value).trim().slice(0, 16); if (!P || !n || P.pil.includes(n) || P.pil.length > 5) return; changerPilotes(P, (L) => L.push(n)); $('nv') && ($('nv').value = ''); garderEndurance(); },
  'pilote-moins'(n) { const P = endu(); if (!P || P.pil.length < 2) return; changerPilotes(P, (L) => L.splice(L.indexOf(n), 1)); garderEndurance(); },
  async 'eq-rejoindre'() {
    const lien = $('eq-code').value; if (await agirEquipe('rejoindre', lien)) return; EQ.lien = '';
    const venir = parDate(E.plans.filter((P) => !solo(P) && !finie(P))), vise = E.plans.find((P) => P.id === /\.(p\d+)\s*$/.exec(lien)?.[1]) ?? (venir.length === 1 ? venir[0] : null);
    if (!vise) versEtape('liste'); else if (pretAVoir(vise)) { EQ.endu = vise.id; voirEndurance(); } else versEtape('nom', vise.id);
  },
  async 'eq-nommer'(v) {
    const P = endu(), avant = moiEquipe()?.nom.slice(0, 16), nom = (v ?? $('eq-nom').value).trim().replace(/\s+/g, ' ').slice(0, 16); EQ.nom = nom;
    if (await agirEquipe('nommer', nom)) return; EQ.nom = null;
    const Q = E.plans.find((x) => x.id === P.id); if (!Q) return versEtape('liste'); // un équipier l'a supprimée entre-temps
    prendreNom(Q, avant, nom); await sauver(); voirEndurance();
  },
  eq(v) { const [a, x] = v.split(':'); agirEquipe(a, x); },
  'eq-mode'(v) { agirEquipe('central', v); },
  'eq-sur'(v, b) { if (b.dataset.sur !== '1') { b.dataset.sur = '1'; b.textContent = 'Appuie encore pour confirmer'; return; } agirEquipe(v); },
  async 'eq-copier'(v, b) {
    try { await navigator.clipboard.writeText(v); } catch { const t = document.createElement('textarea'); t.value = v; document.body.append(t); t.select(); document.execCommand('copy'); t.remove(); }
    b.textContent = 'Copié';
  },
  regarder(v) { agirEquipe('regarder', v || null).then(async () => { if (page === 'direct') { await chargerDirect(); rendre(); } }); },
  oui(v) { agirEquipe('accepter', +v); }, non(v) { agirEquipe('refuser', +v); },
};

// Sur toutes les pages : la question d'un équipier qui attend mon accord. En direct : de quel PC viennent les chiffres.
function barresEquipe() {
  barreSalon();
  const Q = eq(), q = Q?.salle?.central === Q?.moi && Q?.questions.find((x) => x.etat === 'attente' && x.de !== Q.moi);
  cacher($('attente'), !q);
  if (q && $('attente').dataset.id !== String(q.id)) { $('attente').dataset.id = q.id; texte($('attente-qui'), `${q.nom} demande à ton IA`); texte($('attente-q'), q.texte); $('attente-oui').dataset.v = $('attente-non').dataset.v = q.id; }
  $('attente-oui').disabled = $('attente-non').disabled = EQ.occupe;
  const D = E.direct, s = D?.source, voir = page === 'direct' && Q?.salle && s, autres = (Q?.sources || []).filter((x) => x.id !== Q.moi);
  cacher($('source'), !voir); if (!voir) return;
  const age = Math.round(s.id && s.id === Q.source?.id ? Q.source.age : s.age || 0), vieux = !s.moi && !s.direct;
  $('source').className = vieux ? 'vieux' : '';
  texte($('source-t'), s.moi ? (s.conduit ? 'C\'est toi qui conduis : toute l\'équipe voit cette page.' : 'Vu de ton PC. L\'appli de celui qui conduit n\'envoie rien.') : vieux ? `Dernières données du PC de ${s.nom}, il y a ${mmss(age)}.` : `En direct du PC de ${s.nom}, il y a ${age} s.`);
  const plusieurs = autres.length > (s.moi ? 0 : 1) || Q.choix, cle = plusieurs ? JSON.stringify([autres, Q.choix]) : '';
  if ($('source-c').dataset.cle !== cle) { $('source-c').dataset.cle = cle; $('source-c').innerHTML = plusieurs ? `<button class="bt" data-a="regarder" data-v="" aria-pressed="${!Q.choix}">Celui qui conduit</button>` + autres.map((x) => `<button class="bt" data-a="regarder" data-v="${esc(x.id)}" aria-pressed="${Q.choix === x.id}">${esc(x.nom)}</button>`).join('') : ''; }
}
async function suivreEquipe() { // ce qu'un équipier vient de changer apparaît ici sans rien toucher
  barresEquipe(); const Q = eq(); if (!Q) { if (page === 'equipe' && EQ.vu !== 'non') { EQ.vu = 'non'; rendre(); } return; }
  if (EQ.version !== Q.version && !enModif() && !enSaisie() && !RL.geste) { // jamais pendant qu'il déplace un relais
    EQ.version = Q.version; const id = plan()?.id, avant = JSON.stringify([E.plans, TU.pages, TU.perso]), rev = JSON.stringify(plan());
    [E.plans, TU.pages, TU.perso, EQ.locaux] = [await pont().plans(), await pont().dispositions(), await pont().dashboards(), await pont().plans_locaux()];
    const i = E.plans.findIndex((P) => P.id === id); E.i = i >= 0 ? i : Math.max(0, E.plans.length - 1);
    if (rev !== JSON.stringify(plan())) { E.sel = null; E.choix = false; E.avant = null; }
    if (page === 'preparer') await chargerPreparation();
    if (avant !== JSON.stringify([E.plans, TU.pages, TU.perso]) && VUES[page]) rendre();
  }
  const { source, sources, ...reste } = Q, vu = JSON.stringify(reste);
  if (page === 'equipe' && vu !== EQ.vu && !enSaisie() && !document.querySelector('#page [data-sur="1"]')) { EQ.vu = vu; rendre(); }
}
