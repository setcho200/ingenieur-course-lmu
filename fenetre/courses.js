// Endurance : les courses préparées, rangées par moment (à venir, en cours, passées). Historique : toutes les sessions
// roulées avec l'appli, préparées ou non. Ouvrir une course mène à ses dashboards.
'use strict';
const nomCircuit = (cle) => E.circuits.find((c) => c[0] === cle)?.[1];
const depart = (P) => (P.jour ? new Date(`${P.jour}T${String(P.h0).padStart(2, '0')}:00`).getTime() : null);
const finie = (P) => P.jour && depart(P) + P.T * 3.6e6 < Date.now();
const ceJour = (P, t) => t > depart(P) - 4.32e7 && t < depart(P) + P.T * 3.6e6;         // du matin du départ à l'arrivée
const enCours = (P) => !!memeCourse(P) && plansDe(E.direct.circuit).at(-1) === P && (!P.jour || ceJour(P, Date.now())); // le même choix que Python : le plus récent
const solo = (P) => !!P.solo;
const plansDe = (circuit) => E.plans.filter((P) => nomCircuit(P.circuit) === circuit);
const quand = (s) => new Date((s.date || '').replace(' ', 'T')).getTime();
const planDe = (s) => plansDe(s.circuit).filter((P) => P.jour && ceJour(P, quand(s))).at(-1); // roulée ce jour-là
const JOUR = (j) => { const [a, m, d] = j.split('-'); return `${+d}/${m}/${a}`; };

