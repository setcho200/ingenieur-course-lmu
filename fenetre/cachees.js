// Ce que le jeu ne dit pas : « Toi ou la piste », « Où ça passe », « Dans trois tours » (calculés par l'appli, telemetrie/),
// et les trois tableaux lus par l'IA (ingenieur/tableaux_ia.py). Tous suivent la voiture choisie dans « Face à ton rival ».
'use strict';
const nb = (n, m) => `${n} ${m}${n > 1 ? 's' : ''}`;
const ou = (nom) => (/^la /.test(nom) ? 'dans ' : /^virages/.test(nom) ? 'aux ' : /^virage/.test(nom) ? 'au ' : 'à ') + nom;
const nomme = (R) => (R ? `n° ${esc(R.v.num || '–')} ${esc(R.v.nom)}${R.cote ? ', ' + R.cote : ''}` : '');

// ================================================================ calculés
function toiOuPiste(D) {
  const T = D.temoins, seul = T && T.eux == null;
  return pn(12, 'courbe', 'Toi ou la piste', T ? `ton rythme depuis le début du relais, face aux autres voitures` : '', !T ? manque('Il faut quatre tours propres dans ton relais : les autres voitures serviront de témoins.')
    : `<p class="fdit">${esc(T.dit)}</p>${gf('l-temoins', 190, 'Secondes perdues ou gagnées par tour, toi et les autres')}<p class="nt">Zéro : la moyenne des tours ${T.de} à ${T.a}. Plus haut : plus lent.${seul ? '' : ' Les autres : des voitures parties en même temps que toi, sans arrêt depuis.'}</p>`,
    T ? lg(KE[0], 'toi') + (T.l.some((x) => x[2] != null) ? lg(KE[1], 'les autres') : '') : '');
}
function ouCaPasse(D) {
  const S = D.passe, R = leRival(D); if (!D.course) return '';
  let duel = ''; // où ça passe ET où je suis net face à lui : l'endroit pour attaquer, ou à défendre
  if (S?.n >= 5 && R?.g && R.z.length === S.z.length) {
    const avant = R.v.p < D.position, i = S.z.map((n, k) => k).filter((k) => S.z[k] >= 2 && (avant ? R.g[k] > 0 : R.g[k] < 0)).sort((a, b) => S.z[b] - S.z[a])[0];
    duel = i == null ? `Face à la n° ${esc(R.v.num)} : aucun endroit où ça passe ne te donne ${avant ? 'l\'avantage' : 'du souci'}.`
      : avant ? `Pour passer la n° ${esc(R.v.num)} : ${ou(R.z[i][3])}, tu y gagnes ${fr(R.g[i], 2)} s par tour.` : `Méfie-toi de la n° ${esc(R.v.num)} ${ou(R.z[i][3])} : elle y gagne ${fr(-R.g[i], 2)} s par tour.`;
  }
  return pn(12, 'piste', 'Où ça passe', S?.n ? `${nb(S.n, 'dépassement')} dans ta classe, en piste` : '', !D.trace || !S ? manque('Le tracé s\'enregistre pendant ton premier tour complet.')
    : `<p class="fdit">${esc(S.dit)}${duel ? `<br><span class="duel">${duel}</span>` : ''}</p>${gf('l-passe', 300, 'Où les voitures de ta classe se dépassent')}<p class="nt">Un point : une place prise en piste, jamais pendant un arrêt.${S.moi[0] + S.moi[1] ? ` Toi : ${nb(S.moi[0], 'réussi')}, ${nb(S.moi[1], 'subi')}.` : ''}</p>`);
}
function dansTrois(D) {
  if (!D.course) return '';
  const S = D.dans3, R = leRival(D), V = R && S?.v[R.v.id], [bons, faits] = S?.juste || [0, 0];
  const corps = !S || !R ? manque('Il faut un tour complet derrière toi.') : R.v.tours || !V ? vide('Pas d\'écart à suivre avec cette voiture : elle n\'est pas dans ton tour.')
    : `<p class="fdit">${V.b ? esc(V.dit) : `La marge arrive bientôt : ${S.cas} cas observés sur les ${S.mini} qu'il faut.`}</p>${gf('l-dans3', 190, 'Écart avec cette voiture et fourchette à trois tours')}<p class="nt">Si personne ne s'arrête. La zone claire : 8 cas sur 10, d'après ${S.cas} écarts vus dans cette course.${faits ? ` Vérifié : ${bons} de mes ${faits} prévisions passées étaient bonnes.` : ''}</p>`;
  return pn(12, 'direct', 'Dans trois tours', nomme(R), `<div class="lig2">${choixRival(D)}</div>${corps}`);
}

