"""Ingénieur de course IA : l'application (fenêtre).

- Vérifie que tout est branché : Claude, télémétrie LMU, reconnaissance vocale, micro, voix, volant.
- Propose un bouton pour réparer ou expliquer chaque problème.
- Permet de lier le bouton du volant qui « ouvre la radio ».
- Lance la radio.

Lancement depuis le code : python app.py   (l'exécutable fait la même chose)
"""

import os
import queue
import sys
import threading
import time
import traceback
import webbrowser

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")

from ingenieur import config  # noqa: E402

# Une application fenêtrée n'a pas de console : on écrit les messages dans un fichier journal.
if sys.stdout is None or sys.stderr is None:
    config.dossier().mkdir(parents=True, exist_ok=True)
    _journal = open(config.dossier() / "journal.txt", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or _journal
    sys.stderr = sys.stderr or _journal

import customtkinter as ctk  # noqa: E402

from ingenieur import diagnostic  # noqa: E402

VERSION = "0.2"
COULEURS = {"vert": "#2ecc71", "orange": "#f39c12", "rouge": "#e74c3c", "gris": "#7f8c8d"}
MODELES_CLAUDE = {
    "Haiku 5.5 (économique)": "claude-haiku-5-5",
    "Sonnet 5.5 (plus fin)": "claude-sonnet-5-5",
    "Opus 5.5 (le plus cher)": "claude-opus-5-5",
}
PAR_DEFAUT = "Par défaut de Windows"
URL_CLES = "https://platform.claude.com/settings/keys"


def inverse(dico, valeur, defaut):
    return next((k for k, v in dico.items() if v == valeur), defaut)


class Carte(ctk.CTkFrame):
    """Un bloc de l'écran : pastille de couleur, titre, état et zone de boutons."""

    def __init__(self, parent, titre, aide=""):
        super().__init__(parent, corner_radius=10)
        self.grid_columnconfigure(1, weight=1)
        self.pastille = ctk.CTkFrame(self, width=16, height=16, corner_radius=8, fg_color=COULEURS["gris"])
        self.pastille.grid(row=0, column=0, rowspan=2, padx=(12, 6), pady=12, sticky="n")
        ctk.CTkLabel(self, text=titre, font=ctk.CTkFont(size=15, weight="bold"), anchor="w").grid(
            row=0, column=1, sticky="w", padx=4, pady=(8, 0))
        self.etat = ctk.CTkLabel(self, text="Pas encore vérifié", anchor="w", justify="left", wraplength=430)
        self.etat.grid(row=1, column=1, sticky="w", padx=4)
        if aide:
            ctk.CTkLabel(self, text=aide, anchor="w", justify="left", wraplength=430, text_color="gray60",
                         font=ctk.CTkFont(size=11)).grid(row=2, column=1, sticky="w", padx=4)
        self.zone = ctk.CTkFrame(self, fg_color="transparent")
        self.zone.grid(row=3, column=0, columnspan=2, sticky="we", padx=10, pady=(4, 10))

    def afficher(self, couleur, texte):
        self.pastille.configure(fg_color=COULEURS.get(couleur, couleur))
        self.etat.configure(text=texte)

    def bouton(self, texte, commande, **options):
        b = ctk.CTkButton(self.zone, text=texte, command=commande, height=28, **options)
        b.pack(side="left", padx=(0, 6), pady=2)
        return b


class Application(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        self.title(f"Ingénieur de course IA  (V{VERSION})")
        self.geometry("1180x800")
        self.minsize(1000, 650)
        self.cfg = config.charger()
        self.file_ui = queue.Queue()
        self.radio = None
        self.occupe = set()  # tâches en cours, pour éviter de lancer deux fois la même
        self.niveau_micro = 0.0
        from ingenieur.manettes import surveillance
        self.manettes = surveillance()
        self.diag_lmu = diagnostic.DiagnosticLMU()

        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2)
        self.grid_rowconfigure(0, weight=1)
        gauche = ctk.CTkScrollableFrame(self, label_text="Vérifications")
        gauche.grid(row=0, column=0, sticky="nsew", padx=(12, 6), pady=12)
        gauche.grid_columnconfigure(0, weight=1)
        droite = ctk.CTkFrame(self)
        droite.grid(row=0, column=1, sticky="nsew", padx=(6, 12), pady=12)

        self.creer_claude(gauche)
        self.creer_lmu(gauche)
        self.creer_ecoute(gauche)
        self.creer_micro(gauche)
        self.creer_voix(gauche)
        self.creer_volant(gauche)
        self.creer_radio(droite)

        self.bind("<KeyPress-space>", lambda e: self.appui_ecran(True))
        self.bind("<KeyRelease-space>", lambda e: self.appui_ecran(False))
        self.protocol("WM_DELETE_WINDOW", self.fermer)
        self.after(50, self.vider_file)
        self.after(100, self.rafraichir_rapide)
        self.after(300, self.verifier_tout)
        self.after(2000, self.verifier_lmu_auto)

    # ================================================================== outils
    def dans_ui(self, fonction, *args):
        """Demande au fil de la fenêtre d'exécuter fonction(*args) (les autres fils n'y touchent pas)."""
        self.file_ui.put((fonction, args))

    def vider_file(self):
        try:
            while True:
                fonction, args = self.file_ui.get_nowait()
                fonction(*args)
        except queue.Empty:
            pass
        self.after(50, self.vider_file)

    def tache(self, nom, fonction, fin=None):
        """Lance fonction() en arrière-plan ; fin(résultat) est appelé dans la fenêtre ensuite."""
        if nom in self.occupe:
            return
        self.occupe.add(nom)

        def executer():
            try:
                resultat = fonction()
            except Exception as err:
                traceback.print_exc()
                resultat = err
            self.dans_ui(self._fin_tache, nom, fin, resultat)

        threading.Thread(target=executer, daemon=True).start()

    def _fin_tache(self, nom, fin, resultat):
        self.occupe.discard(nom)
        if fin:
            fin(resultat)

    def modifier(self, section, cle, valeur):
        self.cfg = config.modifier(section, cle, valeur)

    def fenetre_texte(self, titre, texte):
        f = ctk.CTkToplevel(self)
        f.title(titre)
        f.geometry("620x420")
        boite = ctk.CTkTextbox(f, wrap="word", font=ctk.CTkFont(size=13))
        boite.pack(fill="both", expand=True, padx=12, pady=12)
        boite.insert("1.0", texte)
        boite.configure(state="disabled")
        f.after(100, f.lift)

    def verifier_tout(self):
        self.verifier_claude()
        self.verifier_lmu()
        self.verifier_ecoute()
        self.lister_micros()
        self.lister_sorties()

    # ================================================================== 1. Claude
    def creer_claude(self, parent):
        c = self.carte_claude = Carte(parent, "1. Cerveau : Claude",
                                      "Seule partie payante (API Claude, à l'usage) : environ 0,05 centime "
                                      "par question avec Haiku. Ton abonnement claude.ai ne peut pas servir ici.")
        c.grid(sticky="we", pady=6, padx=4)
        self.choix_modele = ctk.CTkOptionMenu(
            c.zone, values=list(MODELES_CLAUDE), width=190,
            command=lambda v: (self.modifier("cerveau", "modele", MODELES_CLAUDE[v]), self.verifier_claude()))
        self.choix_modele.set(inverse(MODELES_CLAUDE, self.cfg["cerveau"]["modele"], list(MODELES_CLAUDE)[0]))
        self.choix_modele.pack(side="left", padx=(0, 6))
        c.bouton("Entrer ma clé", self.entrer_cle, width=110)
        c.bouton("Créer une clé", lambda: webbrowser.open(URL_CLES), fg_color="gray30", width=110)
        c.bouton("Vérifier", self.verifier_claude, fg_color="gray30", width=80)

    def entrer_cle(self):
        dialogue = ctk.CTkInputDialog(title="Clé API Claude",
                                      text="Colle ta clé API (elle commence par sk-ant-).\n"
                                           "Elle reste sur ce PC, dans tes réglages Windows.")
        cle = (dialogue.get_input() or "").strip()
        if cle:
            self.modifier("cerveau", "cle_api", cle)
            self.verifier_claude()

    def verifier_claude(self):
        self.carte_claude.afficher("gris", "Vérification...")
        cle, modele = self.cfg["cerveau"]["cle_api"], self.cfg["cerveau"]["modele"]
        self.tache("claude", lambda: diagnostic.verifier_claude(cle, modele),
                   lambda r: self.carte_claude.afficher(*r) if isinstance(r, tuple) else
                   self.carte_claude.afficher("rouge", str(r)))

    # ================================================================== 2. LMU
    def creer_lmu(self, parent):
        c = self.carte_lmu = Carte(parent, "2. Télémétrie Le Mans Ultimate")
        c.grid(sticky="we", pady=6, padx=4)
        self.choix_source = ctk.CTkSegmentedButton(c.zone, values=["LMU en direct", "Fausse course (test)"],
                                                   command=self.changer_source)
        self.choix_source.set("LMU en direct" if self.cfg["telemetrie"]["source"] == "lmu" else "Fausse course (test)")
        self.choix_source.pack(side="left", padx=(0, 6))
        c.bouton("Comment activer ?", lambda: self.fenetre_texte("Activer la télémétrie LMU", diagnostic.AIDE_LMU))
        c.bouton("Lancer LMU", lambda: webbrowser.open(f"steam://rungameid/{diagnostic.ID_STEAM_LMU}"), fg_color="gray30")

    def changer_source(self, valeur):
        self.modifier("telemetrie", "source", "lmu" if valeur == "LMU en direct" else "simulation")
        self.verifier_lmu()

    def verifier_lmu(self):
        if self.cfg["telemetrie"]["source"] != "lmu":
            self.carte_lmu.afficher("vert", "Fausse course active : parfait pour tester sans le jeu.")
        else:
            self.tache("lmu", self.diag_lmu.verifier,
                       lambda r: self.carte_lmu.afficher(*r) if isinstance(r, tuple) else
                       self.carte_lmu.afficher("rouge", str(r)))

    def verifier_lmu_auto(self):
        if self.cfg["telemetrie"]["source"] == "lmu":
            self.tache("lmu", self.diag_lmu.verifier,
                       lambda r: self.carte_lmu.afficher(*r) if isinstance(r, tuple) else None)
        self.after(2000, self.verifier_lmu_auto)

    # ================================================================== 3. reconnaissance vocale
    def creer_ecoute(self, parent):
        c = self.carte_ecoute = Carte(parent, "3. Reconnaissance vocale (gratuite, sur ton PC)",
                                      "small = bon compromis. Si les réponses tardent, essaie base.")
        c.grid(sticky="we", pady=6, padx=4)
        self.choix_ecoute = ctk.CTkOptionMenu(
            c.zone, values=[f"{m} ({t})" for m, t in diagnostic.TAILLES_MODELES.items()], width=170,
            command=lambda v: (self.modifier("ecoute", "modele", v.split()[0]), self.verifier_ecoute()))
        m = self.cfg["ecoute"]["modele"]
        self.choix_ecoute.set(f"{m} ({diagnostic.TAILLES_MODELES.get(m, '?')})")
        self.choix_ecoute.pack(side="left", padx=(0, 6))
        self.bouton_telecharger = c.bouton("Télécharger", self.telecharger_ecoute)

    def verifier_ecoute(self):
        m = self.cfg["ecoute"]["modele"]
        self.tache("ecoute", lambda: diagnostic.modele_ecoute_present(m), lambda present: (
            self.carte_ecoute.afficher("vert", f"Modèle « {m} » prêt.") if present is True else
            self.carte_ecoute.afficher("orange", f"Modèle « {m} » à télécharger une fois "
                                                 f"({diagnostic.TAILLES_MODELES.get(m, '?')}).")))

    def telecharger_ecoute(self):
        m = self.cfg["ecoute"]["modele"]
        self.carte_ecoute.afficher("gris", f"Téléchargement du modèle « {m} »... (quelques minutes)")
        self.bouton_telecharger.configure(state="disabled")

        def fin(r):
            self.bouton_telecharger.configure(state="normal")
            if isinstance(r, Exception):
                self.carte_ecoute.afficher("rouge", f"Échec du téléchargement : {r}. Vérifie Internet et réessaie.")
            else:
                self.verifier_ecoute()

        self.tache("telechargement", lambda: diagnostic.telecharger_modele_ecoute(m), fin)

    # ================================================================== 4. micro
    def creer_micro(self, parent):
        c = self.carte_micro = Carte(parent, "4. Micro")
        c.grid(sticky="we", pady=6, padx=4)
        self.choix_micro = ctk.CTkOptionMenu(c.zone, values=[PAR_DEFAUT], width=260, dynamic_resizing=False,
                                             command=lambda v: self.modifier("micro", "appareil", "" if v == PAR_DEFAUT else v))
        self.choix_micro.pack(side="left", padx=(0, 6))
        self.bouton_test_micro = c.bouton("Tester (4 s)", self.tester_micro)
        c.bouton("Actualiser", self.lister_micros, width=90, fg_color="gray30")
        self.barre_micro = ctk.CTkProgressBar(c, height=10)
        self.barre_micro.set(0)
        self.barre_micro.grid(row=4, column=0, columnspan=2, sticky="we", padx=12, pady=(0, 10))

    def lister_micros(self):
        def lister():
            from ingenieur.micro import micros
            return [n for _, n in micros()]

        def fin(noms):
            if isinstance(noms, Exception):
                self.carte_micro.afficher("rouge", f"Impossible de lister les micros : {noms}")
                return
            self.choix_micro.configure(values=[PAR_DEFAUT] + noms)
            actuel = self.cfg["micro"]["appareil"]
            trouve = next((n for n in noms if actuel and actuel.lower() in n.lower()), None)
            self.choix_micro.set(trouve or PAR_DEFAUT)
            if actuel and not trouve:
                self.carte_micro.afficher("orange", f"Micro « {actuel} » introuvable : branche le casque ou choisis-en un autre.")
            elif not noms:
                self.carte_micro.afficher("rouge", "Aucun micro détecté.")
            else:
                self.carte_micro.afficher("gris", "Choisis ton micro (casque HyperX) puis teste-le.")

        self.tache("micros", lister, fin)

    def tester_micro(self):
        if self.radio:
            return
        self.carte_micro.afficher("gris", "Parle maintenant...")
        self.bouton_test_micro.configure(state="disabled")
        appareil, modele = self.cfg["micro"]["appareil"], self.cfg["ecoute"]["modele"]

        def test():
            from ingenieur.micro import Enregistreur, trouver_micro
            micro = Enregistreur(trouver_micro(appareil), self.recevoir_niveau)
            micro.demarrer()
            time.sleep(4)
            son = micro.arreter()
            niveau = float(abs(son).max()) if len(son) else 0.0
            texte = None
            if niveau >= 0.05 and diagnostic.modele_ecoute_present(modele):
                from ingenieur.moteur import charger_ecoute
                texte = charger_ecoute(modele, self.cfg["ecoute"]["materiel"]).transcrire(son)
            return niveau, texte

        def fin(r):
            self.bouton_test_micro.configure(state="normal")
            if isinstance(r, Exception):
                self.carte_micro.afficher("rouge", f"Micro inutilisable : {r}")
                return
            niveau, texte = r
            if niveau < 0.05:
                self.carte_micro.afficher("rouge", f"Son trop faible ({niveau:.2f}). Micro coupé, mauvais micro choisi, "
                                                   "ou micro bloqué dans Paramètres Windows > Confidentialité > Microphone.")
            elif texte is None:
                self.carte_micro.afficher("vert", f"Micro OK (niveau {niveau:.2f}). Télécharge le modèle (étape 3) pour tester la compréhension.")
            else:
                self.carte_micro.afficher("vert" if texte else "orange", f"Micro OK. J'ai compris : « {texte or '...rien'} »")

        self.tache("test_micro", test, fin)

    def recevoir_niveau(self, niveau):
        self.niveau_micro = niveau  # lu par rafraichir_rapide (pas d'appel à la fenêtre depuis le fil audio)

    # ================================================================== 5. voix
    def creer_voix(self, parent):
        c = self.carte_voix = Carte(parent, "5. Voix de l'ingénieur (gratuite)",
                                    "Voix en ligne Microsoft (Internet), voix Windows hors ligne en secours.")
        c.grid(sticky="we", pady=6, padx=4)
        from ingenieur.voix import VOIX_FR
        self.voix_fr = VOIX_FR
        self.choix_sortie = ctk.CTkOptionMenu(c.zone, values=[PAR_DEFAUT], width=220, dynamic_resizing=False,
                                              command=lambda v: self.modifier("voix", "sortie", "" if v == PAR_DEFAUT else v))
        self.choix_sortie.pack(side="left", padx=(0, 6))
        self.choix_voix = ctk.CTkOptionMenu(c.zone, values=list(VOIX_FR), width=150,
                                            command=lambda v: self.modifier("voix", "voix_edge", VOIX_FR[v]))
        self.choix_voix.set(inverse(VOIX_FR, self.cfg["voix"]["voix_edge"], list(VOIX_FR)[0]))
        self.choix_voix.pack(side="left", padx=(0, 6))
        self.bouton_test_voix = c.bouton("Tester", self.tester_voix, width=80)

    def lister_sorties(self):
        def fin(noms):
            if isinstance(noms, Exception):
                self.carte_voix.afficher("rouge", f"Aucune sortie audio : {noms}")
                return
            self.choix_sortie.configure(values=[PAR_DEFAUT] + noms)
            actuel = self.cfg["voix"]["sortie"]
            trouve = next((n for n in noms if actuel and actuel.lower() in n.lower()), None)
            self.choix_sortie.set(trouve or PAR_DEFAUT)
            self.carte_voix.afficher("orange" if actuel and not trouve else "gris",
                                     f"Sortie « {actuel} » introuvable." if actuel and not trouve else
                                     "Choisis la sortie (casque) puis clique sur Tester.")

        from ingenieur.voix import sorties_audio
        self.tache("sorties", sorties_audio, fin)

    def tester_voix(self):
        if self.radio:
            return
        self.bouton_test_voix.configure(state="disabled")
        self.carte_voix.afficher("gris", "Test en cours...")
        v = dict(self.cfg["voix"])

        def test():
            from ingenieur.voix import Voix
            voix = Voix(v["moteur"], v["voix_edge"], v["vitesse"], v["sortie"])
            voix.bip()
            voix.dire("Radio check. Tu m'entends bien ?")
            return voix.edge_ok

        def fin(r):
            self.bouton_test_voix.configure(state="normal")
            if isinstance(r, Exception):
                self.carte_voix.afficher("rouge", f"Pas de voix : {r}")
            elif r:
                self.carte_voix.afficher("vert", "Voix en ligne OK. Tu dois avoir entendu « Radio check ».")
            else:
                self.carte_voix.afficher("orange", "Voix en ligne injoignable (Internet ?) : la voix Windows prend le relais.")

        self.tache("test_voix", test, fin)

    # ================================================================== 6. volant
    def creer_volant(self, parent):
        c = self.carte_volant = Carte(parent, "6. Bouton « ouvrir la radio » du volant",
                                      "Garde-le appuyé pour parler, relâche pour envoyer. Appuyer pendant que "
                                      "l'ingénieur parle lui coupe la parole.")
        c.grid(sticky="we", pady=6, padx=4)
        self.bouton_lier = c.bouton("Lier un bouton", self.lier_bouton)
        c.bouton("Effacer", self.effacer_bouton, fg_color="gray30", width=80)
        self.temoin = ctk.CTkLabel(c.zone, text="relâché", text_color=COULEURS["gris"], width=90)
        self.temoin.pack(side="left", padx=8)
        self.afficher_bouton()

    def afficher_bouton(self):
        b = self.cfg.getint("volant", "bouton")
        nom = self.cfg["volant"]["manette"]
        if b < 0:
            vues = self.manettes.manettes()
            self.carte_volant.afficher("orange", "Aucun bouton lié. Clique sur « Lier un bouton ». "
                                       + (f"Manettes vues : {', '.join(vues)}" if vues else "Aucune manette vue : volant branché ?"))
        elif nom in self.manettes.manettes():
            self.carte_volant.afficher("vert", f"{nom}, bouton {b + 1}")
        else:
            self.carte_volant.afficher("rouge", f"{nom} (bouton {b + 1}) n'est pas branché.")

    def lier_bouton(self):
        if self.manettes.erreur:
            self.carte_volant.afficher("rouge", f"Lecture des manettes impossible : {self.manettes.erreur}")
            return
        self.carte_volant.afficher("gris", "Appuie maintenant sur le bouton du volant... (15 s)")
        self.bouton_lier.configure(state="disabled")
        self._capture_en_cours = time.monotonic()

        def recu(nom, bouton):  # appelé depuis le fil des manettes
            self.dans_ui(self._bouton_recu, nom, bouton)

        self.manettes.capturer(recu)
        self.after(15000, self._fin_capture, self._capture_en_cours)

    def _bouton_recu(self, nom, bouton):
        self._capture_en_cours = None
        self.bouton_lier.configure(state="normal")
        self.modifier("volant", "manette", nom)
        self.modifier("volant", "bouton", bouton)
        self.afficher_bouton()
        if self.radio:
            self.radio.cfg = self.cfg

    def _fin_capture(self, jeton):
        if getattr(self, "_capture_en_cours", None) == jeton:
            self.manettes.annuler_capture()
            self._capture_en_cours = None
            self.bouton_lier.configure(state="normal")
            self.afficher_bouton()

    def effacer_bouton(self):
        self.modifier("volant", "bouton", -1)
        self.afficher_bouton()

    # ================================================================== radio (colonne de droite)
    def creer_radio(self, parent):
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(4, weight=1)
        self.bouton_radio = ctk.CTkButton(parent, text="▶  LANCER LA RADIO", height=64,
                                          font=ctk.CTkFont(size=20, weight="bold"),
                                          fg_color="#1e8449", hover_color="#196f3d", command=self.basculer_radio)
        self.bouton_radio.grid(row=0, column=0, sticky="we", padx=14, pady=(14, 8))
        self.bouton_parler = ctk.CTkButton(parent, text="Maintenir pour parler (ou barre d'espace)",
                                           height=40, fg_color="gray25", state="disabled")
        self.bouton_parler.grid(row=1, column=0, sticky="we", padx=14, pady=4)
        self.bouton_parler.bind("<ButtonPress-1>", lambda e: self.appui_ecran(True))
        self.bouton_parler.bind("<ButtonRelease-1>", lambda e: self.appui_ecran(False))
        self.barre_radio = ctk.CTkProgressBar(parent, height=10)
        self.barre_radio.set(0)
        self.barre_radio.grid(row=2, column=0, sticky="we", padx=14, pady=6)
        self.cout = ctk.CTkLabel(parent, text="Dépensé cette session : 0 centime", anchor="w", text_color="gray60")
        self.cout.grid(row=3, column=0, sticky="we", padx=14)
        self.journal = ctk.CTkTextbox(parent, wrap="word", font=ctk.CTkFont(size=13))
        self.journal.grid(row=4, column=0, sticky="nsew", padx=14, pady=(6, 14))
        self.journal.tag_config("pilote", foreground="#5dade2")
        self.journal.tag_config("inge", foreground="#58d68d")
        self.journal.tag_config("erreur", foreground="#ec7063")
        self.journal.tag_config("info", foreground="gray60")
        self.ecrire("Bienvenue ! Vérifie que les pastilles sont vertes, puis lance la radio.", "info")

    def ecrire(self, texte, genre="info"):
        prefixe = {"pilote": "Toi  > ", "inge": "Ingé > "}.get(genre, "")
        self.journal.insert("end", f"{time.strftime('%H:%M:%S')}  {prefixe}{texte}\n", genre)
        self.journal.see("end")
        if genre == "inge" and self.radio and self.radio.ingenieur:
            self.cout.configure(text=f"Dépensé cette session : {self.radio.ingenieur.cout_total * 100:.3f} centime")

    def basculer_radio(self):
        if self.radio:
            self.radio.arreter()
            self.bouton_radio.configure(state="disabled", text="Arrêt...")
            return
        from ingenieur.moteur import Radio
        self.cfg = config.charger()
        if self.cfg.getint("volant", "bouton") < 0:
            self.ecrire("Pas de bouton de volant lié : utilise le bouton « Maintenir pour parler » ou la barre d'espace.", "info")
        self.radio = Radio(self.cfg, self.manettes,
                           journal=lambda t, g: self.dans_ui(self.ecrire, t, g),
                           niveau=self.recevoir_niveau,
                           fin=lambda: self.dans_ui(self.radio_arretee))
        self.radio.start()
        self.bouton_radio.configure(text="■  ARRÊTER LA RADIO", fg_color="#922b21", hover_color="#7b241c")
        self.bouton_parler.configure(state="normal")
        for b in (self.bouton_test_micro, self.bouton_test_voix):
            b.configure(state="disabled")

    def radio_arretee(self):
        self.radio = None
        self.ecrire("Radio arrêtée.", "info")
        self.bouton_radio.configure(state="normal", text="▶  LANCER LA RADIO", fg_color="#1e8449", hover_color="#196f3d")
        self.bouton_parler.configure(state="disabled")
        for b in (self.bouton_test_micro, self.bouton_test_voix):
            b.configure(state="normal")

    def appui_ecran(self, appuye):
        if self.radio:
            (self.radio.appui_ecran.set if appuye else self.radio.appui_ecran.clear)()

    # ================================================================== rafraîchissement
    def rafraichir_rapide(self):
        """20 fois par seconde : témoin du bouton du volant et niveau du micro."""
        b = self.cfg.getint("volant", "bouton")
        appuye = b >= 0 and self.manettes.est_appuye(self.cfg["volant"]["manette"], b)
        self.temoin.configure(text="APPUYÉ" if appuye else "relâché",
                              text_color=COULEURS["vert"] if appuye else COULEURS["gris"])
        niveau = min(1.0, self.niveau_micro * 2)
        self.barre_micro.set(niveau)
        self.barre_radio.set(niveau)
        if not hasattr(self, "_dernier_volant") or time.monotonic() - self._dernier_volant > 2:
            self._dernier_volant = time.monotonic()
            if getattr(self, "_capture_en_cours", None) is None:
                self.afficher_bouton()
        self.after(50, self.rafraichir_rapide)

    def fermer(self):
        if self.radio:
            self.radio.arreter()
        self.destroy()


def verifier_installation(chemin_rapport):
    """Mode de test automatique (utilisé lors de la fabrication de l'exe) : vérifie que tout s'importe."""
    lignes, ok = [], True

    def etape(nom, fonction):
        nonlocal ok
        try:
            lignes.append(f"OK   {nom} : {fonction()}")
        except Exception as err:
            ok = False
            lignes.append(f"ECHEC {nom} : {type(err).__name__}: {err}")

    etape("fenêtre", lambda: (ctk.CTk().destroy(), "créée")[1])
    etape("anthropic", lambda: __import__("anthropic").__version__)
    etape("sounddevice", lambda: __import__("sounddevice").get_portaudio_version()[1])
    etape("pygame", lambda: __import__("pygame").version.ver)
    etape("manettes", lambda: (__import__("ingenieur.manettes", fromlist=["x"]).surveillance().erreur or "ok"))
    etape("télémétrie LMU", lambda: diagnostic.DiagnosticLMU().verifier())
    def voix_en_ligne():
        import asyncio

        from ingenieur.voix import synthese_edge
        return f"{asyncio.run(synthese_edge('Radio check', 'fr-FR-HenriNeural', '+0%')).getbuffer().nbytes} octets"

    etape("voix en ligne", voix_en_ligne)
    etape("reconnaissance vocale", lambda: repr(__import__("ingenieur.ecoute", fromlist=["x"]).Ecoute("tiny").transcrire(
        __import__("numpy").zeros(16000, dtype="float32"))))
    with open(chemin_rapport, "w", encoding="utf-8") as f:
        f.write("\n".join(lignes) + "\n")
    return ok


def main():
    if "--verifier" in sys.argv:
        chemin = sys.argv[sys.argv.index("--verifier") + 1]
        sys.exit(0 if verifier_installation(chemin) else 1)
    Application().mainloop()


if __name__ == "__main__":
    main()
