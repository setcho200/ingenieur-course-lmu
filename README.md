# Ingénieur de course IA pour Le Mans Ultimate

Parle à ton ingénieur de course pendant la course, en français.
Tu gardes un bouton du volant appuyé, tu poses ta question (« combien de tours avec l'essence ? »,
« comment vont mes pneus ? »), tu relâches, et il te répond dans le casque à partir de ta télémétrie en direct.

## ⬇️ [Télécharger pour Windows](https://github.com/setcho200/ingenieur-course-lmu/releases/latest/download/IngenieurCourseIA-Setup.exe)

1. Clique sur le lien ci-dessus : le fichier `IngenieurCourseIA-Setup.exe` se télécharge.
2. Double-clique dessus et suis l'installation (rien d'autre à installer, pas de droits administrateur).
   Si Windows affiche « Windows a protégé votre ordinateur » : **Informations complémentaires** > **Exécuter quand même**.
3. Ouvre **Ingénieur de course IA** depuis le Bureau, fais passer les pastilles au vert, puis clique sur **LANCER LA RADIO**.

Il te faudra une **clé API Claude** (le « cerveau », seule partie payante : environ 0,05 centime par question).
L'application t'explique comment l'obtenir en un clic.

---

## Utilisation : suis les pastilles

L'application vérifie tout et met une pastille de couleur à chaque étape
(vert = OK, orange = presque, rouge = problème, gris = pas vérifié).

1. **Cerveau : Claude** : clique sur **Créer une clé** (page de la console Claude : crée un compte,
   ajoute 5 $ de crédit, crée une clé qui commence par `sk-ant-`), puis **Entrer ma clé** et colle-la.
   La pastille passe au vert (cette vérification est gratuite). La clé reste sur ton PC, dans
   `%APPDATA%\IngenieurCourseIA\config.ini`. Ne la partage jamais.
2. **Télémétrie LMU** : choisis « Fausse course (test) » pour essayer sans le jeu, ou « LMU en direct ».
   Si la pastille est rouge, clique sur **Comment activer ?** : dans LMU, Réglages > Gameplay >
   **Enable Plugins** = ON, puis quitte et relance complètement le jeu.
3. **Reconnaissance vocale** : clique sur **Télécharger** une fois (environ 480 Mo pour `small`).
4. **Micro** : choisis ton casque HyperX, clique sur **Tester (4 s)** et parle. L'application te dit ce qu'elle a compris.
5. **Voix** : choisis la sortie (le casque) et une voix, clique sur **Tester** : tu dois entendre « Radio check ».
6. **Bouton du volant** : clique sur **Lier un bouton**, puis appuie sur le bouton du volant Moza
   qui servira à ouvrir la radio. Le témoin « APPUYÉ » s'allume quand tu appuies.

Puis clique sur **LANCER LA RADIO**. Garde le bouton du volant appuyé (bip aigu), parle, relâche
(bip grave) : la réponse arrive dans le casque, phrase par phrase. Appuyer pendant qu'il parle lui
coupe la parole. Sans volant, le bouton « Maintenir pour parler » ou la barre d'espace font pareil.

Le volant est lu même quand c'est le jeu qui est au premier plan.

## Si ça ne marche pas

| Problème | Piste |
|---|---|
| Télémétrie rouge « LMU est lancé mais n'envoie rien » | Enable Plugins = ON, puis relancer complètement le jeu |
| Télémétrie orange « Jeu connecté » | sors du garage, l'ingénieur a besoin d'être en piste |
| Lancer le jeu ou l'appli « en administrateur » | évite : les deux doivent être lancés de la même façon |
| Micro « son trop faible » | mauvais micro choisi, micro coupé sur le casque, ou Paramètres Windows > Confidentialité > Microphone |
| Voix orange | pas d'Internet : la voix Windows (hors ligne) prend le relais |
| Claude rouge « plus de crédit » | ajoute du crédit sur la console Claude |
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

- Alertes automatiques : l'ingénieur parle de lui-même (carburant bas, drapeau jaune, pluie).
- Lier une touche du clavier en plus du volant.
- Choix du jeu (autres simulateurs) pour une version grand public.

## Comment ça marche (détails)

```
Bouton volant ─► Micro ─► Reconnaissance vocale ─► Claude + télémétrie LMU ─► Voix ─► Casque
 (pygame-ce) (sounddevice)  (faster-whisper, PC)     (API, PAYANT)            (edge-tts)
```

| Élément | Outil | Prix |
|---|---|---|
| Bouton du volant (push-to-talk) | pygame-ce | gratuit |
| Télémétrie LMU | mémoire partagée du jeu `LMU_Data` | gratuit |
| Reconnaissance vocale | faster-whisper, sur ton PC (processeur, pas besoin de carte graphique) | gratuit |
| Voix de l'ingénieur | edge-tts (voix Microsoft en ligne), voix Windows hors ligne en secours | gratuit |
| **Cerveau** | **API Claude, Claude Haiku 5.5 par défaut** | **payant à l'usage** |

### Ce que coûte le cerveau, et pourquoi pas ton abonnement Claude

Anthropic interdit d'utiliser un abonnement Claude (Pro, Max) dans une autre application :
il ne marche que sur claude.ai et dans Claude Code. Une application comme celle-ci passe donc
par l'**API Claude**, payée à part avec un crédit prépayé.

Avec Claude Haiku 5.5 (0,10 $ par million de jetons envoyés, 0,50 $ par million reçus, tarif de
décembre 2026), une question coûte **environ 0,03 à 0,05 centime**, soit à peu près **0,50 $ pour
1 000 questions**. 5 $ de crédit suffisent pour des semaines. L'application affiche ce que tu as dépensé.
Rien n'est facturé si tu n'appuies pas sur le bouton, ni quand tu n'es pas en piste.

