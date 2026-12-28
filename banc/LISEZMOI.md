# Banc d'essai de l'ingénieur IA

Le but : que le stratège et l'ingénieur progressent **tout seuls**, sur le fond (bonne donnée, bon chiffre,
bonne décision) comme sur la forme (court, humain, pas gênant en pleine attaque), sans attendre une vraie course.

## Le principe, en une image

```
 fausses courses ──► questions ──► réponses des deux agents ──► notes ──► rapport
   (7 situations)    (53, dont      (avec TES réglages :          │
                      tes 23 vraies) même IA, même modèle)        ▼
                                                     l'optimiseur propose des retouches des consignes
                                                     ──► on rejoue tout ──► gardée seulement si c'est mieux
                                                         sur des questions qu'il n'a jamais vues
```

Le mot juste n'est pas « apprentissage incrémental » (qui voudrait dire réentraîner le modèle, impossible et
inutile avec Claude) : c'est une **évaluation automatique** (des « evals ») suivie d'une **optimisation des
consignes** (« prompt optimization »). On ne change pas le cerveau de l'IA, on améliore son briefing, comme un
chef d'équipe qui réécoute la radio après la course et affine ses consignes.

## Les trois juges

1. **Règles automatiques** (gratuites, instantanées) : nombre de mots, mots interdits (« données », « télémétrie »),
   abréviations mal lues par la voix (« AVG », « 1.2 »), formules d'IA (« n'hésite pas »), hésitations, rôle
   respecté (le stratège ne coache pas), bon agent choisi, et **chiffres attendus** (l'autonomie, la position,
   la moyenne sur 5 tours… calculés sur la fausse course).
2. **Le juge IA** (Claude Sonnet par défaut) : il voit TOUTE la situation et note chaque réponse sur
   **10 critères** de 0 à 10 :
   - fond : justesse (un arrondi est juste), besoin (ce que tu cherchais derrière ta question), essentiel, décision, vigilance ;
   - forme : concision, naturel (humain, pas robot), tournures, pas gênant en course, dosage (pas de chiffres récités).
   Il écrit aussi une critique en une phrase, **la réponse idéale**, et la donnée qui aurait dû servir.
3. **Toi** : ajoute tes avis dans `banc/avis_pilote.jsonl` (une ligne par réponse) et le juge apprendra ton goût :
   `{"question": "Ça va les pneus ?", "reponse": "...", "avis": "trop long, je veux juste l'usure", "note": 4}`

Note retenue par réponse : 70 % juge + 30 % règles, moins 12 points par chiffre attendu absent, moins 10 si le
mauvais agent répond.

## Lancer

| Commande | Ce que ça fait | Appels IA |
|---|---|---|
| `banc.bat --sec` | sans IA : annonces, réponses locales, débrief, routage, couverture de la télémétrie | 0 |
| `banc.bat --rapide` | 2 questions par situation, notées par le juge | environ 15 |
| `banc.bat` | les 100 questions, notées par le juge | environ 100 |
| `banc.bat --boucle 3` | + 3 essais d'amélioration des consignes | environ 100 par essai |
| `banc.bat --pretraitement` | essaie le pré-traitement (chiffres préparés en tête du tableau) | comme sans |
| `banc.bat --mes-notes DOSSIER` | tu notes toi-même des réponses : le juge s'aligne sur tes goûts | 0 |
| `banc.bat --appliquer FICHIER` | met les meilleures consignes trouvées dans `ingenieur/agents.py` | 0 |

Le nombre d'appels est affiché avant de commencer, tu confirmes avec Entrée. Avec ton abonnement Claude, ça
passe par ton Claude Code (comme l'appli) : rien n'est facturé en plus, mais ça consomme ton quota. Les agents
répondent avec Haiku si c'est ton réglage ; le juge est Sonnet (`--juge haiku` pour économiser), l'optimiseur
Opus (`--optimiseur sonnet`).

Les rapports vont dans le dossier des réglages (`%APPDATA%\IngenieurCourseIA\banc`), avec la comparaison avec
le passage précédent. Sur GitHub, la partie gratuite (`--sec`) tourne à chaque modification : rapport dans
l'onglet Actions > Artifacts > « Rapport-banc-essai ».

## Comparer deux versions (duel)

`python -m banc.duel exporter A.json B.json DOSSIER` puis `python -m banc.duel noter DOSSIER` : le juge voit les
deux réponses à la même question, dans un ordre tiré au hasard, et choisit la meilleure. Plus fiable qu'une
note sur 100 (le bruit d'une note est d'environ 5 points par question).

## Le banc de courses : juger le stratège sur l'arrivée

`python -m banc.courses --graines 1-40 --strategies plan` simule des courses complètes de 2 à 6 h. Le pilote obéit
au stratège à la lettre ; deux versions courent avec les mêmes rivaux et les mêmes full course yellow, seule la
stratégie change. Aucun appel à une IA. Pour comparer avec une ancienne version : lancer le banc dans une copie de
cette version avec `--sortie anciens.json`, puis ici avec `--avec anciens.json`.
Graines 1 à 999 pour régler, 5000 et plus pour la mesure finale. Les graines 5000 à 5119 ont déjà servi (décembre
2026) : en prendre d'autres pour juger la version suivante.

Résultat du plan de course contre la v0.9.4, 120 courses de contrôle : aucune course en panne contre 2 ; tour d'arrivée juste 47 % du
temps contre 24 % ; temps +8,6 s en moyenne [+0,8 ; +19,1], mais surtout grâce aux deux grosses pannes évitées (médiane
+1,5 s) ; 64 courses meilleures, 28 égales, 28 moins bonnes ; place à l'arrivée : pas de différence démontrée.
Le simulateur n'a ni pluie, ni trafic, ni bagarre : à confirmer dans LMU.

## Le pré-traitement (essai, coupé par défaut)

`ingenieur/pretraitement.py` classe la question (précise, générale, hors course), met en tête les chiffres
utiles déjà dits à l'oral et un index « question → rubrique ». Pour une question précise sans la donnée :
« Je n'ai pas ça. » et rien d'autre. Activable dans `config.ini` : `[cerveau] pretraitement = oui`. Coupé par
défaut tant que le banc ne montre pas de gain.

## Pourquoi c'est solide

- **Mêmes chiffres à chaque passage** (graines fixes) : deux versions se comparent honnêtement.
- **Questions de validation** : une question sur trois n'est jamais montrée à l'optimiseur. Une retouche n'est
  gardée que si elle gagne au moins 1 point sur ces questions-là (sinon elle « apprend par cœur »).
- **Consignes qui ne gonflent pas** : une retouche qui allonge les consignes de plus de 25 % est refusée
  (plus de texte = plus lent et plus cher en course).
- **Rien ne change sans toi** : la boucle produit un fichier de consignes et un rapport ; c'est `--appliquer`
  puis une PR qui les fait entrer dans l'appli.

## Ajouter une situation ou une question

- Une question : une ligne dans `banc/questions.py` (avec, si possible, le chiffre attendu).
- Une situation : une entrée dans `banc/scenarios.py` (graine + retouche de la télémétrie).
