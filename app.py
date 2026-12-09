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

VERSION = "0.5.0"
COULEURS = {"vert": "#2ecc71", "orange": "#f39c12", "rouge": "#e74c3c", "gris": "#7f8c8d", "bleu": "#5dade2"}
SECONDAIRE = {"fg_color": "gray30", "hover_color": "gray38"}
MODELES_CLAUDE = {
    "Haiku 5.5 (le plus rapide, conseillé)": "claude-haiku-5-5",
    "Sonnet 5.5 (plus lent en course)": "claude-sonnet-5-5",
    "Opus 5.5 (lent, pour analyser)": "claude-opus-5-5",
}
MODES_CERVEAU = {"Mon abonnement Claude": "abonnement", "Clé API": "api"}
ANNONCES = {
    "Annonces : importantes": "importantes",
    "Annonces : toutes": "toutes",
    "Annonces : critiques seulement": "critiques",
    "Annonces : aucune": "aucune",
}
MOTEURS_VOIX = {
    "Auto (conseillé)": "auto",
    "Microsoft (en ligne)": "edge",
    "Supertonic (hors ligne)": "supertonic",
    "Piper (hors ligne)": "piper",
    "Windows (secours)": "windows",
}
SONS_RADIO = {"Radio F1": "f1", "Bip": "bip"}
VITESSES = ["-10%", "+0%", "+10%", "+20%", "+30%"]
PAR_DEFAUT = "Par défaut de Windows"
URL_CLES = "https://platform.claude.com/settings/keys"
QUESTION_TEST = "Combien de tours je peux encore faire avec mon essence ?"

ETATS_RADIO = {
    "arret": ("Radio éteinte", "gris"),
    "demarrage": ("Démarrage de la radio...", "orange"),
    "prete": ("Prête : appuie sur ton bouton pour parler", "vert"),
    "ecoute": ("Je t'écoute...", "bleu"),
    "comprehension": ("Je comprends ta question...", "orange"),
    "reflexion": ("L'ingénieur réfléchit...", "orange"),
    "parle": ("L'ingénieur te répond", "vert"),
}

AIDE_ABONNEMENT = """Ton abonnement Claude (Pro, Max, Team...) peut répondre à la radio, en passant par Claude Code, le programme officiel d'Anthropic.

1. Clique sur « Installer Claude Code » : une fenêtre bleue installe le programme (environ une minute). Ferme-la quand elle dit « Terminé ».
2. Clique sur « Se connecter » : ton navigateur s'ouvre, connecte-toi à ton compte Claude et accepte.
3. La pastille devient verte toute seule (ou clique sur « Vérifier »). « Question test » pose une vraie question pour vérifier que tout répond.

Pourquoi passer par Claude Code ?
Les règles d'Anthropic interdisent à une application de réutiliser ta connexion claude.ai elle-même. En revanche, tu as le droit d'utiliser Claude Code connecté à ton propre abonnement. L'application lui pose simplement les questions de course : elle ne voit jamais ton mot de passe ni tes identifiants.

Bon à savoir
- Les questions comptent dans les limites d'utilisation de ton abonnement. Avec Haiku, une question de course en consomme très peu.
- L'offre gratuite de Claude ne comprend pas Claude Code : il faut Pro ou plus. Sinon, choisis « Clé API » (facturée à l'usage, environ 0,05 centime par question avec Haiku).
- Si tu as aussi une variable ANTHROPIC_API_KEY sur ton PC, Claude Code peut l'utiliser à la place de l'abonnement : la pastille te le signale en orange."""


def inverse(dico, valeur, defaut):
    return next((k for k, v in dico.items() if v == valeur), defaut)


def ouvrir(chemin):
    """Ouvre un fichier ou un dossier avec le programme de Windows."""
    if sys.platform == "win32":
        os.startfile(chemin)  # noqa: S606
    else:
        webbrowser.open(str(chemin))