const TS = ['<Circuit', '<Session', '<Date', 'Tours', 'Résultat'];
const ligneS = (s) => { const P = s.course && planDe(s); return `<tr tabindex="0" data-a="ouvrir-session" data-v="${esc(s.id)}"><td class="l"><b>${esc(P ? P.nom : s.circuit)}</b>${s.simulation ? ' <span class="sou">fausse course</span>' : ''}</td>${td(esc(s.type), 'l')}${td(jour(s.date), 'l')}${td(s.tours)}${td(s.course && s.position ? 'P' + s.position : null)}</tr>`; };
function pageHistorique() {
  const C = E.sessions.filter((s) => s.course), A = E.sessions.filter((s) => !s.course), liste = (icone, nom, L) => (L.length ? pn(24, icone, nom, 'touche une ligne pour ouvrir ses dashboards', dt(TS, L.map(ligneS), 'd6'), '', true) : '');
  return `<div class="gr">${liste('podium', 'Historique des courses', C) + liste('courbe', 'Essais et qualifications', A) || pn(24, 'revoir', 'Historique des courses', '', vide('Aucune course enregistrée.<br>Chaque session roulée avec l\'appli allumée apparaîtra ici, tour par tour.'), '', true)}</div>`;
}
// Courses, en solo : partir tout de suite, préparer une course comme un projet, revoir les anciennes. Tout sur une page.
const TP_ = ['<Course', '<Jour', 'Départ', 'Durée'];
const lignePlan = (P, fin = '') => `<tr tabindex="0" data-a="ouvrir-plan" data-v="${esc(P.id)}"><td class="l"><b>${esc(P.nom)}</b></td>${td(P.jour ? JOUR(P.jour) : 'À fixer', 'l')}${td(hh(P.h0, 0))}${td(P.T + ' h')}${fin}</tr>`;
const tri = (L) => [...L].sort((a, b) => (depart(a) ?? 1e15) - (depart(b) ?? 1e15));
const porte = (icone, titre, dit, bouton) => pn(12, icone, titre, '', `<p class="nt grand">${dit}</p><div class="lig2">${bouton}</div>`);
function pageSolo() {
  const venir = tri(E.plans.filter((P) => solo(P) && !finie(P))), equipe = (s) => { const P = planDe(s); return P && !solo(P); };
  const C = E.sessions.filter((s) => s.course && !equipe(s)), A = E.sessions.filter((s) => !s.course);
  return `<div class="gr">${porte('direct', 'Rouler maintenant', 'Pars tout de suite, sans rien préparer. Chaque tour est enregistré, et la course se range en bas de cette page.', '<button class="go" data-a="rouler">Prendre la piste</button>')}
    ${porte('plan', 'Préparer une course', 'Choisis le circuit, la durée et le jour. Le plan reste ici comme un projet : tu y reviens quand tu veux, et tes essais le mettent à jour.', '<button class="go" data-a="creer-solo">Créer un plan</button>')}
    ${pn(24, 'plan', 'Mes courses en préparation', 'touche une course pour ouvrir son plan', venir.length ? dt([...TP_, '<Voiture'], venir.map((P) => lignePlan(P, `<td class="l lib">${esc(P.voiture) || ND}</td>`)), 'd6') : vide('Aucune course en préparation.'), '', true)}
    ${pn(24, 'podium', 'Mes courses passées', 'touche une course pour la revoir tour par tour', C.length ? dt(TS, C.map(ligneS), 'd6') : vide('Aucune course enregistrée.'), '', true)}
    ${A.length ? pn(24, 'courbe', 'Mes essais', 'ils servent à calculer tes plans', dt(TS.slice(0, -1), A.map((s) => ligneS(s).replace(/<td[^>]*>(?:(?!<td).)*<\/tr>$/, '</tr>')), 'd6'), '', true) : ''}</div>`;
}
function pageCourses() {
  const venir = E.plans.filter((P) => !finie(P) && !enCours(P)).sort((a, b) => (depart(a) ?? 1e15) - (depart(b) ?? 1e15));
  const passe = E.sessions.filter((s) => s.course && planDe(s)), sans = E.plans.filter((P) => finie(P) && !enCours(P) && !passe.some((s) => planDe(s) === P)), D = E.direct, ici = E.onglet ?? (D ? 'cours' : 'venir');
  const O = [['venir', 'À venir', venir.length], ['cours', 'En cours', D ? 1 : 0], ['passees', 'Passées', passe.length + sans.length]];
  const ligneP = (P) => `<tr tabindex="0" data-a="ouvrir-plan" data-v="${esc(P.id)}"><td class="l"><b>${esc(P.nom)}</b></td>${td(P.jour ? JOUR(P.jour) : 'À fixer', 'l')}${td(hh(P.h0, 0))}${td(P.T + ' h')}${td(P.blocs.length)}<td class="l lib">${esc(P.pil.join(', '))}</td><td class="l lib">${esc(P.voiture) || ND}</td></tr>`;
  const TP = ['<Course', '<Jour', 'Départ', 'Durée', 'Relais', '<Équipe', '<Voiture'], neuve = '<button class="bt" data-go="creer">+ Nouvelle endurance</button>';
  const vues = {
    venir: () => pn(24, 'plan', 'Endurances à venir', 'touche une course pour ouvrir ses dashboards', venir.length ? dt(TP, venir.map(ligneP), 'd6') : vide('Aucune endurance à préparer pour l\'instant.<br><br><button class="go" data-go="creer">Créer une endurance</button>'), venir.length ? neuve : '', true),
    cours: () => pn(24, 'direct', 'Course en cours', D ? 'touche-la pour ouvrir ses dashboards' : '', D ? dt(['<Circuit', '<Classe', 'Position', 'Tour', 'Reste', '<Au volant', '<Planning'], [`<tr tabindex="0" data-a="ouvrir-direct"><td class="l"><b>${esc(D.circuit)}</b>${D.simulation ? ' <span class="sou">fausse course</span>' : D.course ? '' : ' <span class="sou">essais</span>'}</td>${td(esc(D.classe), 'l')}${td(su(D.position, (p) => 'P' + p))}${td(D.tour)}${td(D.duree_h ? duree(Math.max(0, D.duree_h - D.ecoule_h)) : null)}${td(esc(D.pilote), 'l')}${td(esc(plansDe(D.circuit).at(-1)?.nom || 'Aucun'), 'l')}</tr>`], 'd6')
      : vide(etat?.suivi ? 'J\'écoute le jeu. La course apparaît ici dès que la voiture est en piste.' : 'Je ne suis aucune course pour l\'instant.<br><br><button class="go" data-a="suivre">Suivre la course</button><br><br>Sans micro ni voix : parfait pour l\'équipe au muret.<br>Avec la voix, touche « Prendre la piste » dans Course.'), '', true),
    passees: () => (passe.length || sans.length ? '' : pn(24, 'revoir', 'Endurances passées', '', vide('Aucune endurance terminée.<br>Celles que tu prépares ici arriveront dans cet onglet.<br>Tout ce que tu roules est aussi dans l\'historique.<br><br><button class="bt" data-go="historique">Historique des courses</button>'), '', true))
      + (passe.length ? pn(24, 'podium', 'Endurances passées', 'touche une course pour ouvrir ses dashboards', dt(TS, passe.map(ligneS), 'd6'), '', true) : '')
      + (sans.length ? pn(24, 'plan', 'Préparées, jamais enregistrées', 'le jour est passé, l\'appli n\'a pas roulé avec', dt(TP, sans.map(ligneP), 'd6'), '', true) : ''),
  };
  return `<div class="moments" role="tablist">${O.map(([k, n, c]) => `<button role="tab" data-a="onglet" data-v="${k}" aria-selected="${k === ici}">${n}<small>${c}</small></button>`).join('')}</div><div class="gr">${vues[ici]()}</div>`;
}
async function chargerCourses() {
  E.sessions = await pont().sessions(); E.direct = courseConnue() ? await pont().direct() : null;
  E.onglet ??= E.direct ? 'cours' : 'venir';
}
const ACT_COURSES = {
  'creer-solo'() { E.solo = true; aller('creer'); },
  onglet(v) { E.onglet = v; $('page').scrollTop = 0; rendre(); },
  'ouvrir-plan'(id) { E.i = E.plans.findIndex((P) => P.id === id); E.salon = !solo(E.plans[E.i]); E.mode = E.salon ? 'equipe' : 'solo'; aller('preparer', E.mode); },
  'ouvrir-direct'() { aller('direct'); },
  'ouvrir-session'(id) { if (id !== E.revId) { E.revId = id; E.rev = null; E.foc = 0; E.filtre = null; } aller('revoir'); },
};
