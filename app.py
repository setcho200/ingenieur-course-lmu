"""suboptimal, l'ingénieur de course IA : le lancement de l'application.

La fenêtre est dans ingenieur/fenetre.py et fenetre/. Ici : le démarrage, et les deux vérifications automatiques
lancées pendant la fabrication Windows (--verifier et --verifier-fenetre).

Lancement depuis le code : python app.py   (l'exécutable fait la même chose)
"""

import os
import sys
import time
import traceback
import webbrowser

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")

import edition  # noqa: E402
from ingenieur import config  # noqa: E402

# Une application fenêtrée n'a pas de console : on écrit les messages dans un fichier journal.
if sys.stdout is None or sys.stderr is None:
    config.dossier().mkdir(parents=True, exist_ok=True)
    _journal = open(config.dossier() / "journal.txt", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or _journal
    sys.stderr = sys.stderr or _journal

from ingenieur import diagnostic  # noqa: E402

VERSION = "0.15.1"
WEBVIEW2 = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"      # l'installeur officiel de Microsoft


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

    etape("anthropic", lambda: __import__("anthropic").__version__)
    etape("sounddevice", lambda: __import__("sounddevice").get_portaudio_version()[1])
    etape("pygame", lambda: __import__("pygame").version.ver)
    etape("manettes", lambda: (__import__("ingenieur.manettes", fromlist=["x"]).surveillance().erreur or "ok"))
    def lire_duckdb():      # un aller-retour dans un vrai fichier : la bibliothèque et son moteur sont dans l'exe
        import tempfile
        from pathlib import Path

        import duckdb
        with tempfile.TemporaryDirectory() as d:
            f = str(Path(d) / "essai.duckdb")
            with duckdb.connect(f) as c:
                c.execute("CREATE TABLE t AS SELECT 42 AS n")
            with duckdb.connect(f, read_only=True) as c:
                assert c.execute("SELECT n FROM t").fetchone() == (42,)
        return duckdb.__version__

    etape("télémétrie enregistrée par LMU (duckdb)", lire_duckdb)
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

        from ingenieur.voix import REMY, synthese_edge
        return f"Rémy {asyncio.run(synthese_edge('Radio check', REMY, '+20%')).getbuffer().nbytes} octets"

    etape("voix de secours (Rémy)", voix_en_ligne)

    def voix_kitten():
        import time as t
        from ingenieur import kitten
        from ingenieur.voix import synthese_kitten
        assert kitten.commande_espeak()[1:], "eSpeak NG n'est pas livré avec l'appli"
        debut = t.monotonic()
        x, sr = synthese_kitten("Radio check. Les pneus sont en température, on fait l'undercut dans 2 tours.")
        return f"{len(x) / sr:.1f} s de voix en {t.monotonic() - debut:.1f} s"

    etape("voix Julien", voix_kitten)

    def voix_windows():
        from ingenieur.voix import lire_wav, synthese_windows
        x, sr = lire_wav(synthese_windows("Radio check, tu m'entends ?"))
        return f"{len(x) / sr:.1f} s de voix"

    etape("voix Windows (homme)", voix_windows)

    def chaine_son():
        import asyncio

        import numpy as np
        import pygame

        from ingenieur.voix import REMY, synthese_edge
        os.environ["SDL_AUDIODRIVER"] = "dummy"  # pas de carte son sur le serveur de test
        pygame.mixer.init(44100, -16, 2)
        mp3 = asyncio.run(synthese_edge("Radio check", REMY, "+10%"))
        x = pygame.sndarray.array(pygame.mixer.Sound(file=mp3)).astype(np.float32).mean(axis=1) / 32768
        return f"{len(x) / 44100:.1f} s"

    etape("chaîne du son (voix en ligne décodée)", chaine_son)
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


def verifier_fenetre(chemin_rapport):
    """Test automatique de la fenêtre : elle s'ouvre, la page se dessine et parle avec Python,
    puis la radio démarre sur la fausse course. Le PC de test n'a ni son, ni micro, ni Claude : on utilise une
    sortie muette, le petit modèle d'écoute, une fausse clé et des réglages temporaires (jamais les tiens)."""
    import tempfile
    from pathlib import Path

    from ingenieur import fenetre
    os.environ["SDL_AUDIODRIVER"] = "dummy"
    temporaire = Path(tempfile.mkdtemp())
    config.FICHIER, config.dossier = temporaire / "config.ini", lambda: temporaire
    for section, cle, valeur in (("cerveau", "mode", "api"), ("cerveau", "cle_api", "essai"),
                                 ("ecoute", "modele", "tiny"), ("voix", "choix", "windows")):
        config.modifier(section, cle, valeur)
    # LMU n'est pas là et l'appli n'a plus de fausse course : sans chiffres, les tuiles ne se modifient pas. Ici seulement, une course simulée.
    from ingenieur import sources
    ouvrir = sources.ouvrir_source
    sources.ouvrir_source = lambda nom: ouvrir("simulation")
    lignes, ok = [], []

    def attendre(f, script, secondes=20):
        fin = time.monotonic() + secondes
        while time.monotonic() < fin:
            resultat = f.evaluate_js(script)
            if resultat:
                return resultat
            time.sleep(0.5)
        raise TimeoutError(script)

    def essai(f, pont):
        try:
            attendre(f, "page === 'depart' && document.querySelectorAll('#page .etp li').length === 6")
            lignes.append("OK   premier lancement : la page de réglage s'ouvre")
            for n in range(1, 6):
                f.evaluate_js("document.querySelector('#page .rang .go').click()")
                attendre(f, f"!!document.querySelector('[data-a=etape][data-v=\"{n}\"][aria-current]')")
                time.sleep(1)
            f.evaluate_js("document.querySelector('#page .rang .go').click()")
            attendre(f, "page === 'accueil'")
            lampes = attendre(f, "document.querySelectorAll('#lampes button').length")
            lignes.append(f"OK   page dessinée, {lampes} lampes")
            attendre(f, "document.fonts.check('700 20px Saira') && document.fonts.size")
            time.sleep(6)
            lignes.append("     titre : " + str(f.evaluate_js("document.getElementById('titre').textContent")))
            f.evaluate_js("document.getElementById('rouler').click()")
            attendre(f, "page === 'direct' && !document.getElementById('voix').hidden", 60)
            lignes.append("OK   En direct ouvert, radio lancée")
            attendre(f, "!!document.querySelector('#page .kp')", 60)
            lignes.append("OK   chiffres : " + str(f.evaluate_js("document.querySelector('#page .kp').innerText")))
            lignes.append("OK   bandeau de la voix : " + str(f.evaluate_js("document.getElementById('voix').innerText")))
            time.sleep(8)
            for nom, repere in (("reglages", "#r-appli"), ("donnees", "#r-donnees"), ("solo", "[data-a=partir]"), ("course", ".kp"), ("creer", ".fiche"), ("preparer", ".plan"), ("equipe", "[data-a=endurance]"), ("direct", ".kp"),
                                ("revoir", ".pn")):
                if nom == "preparer":   # une course inventée, dans les réglages temporaires
                    f.evaluate_js("Object.assign(E.fiche, {circuit: 'le_mans', duree: '6', pil: ['Léo', 'Zoé']}); E.mode = 'equipe'; ACT.creer()")
                    attendre(f, "page === 'equipe' && !!document.querySelector('#page [data-a=pas][data-v=vue].sec')")   # l'étape des pilotes ; on passe l'invitation
                    f.evaluate_js("document.querySelector('#page [data-a=pas][data-v=vue].sec').click()")
                else:
                    f.evaluate_js(f"void aller('{nom}')")
                attendre(f, f"!document.getElementById('page').hidden && !!document.querySelector('#page {repere}')", 40)
                lignes.append(f"OK   page {nom} affichée")
                if nom == "equipe":     # l'endurance créée s'ouvre depuis la page de l'équipe, et n'est pas dans Courses
                    f.evaluate_js("document.querySelector('#page button[data-a=endurance]').click()")
                    attendre(f, "!!document.querySelector('#page [data-a=pas][data-v=vue].sec')")
                    f.evaluate_js("document.querySelector('#page [data-a=pas][data-v=vue].sec').click()")
                    attendre(f, "page === 'preparer' && E.mode === 'equipe' && !!document.querySelector('#page .plan')")
                    f.evaluate_js("void aller('solo')")
                    attendre(f, "page === 'solo' && !!document.querySelector('#page [data-a=partir]') && !document.querySelector('#page [data-a=ouvrir-plan]')")
                    f.evaluate_js("ACT.nouvelle('solo'); Object.assign(E.fiche, {circuit: 'le_mans', duree: '1'}); ACT.creer()")
                    attendre(f, "page === 'preparer' && E.mode === 'solo' && !!document.querySelector('#page .plan')")
                    f.evaluate_js("void aller('solo')")
                    attendre(f, "page === 'solo' && !!document.querySelector('#page [data-a=ouvrir-plan]')")
                    f.evaluate_js("E.mode = 'equipe'")
                    lignes.append("OK   endurance ouverte depuis l'équipe, course en solo rangée dans Courses")
                if nom == "reglages":   # une touche du clavier choisie dans la page
                    f.evaluate_js("ACT.reg('volant|choisir_bouton|radio')")
                    attendre(f, "etat.capture === 'radio'")
                    f.evaluate_js("dispatchEvent(new KeyboardEvent('keydown', {key: 'F9', code: 'F9', keyCode: 120, cancelable: true}))")
                    attendre(f, "document.querySelector('[data-appui=radio]').innerText.includes('Touche F9')")
                    lignes.append("OK   touche du clavier choisie")
                if nom == "direct":   # une tuile enlevée, puis tout remis comme avant
                    f.evaluate_js("ACT.modifier(); ACT.masquer('Journal')")
                    attendre(f, "!!document.querySelector('[data-a=remettre][data-v=Journal]')")
                    f.evaluate_js("ACT['annuler-modif']()")
                    lignes.append("OK   tuiles modifiables")
                time.sleep(4)   # le temps que la photo de contrôle soit prise
            lignes.append("     état : " + str(pont.etat()["radio"]) + " ; " + str(pont.journal()[-3:]))
            ok.append(True)
        except Exception as err:
            traceback.print_exc()
            lignes.append(f"ECHEC {type(err).__name__}: {err} ; journal : {pont.journal()[-4:]}")

    try:
        lignes.append("OK   WebView2 présent" if affichage_possible() else "ECHEC WebView2 absent")
        fenetre.lancer(VERSION, essai)
    except Exception as err:
        lignes.append(f"ECHEC ouverture : {type(err).__name__}: {err}")
    with open(chemin_rapport, "w", encoding="utf-8") as f:
        f.write("\n".join(lignes) + "\n")
    return bool(ok)


def affichage_possible():
    """WebView2 affiche la page : livré avec Windows 11, parfois absent d'un vieux Windows 10."""
    if sys.platform != "win32":
        return True
    from webview.platforms import winforms
    return bool(winforms.is_chromium)


def demander_webview2():
    import ctypes
    oui = ctypes.windll.user32.MessageBoxW(
        0, "Il manque un module gratuit de Microsoft pour afficher l'appli (WebView2).\n\n"
           "Clique sur OK pour le télécharger, installe-le, puis relance l'appli.", edition.NOM, 0x1 | 0x40)
    if oui == 1:
        webbrowser.open(WEBVIEW2)


def main():
    if "--verifier" in sys.argv:
        chemin = sys.argv[sys.argv.index("--verifier") + 1]
        sys.exit(0 if verifier_installation(chemin) else 1)
    if "--verifier-fenetre" in sys.argv:
        chemin = sys.argv[sys.argv.index("--verifier-fenetre") + 1]
        sys.exit(0 if verifier_fenetre(chemin) else 1)
    if not affichage_possible():
        demander_webview2()
        sys.exit(1)
    from ingenieur import fenetre, miseajour, reprise
    miseajour.marquer_ouverte()
    if miseajour.au_lancement(VERSION):
        os._exit(0)             # tout de suite : l'installeur attend la fermeture pour remplacer les fichiers
    reprise.reprendre()
    demandee = fenetre.lancer(VERSION)
    if demandee and miseajour.installer(demandee):
        os._exit(0)


if __name__ == "__main__":
    main()
