"""Le savoir de l'ingénieur sur Le Mans Ultimate (LMU).

Ce que sait un vrai ingénieur d'endurance sans avoir besoin de la télémétrie : règles, classes,
énergie virtuelle, pneus, pluie, enjeux de chaque session. Pour économiser les jetons, on n'envoie
à Claude que les fiches utiles à la question (même tri par sujet que le tableau de bord), plus la
fiche de la session en cours (essais, qualification ou course).

Sources (déc. 2026) : guide officiel LMU (guide.lemansultimate.com : énergie virtuelle, catégorie
Hypercar, multiclasse, limites de piste, départs, réglages de week-end), traxion.gg et
simracingcockpit.gg (gestion de l'énergie), manuel de LMU Engineer (style radio), retours du pilote
en jeu (bascule pneus pluie). Les chiffres marqués « environ » sont des ordres de grandeur.
"""

import re

# Humidité moyenne de la piste (en %) à partir de laquelle le pneu pluie devient plus rapide que le
# slick dans LMU. Retour du pilote en jeu : dès environ 5 %. Réglable dans config.ini, même réglage
# que la télémétrie : [telemetrie] seuil_pluie_pct = 5
SEUIL_PNEUS_PLUIE_PCT = 5


def fiche_pluie(seuil=SEUIL_PNEUS_PLUIE_PCT):
    return f"""PLUIE ET PNEUS PLUIE (LMU)
- Le chiffre qui décide, c'est l'humidité de la PISTE (moyenne, mini, maxi), pas le pourcentage de pluie qui tombe ni la prévision.
- Dans LMU, le pneu pluie devient plus rapide que le slick dès environ {seuil} % d'humidité moyenne de piste. Au-dessus : pneus pluie. En dessous et piste qui sèche : slicks.
- Les mesures du jeu avancent par paliers (environ 5, 12, 40, 60 % d'humidité) : la piste peut sembler sèche puis passer le seuil d'un coup. Dès qu'il pleut vraiment, prépare le passage aux stands pour les pneus pluie sans attendre un chiffre intermédiaire.
- "Pluie en %" dans la télémétrie = la FORCE de la pluie qui tombe maintenant, pas une probabilité. Seul le "risque de pluie" des prévisions est une probabilité.
- Piste qui sèche avec les pneus pluie : ils surchauffent et s'usent vite ; repasse en slicks dès que l'humidité moyenne redescend sous {seuil} %.
- LMU n'a pas de trajectoire de pluie : on reste sur la trajectoire sèche, en évitant les flaques et les vibreurs mouillés. Freinages plus tôt, accélérations douces, contrôle de traction plus haut.
- Sous la pluie, pneus et freins refroidissent : ne t'alarme pas de températures plus basses.
- Prévisions : le jeu découpe la session en 5 blocs de même durée (0 à 20 %, 20 à 40 %, 40 à 60 %, 60 à 80 %, 80 à 100 %) avec un risque de pluie pour chacun ; on ne sait pas quand il pleut à l'intérieur du bloc. Un risque n'est pas une certitude : surveille l'humidité réelle.
- En ligne, la prévision affichée peut ne pas être celle du serveur : s'il pleut alors qu'elle annonce 0 %, elle ne vaut plus rien, seule la mesure compte."""


