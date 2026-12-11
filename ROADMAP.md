# Feuille de route : un vrai ingénieur de course

But : que l'ingénieur sache tout ce que le pilote voit dans sa voiture (et plus), l'analyse comme un
ingénieur d'endurance, et réponde en moins de 3 secondes, en français, à la radio.

Repères : Simulator Controller (assistant « Race Engineer », très complet mais lourd à configurer,
surtout en anglais), CrewChief (annonces automatiques très bien rodées, phrases fixes), TinyPedal
(référence pour lire LMU : mémoire partagée + API web locale du jeu).

## Fait en V0.4

**Télémétrie**
- Lecteur LMU enrichi : secteurs (dernier tour, meilleur tour, tour en cours) de TOUTES les voitures,
  distance dans le tour et vitesse de chaque voiture, état des stands, pénalités, statut ; pour toi :
  pédales, delta, limiteur, températures interne et carcasse des pneus, carto, TC, ABS, anti-roulis,
  régénération, énergie virtuelle, batterie, dégâts (zones de carrosserie, chocs, crevaisons, roues).
- API web locale du jeu (port 6397, facultative) : dégâts aéro et suspension en %, usure des freins,
  durée d'arrêt estimée et temps de réparation, menu des stands, prévisions météo.
- Suivi de course en tâche de fond (10 lectures/s) : chaque tour (temps, secteurs, conso essence et
  énergie, usure par pneu, tour propre ou non), relais, ravitaillements, pneus neufs, tours de toutes
  les voitures, durée des relais des rivaux.
- Points de passage tous les 50 m pour chaque voiture + virages détectés automatiquement sur ta
  courbe de vitesse : où tu gagnes / perds du temps face à la voiture devant, au plus rapide de ta
  classe et à ton meilleur tour.
- Historique enregistré sur le disque (un fichier par session, dossier des réglages > historique).

**Analyses calculées en Python (justes, et l'IA n'a plus à calculer)**
- Conso moyenne sur 3 tours (hors tours aux stands / sous jaune), min/max, autonomie essence et
  énergie, ressource limitante, dernier tour possible.
- Stratégie : tours avant l'arrivée, arrêts nécessaires, économie pour un tour de plus sur le relais
  et pour un arrêt de moins (avec avis : facile / lift and coast / difficile), fenêtre du dernier
  arrêt, quantité à remettre pour finir.
- Pneus : usure par tour, usure projetée en fin de relais et de double relais, températures
  intérieur/centre/extérieur avec indices de pression/carrossage, écart à la température optimale.
- Rivaux : écart, rythme comparé sur les mêmes tours, rattrapage en nombre de tours, tours depuis
  leur arrêt et longueur habituelle de leurs relais.

**IA**
- Tableau de bord compact en texte (deux à trois fois moins long que le JSON d'avant).
- Consignes d'ingénieur de course : réponse d'abord, 30 mots maximum, une action concrète,
  chiffres faciles à dire, quoi regarder pour chaque sujet, exemples de ton.
- Latence : une session Claude Code neuve et déjà ouverte par question (requête petite et
  constante), réflexion coupée sur Haiku avec la clé API, réponses courtes, journal qui affiche le
  délai avant le premier mot et avant la voix.

**Annonces automatiques (style CrewChief)**, réglables (aucune / critiques / importantes / toutes) :
carburant et énergie (3, 2 tours, « box ce tour »), drapeaux (jaune, FCY, rouge, bleu), chocs,
crevaison, surchauffe, pénalité, limites de piste, pluie, fin de course, arrêts des rivaux proches,
voiture derrière dans la seconde, gain ou perte de place.

**Fausse course réaliste** : temps réel, 22 voitures en 3 classes, circuit type Le Mans avec virages,
arrêts aux stands, énergie virtuelle, pneus, contacts rares, jaunes et FCY ; le début de course est
rejoué en accéléré pour que l'ingénieur ait déjà un historique.

## Fait en V0.5.1 : moins de jetons, même intelligence

- Briefing permanent d'environ 150 jetons (position, rythme, autonomie, pneus, rivaux, dégâts,
  derniers événements), toujours envoyé.