// ================================================================ lus par l'IA
const chezMoi = (D) => !D.source || !!D.source.moi; // le tableau d'un équipier : on voit sa lecture, on ne la relance pas
function enteteIA(D, L) { // d'où ça vient, de quand ça date, et le bouton
  const age = L && D.tour - L.tour, lu = L ? `<span class="lu" title="Écrit par l'IA d'après tes chiffres : un avis, pas une mesure.">Lu par l'IA à ${esc(L.heure.replace(':', ' h '))}${age > 0 ? `, il y a ${nb(age, 'tour')}` : ''}</span>` : '';
  const S = etat?.lecture; if (!chezMoi(D) || !S?.ia) return lu;
  return `${lu}<button class="bt" data-a="lire-ia" title="Relit les trois tableaux de l'IA d'un coup" ${S.lit ? 'disabled' : ''}>${S.lit ? 'Je lis...' : 'Actualiser'}</button>`;
}
function sansIA(D, attend) { // ce qu'on montre tant qu'il n'y a pas de lecture
  const S = etat?.lecture;
  if (!chezMoi(D)) return vide('Pas encore de lecture sur le PC de ton équipier.');
  if (!S?.ia) return vide('Ce tableau est lu par l\'IA, et elle n\'est pas reliée.<br>Le reste du dashboard marche sans elle.<br><br><button class="bt" data-ouvrir="claude">Relier mon IA</button>');
  return vide(S.lit ? 'L\'IA lit tes chiffres...' : attend);
}
const piedIA = (D, x) => { const S = etat?.lecture, e = chezMoi(D) && S?.ia && S.erreur, r = D.ia?.retires; return `${e ? `<p class="nt al">Dernière lecture ratée : ${esc(e)}</p>` : ''}${x || r ? `<p class="nt">${x || ''}${r ? ` ${nb(r, 'phrase')} retirée${r > 1 ? 's' : ''} : un chiffre n'était pas dans tes données.` : ''}</p>` : ''}`; };
function preparent(D) {
  const R = leRival(D), I = D.ia?.rivaux, L = R && I?.v[R.v.id], [j, f, a] = I?.score || [0, 0, 0], K = ['#35e08a', '#ffb45e', '#4a7469'];
  const score = j + f + a ? `Ses paris : ${[j && nb(j, 'juste'), f && `${f} faux`, a && `${a} à vérifier`].filter(Boolean).join(', ')}.` : '';
  return pn(12, 'compare', 'Ce que prépare ton rival', nomme(R), `<div class="lig2">${choixRival(D)}</div>` + (!L ? sansIA(D, R ? `Appuie sur « Actualiser » : l'IA cherche ce que prépare la n° ${esc(R.v.num)}.` : 'Personne à lire dans ta classe.') + piedIA(D, score)
    : `<div class="hyps">${L.h.map(([, nom, n, t], i) => `<div><b>${esc(nom)}</b><i style="--n:${n}%;--k:${K[i]}"></i><strong>${n} %</strong>${t ? `<span>${esc(t)}</span>` : ''}</div>`).join('')}</div>${piedIA(D, `${L.h[0][0] === 'normal' ? 'Un avis de l\'IA, pas une mesure.' : 'La première ligne est un pari, vérifié tout seul quelques tours plus tard.'} ${score}`)}`), enteteIA(D, L && { ...I, tour: D.ia.rivaux.tour }), true);
}
function situation(D) {
  const L = D.ia?.situation, n = L?.conseil?.[0];
  return pn(12, 'direct', 'Ta situation', '', !L ? sansIA(D, 'Appuie sur « Actualiser » : l\'IA résume ta course et le choix à faire.') + piedIA(D)
    : `${L.titre ? `<p class="fdit ti">${esc(L.titre)}</p>` : ''}${L.points.length ? `<ul class="pts">${L.points.map((p) => `<li>${esc(p)}</li>`).join('')}</ul>` : ''}${L.choix.length ? dt(['<Le choix', '<Ce que ça rapporte', '<Ce que ça coûte'], L.choix.map(([o, p, c], i) => `<tr class="${i === n ? 'on' : ''}"><td class="l lib"><b>${esc(o)}</b></td><td class="l lib">${esc(p) || ND}</td><td class="l lib">${esc(c) || ND}</td></tr>`), 'txt') : ''}${n != null && L.choix[n] ? `<p class="cia">Son conseil : <b>${esc(L.choix[n][0])}</b>${L.conseil[1] ? '. ' + esc(L.conseil[1][0].toUpperCase() + L.conseil[1].slice(1)) : ''}</p>` : ''}${piedIA(D)}`, enteteIA(D, L), true);
}
function dernierRelais(D) {
  const I = D.ia, L = I?.relais, neuf = I?.fini != null && I.fini !== L?.num;
  return pn(12, 'revoir', 'Ton dernier relais', L ? `relais ${L.num}` : '', !L ? (I?.fini == null ? vide('Le bilan arrive à la fin de ton premier relais.') : sansIA(D, `Appuie sur « Actualiser » : l'IA fait le bilan du relais ${I.fini}.`)) + piedIA(D)
    : `${L.titre ? `<p class="fdit ti">${esc(L.titre)}</p>` : ''}<dl class="bil">${[['bien', 'Ce qui a marché'], ['perdu', 'Où le temps est parti'], ['suite', 'À changer au prochain']].filter(([k]) => L[k]).map(([k, t]) => `<div class="${k}"><dt>${t}</dt><dd>${esc(L[k])}</dd></div>`).join('')}</dl>${neuf ? `<p class="nt al">Le relais ${I.fini} est fini : appuie sur « Actualiser » pour son bilan.</p>` : ''}${piedIA(D)}`, enteteIA(D, L), true);
}
const cachees = (D) => preparent(D) + dansTrois(D) + situation(D) + toiOuPiste(D) + ouCaPasse(D) + dernierRelais(D);
const rivalChoisi = () => (E.direct && leRival(E.direct)?.v.id) ?? null;
const ACT_CACHEES = {
  async 'lire-ia'() { if (etat.lecture) etat.lecture.lit = true; rendre(); await pont().lire_tableaux(rivalChoisi()); },
};
function resumeCachees(D) { // pour l'assistant de la page
  const R = leRival(D), V = R && D.dans3?.v[R.v.id];
  return [D.temoins && `Toi ou la piste (son rythme face à celui des autres depuis le début du relais) : ${D.temoins.dit}`, D.passe?.n && `Où ça passe : ${D.passe.dit}`, V?.b && `Écart avec la n° ${R.v.num} : ${V.dit}`].filter(Boolean);
}

