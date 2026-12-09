"""Banque de VRAIES questions du pilote (tirées de ses essais radio), avec ce que l'ingénieur doit recevoir.

Chaque entrée :
  - "question" : telle que la reconnaissance vocale l'a écrite (fautes comprises : « temps autour ») ;
  - "sujets" : sujets que contexte.sujets_question doit trouver (au moins ceux-là) ; set() = question
    générale, tout le tableau est envoyé ;
  - "doit_contenir" : morceaux de texte qui doivent être dans le tableau envoyé à l'IA pour cette
    question (sinon l'IA ne peut pas répondre juste et risque d'inventer).

Utilisée par tests/test_questions.py. Pour ajouter une question entendue en course : une ligne ici.
"""

QUESTIONS = [
    {"question": "Compare le temps au tour de la voiture devant moi avec le mien, secteur par secteur.",
     "sujets": {"rythme", "rivaux"}, "doit_contenir": ["ÉCART PAR SECTEUR", "contre voiture devant", "moyenne 5 tours S1"]},
    {"question": "Compar le temps autour de la voiture devant moi avec le mien, secteur par secteur.",
     "sujets": {"rythme", "rivaux"}, "doit_contenir": ["ÉCART PAR SECTEUR", "contre voiture devant"]},
    {"question": "Est-ce que c'est intéressant que je fasse du lift, actuellement ?",
     "sujets": {"carburant"}, "doit_contenir": ["UN TOUR DE PLUS", "un arrêt de moins", "ÉNERGIE VIRTUELLE"]},
    {"question": "Est-ce qu'il y a des virages où je freine trop tôt ou trop tard et où je surchauffe mes pneus ou mes freins ?",
     "sujets": {"rythme", "pneus"}, "doit_contenir": ["freinage", "FREINS (température maxi", "PNEUS", "Mulsanne"]},
    {"question": "Quel est ma vitesse de pointe par rapport à celle des autres ?",
     "sujets": {"rythme", "rivaux"}, "doit_contenir": ["VITESSE DE POINTE", "classe : moyenne"]},
    {"question": "Avec ma moyenne de temps autour sur les 5 derniers tours, est-ce que je risque de me faire "
                 "rattraper par une voiture derrière et si oui dans combien de tours ?",
     "sujets": {"rythme", "rivaux"}, "doit_contenir": ["5 tours :", "sur 5 tours, moi", "derrière (classe)"]},
    {"question": "Au vu des conditions actuelles de course, est-ce qu'il vaut mieux que je défende ou que je la "
                 "laisse passer et que je joue par rapport à mon rythme de course ?",
     "sujets": {"rivaux"}, "doit_contenir": ["RIVAUX", "SESSION : Course"]},
    {"question": "Quelles sont les conditions météo ? Est-ce qu'il y a de la pluie prévue ? Et à partir de quand ?",
     "sujets": {"meteo"}, "doit_contenir": ["PISTE ET MÉTÉO", "Prévisions : dans", "risque de pluie"]},
    {"question": "Est-ce que tu es capable de me dire exactement quand est-ce que les pneus pluie seront plus "
                 "performants que les pneus secs ?",
     "sujets": {"meteo", "pneus"}, "doit_contenir": ["Pneus pluie plus rapides dès 5 %", "humidité de la piste moyenne"]},
    {"question": "Combien de tours il me reste avec l'énergie ?",
     "sujets": {"carburant"}, "doit_contenir": ["autonomie", "dernier tour possible"]},
    {"question": "Où je perds du temps sur le plus rapide de ma classe ?",
     "sujets": {"rythme"}, "doit_contenir": ["contre plus rapide de la classe", "vitesse mini"]},
    {"question": "Ça va les pneus ?",
     "sujets": {"pneus"}, "doit_contenir": ["fin de relais", "usure"]},
    {"question": "Quelle est ma moyenne sur les 10 derniers tours ?",
     "sujets": {"rythme"}, "doit_contenir": ["10 tours"]},
    {"question": "J'ai des dégâts ?",
     "sujets": {"degats"}, "doit_contenir": ["DÉGÂTS"]},
    {"question": "Quand est-ce que je dois rentrer aux stands ?",
     "sujets": {"carburant"}, "doit_contenir": ["dernier tour possible", "STRATÉGIE"]},
    {"question": "La voiture devant, elle s'arrête quand ?",
     "sujets": {"rivaux"}, "doit_contenir": ["tours depuis"]},
    {"question": "Comment évolue la température de la piste ?",
     "sujets": {"meteo"}, "doit_contenir": ["piste"]},
    {"question": "Fais-moi un point complet.",
     "sujets": set(), "doit_contenir": ["CARBURANT", "PNEUS", "RIVAUX", "MOYENNES"]},
    {"question": "Il reste combien de temps de course ?",
     "sujets": set(), "doit_contenir": ["reste"]},
    {"question": "Si je rentre aux stands maintenant, je perds combien de places ?",
     "sujets": {"carburant", "rivaux"}, "doit_contenir": ["UN ARRÊT COÛTE", "place(s) en classe"]},
    {"question": "C'est quoi la meilleure fenêtre pour mon prochain arrêt ?",
     "sujets": {"carburant"}, "doit_contenir": ["FENÊTRE DU PROCHAIN ARRÊT", "pneus à la fin de ce relais"]},
    {"question": "Depuis quelques tours, je reprends du temps sur la voiture devant ? Dans quel secteur ?",
     "sujets": {"rythme", "rivaux"}, "doit_contenir": ["tour par tour", "tendance : S1"]},
    {"question": "Je suis où sur la piste par rapport à la voiture devant ?",
     "sujets": {"rivaux"}, "doit_contenir": ["s devant"]},
]
