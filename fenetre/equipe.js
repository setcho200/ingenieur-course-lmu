// L'équipe : connexion Discord, invitation, qui est là, l'IA partagée. Le reste (plannings, dashboards, direct) se partage
// tout seul : les autres pages demandent leurs données à Python comme d'habitude.
'use strict';
const EQ = { msg: '', occupe: false, vu: '', version: null, locaux: [] };
const eq = () => (etat?.equipe?.pret ? etat.equipe : null);
const courseConnue = () => etat?.suivi || eq()?.source;           // ma course, ou celle qu'un équipier m'envoie
const ETATS_Q = { attente: 'En attente', acceptee: 'L\'IA répond...', refusee: 'Pas transmise', annulee: 'Sans réponse' };
const heureDe = (d) => { const x = new Date(d); return `${x.getHours()} h ${String(x.getMinutes()).padStart(2, '0')}`; };

function pageEquipe() {
  const Q = etat?.equipe, seul = (t) => `<div class="gr">${pn(24, 'pilote', 'Équipe', '', vide(t), '', true)}${nosEndurances(null)}</div>`, msg = EQ.msg || Q?.erreur, avis = msg ? `<p class="avis" role="status">${esc(msg)}</p>` : '';
  if (!Q?.pret) return seul('Le service de l\'équipe n\'est pas encore ouvert.<br>Tout le reste de l\'appli marche.');
  if (!Q.connecte) return avis + seul(Q.connexion ? 'Termine la connexion dans ton navigateur.<br>Cette page change toute seule ensuite.' : 'Même course, mêmes plannings, mêmes dashboards pour toute l\'équipe.<br>Pas de compte à créer : ton compte Discord suffit.<br><br><button class="go" data-a="eq" data-v="connecter">Se connecter avec Discord</button>');
  const off = EQ.occupe ? 'disabled' : '', champs = `${pn(12, 'plus', 'Créer une équipe', '', `<div class="lig2"><input id="eq-nom" maxlength="60" placeholder="Nom de l'équipe" aria-label="Nom de l'équipe"><button class="bt" data-a="eq" data-v="creer" ${off}>Créer</button></div>`)}${pn(12, 'pilote', 'Rejoindre une équipe', '', `<div class="lig2"><input id="eq-code" maxlength="14" placeholder="Code d'invitation" aria-label="Code d'invitation"><button class="bt" data-a="eq" data-v="rejoindre" ${off}>Rejoindre</button></div>`)}`;
  const compte = `<div class="lig2 compte"><span class="nd">Connecté : ${esc(Q.nom)}</span><button class="bt" data-a="eq" data-v="deconnecter">Se déconnecter</button><button class="bt" data-a="eq-sur" data-v="supprimer_compte">Supprimer mon compte</button></div>`;
  if (!Q.salle) return `${avis}<div class="gr">${champs}${nosEndurances(Q)}</div>${compte}`;
  const S = Q.salle, central = S.central === Q.moi, C = S.code.slice(0, 5) + '-' + S.code.slice(5);
  const membres = Q.membres.map((m) => `<tr class="${m.moi ? 'moi' : ''}"><td class="l"><b>${esc(m.nom)}</b></td><td class="l"><span class="tg ${m.roule ? '' : m.en_ligne ? 'eau' : 'st'}">${m.roule ? 'Au volant' : m.en_ligne ? 'En ligne' : 'Hors ligne'}</span></td><td class="l lib">${m.salon ? esc(E.plans.find((P) => P.id === m.salon)?.nom) : ''}</td><td class="l">${m.id === S.central ? 'PC central' : ''}</td></tr>`);
  const mode = central ? segments('eq-mode', [['valide', 'Je valide chaque question'], ['seul', 'Moi seul pose les questions']], S.mode) : '';
  const ia = `<p class="nt grand">${S.central ? (central ? 'L\'IA de l\'équipe, c\'est la tienne : tout passe par ce PC, avec ton abonnement ou ta clé.' : `L'IA de l'équipe est sur le PC de ${esc(S.nom_central)}. ${S.mode === 'seul' ? 'Lui seul pose les questions.' : 'Ta question lui arrive, et c\'est lui qui décide de l\'envoyer.'}`) : 'Aucun PC ne porte l\'IA de l\'équipe : personne ne peut lui poser de question.'}</p><div class="lig2">${mode || '<button class="bt" data-a="eq-mode" data-v="valide">Utiliser l\'IA de mon PC</button>'}</div>`;
  const questions = [...Q.questions].reverse().map((q) => `<tr><td class="l">${heureDe(q.posee_le)}</td><td class="l nom">${esc(q.nom)}</td><td class="l lib">${esc(q.texte)}</td><td class="l lib">${q.reponse ? esc(q.reponse) : `<span class="nd">${ETATS_Q[q.etat] || ''}</span>`}</td></tr>`);
  const locaux = EQ.locaux.filter((p) => !E.plans.some((x) => x.id === p.id));
  return `${avis}${kp([[Q.direct ? 'Équipe' : 'Équipe, connexion en cours', esc(S.nom), '', 'ti'], ['En ligne', `${Q.membres.filter((m) => m.en_ligne).length} sur ${Q.membres.length}`], ['Au volant', esc(Q.membres.filter((m) => m.roule).map((m) => m.nom).join(', ')) || 'Personne'], ['IA', S.central ? esc(S.nom_central) : 'Aucune']])}
    <div class="gr">${nosEndurances(Q)}
    ${pn(12, 'pilote', 'Équipiers', '', dt(['<Nom', '<État', '<Où', '<IA'], membres, 'd6'))}
    ${pn(12, 'plus', 'Inviter dans l\'équipe', '', `<p class="code">${esc(C)}</p><div class="lig2"><button class="bt" data-a="eq-copier" data-v="${esc(C)}">Copier le code</button></div><p class="nt">Ton équipier se connecte avec Discord, puis tape ce code. Il voit ensuite toutes vos endurances.</p>`)}
    ${pn(24, 'direct', 'IA de l\'équipe', '', ia, '', true)}
    ${locaux.length ? pn(24, 'plan', 'Tes plannings, sur ce PC seulement', '', dt(['<Course', '<'], locaux.map((p) => `<tr><td class="l"><b>${esc(p.nom)}</b></td><td><button class="bt" data-a="eq" data-v="partager_plan:${esc(p.id)}">Partager avec l'équipe</button></td></tr>`), 'd6'), '', true) : ''}
    ${pn(24, 'liste', 'Questions à l\'IA', 'toute l\'équipe voit les mêmes réponses', questions.length ? `<div class="tl">${dt(['<Heure', '<Qui', '<Question', '<Réponse'], questions, 'd6')}</div>` : vide('Aucune question pour l\'instant.'), '', true)}
    ${champs}</div>
    <div class="lig2 compte">${Q.salles.length > 1 ? `<label for="eq-salle" class="lg">Équipe ouverte</label><select id="eq-salle" data-f="eq-salle">${Q.salles.map((x) => `<option value="${esc(x.id)}" ${x.id === S.id ? 'selected' : ''}>${esc(x.nom)}</option>`).join('')}</select>` : ''}<button class="bt" data-a="eq-sur" data-v="quitter">Quitter cette équipe</button></div>${compte}`;
}
// Les endurances : avec une équipe, chacune a son salon, c'est-à-dire son tableau, le même sur tous les PC.
const dansSalon = (Q, id) => (Q?.salle ? Q.membres.filter((m) => m.en_ligne && m.salon === id) : []);
function nosEndurances(Q) {
  const nous = !!Q?.salle, L = E.plans.filter((P) => !solo(P)), venir = parDate(L.filter((P) => !finie(P) || enCours(P))), sans = jamaisRoulees(L), roulees = E.sessions.filter((s) => s.course && planDe(s) && !solo(planDe(s)));
  const T = [...TP, '<Pilotes', ...(nous ? ['<Dans le salon'] : []), ''];
  const ligneE = (P) => { const M = dansSalon(Q, P.id); return ligneP(P, `<td class="l lib">${esc(P.pil.join(', '))}</td>${nous ? `<td class="l lib">${M.length ? M.map((m) => esc(m.nom)).join(', ') : '<span class="nd">Personne</span>'}</td>` : ''}<td><button class="bt plein" data-a="ouvrir-plan" data-v="${esc(P.id)}">${!nous ? 'Ouvrir' : M.length ? 'Rejoindre le salon' : 'Ouvrir le salon'}</button></td>`); };
  return (E.direct && directEquipe() ? courseEnCours() : '')
    + pn(24, 'plan', nous ? 'Nos endurances' : 'Tes endurances', nous ? 'chaque endurance a son salon : le même tableau pour toute l\'équipe' : 'sur ce PC seulement, tant que tu n\'as pas d\'équipe', venir.length ? dt(T, venir.map(ligneE), 'd6') : vide('Aucune endurance à préparer pour l\'instant.'), '<button class="bt" data-a="nouvelle" data-v="equipe">+ Nouvelle endurance</button>', true)
    + (roulees.length ? pn(24, 'podium', 'Endurances passées', 'touche une course pour la revoir', dt(TS, roulees.map(ligneS), 'd6'), '', true) : '')
    + (sans.length ? pn(24, 'plan', 'Préparées, jamais enregistrées', 'le jour est passé, l\'appli n\'a pas roulé avec', dt(T, sans.map(ligneE), 'd6'), '', true) : '');
}
// En haut de l'endurance ouverte : qui regarde ce tableau en ce moment. Les autres PC savent ainsi dans quel salon je suis.
const salonOuvert = () => (E.mode === 'equipe' && ['preparer', 'direct', 'revoir'].includes(page) && eq()?.salle && !solo(plan()) ? plan()?.id ?? null : null);
function barreSalon() {
  const Q = eq(), id = salonOuvert(), z = $('salon'), dit = JSON.stringify([Q?.salle?.id, id]);
  if (Q?.salle && EQ.salon !== dit) { EQ.salon = dit; pont().equipe('salon', id); }
  cacher(z, !id || enModif()); if (z.hidden) { z.dataset.cle = ''; return; }
  const M = Q.membres.filter((m) => m.moi || (m.en_ligne && m.salon === id)), autre = page === 'preparer' ? (courseConnue() ? ['direct', 'Voir le direct'] : null) : page === 'direct' ? ['preparer', 'Voir le plan'] : null, cle = JSON.stringify([id, M.map((m) => m.nom), autre, Q.salle.code]);
  if (z.dataset.cle === cle) return; z.dataset.cle = cle;
  z.innerHTML = `<b>Salon ouvert</b><span>${M.map((m) => `<em><i class="pt"></i>${esc(m.nom)}${m.moi ? ' (toi)' : ''}</em>`).join('')}</span><small>Tout le monde voit ce tableau. Ce que l'un change, les autres le voient.</small><div>${autre ? `<button class="bt" data-a="salon-page" data-v="${autre[0]}">${autre[1]}</button>` : ''}<button class="bt" data-a="eq-copier" data-v="${esc(Q.salle.code)}">Copier le code d'invitation</button></div>`;
}
async function agirEquipe(action, valeur) {
  if (EQ.occupe) return; EQ.occupe = true; EQ.msg = '';
  if (page === 'equipe' && !enSaisie()) rendre();
  const r = await pont().equipe(action, valeur ?? null); EQ.occupe = false; EQ.msg = r || ''; await lire();
  if (!r && page === 'equipe') document.activeElement?.blur(); // le champ rempli ne doit plus retenir la page
  if (page === 'equipe') rendre();
}
const ACT_EQUIPE = {
  'salon-page'(v) { aller(v, 'equipe'); },
  eq(v) { const [a, x] = v.split(':'), champ = { creer: 'eq-nom', rejoindre: 'eq-code' }[a]; agirEquipe(a, champ ? $(champ).value : x); },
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