Object.assign(G, {
  'l-temoins'(w, h, n) {
    const T = E.direct.temoins, L = T.l, eux = L.filter((x) => x[2] != null), v = [0, ...L.map((x) => x[1]), ...eux.map((x) => x[2])], m = Math.max(0.3, (Math.max(...v) - Math.min(...v)) * 0.08), y = [Math.min(...v) - m, Math.max(...v) + m], X = [L[0][0], L.at(-1)[0]];
    const c = cadre(w, h, { x: X, y, ml: 52, yt: pas(...y, 4).map((t) => [t, sg(t) + ' s']), xt: pas(...X, 8).filter(Number.isInteger).map((t) => [t, 'T' + t]) });
    GS[n] = { c, tip: (t) => { const x = L.find((q) => q[0] === Math.round(t)); return x && `<b>Tour ${x[0]}</b><br>Toi : ${sg(x[1], 2)} s${x[2] == null ? '' : `<br>Les autres : ${sg(x[2], 2)} s<br>${nb(x[3], 'voiture')}`}`; } };
    const points = (P, k) => P.map(([a, b]) => `<circle cx="${c.X(a).toFixed(1)}" cy="${c.Y(b).toFixed(1)}" r="3" fill="${k}"/>`).join('');
    const A = eux.map((x) => [x[0], x[2]]), B = L.map((x) => [x[0], x[1]]);
    return c.s + `<path d="M${c.ml} ${c.Y(0).toFixed(1)}H${w - c.mr}" stroke="#7a9c91" stroke-dasharray="4 4"/>` + ligne(c, A, KE[1], { e: 2.5 }) + points(A, KE[1]) + ligne(c, B, KE[0], { e: 2.5 }) + points(B, KE[0]);
  },
  'l-dans3'(w, h, n) {
    const D = E.direct, V = D.dans3.v[leRival(D).v.id], L = V.l, [t0, e0] = L.at(-1), B = V.b ? [[e0, e0], ...V.b] : [], v = [0, ...L.map((x) => x[1]), ...B.flat()], m = Math.max(0.3, (Math.max(...v) - Math.min(...v)) * 0.1), y = [Math.min(...v) - m, Math.max(...v) + m], X = [L[0][0], t0 + 3];
    const c = cadre(w, h, { x: X, y, inv: 1, ml: 52, mr: V.b ? 58 : 10, yt: pas(...y, 4).map((t) => [t, t ? fr(Math.abs(t)) + ' s' : 'toi']), xt: pas(...X, 7).filter(Number.isInteger).map((t) => [t, 'T' + t]) });
    const dit = (x) => `${fr(Math.abs(x))} s ${x >= 0 ? 'derrière toi' : 'devant toi'}`, bout = V.b?.at(-1);
    GS[n] = { c, tip: (t) => { const k = Math.round(t), x = L.find((q) => q[0] === k), b = B[k - t0]; return x ? `<b>Tour ${k}</b><br>${dit(x[1])}` : b && `<b>Tour ${k}</b> (prévu)<br>de ${dit(b[0])}<br>à ${dit(b[1])}`; } };
    const zone = B.length ? `<path d="M${[...B.map((b, i) => [t0 + i, b[0]]), ...B.map((b, i) => [t0 + i, b[1]]).reverse()].map(([a, b]) => `${c.X(a).toFixed(1)} ${c.Y(b).toFixed(1)}`).join('L')}Z" fill="#c8ff5a" fill-opacity=".22" stroke="#c8ff5a" stroke-opacity=".6"/>` : '';
    return c.s + zone + `<path d="M${c.ml} ${c.Y(0).toFixed(1)}H${w - c.mr}" stroke="#eafff4" stroke-dasharray="4 4"/>` + vertical(c, t0, '#3a6b5f') + ligne(c, L, KE[1], { e: 2.5 }) + L.map(([a, b]) => `<circle cx="${c.X(a).toFixed(1)}" cy="${c.Y(b).toFixed(1)}" r="3" fill="${KE[1]}"/>`).join('')
      + (bout ? bout.map((b, i) => T_(w - c.mr + 5, c.Y(b) + (i ? 9 : 0), fr(Math.abs(b)) + ' s', 'start')).join('') : '');
  },
  'l-passe'(w, h) {
    const D = E.direct, S = D.passe, Z = D.face?.z || [], maxi = Math.max(...S.z, 1);
    const { f, svg } = carteMorceaux(D.trace, Z, w, h, (i) => (S.z[i] ? [`rgba(200,255,90,${(0.3 + 0.6 * S.z[i] / maxi).toFixed(2)})`, String(S.z[i]), KE[0]] : null));
    return svg.replace('<!--points-->', S.p.map((x) => { const [a, b] = f(x * D.trace.length); return `<circle cx="${a.toFixed(1)}" cy="${b.toFixed(1)}" r="4.5" fill="#c8ff5a" stroke="#0b1c1a" stroke-width="1.5"/>`; }).join(''));
  },
});
