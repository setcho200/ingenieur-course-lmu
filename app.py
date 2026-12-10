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

VERSION = "0.8.0"
# Couleurs d'état, adoucies pour un fond sombre.
COULEURS = {"vert": "#3fb97f", "orange": "#e0a35a", "rouge": "#d9675f", "gris": "#6c7785", "bleu": "#5a9bd8"}

# Palette « stand de nuit » : thème sombre seul, accent vert doux.
FOND = "#14181d"
PANNEAU = "#1c2127"
PANNEAU_2 = "#242a32"
BORDURE = "#313944"
TEXTE = "#e6ebf0"
TEXTE_2 = "#8f9baa"
ACCENT = "#2f9e6e"          # vert stand
ACCENT_SURVOL = "#278a5f"
ROUGE_DOUX = "#b5524c"
ROUGE_DOUX_SURVOL = "#9c4540"
SECONDAIRE = {"fg_color": "#2a313a", "hover_color": "#353e49", "text_color": TEXTE}
TAILLES = {"Normal": 1.0, "Grand": 1.12, "Compact": 0.92}
STYLES = {"Très court": "court", "Normal (conseillé)": "normal", "Détaillé": "detaille"}
TONS = {"Calme et précis (conseillé)": "calme", "Motivant": "motivant", "Direct, sans fioritures": "direct"}
PRESSIONS = {"kPa": "kPa", "psi": "psi", "bar": "bar"}
MODES_BOUTON = {"Maintenir pour parler": "maintenir", "Appuyer pour parler, rappuyer pour envoyer": "bascule"}
VOLUMES = ["60 %", "80 %", "100 %", "120 %", "150 %"]


def appliquer_theme():
    """Couleurs et police de toute l'application (thème sombre seulement)."""
    t = ctk.ThemeManager.theme

    def d(c):
        return [c, c]  # customtkinter attend (clair, sombre) : on met la même couleur

    if sys.platform == "win32":
        t["CTkFont"]["family"] = "Segoe UI"
    t["CTk"]["fg_color"] = d(FOND)
    t["CTkToplevel"]["fg_color"] = d(FOND)
    t["CTkFrame"]["fg_color"] = d(PANNEAU)
    t["CTkFrame"]["top_fg_color"] = d(PANNEAU_2)
    t["CTkFrame"]["border_color"] = d(BORDURE)
    t["CTkLabel"]["text_color"] = d(TEXTE)
    t["CTkButton"].update(fg_color=d(ACCENT), hover_color=d(ACCENT_SURVOL), text_color=d("#ffffff"),
                          corner_radius=8)
    t["CTkOptionMenu"].update(fg_color=d(PANNEAU_2), button_color=d(BORDURE), button_hover_color=d(ACCENT),
                              text_color=d(TEXTE), corner_radius=8)
    t["CTkSegmentedButton"].update(fg_color=d(BORDURE), selected_color=d(ACCENT),
                                   selected_hover_color=d(ACCENT_SURVOL), unselected_color=d(PANNEAU_2),
                                   unselected_hover_color=d(BORDURE), text_color=d(TEXTE))
    t["CTkSlider"].update(button_color=d(ACCENT), button_hover_color=d(ACCENT_SURVOL),
                          progress_color=d(ACCENT), fg_color=d(BORDURE))
    t["CTkProgressBar"].update(progress_color=d(ACCENT), fg_color=d(BORDURE))
    t["CTkSwitch"].update(progress_color=d(ACCENT), fg_color=d(BORDURE))
    t["CTkEntry"].update(fg_color=d(PANNEAU_2), border_color=d(BORDURE), text_color=d(TEXTE))
    t["CTkTextbox"].update(fg_color=d(PANNEAU_2), text_color=d(TEXTE), border_color=d(BORDURE))
    t["CTkScrollableFrame"]["label_fg_color"] = d(PANNEAU_2)
    t["CTkScrollbar"].update(button_color=d(BORDURE), button_hover_color=d(TEXTE_2))


MODELES_CLAUDE = {
    "Haiku 5.5 (le plus rapide, conseillé)": "claude-haiku-5-5",
    "Sonnet 5.5 (plus lent en course)": "claude-sonnet-5-5",
    "Opus 5.5 (lent, pour analyser)": "claude-opus-5-5",
}
ANNONCES = {
    "Annonces : importantes": "importantes",
    "Annonces : toutes": "toutes",
    "Annonces : critiques seulement": "critiques",
    "Annonces : aucune": "aucune",
}
MOTEURS_VOIX = {
    "Auto (conseillé)": "auto",
    "Voxtral (en ligne, la plus humaine)": "voxtral",
    "Kyutai (hors ligne, très naturelle)": "kyutai",
    "Supertonic (hors ligne)": "supertonic",
    "Piper (hors ligne)": "piper",
    "Windows (secours)": "windows",
}
SONS_RADIO = {"Radio F1": "f1", "Bip": "bip"}
EXPRESSIVITES = {"Calme": "calme", "Normale (conseillé)": "normal", "Vivante (plus d'émotion)": "vivant"}
VOIX_VOXTRAL_AUTRE = "Autre voix (identifiant)..."
AGENTS = {"Ingénieur + stratège (conseillé)": "deux", "Ingénieur seul": "ingenieur_seul"}
NIVEAUX_VEILLE = {"Arrêt": "arret", "Éco": "eco", "Normale": "normal", "Intense": "intense"}
VITESSES = ["-10%", "+0%", "+10%", "+20%", "+30%"]
PAR_DEFAUT = "Par défaut de Windows"
APPAREIL_AUTO = "Détection automatique (n'importe quel appareil)"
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