FICHES = {
    "carburant": """ÉNERGIE ET CARBURANT (LMU)
- L'énergie virtuelle (affichée NRG) est le budget d'énergie par relais imposé par le règlement WEC, en Hypercar ET en LMGT3. Pas d'énergie virtuelle en LMP2, LMP3, LMGTE ni sur la Camaro du Garage 56 : seulement l'essence.
- Énergie virtuelle à 0 % pendant un relais : stop-and-go de 100 secondes, puis 100 de plus à chaque récidive. C'est la pire chose qui puisse arriver : préviens tôt.
- À l'arrêt, le menu des stands demande un NIVEAU à atteindre (« VIRTUAL ENERGY 82 % » = tu repars à 82 %), pas une quantité à ajouter : donne toujours le niveau. Si le menu a une ligne « FUEL RATIO » (LMGT3, Hypercar), donne le ratio, jamais des litres : essence = énergie × ratio. Le rapport carburant (fuel ratio) dit combien de litres pour 1 % d'énergie ; trop d'essence n'apporte que du poids. Pour un ravitaillement court (splash), on baisse l'énergie à remettre, pas le rapport carburant.
- Économiser : lever le pied avant les gros freinages (lift and coast), passer les rapports plus tôt. Jusqu'à 2 % c'est facile, jusqu'à 5 % en lift and coast, au-delà ça coûte vraiment du temps.
- Box sous Full Course Yellow ou voiture de sécurité : l'arrêt coûte beaucoup moins de temps, c'est souvent le bon moment si la fenêtre est proche.""",

    "pneus": """PNEUS (LMU)
- Composés slicks : tendre (plus de grip, s'use vite, idéal de nuit ou piste froide), medium, dur (dure longtemps, moins de grip). Plus les pneus pluie.
- Nombre de trains limité en course : on fait souvent un double relais, parfois triple, avec le même train, et on peut ne changer que 2 pneus.
- Pas de couvertures chauffantes en WEC : le tour de sortie des stands est sur des pneus froids, il faut les monter en température (le tendre vers 75 degrés environ). Les Hypercars mettent plus longtemps à chauffer depuis la mise à jour 1.2.
- Un blocage de roue crée un plat qui reste sur le pneu. Usure plus forte avec la pluie qui sèche, les vibreurs et les glissades.
- Températures : un pneu nettement plus chaud que les autres = il travaille trop (glisse, carrossage) ; intérieur bien plus chaud que l'extérieur = trop de carrossage ou pression basse.
- Freins : en carbone (Hypercar, LMP2, Camaro du Garage 56) la bonne fenêtre est environ 400 à 800 degrés ; en acier (GT3) environ 300 à 750, avec des pointes normales vers 800 au bout des gros freinages. Batterie à 100 % = plus de récupération au freinage, freins plus chauds et blocages.""",

    "rythme": """RYTHME ET PILOTAGE
- Compare toujours sur plusieurs tours propres (sans arrêt, sans drapeau jaune, sans tour invalidé), jamais sur un tour isolé.
- Pour dire où il perd du temps, parle en virages (numéro ou nom) et en secteurs, avec l'écart en dixièmes et un conseil concret : point de freinage, vitesse mini, sortie, trajectoire.
- Tour idéal = somme de ses meilleurs secteurs : l'écart avec son meilleur tour dit ce qu'il peut encore gagner.
- Vitesse de pointe basse : sortie du virage précédent ratée, aspiration, réglage d'aileron, ou carto moteur ou batterie vide.""",

    "rivaux": """MULTICLASSE ET RIVAUX (LMU)
- Classes, de la plus rapide à la plus lente : Hypercar (LMH et LMDh), LMP2, LMP3, LMGTE, LMGT3 (la LMP3 est plus rapide que les GT dans les virages rapides). La Camaro du Garage 56 roule seule dans sa classe. Chaque classe fait sa propre course : seuls les rivaux de sa classe comptent pour le résultat.
- Drapeau bleu : conseillé, pas obligatoire. C'est la voiture la plus rapide qui doit dépasser proprement ; la plus lente garde une trajectoire prévisible sans freiner sur la trajectoire.
- Dépasser un GT3 : choisis l'endroit (ligne droite, sortie de virage lent), annonce les voitures lentes à l'approche d'une zone de freinage.
- Rival plus rapide derrière : en endurance, se battre trop longtemps coûte du temps et des pneus à tous les deux ; souvent mieux de le laisser passer proprement et de garder son rythme, sauf en fin de course ou s'il va s'arrêter bientôt.
- Rival qui roule depuis plus longtemps que toi sans s'arrêter : son arrêt approche.""",

    "degats": """DÉGÂTS (LMU)
- Aéro abîmé : perte en virages rapides et vitesse de pointe ; suspension touchée : la voiture tire d'un côté, pneus qui s'usent mal.
- FORCE MAJEURE, si elle est là, donne la perte mesurée et la décision déjà calculée : dis la décision, puis sa raison en quelques mots.
- La durée de réparation estimée par le jeu s'ajoute à l'arrêt. Petits dégâts aéro : souvent mieux d'attendre l'arrêt prévu. Suspension ou crevaison : rentrer tout de suite.
- Un pneu crevé ou arraché ne peut pas être remonté.""",

    "meteo": None,  # fiche_pluie(), qui dépend du seuil réglé

    "voiture": """VOITURE ET HYBRIDE (LMU)
- Puissance totale limitée à 500 kilowatts en Hypercar : l'électrique remplace une partie du moteur thermique, il n'ajoute rien. Il sert à consommer moins d'énergie.
- LMH (Toyota, Ferrari, Peugeot) : moteur électrique avant jusqu'à 200 kilowatts, quatre roues motrices au-dessus d'une certaine vitesse. LMDh (Porsche, Cadillac, BMW, Alpine, Lamborghini) : électrique arrière limité à 50 kilowatts.
- Carto moteur électrique haute = batterie qui se vide plus vite ; récupération haute = freinage plus fort et recharge plus rapide. Ne jamais laisser la batterie à 100 % (plus de récupération, blocages : l'arrière sur les LMH, l'avant sur les LMDh) ni rentrer aux stands batterie vide (certaines LMDh repartent à l'électrique).
- ABS seulement en LMGT3 (pas en Hypercar, LMP2, LMP3, LMGTE ni sur la Camaro du Garage 56). Contrôle de traction réglable : plus haut sous la pluie ou pneus usés.""",

    "regles": """RÈGLES ET PÉNALITÉS (LMU)
- Limites de piste : chaque sortie donne des points. Une grosse sortie (plus de 3 points) = drive-through direct ; le cumul au-delà du seuil de la course = drive-through ; une coupe énorme = stop-and-go. En essais et qualification, la sortie annule le tour (et le suivant si elle a lieu après le dernier gros freinage).
- Place gagnée hors piste : environ 15 secondes pour la rendre, sinon pénalité.
- Départ : tour de formation en file, sans zigzag ni dépassement, puis 60 kilomètres heure maximum avant le drapeau vert, sinon drive-through.
- Full Course Yellow : vitesse limitée pour tout le monde, interdiction de dépasser ; drapeau jaune local : pas de dépassement dans la zone.
- Énergie virtuelle à 0 % : stop-and-go de 100 secondes.
- Sortie des stands en coupant la ligne blanche : avertissement, ou drive-through en mode strict.""",

    "reglages": """SYMPTÔME → RÉGLAGE (LMU, garage)
Un seul changement à la fois, petit pas, et on juge sur plusieurs tours. D'abord vérifier pressions et températures des pneus avant de toucher au reste. Pour chaque symptôme, du plus efficace au plus fin :
- Sous-virage à l'entrée (la voiture ne tourne pas au freinage) : répartition de freinage un peu vers l'arrière, barre anti-roulis avant plus souple, aileron arrière moins chargé (ou avant plus), freinage moins appuyé en fin de freinage.
- Sous-virage au milieu du virage : barre avant plus souple ou arrière plus raide, plus de carrossage négatif avant, hauteur avant plus basse (plus d'appui avant).
- Sous-virage en sortie, à la remise des gaz : différentiel moins bloqué en accélération (puissance), ressorts arrière plus raides, remettre les gaz plus progressivement.
- Survirage à l'entrée (l'arrière part au freinage) : répartition de freinage vers l'avant, frein moteur ou récupération moins forte (récupération haute = arrière qui bloque sur les LMH), différentiel plus bloqué en décélération (coast).
- Survirage en sortie (patinage, l'arrière glisse à l'accélération) : contrôle de traction plus haut, différentiel plus ouvert en accélération, barre arrière plus souple, plus d'aileron arrière.
- Instable dans les virages rapides : plus d'aileron arrière, hauteur arrière plus basse (rake réduit).
- Instable ou qui saute sur les vibreurs et les bosses : amortisseurs rapides (fast bump) plus souples, ressorts plus souples, voiture un peu plus haute.
- Blocages de roues : répartition de freinage vers l'essieu qui ne bloque pas, pression de freinage un peu plus basse, ABS plus haut en GT3.
- Pneu trop chaud à l'intérieur : moins de carrossage ou pression un peu plus haute ; trop chaud au centre : pression trop haute ; aux bords : pression trop basse.
- Trop lent en ligne droite : moins d'aileron, si la voiture tient dans les virages rapides.
En course, seuls se changent depuis le volant : répartition de freinage, contrôle de traction, ABS (GT3), cartos moteur et hybride. Le reste attend le garage.""",

    "pilotage": """PILOTAGE ET COACHING (méthode des coachs pros)
Chaque virage a 4 phases : freinage, entrée (lâcher le frein en tournant), milieu (vitesse mini), sortie (remise des gaz). Trouve la phase où il perd, donne UNE consigne, chiffrée en dixièmes.
- Freinage : freiner fort tout de suite (pic de pression au début), puis relâcher progressivement en tournant (trail braking) ; ça charge l'avant et aide la voiture à tourner. Freiner plus tard ne sert à rien si la vitesse mini baisse.
- Vitesse mini plus basse que les rapides : il freine trop ou trop longtemps, ou sa trajectoire est trop serrée ; viser un freinage plus court et porter plus de vitesse au point de corde.
- Même vitesse mini mais perte après : remise des gaz trop tardive ou trop brutale ; ouvrir la trajectoire en sortie, remettre les gaz progressivement mais plus tôt. Une bonne sortie de virage lent vaut du temps sur toute la ligne droite suivante.
- Blocages : trop de pression en fin de freinage ou en tournant ; relâcher plus tôt, ou baisser la pression maximale.
- Patinage : remettre les gaz en ligne plus droite, monter le contrôle de traction d'un cran, rapport plus long en sortie de virage lent.
- Régularité avant vitesse : mêmes repères à chaque tour (panneaux, vibreurs). Un tour propre régulier rapporte plus en endurance qu'un tour record suivi d'une erreur.
- Ne corrige que les erreurs qui se répètent, une priorité à la fois, et dis aussi quand c'est bien.""",
}

