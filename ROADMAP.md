# Feuille de route : un vrai ingénieur de course

Objectif : tu cours une vraie course d'endurance sans regarder un seul chiffre. Ton ingénieur te dit la
bonne chose, au bon moment, et il te connaît.

Version illustrée, à lire et à commenter : https://claude.ai/artifact/STtLzFFo429p6utvZJtufW

Repères : Simulator Controller (assistant « Race Engineer », très complet mais lourd à configurer,
surtout en anglais), CrewChief (annonces automatiques très bien rodées, phrases fixes), TinyPedal
(référence pour lire LMU : mémoire partagée + API web locale du jeu).

## La route : 7 étapes, chacune fermée par une preuve en piste

Une étape part d'un besoin du pilote. Tant que sa preuve manque, elle n'est pas finie, même si le code
est écrit. Les étapes peuvent avancer en parallèle, les preuves s'obtiennent dans l'ordre.

| Étape | Besoin | Preuve |
| --- | --- | --- |
| 1. Je le crois | Un seul chiffre faux et le pilote n'écoute plus | Une vraie course enregistrée et rejouée ; 50 chiffres comparés à l'écran du jeu, aucun faux |
| 2. Il me comprend | Une question floue attend un avis, pas un relevé | Sur 20 vraies questions, 16 réponses jugées « comme un humain » |
| 3. Il sait se taire | En bagarre ou en tour lancé, une phrase de trop gêne | Une heure de course, 9 annonces utiles sur 10 |
| 4. Il me connaît | Ne pas répéter ses préférences | 3 sessions de suite sans redire une consigne |
| 5. On a un plan | Courir vers un but, pas réagir | Mieux que la version actuelle sur des courses simulées identiques, puis une vraie course finie selon le plan annoncé, ou un plan B expliqué |
| 6. Il me fait progresser | Comprendre son résultat, savoir quoi travailler | Un objectif de débrief atteint en 3 sessions sur le même circuit |
| 7. Tout le monde le veut | Une appli reconnaissable, qui marche au premier lancement | 5 pilotes l'installent sans aide, 3 la relancent la semaine suivante |

### Étape 1 : fiabilité de la télémétrie
- [ ] Boîte noire : enregistrer les lectures complètes d'une session (10 Hz, et 50 Hz pour la voiture du
  pilote), et une source « rejeu » qui les redonne au suivi au même format que `lire()` et `lire_rapide()`.
- [ ] Confiance : chaque valeur utile porte son origine (mesurée, estimée, inconnue) et son âge.
- [ ] Fraîcheur : repérer un jeu figé ou fermé (temps de session qui n'avance plus, hors pause).
- [ ] Pannes visibles : une erreur de la lecture rapide du coach est comptée et signalée, plus avalée.
- [ ] Contrôle en 3 tours : vérifier seul les hypothèses de la section « À valider sur ton PC ».
- [ ] Annonces absurdes : « Voiture derrière à 0.0 seconde, défends. »

### Étape 2 : du chiffre au sens
- [ ] Situation : seul, bagarre, trafic, avant un arrêt, jaune, tour lancé, tour de sortie.
- [ ] Faits : 3 à 5 phrases avec leur conséquence et leur urgence, envoyées en premier à l'IA ; le détail
  chiffré seulement à la demande. Point de départ mesuré sur la fausse course (graine 3) : 90 nombres
  envoyés pour « Ça va les pneus ? », 437 pour « Comment je suis là ? ».
- [ ] Réponses qui commencent par le sens (fil « Rendre l'ingénieur humain et évolutif »).

### Étape 3 : le silence utile
- [ ] Filtre avant chaque annonce : est-ce que ça change ce que le pilote va faire ? Danger toujours dit.
- [ ] Regrouper ou reporter les messages mineurs. À décider avec le pilote : silence ou écart en bagarre.

### Étape 4 : la mémoire du pilote
- [ ] Préférences retenues pendant et après la session, visibles et effaçables.
- [ ] Profil : points forts, erreurs habituelles, ce qui le motive.

### Étape 5 : l'objectif et le plan
- [ ] Objectif dit avant le départ, découpé en étapes de course, avec un plan B.
- [x] Décision d'arrêt aux stands jugée sur des courses simulées complètes (`banc/courses.py`, `telemetrie/plan_course.py`).

### Étape 6 : l'après-course
- [ ] Lire l'enregistrement officiel de LMU (`UserData\Telemetry\*.duckdb`, réglage « Automatically Record
  Telemetry », jusqu'à 100 Hz) pour un débrief plus fin que la lecture en direct.
- [ ] Débrief : 3 moments clés, un seul objectif, repris au début de la session suivante.

### Étape 7 : l'appli de tout le monde
- [ ] Identité visuelle (fil « Donner une identité forte à l'appli »), en parallèle de tout le reste.
- [ ] Premier lancement guidé, puis essai par quelques pilotes.

### Paris, une fois les étapes indiquées réussies
- Rejouer sa vraie course avec une autre stratégie (1 et 5).
- Deviner le plan des rivaux avant qu'ils ne l'appliquent (1 et 5).
- Sentir la fatigue ou l'énervement à la régularité, et changer de ton (3 et 4).
- La saison à deux : souvenirs, revanches, objectifs (4 et 6).
- Conversation sans bouton, autres jeux.

## À valider sur ton PC (impossible à tester sans le jeu)

- [ ] Lecture des nouvelles valeurs dans LMU : secteurs des autres voitures, dégâts, énergie.
- [ ] API web du jeu (port 6397) : dégâts aéro/suspension, freins, prévisions.
- [ ] Sens de l'usure des pneus (1 = neuf ?) et ordre des zones de carrosserie.
- [ ] Seuil de « choc » (force) à ajuster.
- [ ] Carburant, énergie et usure des AUTRES voitures (TinyPedal les lit ; à confirmer dans LMU).
- [ ] Format du flux de résultats (`scoringStream`) et dossier des résultats XML.
- [ ] Lecture 50 Hz : signe des glisses de roue, codes de surface, rayon des roues (coach).
- [ ] Délai réel avant la voix avec Haiku 5.5 et avec Sonnet 5.5 (affiché dans le journal).

# Historique : ce qui est fait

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
- **Des essais à la course** (`telemetrie/acquis.py`) : la mémoire nourrit les calculs (autonomie, usure, plan, coût
  d'un arrêt) dès le départ, puis s'efface au troisième tour mesuré. Preuve : `python -m banc.essais --graines 5300-5339`.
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