- Tri par sujet de la question (carburant, pneus, rythme, rivaux, dégâts, météo, voiture) : seul le
  détail utile est ajouté. Question générale ou inconnue : tableau complet, par sécurité.
- Mesure : environ 2 900 jetons par question avant (consignes 1 300 + tableau 1 600),
  1 500 à 2 400 maintenant. Le journal affiche l'estimation à chaque réponse.
- L'analyse continue (10 fois par seconde) et les annonces automatiques tournent sur ton PC et ne
  consomment aucun jeton : Claude n'est appelé que quand tu poses une question.

## V0.6 : un ingénieur expert de LMU, qui parle comme à la radio
- Savoir LMU (`ingenieur/connaissances.py`) : énergie virtuelle (Hypercar et LMGT3, stop-and-go de 100 s à 0 %), rapport carburant, hybrides LMH et LMDh, pneus et trains limités, pluie, multiclasse et drapeaux bleus, limites de piste, départ, Full Course Yellow. Seules les fiches utiles à la question partent à Claude (environ 100 à 450 jetons).
- Pneus pluie : plus rapides que les slicks dès environ 5 % d'humidité moyenne de piste (retour du pilote ; aucun chiffre officiel trouvé). Réglable : `[telemetrie] seuil_pluie_pct = 5`.
- Enjeux selon la session (essais, qualification, course, warm-up), lus sur la première ligne du tableau de bord.
- Ton radio : 20 mots maximum par défaut, réponse exacte au nombre de tours demandé, repères en virages ou secteurs (jamais en kilomètres), prénom presque jamais (bloqué automatiquement s'il a été dit dans les 4 dernières réponses), pas de « je n'ai pas la donnée » à rallonge.
- À valider sur le PC : le seuil de pluie et le ton en vraie course.

## V0.9 : télémétrie complète pour les deux agents (muret, coach 50 Hz, stratège chiffré, mémoire longue), tout en local

Objectifs fixés et mesurés sur la fausse course (tests unitaires) :
- **V0.7 Muret** (`telemetrie/muret.py`) : essence (`mFuelFraction`, `mFuel`), énergie virtuelle, pneus,
  usure et dégâts de CHAQUE voiture, relevés à chaque passage sur la ligne. Conso par tour, autonomie,
  tour d'arrêt au plus tard, qui économise (−3 % de conso ou plus face aux autres), âge des pneus,
  pneus doublés, durée et perte de chaque arrêt des rivaux. Flux de la direction de course
  (`scoringStream`) : contacts, limites de piste et pénalités de tous. Objectif tenu : la voiture qui
  économise dans la fausse course est trouvée, sans faux positif.
- **V0.8 Coach** (`telemetrie/coach.py`, lecture à 50 Hz) : chaque virage en 4 phases (freinage, entrée,
  corde, sortie) avec la perte chiffrée par phase, blocages et patinage par roue, ABS et TC actifs,
  roue libre, trail braking, sous et survirage, sorties et limites par virage, effets en chaîne,
  tour théorique. Une seule priorité à la fois, seulement si l'erreur revient 3 tours sur 5.
  Lignes droites détectées en direct (gaz ≥ 90 %, volant ≤ 10 %, 1,5 s) : `suivi.ligne_droite()`.
  Objectifs tenus : chaque défaut simulé trouvé au bon virage et dans la bonne phase (20 graines sur 20),
  priorité = plus grosse perte à 0,005 s près, aucun conseil sur un tour isolé, 0,007 ms par échantillon.
- **V0.9 Stratège** (`telemetrie/strategie.py`) : perte aux stands mesurée (moi puis rivaux), trafic à la
  sortie des stands, undercut / overcut chiffrés, dégradation des pneus corrigée du carburant, doubler
  les pneus, opportunité FCY, projection des écarts jusqu'à l'arrivée, temps perdu dans le trafic,
  prochain dépassement et drapeau bleu (où, en virage), usure des freins projetée, coût d'un dégât,
  simulateur « et si » (`strategie.et_si(suivi, arret_au_tour=N)`).
- **V1.0 Mémoire** (`telemetrie/memoire_longue.py`, SQLite local) : références par voiture × circuit ×
  conditions, conso, dégradation, perte aux stands, habitudes du coach d'une session à l'autre, conso des
  rivaux, notes de circuit par distance, import des résultats XML de LMU, briefing d'avant-course.
- **Deux agents** : `construire_contexte(suivi, question, agent="strategie" | "ingenieur")`. Le stratège
  reçoit course, carburant, muret, calculs du stratège, météo, incidents ; l'ingénieur reçoit rythme,
  secteurs, virages, COACHING, pilotage par virage, pneus, voiture, dégâts. Chaque tableau fait moins de
  1 900 mots (au lieu d'un seul tableau de plus de 2 000).
## V0.6.1 : annonces d'incidents intelligentes
- `telemetrie/incidents.py` : repère les voitures arrêtées ou très lentes hors stands (plus de 2 s sous 40 km/h), les accrochages (plusieurs voitures au même endroit) et les abandons, puis les relie aux drapeaux jaunes et aux Full Course Yellow.
- Le lieu est toujours dit (« dans Arnage », « entre Mulsanne et Indianapolis », sinon « secteur 2 »). Si c'est la classe du pilote ou son rival direct, l'ingénieur nomme les voitures ; sinon, seulement « attention, drapeau jaune » et le lieu, sauf une voiture lente juste devant lui. Le détail complet part toujours dans le journal du tableau de bord.
- Le tout tourne en local, sans IA : ça marche pareil avec Claude, ChatGPT ou Gemini.

## V0.6.3 : réponses plus rapides et mieux ciblées
- Réponses immédiates, sans IA, aux questions simples (`ingenieur/reponses_rapides.py`) : essence, énergie, autonomie, position, écart devant ou derrière, temps et tours restants, nombre d'arrêts, dernier et meilleur tour, moyenne sur 3, 5 ou 10 tours, vitesse de pointe. Dès qu'il y a une décision, une comparaison, un secteur ou deux questions à la fois, c'est l'IA qui répond.
- La voix part dès la première virgule après 3 mots, sans attendre la fin de la phrase.
- Consignes : repérer le type de question (combien, comparé, où, décision, quand, pourquoi) et y répondre dans la bonne forme, respecter la portée (secteur par secteur, N tours), savoir dans quelle ligne du tableau chercher (écart par secteur, virages avec diagnostic de freinage, freins, fenêtre d'arrêt, coût d'un arrêt en places). Virages : « virage 10, Mulsanne », le nom seulement pour les virages célèbres.

## V0.8 : deux agents, le stratège et l'ingénieur

Objectifs fixés, et où on en est :
- [x] Deux IA briefées chacune sur son rôle (`ingenieur/agents.py`). **Stratège** : carburant, énergie, arrêts, météo et pneus pluie, rivaux, position, scénarios. **Ingénieur** : pilotage et coaching, pneus et freins en température, voiture, réglages, dégâts, sécurité. Une voix chacun (stratège : Vivienne par défaut). Réglage `[agents] mode = deux | ingenieur_seul`.
- [x] Routage automatique de chaque question : appel explicite (« stratège, … », « ingé, … »), sinon le sujet, sinon la suite de l'échange. 2e bouton du volant facultatif = stratège direct. Chaque agent sait ce que l'autre vient de dire.
- [x] Annonces réparties : carburant, arrêts, météo, rivaux = stratège ; drapeaux, dégâts, pénalités, limites, voiture = ingénieur. L'analyse continue choisit aussi qui parle (« priorité|S ou I|message »).
- [x] Radio en ligne droite seulement, sauf urgence (`ingenieur/cadence.py`, idée de LMU Engineer) : accélérateur à fond, pas de frein, plus de 150 km/h depuis 1,5 s ; 10 messages par tour au plus (`[annonces] max_par_tour`) ; une annonce trop vieille est oubliée.
- [x] Scénarios « et si… » chiffrés en local pour le stratège (`ingenieur/scenarios.py`, idée du Race Strategist de Simulator Controller) : box ce tour (places perdues, qui passe devant), rester dehors (fin de fenêtre), arrêt sous Full Course Yellow, doubler les pneus, un tour de plus, un arrêt de moins, arrêts estimés des rivaux et undercut / overcut.
- [x] Débrief local, sans IA (`ingenieur/debrief.py`, idées de LMU Engineer, Track Titan, Coach Dave Delta) : dis « débrief » ou attends la fin de session. Note sur 100, tour théorique, régularité, les 3 virages où tu perds le plus sur la session, UN objectif chiffré. Gardé dans le dossier historique.
- [x] Coaching seulement quand une erreur se répète (même virage, 3 tours sur 4, au moins 15 centièmes), un seul conseil à la fois.
- [x] Fiches de savoir « symptôme → réglage » et « pilotage en 4 phases » (freinage, entrée, milieu, sortie ; trail braking, blocages, patinage), envoyées seulement à l'ingénieur.
- [x] V0.9.1 : les conseils de pilotage viennent du coach du suivi (une cause à la fois, 4 phases, « c'est mieux au virage 10 » quand c'est corrigé), dits par l'ingénieur (même règle que les autres annonces : plus d'attente de ligne droite par défaut) ; le débrief prend le tour théorique et les virages du coach ; les scénarios du stratège ne répètent plus les calculs du stratège avancé.
- [ ] À valider en vrai : le routage sur tes vraies questions, la détection de ligne droite dans LMU, le débrief sur un vrai relais.

## À valider sur ton PC (impossible à tester sans le jeu)

- [ ] Lecture des nouvelles valeurs dans LMU : secteurs des autres voitures, dégâts, énergie.
- [ ] API web du jeu (port 6397) : dégâts aéro/suspension, freins, prévisions.
- [ ] Sens de l'usure des pneus (1 = neuf ?) et ordre des zones de carrosserie.
- [ ] Seuil de « choc » (force) à ajuster.
- [ ] Carburant, énergie et usure des AUTRES voitures (TinyPedal les lit ; à confirmer dans LMU).
- [ ] Format du flux de résultats (`scoringStream`) et dossier des résultats XML.
- [ ] Lecture 50 Hz : signe des glisses de roue, codes de surface, rayon des roues (coach).
- [ ] Délai réel avant la voix avec Haiku 5.5 et avec Sonnet 5.5 (affiché dans le journal).

## Prochaines étapes

### V0.5 : encore plus rapide
- Réponses instantanées sans IA pour les questions simples (« combien de tours d'essence »,
  « écart devant », « dernier tour ») : réponse en moins d'une seconde, l'IA garde le reste.
- Accusé de réception immédiat (« Reçu, je regarde ») si l'IA tarde plus de 2 s.
- Choix automatique : Haiku pour la radio, Sonnet pour les analyses longues (débrief).
- Voix lue en continu pendant la synthèse (premier son encore plus tôt).

### V0.6 : l'ingénieur qui connaît le circuit et la voiture
- Noms des virages par circuit (Le Mans : Tertre Rouge, Mulsanne, Arnage, Porsche...), recalés
  automatiquement sur les virages détectés.
- Mémoire entre les sessions : tes références par circuit et voiture (meilleur tour, conso, usure),
  comparées aux essais précédents.
- Météo : prévoir l'arrivée de la pluie et le bon tour pour passer en pneus pluie.
- Lecture du menu des stands (essence et énergie prévues) et conseil de réglage du ravitaillement.

### V0.7 : stratégie de course complète
- Simulation de la fin de course : plusieurs stratégies comparées (un arrêt de moins, double relais
  pneus, undercut / overcut sur le rival direct), avec le temps gagné ou perdu.
- Prévision de la position à la sortie des stands (dans quel trafic tu ressors).
- Analyse des rivaux : quand ils doivent s'arrêter, menace d'undercut.
- Débrief d'après-course à partir de l'historique enregistré (rythme, régularité, conso, virages).

### Plus tard
- Conversation sans bouton (mot d'activation) en option.
- Autres jeux (rFactor 2, ACC, iRacing) grâce à une source par jeu.
- Coach pilotage : freinages, vitesse mini, trajectoires virage par virage, sur plusieurs tours.