SESSIONS = {
    "essais": """ENJEUX DE LA SESSION : ESSAIS
Pas de résultat en jeu : le but est d'apprendre. Aide-le à trouver le rythme, la régularité, les virages où il perd, la consommation par tour et l'usure des pneus pour préparer la course, et à valider les réglages. Pas de stratégie de course ni d'arrêts à gérer, sauf s'il le demande. Les tours hors limites sont annulés.""",
    "qualification": """ENJEUX DE LA SESSION : QUALIFICATION
Tout se joue sur un ou deux tours rapides. Parle de : position provisoire et écart à la pole de sa classe, delta en direct, secteurs où il peut gagner, pneus à monter en température dans le tour de lancement, trouver un trou dans le trafic. Un tour hors limites est annulé : préviens-le. Aucune stratégie d'arrêts ni d'économie d'énergie.""",
    "course": """ENJEUX DE LA SESSION : COURSE
Ce qui compte : la position dans sa classe, les écarts avec les rivaux de sa classe, la fenêtre d'arrêt (essence ou énergie virtuelle, la plus limitante), l'usure des pneus sur le relais, le trafic multiclasse, les pénalités et la météo. Début de course : passer le premier virage sans casse. Milieu : rythme régulier et bonne stratégie. Fin : attaquer ou gérer selon les écarts.""",
    "warm-up": """ENJEUX DE LA SESSION : WARM-UP
Session courte avant la course : vérifier que la voiture va bien (freins, pneus, consommation) sans prendre de risque.""",
}

