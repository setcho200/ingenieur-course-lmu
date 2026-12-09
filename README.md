# Ingénieur de course IA pour Le Mans Ultimate

Parle à ton ingénieur de course pendant la course, en français.
Tu gardes un bouton du volant appuyé, tu poses ta question (« combien de tours avec l'essence ? »,
« comment vont mes pneus ? »), tu relâches, et il te répond dans le casque à partir de ta télémétrie en direct.

## ⬇️ [Télécharger pour Windows](https://github.com/setcho200/ingenieur-course-lmu/releases/latest/download/IngenieurCourseIA-Setup.exe)

1. Clique sur le lien ci-dessus : le fichier `IngenieurCourseIA-Setup.exe` se télécharge.
2. Double-clique dessus et suis l'installation (rien d'autre à installer, pas de droits administrateur).
   Si Windows affiche « Windows a protégé votre ordinateur » : **Informations complémentaires** > **Exécuter quand même**.
3. Ouvre **Ingénieur de course IA** depuis le Bureau, fais passer les pastilles au vert, puis clique sur **LANCER LA RADIO**.

Le « cerveau », c'est Claude. Deux possibilités, au choix dans l'application :
- **ton abonnement Claude** (Pro, Max...) : rien à payer en plus. L'application installe et connecte
  pour toi **Claude Code**, le programme officiel d'Anthropic, en deux clics ;
- **une clé API Claude** : facturée à l'usage, environ 0,05 centime par question.

Tout le reste (reconnaissance vocale, voix) est gratuit.

---

## Utilisation : suis les pastilles

