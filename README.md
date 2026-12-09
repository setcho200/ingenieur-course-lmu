# Ingénieur de course IA pour Le Mans Ultimate (V0.1)

Tu gardes un bouton du volant appuyé, tu poses ta question dans le micro du casque
(« combien de tours avec l'essence ? », « comment vont mes pneus ? », « écart avec la voiture devant ? »),
tu relâches, et ton ingénieur te répond à la radio, en français, à partir de ta télémétrie en direct.

## Comment ça marche

```
Bouton volant ─► Micro ─► Reconnaissance vocale ─► Claude + télémétrie LMU ─► Voix ─► Casque
 (pygame)    (sounddevice)  (faster-whisper, PC)     (API, PAYANT)            (edge-tts)
```

| Élément | Outil | Prix |
|---|---|---|
| Bouton du volant (push-to-talk) | pygame | gratuit |
| Télémétrie LMU | mémoire partagée du jeu `LMU_Data` | gratuit |
| Reconnaissance vocale | faster-whisper, sur ton PC (processeur) | gratuit |
| Voix de l'ingénieur | edge-tts (voix Microsoft en ligne), voix Windows en secours | gratuit |
| **Cerveau** | **API Claude, modèle Claude Haiku 5.5** | **payant à l'usage** |

### Ce que coûte le cerveau

L'API Claude se paie à part de l'abonnement claude.ai, avec un crédit prépayé.
Claude Haiku 5.5 coûte 0,10 $ par million de mots-jetons envoyés et 0,50 $ par million reçus
(tarif de décembre 2026, à vérifier sur https://claude.com/pricing).
Une question envoie environ 2 000 à 3 000 jetons (la télémétrie) et en reçoit une centaine :
**environ 0,05 centime par question**, soit à peu près **0,50 $ pour 1 000 questions**.
Un crédit de 5 $ suffit largement pour des semaines de test.

Rien n'est facturé quand tu n'appuies pas sur le bouton, ni quand tu n'es pas en piste.

## Installation pas à pas (Windows)

### Étape 1 : installer Python 3.13

1. Va sur https://www.python.org/downloads/windows/ et télécharge **Python 3.13** (« Windows installer (64-bit) »).
   Prends bien la 3.13 : une bibliothèque du projet (pygame) n'existe pas encore pour la 3.14.
2. Lance l'installeur, **coche « Add python.exe to PATH »**, puis « Install Now ».

### Étape 2 : récupérer le projet

Sur la page GitHub du projet : bouton vert **Code** > **Download ZIP**.
Dézippe le dossier où tu veux, par exemple dans `Documents\ingenieur-course-lmu`.

(Si tu connais Git : `git clone` marche aussi.)

### Étape 3 : installer les bibliothèques

Double-clique sur **`1_installer.bat`**. Il crée un dossier `.venv` et installe tout.
Compte quelques minutes. À la fin, il doit écrire « Installation terminée ».

### Étape 4 : ouvrir un accès à l'API Claude (la partie payante)

**Option A, la plus simple : connexion par le navigateur.** Si tu as l'outil `ant` d'Anthropic,
tape `ant auth login` dans une invite de commandes : une page s'ouvre, tu te connectes à ton
compte Claude Console, et le programme trouve l'accès tout seul. Aucune clé à copier.

**Option B : une clé API.**
1. Va sur https://platform.claude.com, crée un compte, ajoute du crédit (5 $ suffisent).
2. Dans « API Keys », crée une clé (elle commence par `sk-ant-`).
3. Ouvre le menu Démarrer, tape `cmd`, ouvre « Invite de commandes » et tape :
   ```
   setx ANTHROPIC_API_KEY "colle-ta-cle-ici"
   ```
4. Ferme cette fenêtre. La clé est enregistrée pour toutes les prochaines.

Ne mets jamais ta clé dans un fichier du projet, et ne la partage pas.

### Étape 5 : les réglages

Double-clique sur **`2_reglages.bat`** et réponds aux questions :
1. **Bouton** : appuie sur le bouton du volant Moza que tu veux pour parler.
2. **Micro** : choisis ton casque HyperX dans la liste. Tu peux tester la reconnaissance vocale
   (la première fois, elle télécharge son modèle, environ 500 Mo).
3. **Sortie audio** : choisis le casque. Tu dois entendre « Radio check ».
4. **Télémétrie** : 1 = fausse course pour tester, 2 = LMU en direct.
5. **Claude** : petit test (moins d'un centime).

Tout est enregistré dans `config.ini`, que tu peux aussi modifier avec le Bloc-notes.

### Étape 6 : parler à ton ingénieur

Double-clique sur **`3_lancer_vocal.bat`**. Quand tu entends « Radio OK » :
garde le bouton appuyé (bip aigu), parle, relâche (bip grave), écoute la réponse.
Appuyer pendant qu'il parle lui coupe la parole.

Sans volant, ça marche aussi au clavier : touche Entrée dans la fenêtre.

### Avec le vrai jeu

1. Dans LMU : **Réglages > Gameplay > « Enable Plugins »**, puis **redémarre le jeu**.
2. Mets `source = lmu` dans `config.ini` (ou choisis 2 dans les réglages).
3. Lance `3_lancer_vocal.bat`, puis le jeu, et va en piste.

Tant que tu n'es pas en piste, l'ingénieur te le dit sans appeler Claude.

## Les autres fichiers à lancer

| Fichier | Rôle |
|---|---|
| `lancer_texte.bat` | discuter au clavier (sans micro ni voix), pratique pour tester le cerveau |
| `lmu_affichage.bat` | afficher la télémétrie LMU en direct dans une fenêtre |
| `lmu_demo.bat` | imiter le jeu avec de fausses données (ne pas lancer en même temps que LMU) |
| `lmu_serveur.bat` | serveur local http://localhost:8765/resume avec la télémétrie en JSON |

## Réglages utiles (`config.ini`)

- `[ecoute] modele` : `small` (conseillé). Si la réponse met trop de temps à arriver
  (le temps s'affiche à l'écran), essaie `base`. Si tu as une carte NVIDIA avec de la place,
  `materiel = cuda` accélère beaucoup (installation en plus, pas encore guidée).
- `[voix] voix_edge` : autres voix françaises, par exemple `fr-FR-DeniseNeural`, `fr-FR-RemyMultilingualNeural`.
- `[voix] moteur = windows` : voix hors ligne si tu n'as pas Internet en course.
- `[cerveau] modele` : `claude-haiku-5-5` (le moins cher), `claude-sonnet-5-5` ou `claude-opus-5-5` (plus fins, plus chers).

## Si ça ne marche pas

| Problème | Piste |
|---|---|
| « Python 3.13 est introuvable » | refais l'étape 1, case « Add to PATH » cochée |
| Le bouton ne réagit pas en jeu | relance `2_reglages.bat` ; le volant doit être branché avant de lancer le programme |
| « Rien compris » à chaque fois | dans les réglages, teste le micro : le niveau doit dépasser 0.05 |
| « Accès à l'API Claude refusé » | refais l'étape 4, puis ferme et rouvre la fenêtre |
| Pas de voix | vérifie la sortie audio dans les réglages ; sans Internet, mets `moteur = windows` |

## Organisation du code

```
vocal.py            boucle vocale : bouton > micro > texte > Claude > voix
texte.py            même chose au clavier
reglages.py         assistant de réglage (écrit config.ini)
telemetrie_lmu.py   outils de télémétrie (affichage, démo, serveur)
ingenieur/          cerveau (Claude), écoute (Whisper), voix, micro, volant, simulateur, config
telemetrie/         lecteur de la mémoire partagée LMU_Data
```

Le format des structures de la mémoire partagée vient de pyLMUSharedMemory (licence MIT,
voir `telemetrie/LICENCE_pyLMUSharedMemory.txt`).

## Prochaines étapes

- Tester en vrai sur LMU et mesurer le temps de réponse total.
- Alertes automatiques : l'ingénieur parle de lui-même (carburant bas, drapeau jaune, pluie).
- Réponses plus rapides : faire parler l'ingénieur phrase par phrase pendant que Claude écrit.
- Choix des périphériques et du jeu dans une vraie fenêtre, pour une version grand public.
