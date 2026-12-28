// Les courses, rangées par moment : à venir (les plannings), en cours (ce que le jeu envoie), passées (les sessions
// enregistrées). Ouvrir une course mène à ses dashboards.
'use strict';
const nomCircuit = (cle) => E.circuits.find((c) => c[0] === cle)?.[1];
const depart = (P) => (P.jour ? new Date(`${P.jour}T${String(P.h0).padStart(2, '0')}:00`).getTime() : null);
const finie = (P) => P.jour && depart(P) + P.T * 3.6e6 < Date.now();
const ceJour = (P, t) => t > depart(P) - 4.32e7 && t < depart(P) + P.T * 3.6e6;         // du matin du départ à l'arrivée
const enCours = (P) => !!memeCourse(P) && plansDe(E.direct.circuit).at(-1) === P && (!P.jour || ceJour(P, Date.now())); // le même choix que Python : le plus récent
const plansDe = (circuit) => E.plans.filter((P) => nomCircuit(P.circuit) === circuit);
const quand = (s) => new Date((s.date || '').replace(' ', 'T')).getTime();
const planDe = (s) => plansDe(s.circuit).filter((P) => P.jour && ceJour(P, quand(s))).at(-1); // roulée ce jour-là
const JOUR = (j) => { const [a, m, d] = j.split('-'); return `${+d}/${m}/${a}`; };

function pageCourses() {
  const venir = E.plans.filter((P) => !finie(P) && !enCours(P)).sort((a, b) => (depart(a) ?? 1e15) - (depart(b) ?? 1e15));
  const passe = E.sessions, sans = E.plans.filter((P) => finie(P) && !enCours(P) && !passe.some((s) => s.course && planDe(s) === P)), D = E.direct, ici = E.onglet ?? (D ? 'cours' : 'venir');
  const O = [['venir', 'À venir', venir.length], ['cours', 'En cours', D ? 1 : 0], ['passees', 'Passées', passe.length + sans.length]];
  const ligneP = (P) => `<tr tabindex="0" data-a="ouvrir-plan" data-v="${esc(P.id)}"><td class="l"><b>${esc(P.nom)}</b></td>${td(P.jour ? JOUR(P.jour) : 'À fixer', 'l')}${td(hh(P.h0, 0))}${td(P.T + ' h')}${td(P.blocs.length)}<td class="l lib">${esc(P.pil.join(', '))}</td><td class="l lib">${esc(P.voiture) || ND}</td></tr>`;
  const TP = ['<Course', '<Jour', 'Départ', 'Durée', 'Relais', '<Équipe', '<Voiture'], neuve = '<button class="bt" data-go="creer">+ Nouvelle course</button>';
  const ligneS = (s) => { const P = s.course && planDe(s); return `<tr tabindex="0" data-a="ouvrir-session" data-v="${esc(s.id)}"><td class="l"><b>${esc(P ? P.nom : s.circuit)}</b>${s.simulation ? ' <span class="sou">fausse course</span>' : ''}</td>${td(esc(s.type), 'l')}${td(jour(s.date), 'l')}${td(s.tours)}${td(s.course && s.position ? 'P' + s.position : null)}</tr>`; };
  const TS = ['<Circuit', '<Session', '<Date', 'Tours', 'Résultat'], C = passe.filter((s) => s.course), A = passe.filter((s) => !s.course);
  const vues = {
    venir: () => pn(24, 'plan', 'Courses à venir', 'touche une course pour ouvrir ses dashboards', venir.length ? dt(TP, venir.map(ligneP), 'd6') : vide('Aucune course à préparer pour l\'instant.<br><br><button class="go" data-go="creer">Créer une course</button>'), venir.length ? neuve : '', true),
    cours: () => pn(24, 'direct', 'Course en cours', D ? 'touche-la pour ouvrir ses dashboards' : '', D ? dt(['<Circuit', '<Classe', 'Position', 'Tour', 'Reste', '<Au volant', '<Planning'], [`<tr tabindex="0" data-a="ouvrir-direct"><td class="l"><b>${esc(D.circuit)}</b>${D.simulation ? ' <span class="sou">fausse course</span>' : D.course ? '' : ' <span class="sou">essais</span>'}</td>${td(esc(D.classe), 'l')}${td(su(D.position, (p) => 'P' + p))}${td(D.tour)}${td(D.duree_h ? duree(Math.max(0, D.duree_h - D.ecoule_h)) : null)}${td(esc(D.pilote), 'l')}${td(esc(plansDe(D.circuit).at(-1)?.nom || 'Aucun'), 'l')}</tr>`], 'd6')
      : vide(etat?.suivi ? 'J\'écoute le jeu. La course apparaît ici dès que la voiture est en piste.' : 'Je ne suis aucune course pour l\'instant.<br><br><button class="go" data-a="suivre">Suivre la course</button><br><br>Sans micro ni voix : parfait pour l\'équipe au muret.<br>Avec la voix, touche « Prendre la piste » sur l\'accueil.'), '', true),
    passees: () => (C.length || sans.length || A.length ? '' : pn(24, 'revoir', 'Courses passées', '', vide('Aucune course enregistrée.<br>Chaque session roulée avec l\'appli allumée apparaîtra ici, tour par tour.'), '', true))
      + (C.length ? pn(24, 'podium', 'Courses passées', 'touche une course pour ouvrir ses dashboards', dt(TS, C.map(ligneS), 'd6'), '', true) : '')
      + (sans.length ? pn(24, 'plan', 'Préparées, jamais enregistrées', 'le jour est passé, l\'appli n\'a pas roulé avec', dt(TP, sans.map(ligneP), 'd6'), '', true) : '')
      + (A.length ? pn(24, 'courbe', 'Essais et qualifications', '', dt(TS, A.map(ligneS), 'd6'), '', true) : ''),
  };
  return `<div class="moments" role="tablist">${O.map(([k, n, c]) => `<button role="tab" data-a="onglet" data-v="${k}" aria-selected="${k === ici}">${n}<small>${c}</small></button>`).join('')}</div><div class="gr">${vues[ici]()}</div>`;
}
async function chargerCourses() {
  E.sessions = await pont().sessions(); E.direct = courseConnue() ? await pont().direct() : null;
  E.onglet ??= E.direct ? 'cours' : 'venir';
}
const ACT_COURSES = {
  onglet(v) { E.onglet = v; $('page').scrollTop = 0; rendre(); },
  'ouvrir-plan'(id) { E.i = E.plans.findIndex((P) => P.id === id); aller('preparer'); },
  'ouvrir-direct'() { aller('direct'); },
  'ouvrir-session'(id) { if (id !== E.revId) { E.revId = id; E.rev = null; E.foc = 0; E.filtre = null; } aller('revoir'); },
};