L'application (thème sombre) a trois onglets en haut : **Préparer la session** (les vérifications,
faites à chaque ouverture), **Mes réglages** (prénom, longueur et ton des réponses, unités, voix,
effet radio, volume, mode du bouton, lancement automatique de la radio, taille de l'affichage) et
**Télémétrie** (ce que l'ingénieur voit de ta voiture, rangé par rubriques, en direct quand la radio
tourne). Le curseur **Effet radio** du panneau de droite se règle même pendant que l'ingénieur parle :
le changement s'entend dès la phrase suivante.

La reconnaissance vocale comprend les mots anglais du sim racing (« lift and coast », « box box »,
« push », « undercut », « stint », « safety car »...).

L'application vérifie tout et met une pastille de couleur à chaque étape
(vert = OK, orange = presque, rouge = problème, gris = pas vérifié).

1. **Cerveau : Claude**
   - **Mon abonnement Claude** (conseillé si tu as Pro ou plus) : clique sur **Installer Claude Code**
     (une fenêtre bleue l'installe, environ une minute), puis sur **Se connecter** (ton navigateur
     s'ouvre, connecte-toi à ton compte Claude). La pastille passe au vert toute seule.
     **Question test** pose une vraie question pour vérifier que Claude répond.
   - **Clé API** : clique sur **Créer une clé** (console Claude : crée un compte, ajoute 5 $ de
     crédit, crée une clé `sk-ant-...`), puis **Entrer ma clé**. La clé reste sur ton PC, dans
     `%APPDATA%\IngenieurCourseIA\config.ini`. Ne la partage jamais.
2. **Télémétrie LMU** : choisis « Fausse course (test) » pour essayer sans le jeu, ou « LMU en direct ».
   Si la pastille est rouge, clique sur **Comment activer ?** : dans LMU, Réglages > Gameplay >
   **Enable Plugins** = ON, puis quitte et relance complètement le jeu.
3. **Reconnaissance vocale** : clique sur **Télécharger** une fois (environ 480 Mo pour `small`).
4. **Micro** : choisis ton casque HyperX, clique sur **Tester (4 s)** et parle. L'application te dit ce qu'elle a compris.
5. **Voix** : choisis la sortie (le casque) et une voix, puis clique sur **Tester**.
   - Les voix les plus naturelles sont **Rémy** et **Vivienne** (Microsoft, en ligne, gratuites).
   - Pour ne pas tomber sur la voix Windows (robotique) quand Internet lâche, télécharge
     **Supertonic** (400 Mo, la plus naturelle hors ligne, 5 voix d'homme et 5 de femme) ou **Piper** (60 Mo).
   - **Effet radio** : de 0 % (voix propre) à 100 % (vraie radio de stand : bande étroite, saturation,
     souffle). **Bruit du micro** : « Radio F1 » (clic et grésillement à l'ouverture et à la fermeture) ou « Bip ».
6. **Bouton du volant** : clique sur **Lier un bouton**, puis appuie sur le bouton du volant Moza
   qui servira à ouvrir la radio. Le témoin « APPUYÉ » s'allume quand tu appuies.

Puis clique sur **LANCER LA RADIO**. Garde le bouton du volant appuyé (bip aigu), parle, relâche
(bip grave) : la réponse arrive dans le casque, phrase par phrase. Appuyer pendant qu'il parle lui
coupe la parole. Sans volant, le bouton « Maintenir pour parler » ou la barre d'espace font pareil.

Le volant est lu même quand c'est le jeu qui est au premier plan.

### Ce que sait ton ingénieur (V0.4)

Il suit la course en permanence (10 lectures par seconde) et garde l'historique : temps et secteurs
de chaque tour (les tiens et ceux des autres), conso d'essence et d'énergie tour par tour, usure des
pneus, relais, arrêts des rivaux, et même **où tu perds du temps virage par virage** face à la voiture
devant. Les calculs (autonomie, arrêts nécessaires, économie pour un tour de plus, usure en fin de
relais...) sont faits par l'application : l'IA n'a plus qu'à te répondre, court et juste.

Exemples de questions : « combien de tours d'essence ? », « si je lift, je gagne un tour ? »,
« où je perds du temps sur la voiture devant ? », « dans quel secteur je suis plus lent ? »,
« ça va les pneus, je peux faire un double relais ? », « j'ai des dégâts ? »,
« la voiture derrière revient ? », « quand est-ce que la voiture devant va s'arrêter ? ».

Il parle aussi **tout seul** quand il le faut (réglable à l'étape 2) : carburant bas et « box ce
tour », drapeaux, chocs et crevaison, pénalité, limites de piste, pluie, fin de course.

Chaque tour est enregistré dans `%APPDATA%\IngenieurCourseIA\historique` (pour les analyses
d'après-course). La feuille de route complète est dans [ROADMAP.md](ROADMAP.md).

**Rapidité** : le journal affiche le délai avant le premier mot de Claude et avant la voix.
**Haiku 5.5 est de loin le plus rapide** pour la radio ; Sonnet et Opus réfléchissent plus longtemps.

## Si ça ne marche pas

| Problème | Piste |
|---|---|
| Télémétrie rouge « LMU est lancé mais n'envoie rien » | Enable Plugins = ON, puis relancer complètement le jeu |
| Télémétrie orange « Jeu connecté » | sors du garage, l'ingénieur a besoin d'être en piste |
| Lancer le jeu ou l'appli « en administrateur » | évite : les deux doivent être lancés de la même façon |
| Micro « son trop faible » | mauvais micro choisi, micro coupé sur le casque, ou Paramètres Windows > Confidentialité > Microphone |
| Voix robotique | c'est la voix Windows de secours : vérifie Internet, ou télécharge Supertonic (étape 5) |
| Cerveau rouge « pas connecté » (abonnement) | clique sur **Se connecter** et termine la connexion dans le navigateur |
| Cerveau orange « connecté avec une clé API » | Claude Code utilise une variable `ANTHROPIC_API_KEY` de ton PC : supprime-la pour revenir à l'abonnement |
| « Limite d'utilisation atteinte » | limite de ton abonnement : attends un peu, ou passe en **Clé API** |
| Cerveau rouge « plus de crédit » (clé API) | ajoute du crédit sur la console Claude |
| Réponses lentes | étape 3 : passe de `small` à `base` |

L'application écrit ses erreurs dans `%APPDATA%\IngenieurCourseIA\journal.txt` : envoie ce fichier à Claude en cas de souci.

## Pour les curieux : lancer depuis le code

1. Il faut Python 3.13 ou 3.14 (si tu n'en as aucun, `1_installer.bat` essaie d'installer la 3.13 tout seul).
2. Double-clique sur `1_installer.bat`, puis sur `lancer_app.bat`.

| Fichier | Rôle |
|---|---|
| `app.py` | l'application (fenêtre) |
| `texte.py` / `lancer_texte.bat` | discuter au clavier, sans micro ni voix |
| `telemetrie_lmu.py` / `lmu_*.bat` | afficher la télémétrie, imiter le jeu (démo), serveur local |
| `ingenieur/` | cerveau (Claude), écoute (Whisper), voix, micro, manettes, radio, diagnostics |
| `telemetrie/` | lecteur de la mémoire partagée `LMU_Data` |
| `.github/workflows/exe-windows.yml` | fabrique et teste l'exe sur un PC Windows de GitHub |

Publier une nouvelle version : chaque modification de `main` refabrique l'installeur et le met dans
**Releases** (une dizaine de minutes). Pour changer de numéro de version, modifie le fichier `VERSION`.

Le format des structures de la mémoire partagée vient de pyLMUSharedMemory (licence MIT,
voir `telemetrie/LICENCE_pyLMUSharedMemory.txt`).

## Prochaines étapes

Voir [ROADMAP.md](ROADMAP.md) : réponses instantanées pour les questions simples, noms des virages,
mémoire entre les sessions, stratégie complète (undercut, sortie des stands), débrief d'après-course.

## Comment ça marche (détails)

```
Bouton volant ─► Micro ─► Reconnaissance vocale ─► Claude + télémétrie LMU ─► Voix ─► Casque
 (pygame-ce) (sounddevice)  (faster-whisper, PC)  (ton abonnement via        (edge-tts, Supertonic, Piper
                                                      Claude Code, ou clé API)    hors ligne)
```

| Élément | Outil | Prix |
|---|---|---|
| Bouton du volant (push-to-talk) | pygame-ce | gratuit |
| Télémétrie LMU | mémoire partagée du jeu `LMU_Data` | gratuit |
| Reconnaissance vocale | faster-whisper, sur ton PC (processeur, pas besoin de carte graphique) | gratuit |
| Voix de l'ingénieur | edge-tts (voix Microsoft en ligne), Supertonic 3 et Piper (hors ligne, sur ton PC), voix Windows en dernier secours, effet radio calculé par l'appli | gratuit |
| **Cerveau** | **Claude Haiku 5.5 par défaut** : ton abonnement via Claude Code, ou l'API Claude | **inclus dans l'abonnement**, ou à l'usage avec une clé |

### Ton abonnement Claude : comment c'est possible (et autorisé)

Les règles d'Anthropic interdisent à une application de récupérer ta connexion claude.ai pour s'en
servir elle-même. En revanche, tu as le droit d'utiliser **Claude Code** (le programme officiel
d'Anthropic, non modifié) connecté à ton propre abonnement. C'est ce que fait l'application : elle
lance ton Claude Code en arrière-plan et lui pose les questions de course. Elle ne lit jamais tes
identifiants : la connexion se fait uniquement dans la fenêtre officielle d'Anthropic.

- Il faut un abonnement Pro ou plus (l'offre gratuite ne comprend pas Claude Code).
- Les questions comptent dans les limites d'utilisation de ton abonnement ; avec Haiku, très peu.
- Claude Code garde un dossier à part pour l'application (`%APPDATA%\IngenieurCourseIA\claude`),
  sans outils ni accès à tes fichiers : il ne fait que répondre.

### Avec une clé API : ce que ça coûte

Avec Claude Haiku 5.5 (0,10 $ par million de jetons envoyés, 0,50 $ par million reçus, tarif de
décembre 2026), une question coûte **environ 0,03 à 0,05 centime**, soit à peu près **0,50 $ pour
1 000 questions**. 5 $ de crédit suffisent pour des semaines. L'application affiche ce que tu as dépensé.
Rien n'est facturé si tu n'appuies pas sur le bouton, ni quand tu n'es pas en piste.

