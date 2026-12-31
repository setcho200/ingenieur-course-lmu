// Courses, en solo : partir tout de suite, préparer une course comme un projet, revoir les anciennes. Les endurances sont
// avec l'équipe (equipe.js). Une course préparée seul porte « solo » : elle reste sur ce PC, même avec une équipe ouverte.
'use strict';
const nomCircuit = (cle) => E.circuits.find((c) => c[0] === cle)?.[1];
const depart = (P) => (P.jour ? new Date(`${P.jour}T${String(P.h0).padStart(2, '0')}:00`).getTime() : null);
const finie = (P) => P.jour && depart(P) + P.T * 3.6e6 < Date.now();
const ceJour = (P, t) => t > depart(P) - 4.32e7 && t < depart(P) + P.T * 3.6e6;         // du matin du départ à l'arrivée
const solo = (P) => !!P?.solo;
const plansDe = (circuit) => E.plans.filter((P) => nomCircuit(P.circuit) === circuit);
const enduranceDe = (circuit) => plansDe(circuit).filter((P) => !solo(P)).at(-1);         // le même choix que Python : la plus récente, jamais une course solo
const planActif = (circuit) => (E.mode === 'solo' ? plansDe(circuit).filter(solo).at(-1) : null) ?? enduranceDe(circuit) ?? (E.mode === 'equipe' ? undefined : plansDe(circuit).at(-1));
const enCours = (P) => !!memeCourse(P) && enduranceDe(E.direct.circuit) === P && (!P.jour || ceJour(P, Date.now()));
const quand = (s) => new Date((s.date || '').replace(' ', 'T')).getTime();
const planDe = (s) => { const L = plansDe(s.circuit).filter((P) => P.jour && ceJour(P, quand(s))); return L.filter((P) => !solo(P)).at(-1) ?? L.at(-1); }; // roulée ce jour-là
const JOUR = (j) => { const [a, m, d] = j.split('-'); return `${+d}/${m}/${a}`; };