# Mots-clés en plus de ceux du tableau de bord, pour les fiches qui n'ont pas de rubrique.
MOTS_REGLAGES = ("sous-vir", "sous vir", "survir", "sur-vir", "reglage", "setup", "set-up", "aileron", "anti-roulis",
                 "barre", "carrossage", "pincement", "ressort", "amortis", "hauteur", "differentiel", "diff ",
                 "repartition", "instable", "flotte", "tire a", "ne tourne pas", "tourne pas", "glisse", "patine",
                 "patinage", "traction", "abs", "bloque", "blocage")
MOTS_PILOTAGE = ("freine", "freinage", "trail", "corde", "trajectoire", "sortie de virage", "entree de virage",
                 "remise des gaz", "comment passer", "comment je passe", "plus vite", "je perds", "ou je perds",
                 "coach", "pilotage", "bloque", "blocage", "patine", "patinage", "regulier", "regularite")
# Ce que chaque agent a besoin de savoir (le stratège ne parle ni pilotage ni réglages).
FICHES_AGENT = {
    "strategie": ("meteo", "carburant", "pneus", "rivaux", "degats", "regles"),
    "ingenieur": ("meteo", "pneus", "rythme", "pilotage", "reglages", "degats", "voiture", "regles", "carburant"),
}
MOTS_REGLES = ("penalit", "drive", "stop and go", "stop-and-go", "limite", "track limit", "drapeau", "fcy",
               "full course", "safety", "voiture de securite", "jaune", "bleu", "regle", "reglement", "avertissement",
               "sanction", "interdit", "le droit")