class Pastille(ctk.CTkFrame):
    def __init__(self, parent, taille=14):
        super().__init__(parent, width=taille, height=taille, corner_radius=taille // 2, fg_color=COULEURS["gris"])

    def couleur(self, c):
        self.configure(fg_color=COULEURS.get(c, c))


class Carte(ctk.CTkFrame):
    """Un bloc de l'écran : pastille de couleur, titre, état, aide et lignes de boutons."""

    def __init__(self, parent, titre, aide="", quand_change=None):
        super().__init__(parent, corner_radius=12)
        self.couleur = "gris"
        self.quand_change = quand_change
        self.grid_columnconfigure(1, weight=1)
        self.pastille = Pastille(self, 16)
        self.pastille.grid(row=0, column=0, rowspan=2, padx=(14, 8), pady=14, sticky="n")
        ctk.CTkLabel(self, text=titre, font=ctk.CTkFont(size=16, weight="bold"), anchor="w").grid(
            row=0, column=1, sticky="w", padx=4, pady=(10, 0))
        self.etat = ctk.CTkLabel(self, text="Pas encore vérifié", anchor="w", justify="left", wraplength=560)
        self.etat.grid(row=1, column=1, sticky="w", padx=4)
        self.aide_label = ctk.CTkLabel(self, text=aide, anchor="w", justify="left", wraplength=560,
                                       text_color="gray60", font=ctk.CTkFont(size=12))
        if aide:
            self.aide_label.grid(row=2, column=1, sticky="w", padx=4)
        self.lignes = ctk.CTkFrame(self, fg_color="transparent")
        self.lignes.grid(row=3, column=0, columnspan=2, sticky="we", padx=12, pady=(6, 12))
        self.zone = self.ligne()
        self.bind("<Configure>", self._ajuster_texte)

    def _ajuster_texte(self, evenement):
        largeur = max(250, evenement.width - 70)
        if abs(largeur - getattr(self, "_largeur", 0)) > 10:
            self._largeur = largeur
            self.etat.configure(wraplength=largeur)
            self.aide_label.configure(wraplength=largeur)

    def ligne(self, parent=None):
        """Ajoute une ligne de boutons sous les précédentes."""
        f = ctk.CTkFrame(parent or self.lignes, fg_color="transparent")
        f.pack(fill="x", pady=2)
        return f

    def afficher(self, couleur, texte):
        self.couleur = couleur
        self.pastille.couleur(couleur)
        self.etat.configure(text=texte)
        if self.quand_change:
            self.quand_change()

    def aide(self, texte):
        self.aide_label.configure(text=texte)
        if texte:
            self.aide_label.grid(row=2, column=1, sticky="w", padx=4)
        else:
            self.aide_label.grid_remove()

    def bouton(self, texte, commande, ligne=None, secondaire=False, **options):
        if secondaire:
            options = {**SECONDAIRE, **options}
        options.setdefault("width", 60)  # s'ajuste au texte
        b = ctk.CTkButton(ligne or self.zone, text=texte, command=commande, height=30, **options)
        b.pack(side="left", padx=(0, 6))
        return b

    def menu(self, valeurs, commande, ligne=None, largeur=180, valeur=None):
        m = ctk.CTkOptionMenu(ligne or self.zone, values=valeurs, command=commande, width=largeur,
                              height=30, dynamic_resizing=False)
        if valeur is not None:
            m.set(valeur)
        m.pack(side="left", padx=(0, 6))
        return m


class Application(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        if sys.platform == "win32":
            ctk.ThemeManager.theme["CTkFont"]["family"] = "Segoe UI"
        self.title(f"Ingénieur de course IA  (V{VERSION})")
        self.geometry("1240x820")
        self.minsize(1040, 680)
        self.cfg = config.charger()
        self.file_ui = queue.Queue()
        self.radio = None
        self.occupe = set()  # tâches en cours, pour éviter de lancer deux fois la même
        self.niveau_micro = 0.0
        self.questions = 0
        self.suivi_claude_jusqua = 0.0
        from ingenieur.manettes import surveillance
        self.manettes = surveillance()
        self.diag_lmu = diagnostic.DiagnosticLMU()

        self.grid_columnconfigure(0, weight=3, uniform="colonnes")
        self.grid_columnconfigure(1, weight=2, uniform="colonnes")
        self.grid_rowconfigure(1, weight=1)
        self.creer_entete()
        gauche = ctk.CTkScrollableFrame(self, label_text="Réglages et vérifications",
                                        label_font=ctk.CTkFont(size=13, weight="bold"))
        gauche.grid(row=1, column=0, sticky="nsew", padx=(14, 7), pady=(0, 14))
        gauche.grid_columnconfigure(0, weight=1)
        droite = ctk.CTkFrame(self, corner_radius=12)
        droite.grid(row=1, column=1, sticky="nsew", padx=(7, 14), pady=(0, 14))

        self.cartes = {}
        self.creer_claude(gauche)
        self.creer_lmu(gauche)
        self.creer_ecoute(gauche)
        self.creer_micro(gauche)
        self.creer_voix(gauche)
        self.creer_volant(gauche)
        self.creer_radio(droite)
        self.maj_resume()

        self.bind("<KeyPress-space>", self._espace_appuye)
        self.bind("<KeyRelease-space>", self._espace_relache)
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

    def carte(self, cle, parent, titre, aide=""):
        c = Carte(parent, titre, aide, quand_change=self.maj_resume)
        c.grid(sticky="we", pady=6, padx=4)
        self.cartes[cle] = c
        return c

    def fenetre_texte(self, titre, texte):
        f = ctk.CTkToplevel(self)
        f.title(titre)
        f.geometry("660x500")
        boite = ctk.CTkTextbox(f, wrap="word", font=ctk.CTkFont(size=14))
        boite.pack(fill="both", expand=True, padx=12, pady=(12, 6))
        boite.insert("1.0", texte)
        boite.configure(state="disabled")
        ctk.CTkButton(f, text="Fermer", command=f.destroy, width=100).pack(pady=(0, 12))
        f.after(100, f.lift)

    def verifier_tout(self):
        self.verifier_claude()
        self.verifier_lmu()
        self.verifier_ecoute()
        self.lister_micros()
        self.lister_sorties()

    # ================================================================== en-tête : prêt à rouler ?
    def creer_entete(self):
        e = ctk.CTkFrame(self, corner_radius=12)
        e.grid(row=0, column=0, columnspan=2, sticky="we", padx=14, pady=14)
        e.grid_columnconfigure(1, weight=1)
        titre = ctk.CTkFrame(e, fg_color="transparent")
        titre.grid(row=0, column=0, rowspan=2, padx=16, pady=10, sticky="w")
        ctk.CTkLabel(titre, text="Ingénieur de course IA", font=ctk.CTkFont(size=22, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(titre, text=f"Le Mans Ultimate  ·  version {VERSION}", text_color="gray60",
                     font=ctk.CTkFont(size=12)).pack(anchor="w")
        self.resume = ctk.CTkLabel(e, text="", font=ctk.CTkFont(size=15, weight="bold"), anchor="e")
        self.resume.grid(row=0, column=1, sticky="e", padx=16, pady=(12, 2))
        self.puces_zone = ctk.CTkFrame(e, fg_color="transparent")
        self.puces_zone.grid(row=1, column=1, sticky="e", padx=16, pady=(0, 12))
        self.puces = {}

    def ajouter_puce(self, cle, nom):
        f = ctk.CTkFrame(self.puces_zone, fg_color="transparent")
        f.pack(side="left", padx=(10, 0))
        p = Pastille(f, 10)
        p.pack(side="left", padx=(0, 4))
        ctk.CTkLabel(f, text=nom, font=ctk.CTkFont(size=12), text_color="gray75").pack(side="left")
        self.puces[cle] = p

    def maj_resume(self):
        if not hasattr(self, "resume"):
            return
        noms = {"claude": "Cerveau", "lmu": "Télémétrie", "ecoute": "Écoute", "micro": "Micro",
                "voix": "Voix", "volant": "Volant"}
        for cle, carte in self.cartes.items():
            if cle not in self.puces:
                self.ajouter_puce(cle, noms.get(cle, cle))
            self.puces[cle].couleur(carte.couleur)
        essentiels = [k for k in ("claude", "lmu", "ecoute", "micro", "voix") if k in self.cartes]
        a_regler = [noms[k] for k in essentiels if self.cartes[k].couleur in ("rouge", "orange")]
        en_cours = [k for k in essentiels if self.cartes[k].couleur == "gris"]
        if a_regler:
            self.resume.configure(text=f"À régler : {', '.join(a_regler)}", text_color=COULEURS["orange"])
        elif en_cours:
            self.resume.configure(text="Vérification en cours...", text_color="gray70")
        else:
            self.resume.configure(text="Tout est prêt : lance la radio !", text_color=COULEURS["vert"])

    # ================================================================== 1. Claude
    def creer_claude(self, parent):
        c = self.carte_claude = self.carte("claude", parent, "1. Cerveau : Claude")
        mode = self.cfg["cerveau"]["mode"]
        self.choix_mode = ctk.CTkSegmentedButton(c.zone, values=list(MODES_CERVEAU), command=self.changer_mode)
        self.choix_mode.set(inverse(MODES_CERVEAU, mode, list(MODES_CERVEAU)[0]))
        self.choix_mode.pack(side="left", padx=(0, 6))
        self.choix_modele = c.menu(
            list(MODELES_CLAUDE), lambda v: (self.modifier("cerveau", "modele", MODELES_CLAUDE[v]), self.verifier_claude()),
            largeur=220, valeur=inverse(MODELES_CLAUDE, self.cfg["cerveau"]["modele"], list(MODELES_CLAUDE)[0]))

        self.lignes_mode = {"abonnement": c.ligne(), "api": c.ligne()}
        l = self.lignes_mode["abonnement"]
        self.bouton_installer = c.bouton("Installer Claude Code", self.installer_claude, ligne=l)
        c.bouton("Se connecter", self.connecter_claude, ligne=l)
        c.bouton("Vérifier", self.verifier_claude, ligne=l, secondaire=True, width=80)
        self.bouton_test_claude = c.bouton("Question test", self.tester_claude, ligne=l, secondaire=True, width=110)
        c.bouton("Comment ça marche ?", lambda: self.fenetre_texte("Utiliser ton abonnement Claude", AIDE_ABONNEMENT),
                 ligne=l, secondaire=True)
        l = self.lignes_mode["api"]
        c.bouton("Entrer ma clé", self.entrer_cle, ligne=l, width=110)
        c.bouton("Créer une clé", lambda: webbrowser.open(URL_CLES), ligne=l, secondaire=True, width=110)
        c.bouton("Vérifier", self.verifier_claude, ligne=l, secondaire=True, width=80)
        c.bouton("Question test", self.tester_claude, ligne=l, secondaire=True, width=110)
        self.afficher_mode()

    def mode(self):
        return self.cfg["cerveau"]["mode"]

    def afficher_mode(self):
        for nom, ligne in self.lignes_mode.items():
            ligne.pack_forget()
        self.lignes_mode[self.mode()].pack(fill="x", pady=2)
        if self.mode() == "abonnement":
            self.carte_claude.aide("Réponses avec ton abonnement Claude (Pro ou plus), via Claude Code, le programme "
                                   "officiel d'Anthropic. Rien à payer en plus.")
        else:
            self.carte_claude.aide("Clé API Claude, facturée à l'usage : environ 0,05 centime par question avec Haiku.")

    def changer_mode(self, valeur):
        self.modifier("cerveau", "mode", MODES_CERVEAU[valeur])
        self.afficher_mode()
        self.verifier_claude()

    def installer_claude(self):
        from ingenieur import claude_code
        try:
            claude_code.installer_claude_code()
        except Exception as err:
            self.carte_claude.afficher("rouge", f"Impossible d'ouvrir l'installation : {err}")
            return
        self.carte_claude.afficher("gris", "Installation dans la fenêtre bleue... Quand elle dit « Terminé », "
                                           "ferme-la et clique sur « Se connecter ».")
        self.suivre_claude()

    def connecter_claude(self):
        from ingenieur import claude_code
        if not claude_code.trouver_claude():
            self.carte_claude.afficher("rouge", "Installe d'abord Claude Code (bouton « Installer Claude Code »).")
            return
        try:
            claude_code.connecter_claude_code()
        except Exception as err:
            self.carte_claude.afficher("rouge", f"Impossible d'ouvrir la connexion : {err}")
            return
        self.carte_claude.afficher("gris", "Connecte-toi dans ton navigateur... La pastille passera au vert toute seule.")
        self.suivre_claude()

    def suivre_claude(self):
        """Après une installation ou une connexion, revérifie toutes les 4 s pendant 3 minutes."""
        self.suivi_claude_jusqua = time.monotonic() + 180
        self.after(4000, self._suivi_claude)

    def _suivi_claude(self):
        if self.mode() != "abonnement" or time.monotonic() > self.suivi_claude_jusqua:
            return
        if self.carte_claude.couleur == "vert":
            return
        from ingenieur import claude_code
        modele = self.cfg["cerveau"]["modele"]

        def suivi():
            r = claude_code.etat_connexion()
            return claude_code.verifier_complet(modele) if r[0] != "rouge" else r

        self.tache("claude_suivi", suivi,
                   lambda r: self.carte_claude.afficher(*r) if isinstance(r, tuple) and r[0] == "vert" else None)
        self.after(4000, self._suivi_claude)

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
        if self.mode() == "abonnement":
            from ingenieur import claude_code
            modele = self.cfg["cerveau"]["modele"]
            fonction = lambda: claude_code.verifier_complet(modele)  # noqa: E731
        else:
            cle, modele = self.cfg["cerveau"]["cle_api"], self.cfg["cerveau"]["modele"]
            fonction = lambda: diagnostic.verifier_claude(cle, modele)  # noqa: E731

        def fin(r):
            if isinstance(r, tuple):
                self.carte_claude.afficher(*r)
                if self.mode() == "abonnement":
                    self.bouton_installer.configure(text="Réinstaller" if "pas installé" not in r[1] else "Installer Claude Code")
            else:
                self.carte_claude.afficher("rouge", str(r))

        self.tache("claude", fonction, fin)

    def tester_claude(self):
        """Pose une vraie question sur une fausse course, pour vérifier que Claude répond."""
        self.carte_claude.afficher("gris", f"Question test : « {QUESTION_TEST} »...")
        cfg = config.charger()

        def test():
            from ingenieur.contexte import construire_contexte
            from ingenieur.moteur import creer_ingenieur
            from ingenieur.sources import ouvrir_suivi
            ingenieur = creer_ingenieur(cfg)
            suivi = ouvrir_suivi("simulation", demarrer=False)
            suivi.source.avance_rapide(suivi.ingerer)  # fausse course déjà commencée
            try:
                debut = time.monotonic()
                reponse = ingenieur.repondre(QUESTION_TEST, construire_contexte(suivi), au_fil=lambda x: None)
                return reponse, time.monotonic() - debut
            finally:
                if hasattr(ingenieur, "fermer"):
                    ingenieur.fermer()

        def fin(r):
            if isinstance(r, Exception):
                from ingenieur.cerveau import message_erreur
                self.carte_claude.afficher("rouge", f"Pas de réponse : {message_erreur(r)}")
            else:
                reponse, duree = r
                self.carte_claude.afficher("vert", f"Claude répond ({duree:.1f} s) : « {reponse} »")

        self.tache("test_claude", test, fin)

    # ================================================================== 2. LMU
    def creer_lmu(self, parent):
        c = self.carte_lmu = self.carte("lmu", parent, "2. Télémétrie Le Mans Ultimate")
        self.choix_source = ctk.CTkSegmentedButton(c.zone, values=["LMU en direct", "Fausse course (test)"],
                                                   command=self.changer_source)
        self.choix_source.set("LMU en direct" if self.cfg["telemetrie"]["source"] == "lmu" else "Fausse course (test)")
        self.choix_source.pack(side="left", padx=(0, 6))
        c.bouton("Comment activer ?", lambda: self.fenetre_texte("Activer la télémétrie LMU", diagnostic.AIDE_LMU))
        c.bouton("Lancer LMU", lambda: webbrowser.open(f"steam://rungameid/{diagnostic.ID_STEAM_LMU}"), secondaire=True)
        ligne = c.ligne()
        c.menu(list(ANNONCES), lambda v: self.modifier("annonces", "niveau", ANNONCES[v]), ligne=ligne, largeur=240,
               valeur=inverse(ANNONCES, self.cfg.get("annonces", "niveau", fallback="importantes"), list(ANNONCES)[0]))
        ctk.CTkLabel(ligne, text="l'ingénieur parle tout seul (carburant, drapeaux, dégâts...)",
                     text_color="gray60").pack(side="left")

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
        c = self.carte_ecoute = self.carte("ecoute", parent, "3. Reconnaissance vocale (gratuite, sur ton PC)",
                                           "small = bon compromis. Si la compréhension est lente, essaie base.")
        m = self.cfg["ecoute"]["modele"]
        self.choix_ecoute = c.menu([f"{n} ({t})" for n, t in diagnostic.TAILLES_MODELES.items()],
                                   lambda v: (self.modifier("ecoute", "modele", v.split()[0]), self.verifier_ecoute()),
                                   largeur=170, valeur=f"{m} ({diagnostic.TAILLES_MODELES.get(m, '?')})")
        self.bouton_telecharger = c.bouton("Télécharger", self.telecharger_ecoute)

    def verifier_ecoute(self):
        m = self.cfg["ecoute"]["modele"]

        def fin(present):
            if present is True:
                self.carte_ecoute.afficher("vert", f"Modèle « {m} » prêt.")
                self.precharger_ecoute()
            else:
                self.carte_ecoute.afficher("orange", f"Modèle « {m} » à télécharger une fois "
                                                     f"({diagnostic.TAILLES_MODELES.get(m, '?')}).")

        self.tache("ecoute", lambda: diagnostic.modele_ecoute_present(m), fin)

    def precharger_ecoute(self):
        """Charge le modèle en mémoire dès maintenant : la radio démarre ensuite tout de suite."""
        m, materiel = self.cfg["ecoute"]["modele"], self.cfg["ecoute"]["materiel"]

        def charger():
            from ingenieur.moteur import charger_ecoute
            charger_ecoute(m, materiel)

        def fin(r):
            if isinstance(r, Exception):
                self.carte_ecoute.afficher("rouge", f"Modèle « {m} » illisible : {r}. Retélécharge-le.")
            elif self.cfg["ecoute"]["modele"] == m:
                self.carte_ecoute.afficher("vert", f"Modèle « {m} » prêt et chargé.")

        self.tache(f"prechargement_{m}", charger, fin)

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
        c = self.carte_micro = self.carte("micro", parent, "4. Micro")
        self.choix_micro = c.menu([PAR_DEFAUT], lambda v: self.modifier("micro", "appareil", "" if v == PAR_DEFAUT else v),
                                  largeur=300)
        self.bouton_test_micro = c.bouton("Tester (4 s)", self.tester_micro)
        c.bouton("Actualiser", self.lister_micros, secondaire=True, width=90)
        self.barre_micro = ctk.CTkProgressBar(c, height=10)
        self.barre_micro.set(0)
        self.barre_micro.grid(row=4, column=0, columnspan=2, sticky="we", padx=14, pady=(0, 12))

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
                self.carte_micro.afficher("rouge", "Aucun micro détecté. Branche ton casque puis clique sur Actualiser.")
            else:
                self.carte_micro.afficher("vert", f"Micro : {trouve or 'celui par défaut de Windows'}. "
                                                  "Clique sur « Tester » pour vérifier le niveau.")

        self.tache("micros", lister, fin)

    def tester_micro(self):
        if self.radio:
            return
        self.carte_micro.afficher("gris", "Parle maintenant... (4 secondes)")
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
        c = self.carte_voix = self.carte("voix", parent, "5. Voix de l'ingénieur (gratuite)",
                                         "Auto : voix Microsoft en ligne (Rémy et Vivienne sont les plus naturelles). "
                                         "Sans Internet : Supertonic ou Piper hors ligne si tu les as téléchargées, "
                                         "sinon la voix Windows (robotique).")
        from ingenieur.voix import VOIX_FR, VOIX_PIPER, VOIX_SUPERTONIC
        v = self.cfg["voix"]
        self.choix_sortie = c.menu([PAR_DEFAUT], lambda x: self.modifier("voix", "sortie", "" if x == PAR_DEFAUT else x),
                                   largeur=300)
        self.bouton_test_voix = c.bouton("Tester", self.tester_voix, width=80)
        l2 = c.ligne()
        self.choix_moteur = c.menu(list(MOTEURS_VOIX), lambda x: (self.modifier("voix", "moteur", MOTEURS_VOIX[x]),
                                                                  self.verifier_voix()),
                                   ligne=l2, largeur=190, valeur=inverse(MOTEURS_VOIX, v["moteur"], "Auto (conseillé)"))
        self.choix_voix = c.menu(list(VOIX_FR), lambda x: self.modifier("voix", "voix_edge", VOIX_FR[x]), ligne=l2,
                                 largeur=250, valeur=inverse(VOIX_FR, v["voix_edge"], list(VOIX_FR)[0]))
        ctk.CTkLabel(l2, text="vitesse", text_color="gray60").pack(side="left", padx=(6, 4))
        self.choix_vitesse = c.menu(VITESSES, lambda x: self.modifier("voix", "vitesse", x), ligne=l2, largeur=80,
                                    valeur=v["vitesse"])
        l3 = c.ligne()
        ctk.CTkLabel(l3, text="Hors ligne :", text_color="gray60", width=80, anchor="w").pack(side="left")
        self.choix_super = c.menu(list(VOIX_SUPERTONIC), lambda x: self.modifier("voix", "voix_super", VOIX_SUPERTONIC[x]),
                                  ligne=l3, largeur=110, valeur=inverse(VOIX_SUPERTONIC, v["voix_super"], "Homme 1"))
        self.bouton_super = c.bouton("Supertonic, naturelle (400 Mo)", self.telecharger_super, ligne=l3, secondaire=True)
        self.choix_piper = c.menu(list(VOIX_PIPER), lambda x: (self.modifier("voix", "voix_piper", VOIX_PIPER[x]),
                                                               self.verifier_voix()),
                                  ligne=l3, largeur=120, valeur=inverse(VOIX_PIPER, v["voix_piper"], list(VOIX_PIPER)[0]))
        self.bouton_piper = c.bouton("Piper (60 Mo)", self.telecharger_piper, ligne=l3, secondaire=True)
        l4 = c.ligne()
        ctk.CTkLabel(l4, text="Effet radio :", text_color="gray60", width=80, anchor="w").pack(side="left")
        self.curseur_effet = ctk.CTkSlider(l4, from_=0, to=100, number_of_steps=20, width=200,
                                           command=self.changer_effet)
        self.curseur_effet.set(float(v["effet_radio"]))
        self.curseur_effet.pack(side="left", padx=(0, 6))
        self.texte_effet = ctk.CTkLabel(l4, text="", width=120, anchor="w")
        self.texte_effet.pack(side="left", padx=(0, 10))
        self.changer_effet(float(v["effet_radio"]), enregistrer=False)
        ctk.CTkLabel(l4, text="bruit du micro :", text_color="gray60").pack(side="left", padx=(0, 4))
        self.choix_son_radio = ctk.CTkSegmentedButton(l4, values=list(SONS_RADIO),
                                                      command=lambda x: self.modifier("voix", "son_radio", SONS_RADIO[x]))
        self.choix_son_radio.set(inverse(SONS_RADIO, v["son_radio"], "Radio F1"))
        self.choix_son_radio.pack(side="left")

    def changer_effet(self, valeur, enregistrer=True):
        valeur = int(round(float(valeur)))
        nom = "voix propre" if valeur == 0 else "léger" if valeur <= 30 else "radio" if valeur <= 70 else "radio franche"
        self.texte_effet.configure(text=f"{valeur} %  ({nom})")
        if enregistrer:
            # On enregistre quand le curseur s'arrête (pas à chaque pixel).
            if getattr(self, "_effet_en_attente", None):
                self.after_cancel(self._effet_en_attente)
            self._effet_en_attente = self.after(400, lambda: self.modifier("voix", "effet_radio", valeur))

    def lister_sorties(self):
        def fin(noms):
            if isinstance(noms, Exception):
                self.carte_voix.afficher("rouge", f"Aucune sortie audio : {noms}")
                return
            self.choix_sortie.configure(values=[PAR_DEFAUT] + noms)
            actuel = self.cfg["voix"]["sortie"]
            trouve = next((n for n in noms if actuel and actuel.lower() in n.lower()), None)
            self.choix_sortie.set(trouve or PAR_DEFAUT)
            if actuel and not trouve:
                self.carte_voix.afficher("orange", f"Sortie « {actuel} » introuvable : branche le casque ou choisis-en une autre.")
            else:
                self.verifier_voix()

        from ingenieur.voix import sorties_audio
        self.tache("sorties", sorties_audio, fin)

    def verifier_voix(self):
        from ingenieur.voix import piper_presente, supertonic_present
        v = self.cfg["voix"]
        piper = piper_presente(v["voix_piper"])
        sup = supertonic_present()
        self.bouton_piper.configure(text="Piper installée" if piper else "Piper (60 Mo)",
                                    state="disabled" if piper else "normal")
        self.bouton_super.configure(text="Supertonic installée" if sup else "Supertonic, naturelle (400 Mo)",
                                    state="disabled" if sup else "normal")
        moteur = v["moteur"]
        if moteur == "piper" and not piper:
            self.carte_voix.afficher("orange", "Voix Piper choisie mais pas téléchargée : clique sur « Piper (60 Mo) ».")
        elif moteur == "supertonic" and not sup:
            self.carte_voix.afficher("orange", "Voix Supertonic choisie mais pas téléchargée : clique sur « Supertonic ».")
        elif moteur == "windows":
            self.carte_voix.afficher("orange", "Voix Windows : elle marche partout mais elle est robotique.")
        elif moteur in ("piper", "supertonic"):
            self.carte_voix.afficher("vert", f"Voix {moteur.capitalize()} hors ligne prête. Clique sur « Tester ».")
        else:
            secours = ("Supertonic" if sup else "Piper" if piper else None)
            texte = (f"voix {secours} hors ligne prête en secours" if secours else
                     "voix Windows (robotique) en secours : télécharge Supertonic pour un meilleur secours")
            self.carte_voix.afficher("vert", f"Voix Microsoft en ligne, {texte}. Clique sur « Tester ».")

    def _telecharger_voix(self, nom_tache, bouton, libelle, fonction):
        bouton.configure(state="disabled")
        self.carte_voix.afficher("gris", f"Téléchargement de {libelle}... (garde l'appli ouverte)")

        def fin(r):
            if isinstance(r, Exception):
                bouton.configure(state="normal")
                self.carte_voix.afficher("rouge", f"Échec du téléchargement : {r}. Vérifie Internet et réessaie.")
            else:
                self.verifier_voix()

        self.tache(nom_tache, fonction, fin)

    def telecharger_piper(self):
        from ingenieur.voix import telecharger_piper
        nom = self.cfg["voix"]["voix_piper"]

        def progression(fraction):
            self.dans_ui(self.carte_voix.afficher, "gris", f"Téléchargement de la voix Piper... {fraction:.0%}")

        self._telecharger_voix("piper", self.bouton_piper, "la voix Piper",
                               lambda: telecharger_piper(nom, progression))

    def telecharger_super(self):
        from ingenieur.voix import telecharger_supertonic
        self._telecharger_voix("supertonic", self.bouton_super, "la voix Supertonic (400 Mo, quelques minutes)",
                               telecharger_supertonic)

    def tester_voix(self):
        if self.radio:
            return
        self.bouton_test_voix.configure(state="disabled")
        self.carte_voix.afficher("gris", "Test en cours...")
        v = dict(self.cfg["voix"])
        v["effet_radio"] = str(int(self.curseur_effet.get()))

        def test():
            from ingenieur.voix import Voix
            voix = Voix.depuis_config(v)
            voix.bip(aigu=True)
            voix.dire("Radio check. Les pneus sont en température, on rentre dans deux tours. Tu m'entends bien ?")
            voix.bip(aigu=False)
            return voix.dernier_moteur

        def fin(r):
            self.bouton_test_voix.configure(state="normal")
            noms = {"edge": "voix Microsoft en ligne", "supertonic": "voix Supertonic hors ligne",
                    "piper": "voix Piper hors ligne", "windows": "voix Windows"}
            if isinstance(r, Exception):
                self.carte_voix.afficher("rouge", f"Pas de voix : {r}")
            elif r == "windows" and v["moteur"] != "windows":
                self.carte_voix.afficher("orange", "Les autres voix n'ont pas répondu : c'est la voix Windows (robotique) "
                                                   "que tu as entendue. Vérifie Internet, ou télécharge Supertonic.")
            else:
                self.carte_voix.afficher("vert", f"Tu dois avoir entendu « Radio check » ({noms.get(r, r)}).")

        self.tache("test_voix", test, fin)

    # ================================================================== 6. volant
    def creer_volant(self, parent):
        c = self.carte_volant = self.carte("volant", parent, "6. Bouton « ouvrir la radio » du volant",
                                           "Garde-le appuyé pour parler, relâche pour envoyer. Appuyer pendant que "
                                           "l'ingénieur parle lui coupe la parole.")
        self.bouton_lier = c.bouton("Lier un bouton", self.lier_bouton)
        c.bouton("Effacer", self.effacer_bouton, secondaire=True, width=80)
        self.temoin = ctk.CTkLabel(c.zone, text="relâché", text_color=COULEURS["gris"], width=90,
                                   font=ctk.CTkFont(weight="bold"))
        self.temoin.pack(side="left", padx=8)
        self.afficher_bouton()

    def afficher_bouton(self):
        b = self.cfg.getint("volant", "bouton")
        nom = self.cfg["volant"]["manette"]
        if b < 0:
            vues = self.manettes.manettes()
            self.carte_volant.afficher("orange", "Aucun bouton lié (la barre d'espace marche quand même). "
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
        if self.radio:
            self.radio.cfg = self.cfg

    # ================================================================== radio (colonne de droite)
    def creer_radio(self, parent):
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(5, weight=1)
        self.bouton_radio = ctk.CTkButton(parent, text="▶  LANCER LA RADIO", height=64, corner_radius=12,
                                          font=ctk.CTkFont(size=20, weight="bold"),
                                          fg_color="#1e8449", hover_color="#196f3d", command=self.basculer_radio)
        self.bouton_radio.grid(row=0, column=0, sticky="we", padx=16, pady=(16, 10))

        etat = ctk.CTkFrame(parent, fg_color="gray17", corner_radius=10)
        etat.grid(row=1, column=0, sticky="we", padx=16, pady=4)
        self.pastille_radio = Pastille(etat, 14)
        self.pastille_radio.pack(side="left", padx=(14, 8), pady=14)
        self.etat_radio = ctk.CTkLabel(etat, text="", font=ctk.CTkFont(size=16, weight="bold"), anchor="w")
        self.etat_radio.pack(side="left", fill="x", expand=True)
        self.afficher_etat_radio("arret")

        self.bouton_parler = ctk.CTkButton(parent, text="Maintenir pour parler (ou barre d'espace)",
                                           height=44, state="disabled", **SECONDAIRE)
        self.bouton_parler.grid(row=2, column=0, sticky="we", padx=16, pady=(8, 4))
        self.bouton_parler.bind("<ButtonPress-1>", lambda e: self.appui_ecran(True))
        self.bouton_parler.bind("<ButtonRelease-1>", lambda e: self.appui_ecran(False))
        self.barre_radio = ctk.CTkProgressBar(parent, height=10)
        self.barre_radio.set(0)
        self.barre_radio.grid(row=3, column=0, sticky="we", padx=16, pady=6)
        self.compteur = ctk.CTkLabel(parent, text="", anchor="w", text_color="gray60")
        self.compteur.grid(row=4, column=0, sticky="we", padx=16)
        self.maj_compteur()
        self.journal = ctk.CTkTextbox(parent, wrap="word", font=ctk.CTkFont(size=14), corner_radius=10)
        self.journal.grid(row=5, column=0, sticky="nsew", padx=16, pady=(6, 8))
        self.journal.tag_config("pilote", foreground="#5dade2")
        self.journal.tag_config("inge", foreground="#58d68d")
        self.journal.tag_config("annonce", foreground="#f5b041")
        self.journal.tag_config("erreur", foreground="#ec7063")
        self.journal.tag_config("info", foreground="gray60")
        pied = ctk.CTkFrame(parent, fg_color="transparent")
        pied.grid(row=6, column=0, sticky="we", padx=16, pady=(0, 14))
        ctk.CTkButton(pied, text="Effacer", width=80, height=26, command=lambda: self.journal.delete("1.0", "end"),
                      **SECONDAIRE).pack(side="left", padx=(0, 6))
        ctk.CTkButton(pied, text="Dossier des réglages", height=26, command=self.ouvrir_reglages,
                      **SECONDAIRE).pack(side="left", padx=(0, 6))
        ctk.CTkButton(pied, text="Journal technique", height=26, command=self.ouvrir_journal_technique,
                      **SECONDAIRE).pack(side="left")
        self.ecrire("Bienvenue ! Quand le résumé en haut dit « Tout est prêt », lance la radio.", "info")

    def afficher_etat_radio(self, etat):
        texte, couleur = ETATS_RADIO.get(etat, (etat, "gris"))
        self.pastille_radio.couleur(couleur)
        self.etat_radio.configure(text=texte, text_color=COULEURS.get(couleur) if etat != "arret" else "gray70")

    def maj_compteur(self):
        if self.mode() == "abonnement":
            self.compteur.configure(text=f"Questions cette session : {self.questions}  ·  inclus dans ton abonnement")
        else:
            cout = self.radio.ingenieur.cout_total * 100 if self.radio and self.radio.ingenieur else 0
            self.compteur.configure(text=f"Questions cette session : {self.questions}  ·  dépensé : {cout:.3f} centime")

    def ecrire(self, texte, genre="info"):
        prefixe = {"pilote": "Toi  > ", "inge": "Ingé > ", "annonce": "Ingé (annonce) > "}.get(genre, "")
        self.journal.insert("end", f"{time.strftime('%H:%M:%S')}  {prefixe}{texte}\n", genre)
        self.journal.see("end")
        if genre == "inge":
            self.questions += 1
            self.maj_compteur()
        if genre == "erreur" and "Se connecter" in texte:
            self.carte_claude.afficher("rouge", texte)  # la pastille du cerveau dit la vérité

    def ouvrir_reglages(self):
        config.dossier().mkdir(parents=True, exist_ok=True)
        ouvrir(config.dossier())

    def ouvrir_journal_technique(self):
        chemin = config.dossier() / "journal.txt"
        if chemin.exists():
            ouvrir(chemin)
        else:
            self.ecrire("Pas encore de journal technique (il se crée quand l'application tourne en .exe).", "info")

    def basculer_radio(self):
        if self.radio:
            self.radio.arreter()
            self.bouton_radio.configure(state="disabled", text="Arrêt...")
            return
        from ingenieur.moteur import Radio
        self.cfg = config.charger()
        if self.cfg.getint("volant", "bouton") < 0:
            self.ecrire("Pas de bouton de volant lié : utilise « Maintenir pour parler » ou la barre d'espace.", "info")
        if self.mode() == "abonnement" and self.carte_claude.couleur == "rouge":
            self.ecrire("Attention : Claude Code n'est pas prêt (étape 1). La radio démarre, mais Claude ne pourra pas répondre.", "erreur")
        self.radio = Radio(self.cfg, self.manettes,
                           journal=lambda t, g: self.dans_ui(self.ecrire, t, g),
                           niveau=self.recevoir_niveau,
                           fin=lambda: self.dans_ui(self.radio_arretee),
                           etat=lambda e: self.dans_ui(self.afficher_etat_radio, e))
        self.radio.start()
        self.maj_compteur()
        self.bouton_radio.configure(text="■  ARRÊTER LA RADIO", fg_color="#922b21", hover_color="#7b241c")
        self.bouton_parler.configure(state="normal")
        for b in (self.bouton_test_micro, self.bouton_test_voix):
            b.configure(state="disabled")

    def radio_arretee(self):
        self.radio = None
        self.ecrire("Radio arrêtée.", "info")
        self.afficher_etat_radio("arret")
        self.bouton_radio.configure(state="normal", text="▶  LANCER LA RADIO", fg_color="#1e8449", hover_color="#196f3d")
        self.bouton_parler.configure(state="disabled")
        for b in (self.bouton_test_micro, self.bouton_test_voix):
            b.configure(state="normal")

    def _espace_appuye(self, evenement):
        if not isinstance(evenement.widget, (ctk.CTkEntry, ctk.CTkTextbox)) and "entry" not in str(evenement.widget):
            self.appui_ecran(True)

    def _espace_relache(self, evenement):
        self.appui_ecran(False)

    def appui_ecran(self, appuye):
        if self.radio:
            (self.radio.appui_ecran.set if appuye else self.radio.appui_ecran.clear)()

    # ================================================================== rafraîchissement
    def rafraichir_rapide(self):
        """20 fois par seconde : témoin du bouton du volant et niveau du micro."""
        b = self.cfg.getint("volant", "bouton")
        appuye = (b >= 0 and self.manettes.est_appuye(self.cfg["volant"]["manette"], b)) or \
            bool(self.radio and self.radio.appui_ecran.is_set())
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
        radio = self.radio
        if radio:
            radio.arreter()
            radio.join(timeout=2)
            if radio.ingenieur is not None and hasattr(radio.ingenieur, "fermer"):
                radio.ingenieur.fermer()  # ne pas laisser Claude Code tourner après la fermeture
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

    def suivi_simulation():
        from ingenieur.contexte import construire_contexte
        from ingenieur.sources import ouvrir_suivi
        suivi = ouvrir_suivi("simulation", demarrer=False)
        suivi.source.avance_rapide(suivi.ingerer)
        return f"tableau de bord de {len(construire_contexte(suivi).split())} mots"

    etape("suivi de course (fausse course)", suivi_simulation)
    def voix_en_ligne():
        import asyncio

        from ingenieur.voix import synthese_edge
        return f"{asyncio.run(synthese_edge('Radio check', 'fr-FR-HenriNeural', '+0%')).getbuffer().nbytes} octets"

    etape("voix en ligne", voix_en_ligne)

    def voix_hors_ligne():
        from ingenieur.voix import VOIX_PIPER, Voix, piper_presente, telecharger_piper
        tailles = []
        for nom in VOIX_PIPER.values():
            if not piper_presente(nom):
                telecharger_piper(nom)
            v = Voix.__new__(Voix)  # sans ouvrir de sortie audio (pas de carte son sur le serveur)
            v.voix_piper, v.vitesse = nom, "+10%"
            tailles.append(f"{nom} {v._piper('Radio check, tu m entends ?').getbuffer().nbytes} octets")
        return ", ".join(tailles)

    etape("voix hors ligne (Piper)", voix_hors_ligne)

    def voix_supertonic():
        import time as t
        from ingenieur.voix import VOIX_SUPERTONIC, Voix, supertonic_present, telecharger_supertonic
        if not supertonic_present():
            telecharger_supertonic()
        v = Voix.__new__(Voix)
        v.vitesse = "+10%"
        resultats = []
        for code in ("M1", "F1"):
            v.voix_super = code
            debut = t.monotonic()
            x, sr = v._supertonic("Radio check. Les pneus sont en température, on rentre dans deux tours.")
            resultats.append(f"{code} {len(x) / sr:.1f} s de voix en {t.monotonic() - debut:.1f} s")
        return f"{len(VOIX_SUPERTONIC)} voix ; " + ", ".join(resultats)

    etape("voix hors ligne (Supertonic)", voix_supertonic)

    def chaine_son():
        import asyncio

        import numpy as np
        import pygame

        from ingenieur import radio_fx
        from ingenieur.voix import synthese_edge
        os.environ["SDL_AUDIODRIVER"] = "dummy"  # pas de carte son sur le serveur de test
        pygame.mixer.init(44100, -16, 2)
        resume = []
        for nom in ("fr-FR-RemyMultilingualNeural", "fr-FR-VivienneMultilingualNeural", "fr-FR-DeniseNeural"):
            mp3 = asyncio.run(synthese_edge("Radio check", nom, "+10%"))
            x = pygame.sndarray.array(pygame.mixer.Sound(file=mp3)).astype(np.float32).mean(axis=1) / 32768
            resume.append(f"{nom.split('-')[2][:6]} {len(x) / 44100:.1f} s")
        y = radio_fx.appliquer_effet(x, 44100, 60)
        assert np.isfinite(y).all() and len(y) == len(x)
        resume.append(f"effet radio OK, bruits {len(radio_fx.son_ouverture(44100))}/{len(radio_fx.son_fermeture(44100))}")
        return ", ".join(resume)

    etape("voix Microsoft + effet radio", chaine_son)
    etape("voie abonnement", lambda: __import__("ingenieur.claude_code", fromlist=["x"]).etat_connexion()[1])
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