AIDE_CHATGPT = """Ton abonnement ChatGPT (Plus, Pro...) peut répondre à la radio, en passant par Codex, le programme officiel d'OpenAI.

1. Clique sur « Installer Codex » : une fenêtre bleue installe Node.js si besoin, puis Codex (quelques minutes). Ferme-la quand elle dit « Terminé ».
2. Clique sur « Se connecter » : choisis « Sign in with ChatGPT » et connecte-toi dans ton navigateur.
3. La pastille devient verte toute seule (ou clique sur « Vérifier »). « Question test » pose une vraie question.

Pourquoi passer par Codex ?
OpenAI permet d'utiliser Codex, connecté à ton compte ChatGPT, dans tes propres scripts (commande « codex exec »). L'application lui pose simplement les questions de course : elle ne voit jamais ton mot de passe ni tes identifiants.

Bon à savoir
- Les questions comptent dans les limites d'utilisation de ton abonnement ChatGPT.
- Codex donne sa réponse d'un bloc : compte quelques secondes de plus qu'avec Claude Code.
- Pas d'abonnement ChatGPT ? Choisis « Clé API » (facturée à l'usage par OpenAI)."""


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
        super().__init__(parent, corner_radius=12, fg_color=PANNEAU, border_width=1, border_color=BORDURE)
        self.couleur = "gris"
        self.quand_change = quand_change
        self.grid_columnconfigure(1, weight=1)
        self.pastille = Pastille(self, 16)
        self.pastille.grid(row=0, column=0, rowspan=2, padx=(14, 8), pady=14, sticky="n")
        self.titre = ctk.CTkLabel(self, text=titre, font=ctk.CTkFont(size=16, weight="bold"), anchor="w")
        self.titre.grid(row=0, column=1, sticky="w", padx=4, pady=(10, 0))
        self.etat = ctk.CTkLabel(self, text="Pas encore vérifié", anchor="w", justify="left", wraplength=560)
        self.etat.grid(row=1, column=1, sticky="w", padx=4)
        self.aide_label = ctk.CTkLabel(self, text=aide, anchor="w", justify="left", wraplength=560,
                                       text_color=TEXTE_2, font=ctk.CTkFont(size=12))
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
        self.cfg = config.charger()
        appliquer_theme()
        ctk.set_appearance_mode("dark")
        ctk.set_widget_scaling(float(self.cfg.get("interface", "taille", fallback="1.0")))
        super().__init__()
        self.title(f"Ingénieur de course IA  (V{VERSION})")
        self.geometry("1320x860")
        self.minsize(1100, 700)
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
        self.grid_rowconfigure(2, weight=1)
        self.creer_entete()
        self.creer_onglets()
        self.pages = {}
        session = self.creer_page("session", "Préparation de ta session",
                                  "On vérifie que tout est branché avant de rouler. Chaque étape passe au vert "
                                  "quand elle est prête ; sinon, le bouton à côté t'aide à la régler.")
        reglages = self.creer_page("reglages", "Mes réglages",
                                   "Ta façon de rouler avec l'ingénieur : sa personnalité, sa voix, la radio et "
                                   "l'affichage. Tout est enregistré tout de suite.")
        telemetrie = self.creer_page("telemetrie", "Télémétrie en direct",
                                     "Ce que l'ingénieur voit de ta voiture, rangé par rubriques et mis à jour "
                                     "deux fois par seconde quand la radio tourne.")
        droite = ctk.CTkFrame(self, corner_radius=14, fg_color=PANNEAU, border_width=1, border_color=BORDURE)
        droite.grid(row=1, column=1, rowspan=2, sticky="nsew", padx=(7, 14), pady=(0, 14))

        self.cartes = {}
        self.creer_claude(session)
        self.creer_lmu(session)
        self.creer_ecoute(session)
        self.creer_micro(session)
        self.creer_voix(session)
        self.creer_volant(session)
        self.creer_reglages(reglages)
        self.creer_telemetrie(telemetrie)
        self.creer_radio(droite)
        self.afficher_page("session")
        self.maj_resume()

        self.bind("<KeyPress-space>", self._espace_appuye)
        self.bind("<KeyRelease-space>", self._espace_relache)
        self.protocol("WM_DELETE_WINDOW", self.fermer)
        self.after(50, self.vider_file)
        self.after(100, self.rafraichir_rapide)
        self.after(300, self.verifier_tout)
        self.after(2000, self.verifier_lmu_auto)
        self.after(1000, self.rafraichir_telemetrie)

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
        e = ctk.CTkFrame(self, corner_radius=14, fg_color=PANNEAU, border_width=1, border_color=BORDURE)
        e.grid(row=0, column=0, columnspan=2, sticky="we", padx=14, pady=(14, 8))
        e.grid_columnconfigure(2, weight=1)
        # Bandeau aux couleurs d'une livrée d'endurance (vert, puis deux filets).
        bandes = ctk.CTkFrame(e, fg_color="transparent")
        bandes.grid(row=0, column=0, rowspan=2, padx=(16, 12), pady=12, sticky="ns")
        for largeur, couleur in ((8, ACCENT), (4, TEXTE), (2, TEXTE_2)):
            ctk.CTkFrame(bandes, width=largeur, height=46, corner_radius=2, fg_color=couleur).pack(side="left", padx=2)
        titre = ctk.CTkFrame(e, fg_color="transparent")
        titre.grid(row=0, column=1, rowspan=2, pady=10, sticky="w")
        ctk.CTkLabel(titre, text="INGÉNIEUR DE COURSE IA", font=ctk.CTkFont(size=22, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(titre, text=f"Radio d'équipe pour Le Mans Ultimate  ·  version {VERSION}", text_color=TEXTE_2,
                     font=ctk.CTkFont(size=12)).pack(anchor="w")
        self.resume = ctk.CTkLabel(e, text="", font=ctk.CTkFont(size=15, weight="bold"), anchor="e")
        self.resume.grid(row=0, column=2, sticky="e", padx=16, pady=(12, 2))
        self.puces_zone = ctk.CTkFrame(e, fg_color="transparent")
        self.puces_zone.grid(row=1, column=2, sticky="e", padx=16, pady=(0, 12))
        self.puces = {}

    # ================================================================== navigation et pages
    def creer_onglets(self):
        """Barre d'onglets horizontale, au-dessus des pages."""
        barre = ctk.CTkFrame(self, fg_color="transparent")
        barre.grid(row=1, column=0, sticky="we", padx=(14, 7), pady=(0, 8))
        self.boutons_nav = {}
        for cle, texte in (("session", "Préparer la session"), ("reglages", "Mes réglages"),
                           ("telemetrie", "Télémétrie")):
            b = ctk.CTkButton(barre, text=texte, height=38, corner_radius=19, width=60, border_width=1,
                              font=ctk.CTkFont(size=14, weight="bold"), command=lambda c=cle: self.afficher_page(c))
            b.pack(side="left", padx=(0, 8))
            self.boutons_nav[cle] = b
        ctk.CTkLabel(barre, text="Le bouton du volant ouvre la radio, même en jeu.", text_color=TEXTE_2,
                     font=ctk.CTkFont(size=12)).pack(side="right", padx=(8, 4))

    def creer_page(self, cle, titre, sous_titre):
        page = ctk.CTkScrollableFrame(self, corner_radius=14, fg_color=FOND)
        page.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(page, text=titre, font=ctk.CTkFont(size=21, weight="bold"), anchor="w").grid(
            sticky="w", padx=6, pady=(4, 0))
        ctk.CTkLabel(page, text=sous_titre, text_color=TEXTE_2, anchor="w", justify="left", wraplength=640).grid(
            sticky="w", padx=6, pady=(0, 8))
        self.pages[cle] = page
        return page

    def afficher_page(self, cle):
        for nom, page in self.pages.items():
            if nom == cle:
                page.grid(row=2, column=0, sticky="nsew", padx=(14, 7), pady=(0, 14))
            else:
                page.grid_forget()
        for nom, b in self.boutons_nav.items():
            actif = nom == cle
            b.configure(fg_color=ACCENT if actif else PANNEAU, hover_color=ACCENT_SURVOL if actif else PANNEAU_2,
                        border_color=ACCENT if actif else BORDURE, text_color="#ffffff" if actif else TEXTE_2)

    def ajouter_puce(self, cle, nom):
        f = ctk.CTkFrame(self.puces_zone, fg_color="transparent")
        f.pack(side="left", padx=(10, 0))
        p = Pastille(f, 10)
        p.pack(side="left", padx=(0, 4))
        ctk.CTkLabel(f, text=nom, font=ctk.CTkFont(size=12), text_color=TEXTE_2).pack(side="left")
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
            self.resume.configure(text="Vérification en cours...", text_color=TEXTE_2)
        else:
            self.resume.configure(text="Tout est prêt : lance la radio !", text_color=COULEURS["vert"])
            if (self.cfg.get("radio", "auto", fallback="non") == "oui" and not getattr(self, "_auto_lance", False)
                    and not self.radio and hasattr(self, "bouton_radio")):
                self._auto_lance = True  # une seule fois par ouverture de l'application
                self.after(500, self.basculer_radio)

    # ================================================================== 1. cerveau (l'IA choisie)
    def creer_claude(self, parent):
        from ingenieur.fournisseurs import FOURNISSEURS, ORDRE
        self.noms_ia = {FOURNISSEURS[f]["nom"]: f for f in ORDRE}
        c = self.carte_claude = self.carte("claude", parent, "1. Cerveau : l'IA de ton choix")
        ctk.CTkLabel(c.zone, text="IA", text_color=TEXTE_2).pack(side="left", padx=(0, 6))
        self.choix_ia = c.menu(list(self.noms_ia), self.changer_ia, largeur=210,
                               valeur=inverse(self.noms_ia, self.fournisseur(), list(self.noms_ia)[0]))
        self.choix_mode = ctk.CTkSegmentedButton(c.zone, values=["Mon abonnement", "Clé API"],
                                                 command=self.changer_mode)
        self.texte_sans_abonnement = ctk.CTkLabel(c.zone, text="Clé API seulement", text_color=TEXTE_2)

        self.lignes_mode = {"abonnement": c.ligne(), "api": c.ligne()}
        l = self.lignes_mode["abonnement"]
        self.bouton_installer = c.bouton("Installer", self.installer_claude, ligne=l)
        c.bouton("Se connecter", self.connecter_claude, ligne=l)
        c.bouton("Vérifier", self.verifier_claude, ligne=l, secondaire=True, width=80)
        self.bouton_test_claude = c.bouton("Question test", self.tester_claude, ligne=l, secondaire=True, width=110)
        c.bouton("Comment ça marche ?", self.aide_abonnement, ligne=l, secondaire=True)
        l = self.lignes_mode["api"]
        c.bouton("Entrer ma clé", self.entrer_cle, ligne=l, width=110)
        c.bouton("Créer une clé", self.ouvrir_page_cle, ligne=l, secondaire=True, width=110)
        c.bouton("Vérifier", self.verifier_claude, ligne=l, secondaire=True, width=80)
        c.bouton("Question test", self.tester_claude, ligne=l, secondaire=True, width=110)

        self.ligne_modele = c.ligne()
        ctk.CTkLabel(self.ligne_modele, text="Modèle", text_color=TEXTE_2).pack(side="left", padx=(0, 6))
        self.choix_modele = c.menu([""], self.changer_modele, ligne=self.ligne_modele, largeur=300)
        self.bouton_actualiser = c.bouton("Actualiser la liste", self.actualiser_modeles, ligne=self.ligne_modele,
                                          secondaire=True)
        self.afficher_mode()

    def fournisseur(self):
        from ingenieur.fournisseurs import fournisseur_choisi
        return fournisseur_choisi(self.cfg)

    def mode(self):
        from ingenieur.fournisseurs import mode_choisi
        return mode_choisi(self.cfg)

    def nom_ia(self):
        from ingenieur.fournisseurs import nom_court
        return nom_court(self.cfg)

    def modeles_proposes(self):
        """{libellé: identifiant} pour le menu « Modèle », selon l'IA et le mode."""
        from ingenieur.fournisseurs import FOURNISSEURS
        f = self.fournisseur()
        if f == "claude":
            return dict(MODELES_CLAUDE)
        choix = {}
        if f == "openai" and self.mode() == "abonnement":
            choix["Par défaut de Codex (conseillé)"] = ""
        choix.update({libelle: m for m, (libelle, *_prix) in FOURNISSEURS[f].get("modeles", {}).items()})
        for m in self.cfg.get("cerveau", f"liste_{f}", fallback="").split(","):
            if m.strip() and m.strip() not in choix.values():
                choix[m.strip()] = m.strip()
        return choix

    def cle_modele(self):
        f = self.fournisseur()
        if f == "claude":
            return "modele"
        return "modele_codex" if (f == "openai" and self.mode() == "abonnement") else f"modele_{f}"

    def afficher_mode(self):
        from ingenieur.fournisseurs import FOURNISSEURS, modele
        f = self.fournisseur()
        infos = FOURNISSEURS[f]
        nom = self.nom_ia()
        self.carte_claude.titre.configure(text=f"1. Cerveau : {nom}")
        if infos["abonnement"]:
            self.texte_sans_abonnement.pack_forget()
            self.choix_mode.pack(side="left", padx=(6, 6))
            self.choix_mode.set("Mon abonnement" if self.mode() == "abonnement" else "Clé API")
        else:
            self.choix_mode.pack_forget()
            self.texte_sans_abonnement.pack(side="left", padx=(6, 6))
        for ligne in list(self.lignes_mode.values()) + [self.ligne_modele]:
            ligne.pack_forget()
        self.lignes_mode[self.mode()].pack(fill="x", pady=2)
        self.ligne_modele.pack(fill="x", pady=2)
        programme = infos["abonnement"]
        self.bouton_installer.configure(text=f"Installer {programme}" if programme else "Installer")
        if f == "claude" or self.mode() == "abonnement":
            self.bouton_actualiser.pack_forget()
        else:
            self.bouton_actualiser.pack(side="left", padx=(0, 6))
        choix = self.modeles_proposes()
        actuel = modele(self.cfg, f) if (f == "claude" or self.mode() == "api") else \
            self.cfg.get("cerveau", self.cle_modele(), fallback="")
        self.choix_modele.configure(values=list(choix))
        self.choix_modele.set(inverse(choix, actuel, list(choix)[0]))
        if self.mode() == "abonnement":
            aides = {
                "claude": "Réponses avec ton abonnement Claude (Pro ou plus), via Claude Code, le programme officiel "
                          "d'Anthropic. Rien à payer en plus.",
                "openai": "Réponses avec ton abonnement ChatGPT (Plus ou plus), via Codex, le programme officiel "
                          "d'OpenAI. Rien à payer en plus, mais un peu plus lent que Claude Code.",
            }
            self.carte_claude.aide(aides.get(f, ""))
        elif f == "claude":
            self.carte_claude.aide("Clé API Claude, facturée à l'usage : environ 0,05 centime par question avec Haiku.")
        else:
            raison = infos.get("raison_sans_abonnement", "")
            self.carte_claude.aide((raison + " " if raison else "")
                                   + f"Clé API {nom} : {infos.get('tarif', 'facturée à l’usage, quelques centimes par course')}.")

    def changer_ia(self, libelle):
        self.modifier("cerveau", "fournisseur", self.noms_ia[libelle])
        self.afficher_mode()
        self.verifier_claude()

    def changer_mode(self, valeur):
        f = self.fournisseur()
        self.modifier("cerveau", "mode" if f == "claude" else f"mode_{f}",
                      "abonnement" if valeur == "Mon abonnement" else "api")
        self.afficher_mode()
        self.verifier_claude()

    def changer_modele(self, libelle):
        self.modifier("cerveau", self.cle_modele(), self.modeles_proposes().get(libelle, libelle))
        self.verifier_claude()

    def actualiser_modeles(self):
        from ingenieur.fournisseurs import cle, lister_modeles
        f = self.fournisseur()
        k = cle(self.cfg, f)
        self.carte_claude.afficher("gris", "Lecture des modèles disponibles avec ta clé...")

        def fin(r):
            if isinstance(r, Exception):
                self.carte_claude.afficher("rouge", str(r))
                return
            self.modifier("cerveau", f"liste_{f}", ",".join(r))
            self.afficher_mode()
            self.carte_claude.afficher("vert", f"{len(r)} modèles trouvés : choisis-en un dans la liste.")

        self.tache("modeles", lambda: lister_modeles(f, k), fin)

    def aide_abonnement(self):
        if self.fournisseur() == "openai":
            self.fenetre_texte("Utiliser ton abonnement ChatGPT", AIDE_CHATGPT)
        else:
            self.fenetre_texte("Utiliser ton abonnement Claude", AIDE_ABONNEMENT)

    def ouvrir_page_cle(self):
        from ingenieur.fournisseurs import FOURNISSEURS
        webbrowser.open(FOURNISSEURS[self.fournisseur()]["page_cle"])

    def _module_abonnement(self):
        if self.fournisseur() == "openai":
            from ingenieur import codex_cli as module
            return module, module.trouver_codex, module.installer_codex, module.connecter_codex, "Codex"
        from ingenieur import claude_code as module
        return module, module.trouver_claude, module.installer_claude_code, module.connecter_claude_code, "Claude Code"

    def installer_claude(self):
        _, _, installer, _, nom = self._module_abonnement()
        try:
            installer()
        except Exception as err:
            self.carte_claude.afficher("rouge", f"Impossible d'ouvrir l'installation : {err}")
            return
        self.carte_claude.afficher("gris", f"Installation de {nom} dans la fenêtre bleue... Quand elle dit "
                                           "« Terminé », ferme-la et clique sur « Se connecter ».")
        self.suivre_claude()

    def connecter_claude(self):
        _, trouver, _, connecter, nom = self._module_abonnement()
        if not trouver():
            self.carte_claude.afficher("rouge", f"Installe d'abord {nom} (bouton « Installer {nom} »).")
            return
        try:
            connecter()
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
        module = self._module_abonnement()[0]
        modele = self.cfg.get("cerveau", self.cle_modele(), fallback="")

        def suivi():
            r = module.etat_connexion()
            return module.verifier_complet(modele) if r[0] != "rouge" else r

        self.tache("claude_suivi", suivi,
                   lambda r: self.carte_claude.afficher(*r) if isinstance(r, tuple) and r[0] == "vert" else None)
        self.after(4000, self._suivi_claude)

    def entrer_cle(self):
        from ingenieur.fournisseurs import FOURNISSEURS
        f = self.fournisseur()
        prefixe = FOURNISSEURS[f].get("prefixe", "")
        dialogue = ctk.CTkInputDialog(title=f"Clé API {self.nom_ia()}",
                                      text=f"Colle ta clé API {self.nom_ia()}"
                                           + (f" (elle commence par {prefixe})" if prefixe else "") + ".\n"
                                           "Elle reste sur ce PC, dans tes réglages Windows.")
        cle = (dialogue.get_input() or "").strip()
        if cle:
            self.modifier("cerveau", "cle_api" if f == "claude" else f"cle_{f}", cle)
            self.verifier_claude()

    def verifier_claude(self):
        from ingenieur.fournisseurs import cle, modele, verifier_cle
        self.carte_claude.afficher("gris", "Vérification...")
        f, cfg = self.fournisseur(), self.cfg
        if self.mode() == "abonnement":
            module = self._module_abonnement()[0]
            m = cfg.get("cerveau", self.cle_modele(), fallback="")
            fonction = lambda: module.verifier_complet(m)  # noqa: E731
        elif f == "claude":
            k, m = cle(cfg, f), modele(cfg, f)
            fonction = lambda: diagnostic.verifier_claude(k, m)  # noqa: E731
        else:
            k, m = cle(cfg, f), modele(cfg, f)
            fonction = lambda: verifier_cle(f, k, m)  # noqa: E731

        def fin(r):
            if f != self.fournisseur():
                return  # l'IA a changé entre-temps
            if isinstance(r, tuple):
                self.carte_claude.afficher(*r)
                if self.mode() == "abonnement":
                    nom = self._module_abonnement()[4]
                    self.bouton_installer.configure(text="Réinstaller" if "pas installé" not in r[1] else f"Installer {nom}")
            else:
                self.carte_claude.afficher("rouge", str(r))

        self.tache("claude", fonction, fin)

    def tester_claude(self):
        """Pose une vraie question sur une fausse course, pour vérifier que l'IA répond."""
        self.carte_claude.afficher("gris", f"Question test : « {QUESTION_TEST} »...")
        cfg = config.charger()
        nom = self.nom_ia()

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
                self.carte_claude.afficher("vert", f"{nom} répond ({duree:.1f} s) : « {reponse} »")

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
        c = self.carte_voix = self.carte("voix", parent, "5. Sortie audio et voix",
                                         "Choisis ton casque puis clique sur « Tester ». Le choix de la voix, l'effet "
                                         "radio et le volume sont dans « Mes réglages ».")
        self.choix_sortie = c.menu([PAR_DEFAUT], lambda x: self.modifier("voix", "sortie", "" if x == PAR_DEFAUT else x),
                                   largeur=300)
        self.bouton_test_voix = c.bouton("Tester", self.tester_voix, width=80)
        c.bouton("Choisir la voix", lambda: self.afficher_page("reglages"), secondaire=True)

    # ================================================================== page « Mes réglages »
    def section(self, parent, titre, aide=""):
        f = ctk.CTkFrame(parent, corner_radius=12, fg_color=PANNEAU, border_width=1, border_color=BORDURE)
        f.grid(sticky="we", pady=6, padx=4)
        f.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(f, text=titre, font=ctk.CTkFont(size=17, weight="bold"), anchor="w").grid(
            row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(12, 0 if aide else 6))
        if aide:
            ctk.CTkLabel(f, text=aide, text_color=TEXTE_2, font=ctk.CTkFont(size=12), anchor="w", justify="left",
                         wraplength=600).grid(row=1, column=0, columnspan=2, sticky="w", padx=16, pady=(0, 6))
        f._rang = 2
        return f

    def reglage(self, section, libelle, aide=""):
        """Une ligne « libellé : contrôles » dans une section ; renvoie le cadre où poser les contrôles."""
        r = section._rang
        ctk.CTkLabel(section, text=libelle, anchor="w", width=190, font=ctk.CTkFont(weight="bold")).grid(
            row=r, column=0, sticky="nw", padx=(16, 8), pady=(8, 0))
        zone = ctk.CTkFrame(section, fg_color="transparent")
        zone.grid(row=r, column=1, sticky="we", padx=(0, 16), pady=(4, 0))
        if aide:
            ctk.CTkLabel(section, text=aide, text_color=TEXTE_2, font=ctk.CTkFont(size=11), anchor="w",
                         justify="left", wraplength=380).grid(row=r + 1, column=1, sticky="w", padx=(0, 16))
        section._rang = r + 2
        ctk.CTkFrame(section, height=8, fg_color="transparent").grid(row=section._rang, column=0)
        section._rang += 1
        return zone

    def menu_reglage(self, zone, choix, section_cfg, cle, defaut, largeur=260, apres=None):
        def changer(libelle):
            self.modifier(section_cfg, cle, choix[libelle])
            if apres:
                apres()
        m = ctk.CTkOptionMenu(zone, values=list(choix), command=changer, width=largeur, height=30,
                              dynamic_resizing=False)
        m.set(inverse(choix, self.cfg.get(section_cfg, cle, fallback=defaut), list(choix)[0]))
        m.pack(side="left", padx=(0, 6))
        return m

    def menu_voxtral(self, zone, cle, defaut):
        """Menu des voix Voxtral, + « Autre voix » pour coller l'identifiant d'une voix (préréglée ou clonée)."""
        from ingenieur.voix import VOIX_VOXTRAL
        choix = dict(VOIX_VOXTRAL)
        actuel = self.cfg.get("voix", cle, fallback="") or defaut
        if actuel not in choix.values():
            choix[f"Voix {actuel}"] = actuel

        def changer(libelle):
            if libelle == VOIX_VOXTRAL_AUTRE:
                ident = ctk.CTkInputDialog(text="Identifiant de la voix Voxtral (ex : voice_592) :",
                                           title="Autre voix").get_input()
                if not ident or not ident.strip():
                    m.set(inverse(choix, self.cfg.get("voix", cle, fallback="") or defaut, list(choix)[0]))
                    return
                choix[f"Voix {ident.strip()}"] = ident.strip()
                m.configure(values=list(choix) + [VOIX_VOXTRAL_AUTRE])
                m.set(f"Voix {ident.strip()}")
                self.modifier("voix", cle, ident.strip())
            else:
                self.modifier("voix", cle, choix[libelle])

        m = ctk.CTkOptionMenu(zone, values=list(choix) + [VOIX_VOXTRAL_AUTRE], command=changer, width=240,
                              height=30, dynamic_resizing=False)
        m.set(inverse(choix, actuel, list(choix)[0]))
        m.pack(side="left", padx=(0, 6))
        return m

    def creer_reglages(self, page):
        from ingenieur.voix import VOIX_KYUTAI, VOIX_PIPER, VOIX_SUPERTONIC, VOIX_VOXTRAL, effet_strategie_auto
        v = self.cfg["voix"]

        # ---------------------------------------------------------- ingénieur
        s = self.section(page, "Ton ingénieur", "Sa personnalité et sa façon de te parler. Les changements "
                                                "s'appliquent à la prochaine radio.")
        z = self.reglage(s, "Ton prénom", "Il ne l'utilise que quand c'est utile, comme un vrai ingénieur (laisser vide sinon).")
        self.champ_prenom = ctk.CTkEntry(z, width=260, placeholder_text="ex : Tancrède")
        self.champ_prenom.insert(0, self.cfg.get("ingenieur", "prenom", fallback=""))
        self.champ_prenom.pack(side="left")
        for evenement in ("<FocusOut>", "<Return>"):
            self.champ_prenom.bind(evenement, lambda e: self.modifier("ingenieur", "prenom",
                                                                       self.champ_prenom.get().strip()))
        z = self.reglage(s, "Longueur des réponses")
        self.menu_reglage(z, STYLES, "ingenieur", "style", "normal")
        z = self.reglage(s, "Ton")
        self.menu_reglage(z, TONS, "ingenieur", "ton", "calme")
        z = self.reglage(s, "Annonces spontanées", "Il parle de lui-même : carburant bas, drapeaux, dégâts, "
                                                   "rivaux qui reviennent...")
        self.menu_reglage(z, ANNONCES, "annonces", "niveau", "importantes")
        z = self.reglage(s, "Pressions des pneus en")
        self.menu_reglage(z, PRESSIONS, "ingenieur", "pression", "kPa", largeur=110)
        try:
            from ingenieur import veille
        except ImportError:
            veille = None
        if veille is not None and self.cfg.has_section("veille"):
            z = self.reglage(s, "Veille de l'ingénieur", "Il analyse la télémétrie en continu et te prévient de "
                                                         "lui-même. Plus c'est intense, plus il consomme.")
            self.texte_veille = ctk.CTkLabel(z, text="", text_color=TEXTE_2, anchor="w")

            def maj_veille():
                try:
                    texte = veille.estimation(self.cfg.get("veille", "niveau", fallback="arret")).get("texte", "")
                except Exception as err:
                    texte = f"estimation indisponible : {err}"
                self.texte_veille.configure(text=texte)

            def changer_veille():
                maj_veille()
                en_cours = getattr(self.radio, "veille", None) if self.radio else None
                if en_cours is not None and hasattr(en_cours, "changer_niveau"):
                    en_cours.changer_niveau(self.cfg.get("veille", "niveau", fallback="arret"))  # à chaud

            self.menu_reglage(z, NIVEAUX_VEILLE, "veille", "niveau", "arret", largeur=130, apres=changer_veille)
            self.texte_veille.pack(side="left", padx=(6, 0))
            maj_veille()

        # ---------------------------------------------------------- voix
        s = self.section(page, "Voix de l'ingénieur", "La plus humaine : Voxtral (Mistral, en ligne), avec de vraies "
                                                      "émotions. Sans Internet : Kyutai, très naturelle.")
        z = self.reglage(s, "Voix utilisée", "Auto : Voxtral si ta clé Mistral est enregistrée, sinon Kyutai, puis "
                                             "Supertonic, Piper, et Windows (robotique) en tout dernier secours.")
        self.choix_moteur = self.menu_reglage(z, MOTEURS_VOIX, "voix", "moteur", "auto", largeur=220,
                                              apres=self.verifier_voix)
        z = self.reglage(s, "Kyutai : la plus réaliste", "Sans Internet, sur ton PC (≈ 500 Mo une fois). Intonation "
                                                         "humaine. Estelle est la voix française native.")
        from ingenieur.voix import fichier_ma_voix
        from ingenieur.voix import voix_livrees
        catalogue_kyutai = {"Par défaut (voix de l'appli)": "", "Ma voix (enregistrée)": str(fichier_ma_voix("calme")),
                            **voix_livrees(), **VOIX_KYUTAI}
        self.choix_kyutai = self.menu_reglage(z, catalogue_kyutai, "voix", "voix_kyutai", "", largeur=200)
        self.bouton_kyutai = ctk.CTkButton(z, text="Télécharger Kyutai", command=self.telecharger_kyutai, height=30,
                                           width=60, **SECONDAIRE)
        self.bouton_kyutai.pack(side="left")
        z = self.reglage(s, "Ma propre voix (Kyutai)", f"Enregistre {15} s de ta voix (ou d'un pote d'accord) : "
                                                        "lis un texte d'ingénieur, d'abord calmement, puis d'un ton urgent.")
        self.bouton_ma_voix = ctk.CTkButton(z, text="Enregistrer (calme)", height=30, width=60,
                                            command=lambda: self.enregistrer_ma_voix("calme"))
        self.bouton_ma_voix.pack(side="left", padx=(0, 6))
        self.bouton_ma_voix_urgente = ctk.CTkButton(z, text="Enregistrer (urgent)", height=30, width=60, **SECONDAIRE,
                                                    command=lambda: self.enregistrer_ma_voix("urgent"))
        self.bouton_ma_voix_urgente.pack(side="left", padx=(0, 6))
        self.bouton_exporter = ctk.CTkButton(z, text="Exporter pour l'appli", height=30, width=60, **SECONDAIRE,
                                             command=self.exporter_ma_voix)
        self.bouton_exporter.pack(side="left")
        z = self.reglage(s, "Jeton Hugging Face", "Gratuit, une seule fois : crée un compte, accepte les conditions de "
                                                  "Kyutai, puis crée un jeton « Read » et colle-le ici.")
        self.champ_jeton_hf = ctk.CTkEntry(z, width=200, show="•", placeholder_text="hf_...")
        self.champ_jeton_hf.insert(0, self.cfg.get("voix", "jeton_hf", fallback=""))
        self.champ_jeton_hf.pack(side="left", padx=(0, 6))
        for evenement in ("<FocusOut>", "<Return>"):
            self.champ_jeton_hf.bind(evenement, lambda e: self.modifier("voix", "jeton_hf", self.champ_jeton_hf.get().strip()))
        from ingenieur.voix import PAGE_CONDITIONS_KYUTAI, PAGE_JETON_HF
        ctk.CTkButton(z, text="1. Conditions", height=30, width=60, **SECONDAIRE,
                      command=lambda: webbrowser.open(PAGE_CONDITIONS_KYUTAI)).pack(side="left", padx=(0, 6))
        ctk.CTkButton(z, text="2. Jeton", height=30, width=60, **SECONDAIRE,
                      command=lambda: webbrowser.open(PAGE_JETON_HF)).pack(side="left")
        z = self.reglage(s, "Émotion de la voix", "Voxtral : urgent sur un drapeau, enthousiaste sur un bon tour... "
                                                  "Vivante = le plus d'émotion. Calme = toujours posée.")
        self.menu_reglage(z, EXPRESSIVITES, "voix", "expressivite", "normal", largeur=220)
        z = self.reglage(s, "Voxtral : la plus humaine", "Voix Mistral en ligne, gratuite avec la formule Free "
                                                         "(quota limité). Il faut une clé Mistral.")
        self.choix_voxtral = self.menu_voxtral(z, "voix_voxtral", "voice_3141")
        z = self.reglage(s, "Clé Mistral", "Gratuite sur console.mistral.ai (formule Free, sans carte bancaire). "
                                           "La même que pour l'IA Mistral.")
        self.champ_cle_voxtral = ctk.CTkEntry(z, width=260, show="•", placeholder_text="colle ta clé ici")
        self.champ_cle_voxtral.insert(0, self.cfg.get("cerveau", "cle_mistral", fallback=""))
        self.champ_cle_voxtral.pack(side="left", padx=(0, 6))
        for evenement in ("<FocusOut>", "<Return>"):
            self.champ_cle_voxtral.bind(evenement, lambda e: (self.modifier(
                "cerveau", "cle_mistral", self.champ_cle_voxtral.get().strip()), self.verifier_voix()))
        ctk.CTkButton(z, text="Créer ma clé", height=30, width=60, **SECONDAIRE,
                      command=lambda: webbrowser.open("https://console.mistral.ai/api-keys")).pack(side="left")
        z = self.reglage(s, "Hors ligne : Supertonic", "Sans Internet. 400 Mo, la plus naturelle des voix hors ligne.")
        self.choix_super = self.menu_reglage(z, VOIX_SUPERTONIC, "voix", "voix_super", "M1", largeur=110)
        self.bouton_super = ctk.CTkButton(z, text="Télécharger Supertonic", command=self.telecharger_super, height=30,
                                          width=60, **SECONDAIRE)
        self.bouton_super.pack(side="left")
        z = self.reglage(s, "Hors ligne : Piper", "60 Mo, plus légère mais moins naturelle.")
        self.choix_piper = self.menu_reglage(z, VOIX_PIPER, "voix", "voix_piper", "fr_FR-siwis-medium", largeur=130,
                                             apres=self.verifier_voix)
        self.bouton_piper = ctk.CTkButton(z, text="Piper", command=self.telecharger_piper, height=30, width=60,
                                          **SECONDAIRE)
        self.bouton_piper.pack(side="left")
        z = self.reglage(s, "Vitesse et volume")
        self.choix_vitesse = ctk.CTkOptionMenu(z, values=VITESSES, width=90, height=30,
                                               command=lambda x: self.modifier("voix", "vitesse", x))
        self.choix_vitesse.set(v["vitesse"])
        self.choix_vitesse.pack(side="left", padx=(0, 12))
        ctk.CTkLabel(z, text="volume", text_color=TEXTE_2).pack(side="left", padx=(0, 4))
        self.choix_volume = ctk.CTkOptionMenu(z, values=VOLUMES, width=90, height=30,
                                              command=lambda x: self.modifier("voix", "volume", x.split()[0]))
        self.choix_volume.set(f"{v['volume']} %" if f"{v['volume']} %" in VOLUMES else "100 %")
        self.choix_volume.pack(side="left")
        z = self.reglage(s, "Effet radio", "0 % : voix propre. 100 % : vraie radio de stand (bande étroite, "
                                           "saturation, souffle).")
        self.curseur_effet = ctk.CTkSlider(z, from_=0, to=100, number_of_steps=20, width=240,
                                           command=self.changer_effet)
        self.curseur_effet.set(float(v["effet_radio"]))
        self.curseur_effet.pack(side="left", padx=(0, 8))
        self.texte_effet = ctk.CTkLabel(z, text="", width=150, anchor="w")
        self.texte_effet.pack(side="left")
        self.changer_effet(float(v["effet_radio"]), enregistrer=False)
        z = self.reglage(s, "Bruit d'ouverture du micro", "« Radio F1 » : clic et grésillement quand tu appuies "
                                                          "et quand tu relâches.")
        self.choix_son_radio = ctk.CTkSegmentedButton(z, values=list(SONS_RADIO),
                                                      command=lambda x: self.modifier("voix", "son_radio", SONS_RADIO[x]))
        self.choix_son_radio.set(inverse(SONS_RADIO, v["son_radio"], "Radio F1"))
        self.choix_son_radio.pack(side="left", padx=(0, 12))
        ctk.CTkButton(z, text="Écouter un essai", command=self.tester_voix, height=30, width=60).pack(side="left")

        # ---------------------------------------------------------- équipe : ingénieur + stratège
        s = self.section(page, "Ton équipe à la radio", "Deux agents IA, chacun avec sa voix : l'INGÉNIEUR (pilotage, "
                                                        "voiture, incidents) et le STRATÈGE (carburant, arrêts, pneus, "
                                                        "météo, rivaux). Ta question va automatiquement au bon.")
        z = self.reglage(s, "Agents")
        self.menu_reglage(z, AGENTS, "agents", "mode", "deux", largeur=300)
        z = self.reglage(s, "Voix du stratège", "Choisis un timbre bien différent de celui de l'ingénieur.")
        self.choix_voix_strategie = self.menu_voxtral(z, "voix_voxtral_strategie", "voice_592")
        ctk.CTkButton(z, text="Écouter le stratège", command=lambda: self.tester_voix("strategie"), height=30,
                      width=60, **SECONDAIRE).pack(side="left")
        z = self.reglage(s, "Voix Kyutai du stratège", "La plus réaliste (si Kyutai est téléchargée).")
        self.menu_reglage(z, {"Par défaut (voix de l'appli)": "", **voix_livrees(), **VOIX_KYUTAI}, "voix",
                          "voix_kyutai_strategie", "", largeur=200)
        z = self.reglage(s, "Hors ligne", "Voix du stratège quand Internet lâche (Supertonic, puis Piper).")
        self.menu_reglage(z, VOIX_SUPERTONIC, "voix", "voix_super_strategie", "F1", largeur=110)
        self.menu_reglage(z, VOIX_PIPER, "voix", "voix_piper_strategie", "fr_FR-tom-medium", largeur=130)
        z = self.reglage(s, "Effet radio du stratège", "Un peu plus propre que l'ingénieur par défaut : il parle "
                                                       "depuis le muret des stands.")
        self.curseur_effet_strategie = ctk.CTkSlider(z, from_=0, to=100, number_of_steps=20, width=240,
                                                     command=self.changer_effet_strategie)
        self.texte_effet_strategie = ctk.CTkLabel(z, text="", width=150, anchor="w")
        valeur = v.get("effet_strategie", "") or str(effet_strategie_auto(v["effet_radio"]))
        self.curseur_effet_strategie.set(float(valeur))
        self.curseur_effet_strategie.pack(side="left", padx=(0, 8))
        self.texte_effet_strategie.pack(side="left")
        self.changer_effet_strategie(float(valeur), enregistrer=False)

        # ---------------------------------------------------------- radio
        s = self.section(page, "Radio et volant")
        z = self.reglage(s, "Bouton du volant", "« Appuyer / rappuyer » : pratique si ton bouton est difficile à "
                                                "garder enfoncé en virage.")
        self.menu_reglage(z, MODES_BOUTON, "radio", "mode_bouton", "maintenir", largeur=330)
        z = self.reglage(s, "Lancer la radio à l'ouverture", "Dès que les vérifications sont au vert.")
        self.interrupteur_auto = ctk.CTkSwitch(z, text="", command=lambda: self.modifier(
            "radio", "auto", "oui" if self.interrupteur_auto.get() else "non"))
        if self.cfg.get("radio", "auto", fallback="non") == "oui":
            self.interrupteur_auto.select()
        self.interrupteur_auto.pack(side="left")
        z = self.reglage(s, "Reconnaissance vocale sur", "La carte graphique (NVIDIA) comprend plus vite, mais LMU "
                                                         "l'utilise déjà : le processeur est plus sûr.")
        self.menu_reglage(z, {"Processeur (conseillé)": "cpu", "Carte graphique NVIDIA": "cuda"}, "ecoute", "materiel",
                          "cpu", largeur=230, apres=self.verifier_ecoute)

        # ---------------------------------------------------------- application
        s = self.section(page, "Application")
        z = self.reglage(s, "Taille de l'affichage")
        self.choix_taille = ctk.CTkSegmentedButton(z, values=list(TAILLES), command=self.changer_taille)
        self.choix_taille.set(inverse(TAILLES, float(self.cfg.get("interface", "taille", fallback="1.0")), "Normal"))
        self.choix_taille.pack(side="left")
        z = self.reglage(s, "Fichiers")
        ctk.CTkButton(z, text="Dossier des réglages", command=self.ouvrir_reglages, height=30, width=60,
                      **SECONDAIRE).pack(side="left", padx=(0, 6))
        ctk.CTkButton(z, text="Journal technique", command=self.ouvrir_journal_technique, height=30, width=60,
                      **SECONDAIRE).pack(side="left")

    def changer_effet_strategie(self, valeur, enregistrer=True):
        valeur = int(round(float(valeur)))
        self.texte_effet_strategie.configure(text=f"{valeur} %")
        voix = getattr(self.radio, "voix_strategie", None) if self.radio else None
        if voix is not None:
            voix.effet_radio = float(valeur)
        if enregistrer:
            if getattr(self, "_effet_strat_attente", None):
                self.after_cancel(self._effet_strat_attente)
            self._effet_strat_attente = self.after(400, lambda: self.modifier("voix", "effet_strategie", valeur))

    def changer_taille(self, libelle):
        ctk.set_widget_scaling(TAILLES[libelle])
        self.modifier("interface", "taille", TAILLES[libelle])

    def changer_effet(self, valeur, enregistrer=True):
        """Curseur d'effet radio (réglages ou panneau radio) : les deux restent synchronisés,
        et la radio en marche l'applique dès la phrase suivante."""
        valeur = int(round(float(valeur)))
        nom = "voix propre" if valeur == 0 else "léger" if valeur <= 30 else "radio" if valeur <= 70 else "radio franche"
        for curseur, texte in ((getattr(self, "curseur_effet", None), getattr(self, "texte_effet", None)),
                               (getattr(self, "curseur_effet_radio", None), getattr(self, "texte_effet_radio", None))):
            if curseur is not None and int(round(curseur.get())) != valeur:
                curseur.set(valeur)
            if texte is not None:
                texte.configure(text=f"{valeur} %  ({nom})")
        voix = getattr(self.radio, "voix", None) if self.radio else None
        if voix is not None:
            voix.effet_radio = float(valeur)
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
        from ingenieur.voix import kyutai_presente, piper_presente, supertonic_present
        v = self.cfg["voix"]
        piper = piper_presente(v["voix_piper"])
        sup = supertonic_present()
        kyu = kyutai_presente()
        if hasattr(self, "bouton_kyutai"):
            self.bouton_kyutai.configure(text="Kyutai installée" if kyu else "Télécharger Kyutai",
                                         state="disabled" if kyu else "normal")
        self.bouton_piper.configure(text="Piper installée" if piper else "Télécharger Piper",
                                    state="disabled" if piper else "normal")
        self.bouton_super.configure(text="Supertonic installée" if sup else "Télécharger Supertonic",
                                    state="disabled" if sup else "normal")
        moteur = v["moteur"]
        cle_mistral = self.cfg.get("cerveau", "cle_mistral", fallback="").strip()
        if moteur == "voxtral" and not cle_mistral:
            self.carte_voix.afficher("orange", "Voix Voxtral choisie mais pas de clé Mistral : colle-la dans « Mes réglages » (Créer ma clé).")
        elif moteur in ("voxtral", "auto") and cle_mistral:
            secours = "Kyutai" if kyu else "Supertonic" if sup else "Piper" if piper else "Windows (robotique)"
            self.carte_voix.afficher("vert", f"Voix Voxtral en ligne (la plus humaine), {secours} en secours. Clique sur « Tester ».")
        elif moteur == "kyutai" and not kyu:
            self.carte_voix.afficher("orange", "Voix Kyutai choisie mais pas téléchargée : va dans « Mes réglages » et clique sur « Télécharger Kyutai ».")
        elif moteur == "kyutai" or (moteur == "auto" and kyu):
            self.carte_voix.afficher("vert", "Voix Kyutai hors ligne prête (la plus réaliste). Clique sur « Tester ».")
        elif moteur == "piper" and not piper:
            self.carte_voix.afficher("orange", "Voix Piper choisie mais pas téléchargée : va dans « Mes réglages » et clique sur « Télécharger Piper ».")
        elif moteur == "supertonic" and not sup:
            self.carte_voix.afficher("orange", "Voix Supertonic choisie mais pas téléchargée : va dans « Mes réglages » et clique sur « Télécharger Supertonic ».")
        elif moteur == "windows":
            self.carte_voix.afficher("orange", "Voix Windows : elle marche partout mais elle est robotique.")
        elif moteur in ("piper", "supertonic"):
            self.carte_voix.afficher("vert", f"Voix {moteur.capitalize()} hors ligne prête. Clique sur « Tester ».")
        else:
            secours = ("Supertonic" if sup else "Piper" if piper else None)
            if moteur == "edge":
                self.carte_voix.afficher("orange", "Voix Microsoft (ancienne) : passe en Auto avec une clé Mistral pour Voxtral.")
            elif secours:
                self.carte_voix.afficher("vert", f"Voix {secours} hors ligne. Pour la plus humaine, ajoute ta clé Mistral (Voxtral).")
            else:
                self.carte_voix.afficher("orange", "Seule la voix Windows (robotique) est prête : ajoute ta clé Mistral (Voxtral) "
                                                   "ou télécharge Kyutai dans « Mes réglages ».")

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
        noms = {self.cfg["voix"]["voix_piper"], self.cfg["voix"].get("voix_piper_strategie", "") or "fr_FR-tom-medium"}

        def progression(fraction):
            self.dans_ui(self.carte_voix.afficher, "gris", f"Téléchargement des voix Piper... {fraction:.0%}")

        def tout():
            for nom in sorted(noms):  # la voix de l'ingénieur et celle du stratège
                telecharger_piper(nom, progression)

        self._telecharger_voix("piper", self.bouton_piper, "les voix Piper", tout)

    def enregistrer_ma_voix(self, humeur):
        """Enregistre 15 s au micro, puis la voix Kyutai de l'ingénieur devient « ma voix »."""
        from ingenieur import micro as M
        from ingenieur.voix import DUREE_ENREGISTREMENT_S, enregistrer_ma_voix
        if self.radio:
            return
        for b in (self.bouton_ma_voix, self.bouton_ma_voix_urgente):
            b.configure(state="disabled")
        consigne = ("calmement, comme un plan de course" if humeur == "calme" else
                    "d'un ton urgent, comme un drapeau jaune ou un box immédiat")
        self.carte_voix.afficher("gris", f"Prépare-toi : parle {consigne} pendant {DUREE_ENREGISTREMENT_S} s...")
        appareil = M.trouver_micro(self.cfg.get("micro", "appareil", fallback=""))

        def compte(restant):
            self.dans_ui(self.carte_voix.afficher, "rouge", f"● Enregistrement ({humeur}) : parle {consigne}... {restant} s")

        def fin(r):
            for b in (self.bouton_ma_voix, self.bouton_ma_voix_urgente):
                b.configure(state="normal")
            if isinstance(r, Exception):
                self.carte_voix.afficher("rouge", f"Enregistrement raté : {r}")
                return
            cle = "voix_kyutai" if humeur == "calme" else "voix_kyutai_urgente"
            self.modifier("voix", cle, str(r))
            if humeur == "calme":
                self.choix_kyutai.set("Ma voix (enregistrée)")
            manque = "" if self.cfg.get("voix", "jeton_hf", fallback="") else " Colle ton jeton Hugging Face pour l'activer."
            self.carte_voix.afficher("vert", f"Voix « {humeur} » enregistrée. Choisis Kyutai et clique sur « Tester ».{manque}")

        self.tache("ma_voix", lambda: enregistrer_ma_voix(humeur, DUREE_ENREGISTREMENT_S, appareil, compte), fin)

    def exporter_ma_voix(self):
        """Transforme tes enregistrements en voix livrables avec l'appli (sans jeton pour les autres)."""
        from ingenieur.voix import dossier_kyutai, exporter_voix_kyutai, fichier_ma_voix
        jeton = self.cfg.get("voix", "jeton_hf", fallback="").strip()
        humeurs = [h for h in ("calme", "urgent") if fichier_ma_voix(h).exists()]
        if not humeurs:
            self.carte_voix.afficher("orange", "Enregistre d'abord ta voix (calme, et urgent si tu veux).")
            return
        if not jeton:
            self.carte_voix.afficher("orange", "Colle d'abord ton jeton Hugging Face (boutons « Conditions » puis « Jeton »).")
            return
        dossier = dossier_kyutai() / "a_livrer"
        self.bouton_exporter.configure(state="disabled")
        self.carte_voix.afficher("gris", "Export de ta voix... (quelques secondes, plus le 1er téléchargement du modèle)")

        def exporter():
            return [exporter_voix_kyutai(fichier_ma_voix(h), dossier / f"ingenieur_{h}.safetensors", jeton) for h in humeurs]

        def fin(r):
            self.bouton_exporter.configure(state="normal")
            if isinstance(r, Exception):
                self.carte_voix.afficher("rouge", f"Export raté : {r}")
                return
            self.carte_voix.afficher("vert", f"{len(r)} voix exportée(s) dans {dossier}. Envoie ces fichiers pour les "
                                             "intégrer à l'appli (avec l'accord de la personne enregistrée).")
            webbrowser.open(str(dossier))

        self.tache("exporter_voix", exporter, fin)

    def telecharger_kyutai(self):
        from ingenieur.voix import telecharger_kyutai
        v = self.cfg["voix"]
        voix = (v.get("voix_kyutai", "") or "marius", v.get("voix_kyutai_strategie", "") or "estelle")
        self._telecharger_voix("kyutai", self.bouton_kyutai, "la voix Kyutai (≈ 500 Mo, quelques minutes)",
                               lambda: telecharger_kyutai(voix))

    def telecharger_super(self):
        from ingenieur.voix import telecharger_supertonic
        self._telecharger_voix("supertonic", self.bouton_super, "la voix Supertonic (400 Mo, quelques minutes)",
                               telecharger_supertonic)

    def tester_voix(self, agent="ingenieur"):
        if self.radio:
            return
        self.bouton_test_voix.configure(state="disabled")
        self.carte_voix.afficher("gris", "Test en cours...")
        v = dict(self.cfg["voix"])
        v["cle_voxtral"] = self.cfg.get("cerveau", "cle_mistral", fallback="")
        v["effet_radio"] = str(int(self.curseur_effet.get()))
        if hasattr(self, "curseur_effet_strategie"):
            v["effet_strategie"] = str(int(self.curseur_effet_strategie.get()))
        phrase = ("Radio check. Les pneus sont en température, on rentre dans deux tours. Tu m'entends bien ?"
                  if agent == "ingenieur" else
                  "Ici la stratégie. On vise un arrêt au tour 14, carburant et pneus. Je surveille la pluie.")

        def test():
            from ingenieur.voix import Voix
            voix = Voix.depuis_config(v, agent)
            voix.bip(aigu=True)
            voix.dire(phrase)
            voix.bip(aigu=False)
            return voix.dernier_moteur

        def fin(r):
            self.bouton_test_voix.configure(state="normal")
            noms = {"voxtral": "voix Voxtral en ligne", "kyutai": "voix Kyutai hors ligne", "edge": "voix Microsoft en ligne",
                    "supertonic": "voix Supertonic hors ligne",
                    "piper": "voix Piper hors ligne", "windows": "voix Windows"}
            if isinstance(r, Exception):
                self.carte_voix.afficher("rouge", f"Pas de voix : {r}")
            elif r == "windows" and v["moteur"] != "windows":
                self.carte_voix.afficher("orange", "Les autres voix n'ont pas répondu : c'est la voix Windows (robotique) "
                                                   "que tu as entendue. Ajoute ta clé Mistral, ou télécharge Kyutai.")
            else:
                self.carte_voix.afficher("vert", f"Tu dois avoir entendu « Radio check » ({noms.get(r, r)}).")

        self.tache("test_voix", test, fin)

    # ================================================================== 6. volant
    def creer_volant(self, parent):
        from ingenieur.manettes import MARQUES
        c = self.carte_volant = self.carte("volant", parent, "6. Bouton « ouvrir la radio » du volant",
                                           "Toutes les marques : Moza, Fanatec, Logitech, Thrustmaster, Simucube, "
                                           "Simagic... Garde le bouton appuyé pour parler, relâche pour envoyer.")
        self.bouton_lier = c.bouton("Lier un bouton", self.lier_bouton)
        c.bouton("Effacer", self.effacer_bouton, secondaire=True, width=80)
        self.temoin = ctk.CTkLabel(c.zone, text="relâché", text_color=COULEURS["gris"], width=90,
                                   font=ctk.CTkFont(weight="bold"))
        self.temoin.pack(side="left", padx=8)
        l = c.ligne()
        ctk.CTkLabel(l, text="Stratège", text_color=TEXTE_2).pack(side="left", padx=(0, 6))
        self.bouton_lier_strat = c.bouton("Lier un 2e bouton", lambda: self.lier_bouton("strategie"), ligne=l,
                                          secondaire=True)
        c.bouton("Effacer", self.effacer_bouton_strategie, ligne=l, secondaire=True, width=80)
        self.texte_bouton_strat = ctk.CTkLabel(l, text="", text_color=TEXTE_2)
        self.texte_bouton_strat.pack(side="left", padx=6)
        l = c.ligne()
        ctk.CTkLabel(l, text="Appareil", text_color=TEXTE_2).pack(side="left", padx=(0, 6))
        self.choix_appareil = c.menu([APPAREIL_AUTO], self.changer_appareil, ligne=l, largeur=380, valeur=APPAREIL_AUTO)
        self._libelles_appareils = {APPAREIL_AUTO: ""}
        # Si Windows ne voit aucun volant : choisir sa marque pour savoir quel logiciel installer.
        self.ligne_marque = c.ligne()
        ctk.CTkLabel(self.ligne_marque, text="Ta marque", text_color=TEXTE_2).pack(side="left", padx=(0, 6))
        self.marques = {f[0]: f for f in MARQUES if f[3] != "aucun"}
        self.choix_marque = c.menu(["Choisis ta marque..."] + list(self.marques), self.changer_marque,
                                   ligne=self.ligne_marque, largeur=200,
                                   valeur=self.cfg.get("volant", "marque", fallback="") or "Choisis ta marque...")
        self.bouton_logiciel = c.bouton("Télécharger le logiciel", self.ouvrir_logiciel_volant, ligne=self.ligne_marque,
                                        secondaire=True)
        self.afficher_bouton()

    def maj_appareils(self):
        """Remplit le menu « Appareil » avec ce qui est branché (marque reconnue automatiquement)."""
        appareils = self.manettes.appareils()
        libelles = {APPAREIL_AUTO: ""}
        for a in appareils:
            libelles[f"{a['marque']} · {a['nom']} ({a['genre']})"] = a["nom"]
        choisi = self.cfg.get("volant", "appareil", fallback="")
        if choisi and choisi not in libelles.values():
            libelles[f"{choisi} (débranché)"] = choisi
        if libelles != self._libelles_appareils:
            self._libelles_appareils = libelles
            self.choix_appareil.configure(values=list(libelles))
            self.choix_appareil.set(inverse(libelles, choisi, APPAREIL_AUTO))
        if appareils:
            self.ligne_marque.pack_forget()
        else:
            self.ligne_marque.pack(fill="x", pady=2)
        return appareils

    def changer_appareil(self, libelle):
        self.modifier("volant", "appareil", self._libelles_appareils.get(libelle, ""))
        self.afficher_bouton()

    def changer_marque(self, libelle):
        if libelle in self.marques:
            self.modifier("volant", "marque", libelle)
            self.afficher_bouton()

    def ouvrir_logiciel_volant(self):
        fiche = self.marques.get(self.cfg.get("volant", "marque", fallback=""))
        if fiche and fiche[4]:
            webbrowser.open(fiche[4])

    def afficher_bouton(self):
        appareils = self.maj_appareils()
        bs = self.cfg.getint("radio", "bouton_strategie", fallback=-1)
        self.texte_bouton_strat.configure(
            text=f"{self.cfg.get('radio', 'manette_strategie', fallback='')}, bouton {bs + 1}" if bs >= 0 else
            "aucun : ta question va automatiquement au bon agent")
        b = self.cfg.getint("volant", "bouton")
        nom = self.cfg["volant"]["manette"]
        noms = [a["nom"] for a in appareils]
        volants = [a for a in appareils if a["genre"] == "volant"]
        if not appareils:
            fiche = self.marques.get(self.cfg.get("volant", "marque", fallback=""))
            conseil = (f"Installe {fiche[3]}, branche le volant, puis rouvre l'application." if fiche else
                       "Choisis ta marque ci-dessous pour savoir quel logiciel installer.")
            self.carte_volant.afficher("orange", "Aucun volant vu par Windows (la barre d'espace marche quand même). "
                                       + conseil)
        elif b < 0:
            vu = volants[0] if volants else appareils[0]
            self.carte_volant.afficher("orange", f"{vu['marque']} détecté ({vu['nom']}). Clique sur « Lier un bouton » "
                                       "et appuie sur le bouton qui ouvrira la radio.")
        elif nom in noms:
            m = next(a["marque"] for a in appareils if a["nom"] == nom)
            self.carte_volant.afficher("vert", f"{m} · {nom}, bouton {b + 1}")
        else:
            self.carte_volant.afficher("rouge", f"{nom} (bouton {b + 1}) n'est pas branché.")

    def lier_bouton(self, cible="ingenieur"):
        if self.manettes.erreur:
            self.carte_volant.afficher("rouge", f"Lecture des manettes impossible : {self.manettes.erreur}")
            return
        appareil = self.cfg.get("volant", "appareil", fallback="")
        quoi = "du stratège" if cible == "strategie" else "qui ouvrira la radio"
        self.carte_volant.afficher("gris", f"Appuie maintenant sur le bouton {quoi}"
                                           f"{' (' + appareil + ')' if appareil else ''}... (15 s)")
        self.bouton_lier.configure(state="disabled")
        self.bouton_lier_strat.configure(state="disabled")
        self._capture_en_cours = time.monotonic()

        def recu(nom, bouton):  # appelé depuis le fil des manettes
            self.dans_ui(self._bouton_recu, nom, bouton, cible)

        self.manettes.capturer_sur(appareil or None, recu)
        self.after(15000, self._fin_capture, self._capture_en_cours)

    def _bouton_recu(self, nom, bouton, cible="ingenieur"):
        self._capture_en_cours = None
        self.bouton_lier.configure(state="normal")
        self.bouton_lier_strat.configure(state="normal")
        if cible == "strategie":
            self.modifier("radio", "manette_strategie", nom)
            self.modifier("radio", "bouton_strategie", bouton)
        else:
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
            self.bouton_lier_strat.configure(state="normal")
            self.afficher_bouton()

    def effacer_bouton_strategie(self):
        self.modifier("radio", "bouton_strategie", -1)
        self.afficher_bouton()
        if self.radio:
            self.radio.cfg = self.cfg

    def effacer_bouton(self):
        self.modifier("volant", "bouton", -1)
        self.afficher_bouton()
        if self.radio:
            self.radio.cfg = self.cfg

    # ================================================================== télémétrie en direct
    def creer_telemetrie(self, page):
        s = self.section(page, "Tableau de bord de l'ingénieur",
                         "Exactement ce que l'ingénieur reçoit avant de te répondre. Lance la radio pour le voir "
                         "en direct.")
        self.texte_telemetrie = ctk.CTkTextbox(s, wrap="word", height=520, corner_radius=10,
                                               font=ctk.CTkFont(family="Consolas" if sys.platform == "win32"
                                                                else "DejaVu Sans Mono", size=13))
        self.texte_telemetrie.grid(row=s._rang, column=0, columnspan=2, sticky="nsew", padx=14, pady=(4, 14))
        self.texte_telemetrie.tag_config("titre", foreground="#5cc994")
        self.texte_telemetrie.tag_config("titre_alerte", foreground="#e3b25c")
        self.texte_telemetrie.insert("1.0", "La radio est éteinte : lance-la pour voir la télémétrie en direct.")
        self.texte_telemetrie.configure(state="disabled")

    def lire_telemetrie(self):
        """Rubriques à afficher : liste de {"titre", "lignes", "alerte"} (rangement du suivi s'il existe),
        sinon le texte du contexte envoyé à l'IA, ou None si la radio est éteinte."""
        suivi = getattr(self.radio, "suivi", None) if self.radio else None
        if suivi is None:
            return None
        try:
            from telemetrie import themes
        except ImportError:
            themes = None
        if themes is not None and hasattr(themes, "resume_affichage"):
            return themes.resume_affichage(suivi)
        from ingenieur.contexte import construire_contexte
        return construire_contexte(suivi)

    def afficher_telemetrie(self, contenu):
        boite = self.texte_telemetrie
        boite.configure(state="normal")
        boite.delete("1.0", "end")
        if isinstance(contenu, str):
            boite.insert("1.0", contenu)
        else:
            for rubrique in contenu:
                alerte = bool(rubrique.get("alerte"))
                titre = rubrique.get("titre") or rubrique.get("theme", "")
                boite.insert("end", ("⚠ " if alerte else "■ ") + titre.upper() + "\n",
                             "titre_alerte" if alerte else "titre")
                for ligne in rubrique.get("lignes", []):
                    boite.insert("end", f"   {ligne}\n")
                boite.insert("end", "\n")
        boite.configure(state="disabled")

    def rafraichir_telemetrie(self):
        """Deux fois par seconde, si l'onglet Télémétrie est affiché."""
        page = self.pages.get("telemetrie")
        if page is not None and page.winfo_ismapped():
            try:
                contenu = self.lire_telemetrie()
            except Exception as err:
                contenu = f"Lecture impossible : {err}"
            contenu = contenu or "La radio est éteinte : lance-la pour voir la télémétrie en direct."
            if contenu != getattr(self, "_derniere_telemetrie", None):
                self._derniere_telemetrie = contenu
                haut = self.texte_telemetrie.yview()[0]
                self.afficher_telemetrie(contenu)
                self.texte_telemetrie.yview_moveto(haut)
        self.after(500, self.rafraichir_telemetrie)

    # ================================================================== radio (colonne de droite)
    def creer_radio(self, parent):
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(6, weight=1)
        self.bouton_radio = ctk.CTkButton(parent, text="▶  LANCER LA RADIO", height=64, corner_radius=12,
                                          font=ctk.CTkFont(size=20, weight="bold"),
                                          fg_color=ACCENT, hover_color=ACCENT_SURVOL, command=self.basculer_radio)
        self.bouton_radio.grid(row=0, column=0, sticky="we", padx=16, pady=(16, 10))

        etat = ctk.CTkFrame(parent, fg_color=PANNEAU_2, corner_radius=10)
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
        effet = ctk.CTkFrame(parent, fg_color=PANNEAU_2, corner_radius=10)
        effet.grid(row=4, column=0, sticky="we", padx=16, pady=(4, 4))
        ctk.CTkLabel(effet, text="Effet radio", font=ctk.CTkFont(size=13, weight="bold")).pack(
            side="left", padx=(12, 8), pady=8)
        self.curseur_effet_radio = ctk.CTkSlider(effet, from_=0, to=100, number_of_steps=20, width=150,
                                                 command=self.changer_effet)
        self.curseur_effet_radio.set(float(self.cfg["voix"]["effet_radio"]))
        self.curseur_effet_radio.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.texte_effet_radio = ctk.CTkLabel(effet, text="", width=130, anchor="w", text_color=TEXTE_2)
        self.texte_effet_radio.pack(side="left", padx=(0, 10))
        self.changer_effet(float(self.cfg["voix"]["effet_radio"]), enregistrer=False)
        self.compteur = ctk.CTkLabel(parent, text="", anchor="w", text_color=TEXTE_2)
        self.compteur.grid(row=5, column=0, sticky="we", padx=16)
        self.maj_compteur()
        self.journal = ctk.CTkTextbox(parent, wrap="word", font=ctk.CTkFont(size=14), corner_radius=10)
        self.journal.grid(row=6, column=0, sticky="nsew", padx=16, pady=(6, 8))
        self.journal.tag_config("pilote", foreground="#6aaee8")
        self.journal.tag_config("inge", foreground="#5cc994")
        self.journal.tag_config("annonce", foreground="#e3b25c")
        self.journal.tag_config("strategie", foreground="#b79cf0")
        self.journal.tag_config("annonce_strategie", foreground="#d6a8e8")
        self.journal.tag_config("erreur", foreground="#e07a72")
        self.journal.tag_config("info", foreground="#7f8b99")
        pied = ctk.CTkFrame(parent, fg_color="transparent")
        pied.grid(row=7, column=0, sticky="we", padx=16, pady=(0, 14))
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
        self.etat_radio.configure(text=texte, text_color=COULEURS.get(couleur) if etat != "arret" else TEXTE_2)

    def maj_compteur(self):
        if self.mode() == "abonnement":
            self.compteur.configure(text=f"Questions cette session : {self.questions}  ·  inclus dans ton abonnement")
        else:
            cout = self.radio.ingenieur.cout_total * 100 if self.radio and self.radio.ingenieur else 0
            self.compteur.configure(text=f"Questions cette session : {self.questions}  ·  dépensé : {cout:.3f} centime")

    def ecrire(self, texte, genre="info"):
        prefixe = {"pilote": "Toi  > ", "inge": "Ingé > ", "annonce": "Ingé (annonce) > ", "strategie": "Stratège > ",
                   "annonce_strategie": "Stratège (annonce) > "}.get(genre, "")
        self.journal.insert("end", f"{time.strftime('%H:%M:%S')}  {prefixe}{texte}\n", genre)
        self.journal.see("end")
        if genre in ("inge", "strategie"):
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
        if self.carte_claude.couleur == "rouge":
            self.ecrire(f"Attention : {self.nom_ia()} n'est pas prêt (étape 1). La radio démarre, mais l'IA ne pourra "
                        "pas répondre.", "erreur")
        self.radio = Radio(self.cfg, self.manettes,
                           journal=lambda t, g: self.dans_ui(self.ecrire, t, g),
                           niveau=self.recevoir_niveau,
                           fin=lambda: self.dans_ui(self.radio_arretee),
                           etat=lambda e: self.dans_ui(self.afficher_etat_radio, e))
        self.radio.start()
        self.maj_compteur()
        self.bouton_radio.configure(text="■  ARRÊTER LA RADIO", fg_color=ROUGE_DOUX, hover_color=ROUGE_DOUX_SURVOL)
        self.bouton_parler.configure(state="normal")
        for b in (self.bouton_test_micro, self.bouton_test_voix):
            b.configure(state="disabled")

    def radio_arretee(self):
        self.radio = None
        self.ecrire("Radio arrêtée.", "info")
        self.afficher_etat_radio("arret")
        self.bouton_radio.configure(state="normal", text="▶  LANCER LA RADIO", fg_color=ACCENT, hover_color=ACCENT_SURVOL)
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

    def deux_agents():
        from ingenieur import agents, debrief, moteur, scenarios
        from ingenieur.sources import ouvrir_suivi
        suivi = ouvrir_suivi("simulation", demarrer=False)
        suivi.source.avance_rapide(suivi.ingerer)
        n = len(scenarios.scenarios(suivi))
        d = debrief.calculer(suivi)
        assert agents.choisir_agent("on rentre quand ?") == agents.STRATEGIE and moteur.Cadence
        return f"{n} scénarios, débrief {d['note'] if d else '-'}/100"

    etape("stratège et ingénieur", deux_agents)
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

    def voix_kyutai():
        import time as t
        from ingenieur.voix import synthese_kyutai, telecharger_kyutai
        telecharger_kyutai(("marius", "estelle"))
        resultats = []
        for nom in ("marius", "estelle"):
            debut = t.monotonic()
            x, sr = synthese_kyutai("Radio check. Les pneus sont en température, on rentre dans deux tours.", nom)
            resultats.append(f"{nom} {len(x) / sr:.1f} s de voix en {t.monotonic() - debut:.1f} s")
        return ", ".join(resultats)

    etape("voix hors ligne (Kyutai)", voix_kyutai)

    def voix_voxtral():
        # Sans clé on ne peut pas faire parler Voxtral : on vérifie que le serveur Mistral répond (la requête
        # et le décodage du son sont testés à part, dans tests/test_voix_kyutai.py).
        import httpx
        from ingenieur.voix import MODELE_VOXTRAL
        r = httpx.get("https://api.mistral.ai/v1/models", timeout=20)
        return f"serveur Mistral joignable (réponse {r.status_code} sans clé), modèle {MODELE_VOXTRAL}"

    etape("voix en ligne (Voxtral)", voix_voxtral)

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
    etape("abonnement ChatGPT (Codex)", lambda: __import__("ingenieur.codex_cli", fromlist=["x"]).etat_connexion()[1])

    def autres_ia():
        from ingenieur import fournisseurs
        import httpx
        r = httpx.get(fournisseurs.FOURNISSEURS["openai"]["url"] + "/models", timeout=20)
        return f"{len(fournisseurs.ORDRE)} IA ; API OpenAI joignable (réponse {r.status_code} sans clé)"

    etape("autres IA (ChatGPT, Gemini...)", autres_ia)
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