def _seuil(cfg):
    try:
        return max(1, min(50, round(float(cfg.get("telemetrie", "seuil_pluie_pct", fallback=SEUIL_PNEUS_PLUIE_PCT)))))
    except (AttributeError, ValueError, TypeError):
        return SEUIL_PNEUS_PLUIE_PCT


def detecter_session(tableau):
    """Essais, qualification, course ou warm-up, d'après la première ligne du tableau de bord."""
    if not isinstance(tableau, str):
        return None
    premiere = _sans_accents(tableau.strip().split("\n", 1)[0])[:200]
    m = re.search(r"session\s*:\s*([a-z-]+)", premiere)
    mot = m.group(1) if m else premiere
    for cle, motifs in (("qualification", ("qualif", "hyperpole")), ("warm-up", ("warm",)),
                        ("course", ("course", "race")), ("essais", ("essai", "practice", "test"))):
        if any(x in mot for x in motifs):
            return cle
    return None


def _sans_accents(texte):
    from ingenieur.contexte import _sans_accents as f
    return f(texte)


def detecter_agent(tableau):
    """« strategie » ou « ingenieur » si la radio à deux agents a marqué le tableau (ligne « AGENT : … »)."""
    if not isinstance(tableau, str):
        return None
    m = re.search(r"^AGENT : (strat|ing)", tableau, re.M | re.I)
    return None if not m else ("strategie" if m.group(1).lower() == "strat" else "ingenieur")


def _contient(q, mots):
    return any(re.search(r"(?<![a-z0-9])" + re.escape(m), q) for m in mots)


def savoir_pour(question, tableau=None, cfg=None, agent=None):
    """Les fiches de savoir LMU utiles pour cette question (texte court, ou chaîne vide).
    agent : « strategie » / « ingenieur » pour n'envoyer que les fiches de son rôle (sinon lu dans le tableau)."""
    from ingenieur.contexte import sujets_question
    sujets = sujets_question(question)
    q = _sans_accents(question or "")
    if _contient(q, MOTS_REGLES):
        sujets.add("regles")
    if _contient(q, MOTS_REGLAGES):
        sujets.add("reglages")
    if _contient(q, MOTS_PILOTAGE):
        sujets.add("pilotage")
    agent = agent or detecter_agent(tableau)
    if agent in FICHES_AGENT:
        sujets &= set(FICHES_AGENT[agent])
    if "meteo" in sujets and "pluie" in q:
        sujets.discard("pneus")  # la fiche pluie suffit : moins de jetons
    fiches = []
    session = detecter_session(tableau)
    if session:
        fiches.append(SESSIONS[session])
    for sujet in ("meteo", "carburant", "pneus", "rythme", "pilotage", "reglages", "rivaux", "degats", "voiture", "regles"):
        if sujet in sujets:
            fiches.append(fiche_pluie(_seuil(cfg)) if sujet == "meteo" else FICHES[sujet])
    return "\n\n".join(fiches)