const TS = ['<Circuit', '<Session', '<Date', 'Tours', 'Résultat'], TP = ['<Course', '<Jour', 'Départ', 'Durée'];
const ligneS = (s) => { const P = s.course && planDe(s); return `<tr tabindex="0" data-a="ouvrir-session" data-v="${esc(s.id)}"><td class="l"><b>${esc(P ? P.nom : s.circuit)}</b>${s.simulation ? ' <span class="sou">fausse course</span>' : ''}</td>${td(esc(s.type), 'l')}${td(jour(s.date), 'l')}${td(s.tours)}${s.course ? td(s.position ? 'P' + s.position : null) : ''}</tr>`; };
const ligneP = (P, fin) => `<tr tabindex="0" data-a="ouvrir-plan" data-v="${esc(P.id)}"><td class="l"><b>${esc(P.nom)}</b></td>${td(P.jour ? JOUR(P.jour) : 'À fixer', 'l')}${td(hh(P.h0, 0))}${td(duree(P.T))}${fin}</tr>`;
const parDate = (L) => [...L].sort((a, b) => (depart(a) ?? 1e15) - (depart(b) ?? 1e15));
const jamaisRoulees = (L) => L.filter((P) => finie(P) && !enCours(P) && !E.sessions.some((s) => s.course && planDe(s) === P));
// La course en cours s'affiche avec l'équipe si c'est votre endurance, ou si elle vient du PC d'un équipier ; sinon dans Courses.
const directEquipe = () => { const D = E.direct, P = D && enduranceDe(D.circuit); return !!D && ((!!D.source && !D.source.moi) || (!!P && enCours(P))); };
const courseEnCours = () => { const D = E.direct; return pn(24, 'direct', 'En piste maintenant', 'touche la ligne pour ouvrir le direct', dt(['<Circuit', '<Classe', 'Position', 'Tour', 'Reste', '<Au volant', '<Planning'], [`<tr tabindex="0" data-a="ouvrir-direct"><td class="l"><b>${esc(D.circuit)}</b>${D.simulation ? ' <span class="sou">fausse course</span>' : D.course ? '' : ' <span class="sou">essais</span>'}</td>${td(esc(D.classe), 'l')}${td(su(D.position, (p) => 'P' + p))}${td(D.tour)}${td(D.duree_h ? duree(Math.max(0, D.duree_h - D.ecoule_h)) : null)}${td(esc(D.pilote), 'l')}${td(esc(enduranceDe(D.circuit)?.nom || 'Aucun'), 'l')}</tr>`], 'd6'), '', true); };
function pageSolo() {
  const S = E.plans.filter(solo), venir = parDate(S.filter((P) => !finie(P))), sans = jamaisRoulees(S), voiture = (P) => `<td class="l lib">${esc(P.voiture) || ND}</td>`;
  const C = E.sessions.filter((s) => s.course && !(planDe(s) && !solo(planDe(s)))), A = E.sessions.filter((s) => !s.course), porte = (icone, titre, dit, boutons) => pn(12, icone, titre, '', `<p class="nt grand">${dit}</p><div class="lig2">${boutons}</div>`);
  return `<div class="gr">${porte('direct', 'Rouler maintenant', 'Pars tout de suite, sans rien préparer. Chaque tour est enregistré, et la course se range en bas de cette page.', '<button class="go" data-a="partir">Prendre la piste</button><button class="sec" data-go="course">Voir le direct et la stratégie</button>')}
    ${porte('plan', 'Préparer une course', 'Choisis le circuit, la durée et le jour. Le plan reste ici comme un projet : tu y reviens quand tu veux, et tes essais le mettent à jour.', '<button class="go" data-a="nouvelle" data-v="solo">Créer un plan</button>')}
    ${E.direct && !directEquipe() ? courseEnCours() : ''}
    ${pn(24, 'plan', 'Mes courses en préparation', venir.length ? 'touche une course pour ouvrir son plan' : '', venir.length ? dt([...TP, '<Voiture'], venir.map((P) => ligneP(P, voiture(P))), 'd6') : vide('Aucune course en préparation.'), '', true)}
    ${pn(24, 'podium', 'Mes courses passées', C.length ? 'touche une course pour la revoir tour par tour' : '', C.length ? dt(TS, C.map(ligneS), 'd6') : vide('Aucune course enregistrée.<br>Chaque course roulée avec l\'appli allumée apparaîtra ici.'), '', true)}
    ${sans.length ? pn(24, 'plan', 'Préparées, jamais enregistrées', 'le jour est passé, l\'appli n\'a pas roulé avec', dt([...TP, '<Voiture'], sans.map((P) => ligneP(P, voiture(P))), 'd6'), '', true) : ''}
    ${A.length ? pn(24, 'courbe', 'Mes essais et qualifications', 'touche une ligne pour ouvrir ses dashboards', dt(TS.slice(0, -1), A.map(ligneS), 'd6'), '', true) : ''}</div>`;
}
async function chargerCourses() { E.sessions = await pont().sessions(); E.direct = courseConnue() ? await pont().direct() : null; }
const ACT_COURSES = {
  nouvelle(v) { // en équipe, les équipiers sont déjà inscrits comme pilotes
    E.mode = v; const Q = v === 'equipe' && eq(); E.fiche.pil = Q?.salle ? [...new Set(Q.membres.map((m) => m.nom.slice(0, 16)))].slice(0, 6) : v === 'solo' ? [(eq()?.nom || 'Toi').slice(0, 16)] : []; aller('creer');
  },
  partir() { E.mode = 'course'; if (etat.radio !== 'arret') aller('course'); else ACT.rouler().then(() => page === 'solo' && aller('course')); } , // s'il manque un réglage, le bandeau du direct le dit
  'ouvrir-plan'(id) { E.i = E.plans.findIndex((P) => P.id === id); if (E.i >= 0) aller('preparer'); },
  'ouvrir-direct'() { aller('direct', directEquipe() ? 'equipe' : 'course'); },
  'ouvrir-session'(id) { if (id !== E.revId) { E.revId = id; E.rev = null; E.foc = 0; E.filtre = null; } const s = E.sessions.find((x) => x.id === id), P = s?.course && planDe(s); aller('revoir', P && !solo(P) ? 'equipe' : 'solo'); },
};
