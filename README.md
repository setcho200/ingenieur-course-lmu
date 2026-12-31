<p align="center"><img src="fenetre/logo.svg" alt="suboptimal" width="720"></p>

# suboptimal, l'ingénieur de course IA pour Le Mans Ultimate

**Un ingénieur de course qui te parle à la radio, en français, pendant que tu roules.**
Tu appuies sur un bouton du volant, tu poses ta question (« combien de tours avec l'essence ? »,
« où je perds du temps ? », « on rentre quand ? »), tu relâches : il te répond dans le casque, en
quelques mots, à partir de la télémétrie de ta voiture en direct. Et il te prévient tout seul quand
il le faut (carburant, drapeaux, pluie, dégâts, pénalités).

<p align="center">
  <a href="https://github.com/setcho200/ingenieur-course-lmu/releases/latest/download/IngenieurCourseIA-Equipe-Setup.exe"><b>⬇️ Télécharger suboptimal (Windows)</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/setcho200/ingenieur-course-lmu/releases"><b>📦 Toutes les versions et nouveautés</b></a>
</p>

---

## Sommaire

- [Seul ou en équipe](#seul-ou-en-équipe)
- [Ce qu'il sait faire](#ce-quil-sait-faire)
- [Ce qu'il te faut](#ce-quil-te-faut)
- [Installation en 3 minutes](#installation-en-3-minutes)
- [Premier lancement](#premier-lancement)
- [En course](#en-course)
- [Combien ça coûte ?](#combien-ça-coûte-)
- [Questions fréquentes et dépannage](#questions-fréquentes-et-dépannage)
- [Confidentialité](#confidentialité)
- [Pour les développeurs](#pour-les-développeurs)

---

## Seul ou en équipe

La même appli sert aux deux :

- **Seul** : aucun compte à créer. L'ingénieur à la radio, les essais et les tableaux marchent tout de suite.
- **En équipe** : dans la page Endurance et équipe, choisis ou crée une endurance, envoie le lien d'invitation à tes équipiers, choisis ton nom : vous voyez tous le même tableau, planning et course en direct.

**Tu avais la version hors ligne ?** Elle n'est plus publiée. Installe celle-ci : au premier lancement, elle reprend tes réglages et
tes essais. Ouvre-la une première fois avant de désinstaller l'ancienne.

---

## Ce qu'il sait faire

**🎙️ Une vraie radio d'équipe**
- **L'IA de ton choix** : Claude, ChatGPT, Gemini, Mistral, Grok ou DeepSeek, avec les mêmes fonctions.
- Push-to-talk sur **le bouton de ton volant, quelle que soit la marque** (reconnue automatiquement, lu même
  quand le jeu est au premier plan), ou une touche du clavier.
- Réponses **courtes et directes**, comme un ingénieur pro : virages et secteurs plutôt que kilomètres,
  pas de bavardage.
- Comprend le **franglais du sim racing** : « lift and coast », « box box », « push », « undercut »,
  « stint », « safety car »...
- **Une voix gratuite et réaliste** : Julien, sur ton PC, sans Internet. S'il plante ou déraille, Rémy (en ligne) prend
  le relais tout de suite, puis la voix Windows : l'ingénieur ne reste jamais muet.

**📊 Il connaît ta course**
- Télémétrie lue **10 fois par seconde** : temps et secteurs (les tiens et ceux des rivaux),
  carburant et énergie virtuelle tour par tour, usure et températures des pneus, freins, dégâts, météo.
- Sait si tu es en **essais, qualif ou course**, et ce qui compte dans chaque cas.
- **Virages nommés** sur les circuits de LMU, et où tu perds du temps virage par virage face à la
  voiture devant, au plus rapide de ta classe ou à ton meilleur tour.
- Calculs faits par l'application, donc justes : autonomie, arrêts nécessaires, économie pour un
  tour de plus, usure en fin de relais, moyennes sur 3, 5 ou 10 tours.
- Connaissances de LMU (pneus pluie, énergie virtuelle, classes Hypercar / LMP2 / LMGT3...).

**🧠 Il te comprend, et il apprend à te connaître**
- Il cherche ce que tu veux derrière ta question : « ça va les pneus ? » reçoit un avis (« ils tiennent, tu peux
  attaquer »), pas un relevé. Tu veux les chiffres ? Demande-les, ou dis « détaille ».
- Dis-lui comment tu veux qu'il te parle : **« parle moins »**, **« pas besoin de me parler des freins »**. C'est appliqué
  tout de suite, aux annonces comme aux réponses, et retenu pour les prochaines courses. Il répond « Reçu. », rien d'autre.
  Redis « parle moins » pour encore moins, « parle plus » pour l'inverse.
- **« Stop »** s'adapte à ce qui se passe :
  - il parle : il lâche sa phrase, te laisse une minute et met ce sujet de côté (toute la session si tu le coupes deux fois) ;
  - tu te bats, ou tu dis « laisse-moi me concentrer » : il se tait jusqu'à ce que ça se calme ;
  - tu redis « stop », tu le dis à froid, ou « tais-toi » : silence jusqu'à « tu peux parler » ou la prochaine session ;
  - « stop pendant deux tours », « silence jusqu'à l'arrêt » : il reparle au moment dit. « Stop les écarts » ne coupe que ce sujet.
- Pendant un silence, il répond toujours à tes questions. Les urgences passent (box ce tour, crevaison, pénalité). Ce qui change
  ta course (essence, pluie, dégâts, drapeau) attend un moment calme, une fois par tour au plus.
- **« Je mets quoi à l'arrêt ? »** : l'énergie virtuelle et l'essence à régler. Les pneus seulement si tu les demandes ou si
  c'est évident (40 % de gomme ou moins et encore du chemin, crevaison, piste mouillée).
- Une info demandée, une info donnée : le bavardage de l'IA est coupé avant la voix.
- **« Qu'est-ce que tu as retenu ? »** pour l'entendre, **« oublie ça »** pour effacer la dernière consigne.
- Après la session, il relit vos échanges et en tire des leçons, seulement à partir de phrases que tu as vraiment dites.

**🔔 Il parle quand il faut**
- D'origine, il se tait et attend tes questions. Il ne prend la parole que pour les **alertes** (drapeau sur ta route,
  danger devant toi, dégâts et crevaison, pénalité, mauvais pneus pour la piste, moteur trop chaud) et pour **« box ce tour »**.
  Jamais de conseil de pilotage que tu n'as pas demandé ; le débrief de fin s'écrit, dis « débrief » pour l'entendre.
- Tu veux plus ? « Préviens-moi s'il pleut » ouvre ce sujet, « parle plus » ouvre les annonces importantes, et le réglage
  « Il parle de lui-même » va de « Jamais » à « Souvent ».
- **Analyse continue** facultative : l'IA surveille ta télémétrie et te glisse un conseil quand
  c'est utile. Tu choisis l'intensité (et donc la consommation) dans les réglages.

**🖥️ Une application simple**
- Un **Accueil** qui vérifie tout (IA, jeu, micro, voix, volant) et te montre la prochaine chose à régler.
- **Courses** : ton dashboard prêt à rouler, tes plans de course et tes anciennes courses. **Endurance et équipe** : des courses longues à préparer, à suivre et à revoir : relais, arrêts, énergie, pneus, météo, classement.
- **Mes données** : tout ce que l'appli a lu, calculé, affiché et répondu dans un dossier à télécharger, et un bouton pour l'envoyer
  puis libérer la place sur ton PC.
- **Aucun chiffre inventé** : sans mesure, l'écran écrit « Données manquantes ». Roule, écris la valeur dans sa case, ou dis-la à l'assistant de droite.

---

## Ce qu'il te faut

| | |
|---|---|
| **PC** | Windows 10 ou 11. Pas besoin de carte graphique pour l'IA : la reconnaissance vocale tourne sur le processeur. |
| **Jeu** | Le Mans Ultimate (Steam), avec l'option **Enable Plugins** activée (voir plus bas). |
| **Micro et casque** | N'importe lesquels (casque gaming, micro USB...). |
| **Volant** | Facultatif. N'importe quelle marque : tu lies le bouton de ton choix. Sans volant, choisis une touche du clavier. |
| **Cerveau (IA)** | L'IA de ton choix : **Claude** ou **ChatGPT** avec ton abonnement, ou une clé API **Claude, ChatGPT, Gemini** (offre gratuite), **Mistral, Grok** ou **DeepSeek**. |
| **Internet** | Conseillé (IA et voix les plus naturelles). |

---

## Installation en 3 minutes

1. Clique sur **[⬇️ Télécharger suboptimal](https://github.com/setcho200/ingenieur-course-lmu/releases/latest/download/IngenieurCourseIA-Equipe-Setup.exe)** :
   le fichier `IngenieurCourseIA-Equipe-Setup.exe` se télécharge.
2. Double-clique dessus et suis l'installation (pas besoin de droits administrateur).
   Si Windows affiche « Windows a protégé votre ordinateur » : **Informations complémentaires** > **Exécuter quand même**.
3. Ouvre **suboptimal (équipe)** depuis le Bureau.

**Mettre à jour** : rien à faire à partir de la 0.13.0. L'appli télécharge la nouvelle version quand LMU est fermé, puis
l'installe à sa prochaine ouverture (ou tout de suite avec **Redémarrer maintenant**). Le bouton **Rechercher une mise à jour**, en bas à gauche, passe en orange dès qu'une version sort. Elle ne se coupe jamais toute seule, et
ne s'installe pas si LMU est ouvert. Tes réglages sont conservés. Avant la 0.13.0 ou avec la version portable : télécharge la
nouvelle version et installe-la par-dessus l'ancienne. Le numéro de version est dans **Réglages > L'appli**.
Les nouveautés de chaque version sont sur la page **[Toutes les versions](https://github.com/setcho200/ingenieur-course-lmu/releases)**.

---

## La fenêtre

- **Accueil** : cinq vérifications (ton IA, le jeu, ton micro, sa voix, ton volant). Une case ouvre son réglage.
- **Courses** : en solo. « Prendre la piste » lance la radio, et le dashboard se remplit dès que tu roules. Tu peux aussi
  créer le plan d'une course à venir, et rouvrir tour par tour tout ce que tu as roulé.
- **Endurance et équipe** : quatre étapes. Choisis ou crée l'endurance, envoie le lien d'invitation à tes pilotes,
  choisis ton nom, et vous arrivez tous sur la même vue partagée.
- **En piste**, tu n'as que la voix : aucun écran n'est fait pour le pilote. Le dashboard sert à préparer, et à
  l'équipier qui regarde.
- **Pendant tes essais**, laisse simplement l'appli ouverte : dès que le jeu tourne, elle enregistre tes tours toute
  seule, sans micro, sans voix et sans IA. L'accueil te dit combien de tours propres sont gardés. En course, sur le même
  circuit avec la même voiture, l'ingénieur connaît alors dès le départ ta conso d'énergie et d'essence, l'usure de tes
  pneus (gomme par gomme) et le temps d'un arrêt. Au bout de trois tours, ce sont les mesures de la course qui
  comptent ; si elles contredisent tes essais, ils sont oubliés. Le plus utile à rouler : un relais complet, puis un
  arrêt comme en course, en passant par la voie des stands (pas par le garage).
- **Créer** et **Préparer** : le planning des relais, les stratégies de pneus et tes essais comparés. Tout se recalcule
  quand tu changes une hypothèse.
- **En direct** : la course en cours (relais, classement, arrêt au stand, énergie, pneus, météo). Elle marche
  aussi sans micro ni voix.
  En haut, ce que l'ingénieur vient de dire au pilote ; radio éteinte, une phrase qu'un équipier peut lui dire.
- **Revoir** : chaque session roulée avec l'appli est gardée sur ton PC, dans le dossier `courses` des réglages.
- **Modifier mon dashboard** (Préparer, En direct, Revoir) : glisse une tuile pour la déplacer, tire son coin pour
  changer sa taille, masque celles qui ne te servent pas. L'appli s'en souvient, page par page.
- **Assistant** (à droite de Préparer, En direct et Revoir) : il connaît ce que la page affiche. Il peut proposer un
  changement de planning ; rien ne change sans ton appui sur « Appliquer ».
- Le repère « à vérifier en jeu » signale un chiffre jamais encore comparé au vrai jeu.
- **Réglages** : tout est sur une seule page (IA, touches, micro, voix, jeu, ingénieur, appli), avec l'état de chaque chose.

## Premier lancement

Au premier lancement, l'appli ouvre une page qui te fait tout régler, une chose à la fois. Tu peux la passer, et y revenir
avec « Refaire le réglage de départ » dans Réglages.

1. **Ton IA** (la première étape) : choisis-la, puis connecte-la.

   | IA | Avec ton abonnement | Avec une clé API |
   |---|---|---|
   | **Claude** (Anthropic) | ✅ Pro ou plus, via **Claude Code** (programme officiel) | ✅ |
   | **ChatGPT** (OpenAI) | ✅ Plus ou plus, via **Codex** (programme officiel) | ✅ |
   | **Gemini** (Google) | ❌ Google ne l'autorise pas dans une autre appli | ✅ **gratuite** jusqu'à une limite par jour (Google AI Studio, sans carte bancaire) |
   | **Mistral** (Le Chat) | ❌ | ✅ |
   | **Grok** (xAI) | ❌ | ✅ |
   | **DeepSeek** | ❌ | ✅ très bon marché |

   - **Abonnement** : **Installer** (une fenêtre bleue installe le programme officiel), puis **Se connecter**
     dans ton navigateur. L'étape passe à « Prêt » toute seule.
   - **Clé API** : **Créer une clé** ouvre la bonne page chez le fournisseur ; colle la clé, puis **Enregistrer**.
     Pour Gemini, elle est gratuite.
   - Toutes les IA ont les mêmes fonctions. « Comment faire ? » donne le pas à pas de chacune.
2. **Tes touches** : **Choisir**, puis appuie sur le bouton du volant ou la touche du clavier qui ouvrira la radio. Elle marche
   même quand le jeu est devant. Un deuxième bouton peut parler directement au stratège.
3. **Ton micro** : clique sur **Télécharger l'écoute** une seule fois (environ 480 Mo), choisis ton micro, puis **Tester**
   et parle : l'appli affiche ce qu'elle a compris.
4. **Sa voix** : choisis ton casque et son ton (énergique au départ), puis **Écouter**. L'appli te dit dans quel appareil il vient
   de parler. La voix est livrée avec l'appli, rien à télécharger.
5. **Le jeu** : dans LMU, Réglages > Gameplay > **Enable Plugins** = ON, puis quitte et relance complètement le jeu.
6. **Ton ingénieur** : ton prénom, la longueur de ses réponses, quand il parle de lui-même.

Quand tout est prêt, clique sur **Prendre la piste**.

**Avant une course importante**, roule quelques tours d'essais avec l'appli ouverte et pose deux ou trois questions.

**Après la course**, « Mes données » (en bas à gauche) puis « Télécharger les données » prépare un dossier dans tes
Téléchargements. Rien n'est envoyé : c'est toi qui choisis à qui le donner. Pour l'envoyer en ligne et libérer de la
place sur ton PC, choisis « Nettoyer mes données » (il faut un code d'envoi).

**Pour vérifier la télémétrie** : dans LMU, active « Automatically Record Telemetry » (réglages Gameplay). Le jeu enregistre alors
lui-même tes pneus et la météo, et l'appli les compare à ce qu'elle a lu dans `bilan.md`.

---

## En course

- **Maintiens** le bouton (bip d'ouverture), **parle**, **relâche** (bip de fermeture) : la réponse
  arrive dans le casque, phrase par phrase. Si ton bouton est difficile à garder enfoncé, choisis
  « Un appui ouvre, un appui ferme » dans Réglages.
- Appuyer pendant qu'il parle **lui coupe la parole**.
- **Deux agents à la radio**, avec la même voix :
  le **stratège** (carburant, arrêts, météo, rivaux) et l'**ingénieur**
  (pilotage, pneus, freins, voiture, réglages). Chaque question va automatiquement au bon ; pour
  choisir, commence par « Stratège, … » ou « Ingé, … », ou lie un 2e bouton au stratège.
- Les annonces arrivent **dès qu'il y a quelque chose à dire** (4 par tour au plus, espacées, sauf urgence :
  box ce tour, crevaison, drapeau). Dis **« débrief »** pour ce que tu as réussi, où tu perds et un
  objectif pour le relais suivant (la note sur 100 reste à l'écran).

**Exemples de questions**
- « Combien de tours d'essence ? » · « Si je fais du lift and coast, je gagne un tour ? »
- « Où je perds du temps sur la voiture devant ? » · « Dans quel secteur je suis lent ? »
- « Mes pneus tiennent un double relais ? » · « Il va pleuvoir ? On passe en pluie quand ? »
- « La voiture derrière revient ? » · « Quand est-ce que la voiture devant s'arrête ? »
- « J'ai des dégâts ? » · « Combien de temps il reste ? »
- « Je rentre » · « Je reste en piste » · « Je rentre ou je reste ? » · « Je perds combien au tour ? » : après un choc,
  réponse immédiate, sans IA. Si tu appuies sur la demande d'arrêt du jeu, il te dit aussitôt ce que l'arrêt comprend,
  le temps perdu et la place où tu ressors.
- « Et si je rentre maintenant ? » · « Et s'il y a une Full Course Yellow ? » · « Ça sous-vire en entrée, je règle quoi ? »

---

## Combien ça coûte ?

| Élément | Prix |
|---|---|
| L'application, la reconnaissance vocale, les voix, la télémétrie | **Gratuit** |
| Cerveau avec ton **abonnement Claude ou ChatGPT** | **Inclus** dans ton abonnement (les questions comptent dans ses limites d'utilisation) |
| Cerveau avec une **clé API Claude** | Environ **0,03 à 0,05 centime par question** avec Haiku, soit à peu près **0,50 $ pour 1 000 questions** |
| Cerveau avec une **clé API Gemini** | **Gratuit** jusqu'à la limite de Google AI Studio, puis à l'usage |
| Autres clés API (ChatGPT, Mistral, Grok, DeepSeek) | À l'usage, du même ordre que Claude Haiku avec les modèles rapides conseillés |
| Analyse continue (facultative) | De 0 à environ 150 000 jetons par heure selon le niveau choisi (l'estimation s'affiche dans Réglages) |

Rien n'est facturé quand tu n'appuies pas sur le bouton, sauf si tu actives l'analyse continue.
Avec une clé API, le coût de chaque réponse s'affiche dans « Tout ce qui s'est dit ».

---

## Questions fréquentes et dépannage

**C'est autorisé d'utiliser mon abonnement Claude ou ChatGPT ?**
Oui, de cette façon. L'application n'utilise pas ta connexion elle-même : elle lance le programme
officiel (**Claude Code** d'Anthropic, ou **Codex** d'OpenAI) que tu connectes toi-même à ton abonnement,
et lui pose les questions de course. Elle ne voit jamais ton mot de passe ni tes identifiants.
Pour Gemini, Google interdit ce fonctionnement avec les offres grand public : l'application passe donc
par une clé API (gratuite jusqu'à une limite par jour). Depuis juin 2026, Google ne sert d'ailleurs plus
les abonnements Gemini dans son propre programme en ligne de commande. Si un modèle Gemini atteint sa limite
gratuite, l'application passe toute seule au suivant (chaque modèle a sa propre limite).

**Quelle IA choisir ?**
Pour la radio, la rapidité compte le plus. Claude Haiku via Claude Code ou en clé API est le plus rapide
et le mieux testé. ChatGPT via Codex répond d'un bloc, donc une ou deux secondes plus tard (l'application
remplace les longues consignes de programmeur de Codex par celles de l'ingénieur et prend GPT-6 Luna, le
modèle le plus rapide). Gemini en clé API est un bon choix gratuit ; en endurance, garde l'analyse continue
sur « Arrêt » ou « Éco » pour rester dans la limite gratuite.

**Il faut une grosse carte graphique ?**
Non. La reconnaissance vocale tourne sur le processeur, et l'IA tourne dans le cloud. LMU garde
toute ta carte graphique.

**Ça marche avec mon volant (Fanatec, Logitech, Thrustmaster, Simucube, Moza, Simagic...) ?**
Oui : tout volant ou boîtier de boutons vu par Windows fonctionne. La marque est reconnue
automatiquement ; tu peux aussi choisir l'appareil dans le menu (utile avec plusieurs boîtiers). Si
Windows ne voit rien, choisis ta marque : l'application t'indique le logiciel du fabricant à installer.

| Problème | Solution |
|---|---|
| Télémétrie rouge « LMU est lancé mais n'envoie rien » | Enable Plugins = ON, puis relance complètement le jeu |
| Télémétrie orange « jeu connecté » | Sors du garage : l'ingénieur a besoin que tu sois en piste |
| Rien ne marche avec le jeu | Lance le jeu et l'application de la même façon (évite « en administrateur » pour un seul des deux) |
| Micro « son trop faible » | Vérifie le micro choisi, le bouton muet du casque, et Paramètres Windows > Confidentialité > Microphone |
| Il comprend mal | Parle après le bip, en phrases courtes. Si tu as une carte NVIDIA avec de la marge, choisis-la pour la reconnaissance vocale dans Réglages |
| Voix robotique | C'est la voix Windows de secours : dans Réglages, « Sa voix », choisis Julien, puis Écouter ; si ça continue, envoie tes données (voir plus bas) |
| Cerveau rouge « pas connecté » ou « connexion expirée » | Clique sur **Se connecter** et termine la connexion dans le navigateur |
| Cerveau orange « connecté avec une clé API » | Claude Code utilise une variable `ANTHROPIC_API_KEY` de ton PC : supprime-la pour revenir à l'abonnement |
| « Limite d'utilisation atteinte » | Limite de ton abonnement : attends un peu, ou passe en clé API |
| « Plus de crédit » (clé API) | Ajoute du crédit sur la console Claude |
| Réponses lentes | Choisis **Haiku** (le plus rapide) dans Réglages, et la reconnaissance vocale `base` au lieu de `small` |
| Le bouton Télécharger donne une ancienne version | Une nouvelle version met une dizaine de minutes à être publiée : réessaie un peu plus tard |

**Un bug ?** « Mes données » puis « Télécharger les données » prépare un dossier dans tes Téléchargements (**sans tes clés ni
tes identifiants**). Envoie-le à la personne qui t'a donné l'appli, avec ce qui s'est passé.

---

## Confidentialité

- Tes réglages et ta clé API restent **sur ton PC**, dans `%APPDATA%\IngenieurCourseIA-Equipe\config.ini`.
  Ne partage jamais ce fichier.
- Ta voix est transcrite **sur ton PC** : aucun enregistrement n'est envoyé sur Internet.
- Seuls le texte de ta question et un résumé de la télémétrie partent vers l'IA que tu as choisie.
- L'historique de tes tours est enregistré dans `%APPDATA%\IngenieurCourseIA-Equipe\historique` pour les analyses.
- **Mes données** (en bas à gauche) : « Télécharger les données » prépare dans Téléchargements un dossier avec tout ce
  que l'appli a lu, calculé, affiché et répondu, pour la vérifier. Il marche pendant la course et après. Il contient les noms des
  pilotes en course et ce que tu as dit à la radio (en texte), mais ni clé, ni jeton, ni ta voix. **Rien n'est envoyé** :
  c'est toi qui choisis à qui donner le fichier.
- **Nettoyer mes données** : seulement si tu le confirmes, l'appli envoie ce même dossier dans un espace en ligne privé
  (Supabase), que seule la personne qui t'a donné ton code peut ouvrir. Une fois l'envoi vérifié, elle efface de ton PC
  les relevés envoyés et les enregistrements complets, qui eux ne sont pas envoyés. Tes courses et tes essais restent.
- Pour améliorer l'IA un jour, l'appli range aussi tes sessions et tes réactions à l'ingénieur dans le dossier `recolte`
  des réglages : sans ton nom ni ta voix, les phrases de la radio à part. **Ce dossier n'est pas envoyé.** Dans Mes données, tu
  peux les voir, les effacer ou arrêter. Les effacer supprime aussi les enregistrements complets, mais ne touche ni à la page Revoir ni aux dernières radios (dossier `radio`).

---

## Pour les développeurs

<details>
<summary>Lancer depuis le code, architecture et fabrication</summary>

### Lancer depuis le code

1. Python 3.13 ou 3.14 (`1_installer.bat` essaie d'installer la 3.13 s'il n'en trouve aucun).
2. Double-clique sur `1_installer.bat`, puis sur `lancer_app.bat`.

### Comment ça marche

```
Bouton volant ─► Micro ─► Reconnaissance vocale ─► IA + télémétrie LMU ─► Voix ─► Casque
 (pygame-ce) (sounddevice) (faster-whisper, sur le PC) (Claude, ChatGPT, Gemini...)  (Kitten, en ligne, Windows)
```

| Dossier / fichier | Rôle |
|---|---|
| `app.py` | le lancement et les contrôles de fabrication |
| `ingenieur/fenetre.py` | la fenêtre : lien entre la page et le moteur (pywebview, WebView2) |
| `fenetre/` | la page affichée : écrans, tableaux, graphiques, police Saira (licence OFL) |
| `ingenieur/tableau.py`, `ingenieur/assistant.py` | les chiffres des tableaux, et l'assistant de chaque page |
| `ingenieur/` | cerveau, savoir LMU, écoute, voix, effet radio, micro, manettes, radio, analyse continue |
| `ingenieur/recolte.py` | les données rangées sur le PC pour améliorer l'IA plus tard (aucun envoi) |
| `ingenieur/carnet.py`, `ingenieur/dossier.py`, `ingenieur/revue.py` | tout ce que l'appli calcule et répond, le dossier à télécharger, les prévisions comparées au réel |
| `ingenieur/envoi.py`, `service/donnees.sql` | « Nettoyer mes données » : l'envoi en ligne, vérifié avant d'effacer |
| `ingenieur/miseajour.py` | la mise à jour automatique : recherche, téléchargement vérifié, installation |
| `telemetrie/` | lecture de la mémoire partagée `LMU_Data`, suivi de course, circuits, rangement par thèmes |
| `texte.py` / `lancer_texte.bat` | discuter au clavier, sans micro ni voix |
| `telemetrie_lmu.py` / `lmu_*.bat` | afficher la télémétrie, imiter le jeu, serveur local |
| `tests/` | tests unitaires |
| `banc/` / `banc.bat` | banc d'essai de l'IA : fausses courses, notation, amélioration des consignes (voir [banc/LISEZMOI.md](banc/LISEZMOI.md)) |
| `.github/workflows/exe-windows.yml` | fabrique, teste et publie l'installeur sur un PC Windows de GitHub |

### Publier une version

Chaque modification de la branche `equipe` refabrique et teste l'installeur, puis le publie dans
[Releases](https://github.com/setcho200/ingenieur-course-lmu/releases) avec l'étiquette `equipe-v<VERSION>`
(une dizaine de minutes). Pour changer de numéro, modifie le fichier `VERSION` et `app.py`.
**Les applis déjà installées prennent toutes seules la « dernière version » publiée** si son numéro est plus grand : ne publie
que ce qui est prêt pour tout le monde. Même numéro = pas de mise à jour chez ceux qui l'ont déjà.
`main` porte le code commun et ne publie plus rien (l'édition hors ligne est arrêtée depuis la 0.12.0). On reprend `main` dans
`equipe`, jamais l'inverse : `edition.py` dit quelle édition une branche fabrique.

La feuille de route est dans [ROADMAP.md](ROADMAP.md).

### Licences

Le format des structures de la mémoire partagée vient de pyLMUSharedMemory (licence MIT, voir
`telemetrie/LICENCE_pyLMUSharedMemory.txt`). Voix Kitten TTS 2 Mini (KittenML) : licence Apache 2.0.
Prononciation : eSpeak NG 1.52.0, programme séparé sous licence GPL v3, livré avec sa licence (dossier `espeak-ng`),
code source : https://github.com/espeak-ng/espeak-ng/tree/1.52.0
Le Mans Ultimate est une marque de ses propriétaires ; ce projet n'y est pas affilié.

</details>
