"""Vérifications affichées dans l'application : Claude, télémétrie LMU, reconnaissance vocale.

Chaque vérification renvoie (couleur, texte) avec couleur parmi
"vert" (tout va bien), "orange" (presque), "rouge" (problème), "gris" (pas encore vérifié / inactif).
"""

import socket

ID_STEAM_LMU = 2399420
PORT_API_LMU = 6397  # petit serveur web local que LMU ouvre quand il tourne

AIDE_LMU = """Pour que l'ingénieur lise la télémétrie de Le Mans Ultimate :

1. Dans LMU : Réglages (roue dentée) > Gameplay > « Enable Plugins » = ON.
   Ce réglage active aussi la télémétrie intégrée du jeu, même sans aucun plugin.
2. Quitte complètement le jeu puis relance-le (redémarrer la session ne suffit pas).
3. Lance une séance (essais, qualif ou course) et sors du garage.

Si ça ne marche toujours pas :
• Ne lance ni le jeu ni cette application « en tant qu'administrateur » (ou les deux, mais pas un seul).
• Ferme la démo de télémétrie (lmu_demo) si elle tourne : elle écrase les données du jeu.
• Après une grosse mise à jour de LMU, le format des données peut changer : signale-le à Claude."""


def jeu_lance():
    """Vrai si LMU tourne (il ouvre alors son serveur local sur le port 6397)."""
    try:
        with socket.create_connection(("127.0.0.1", PORT_API_LMU), timeout=0.2):
            return True
    except OSError:
        return False


def sans_donnees():
    """Pourquoi le jeu n'envoie rien : (couleur, texte)."""
    if jeu_lance():
        return "rouge", "LMU est lancé mais n'envoie rien : active « Enable Plugins » puis relance le jeu."
    return "gris", "Le Mans Ultimate n'est pas lancé."


class DiagnosticLMU:
    def __init__(self):
        self.source = None

    def verifier(self):
        try:
            if self.source is None:
                from telemetrie.lecteur_lmu import SourceLMU
                self.source = SourceLMU(api_rest=False)
            etat = self.source.lire()
        except Exception as err:
            return "rouge", f"Lecture impossible : {err}"
        if etat.get("connecte"):
            j = etat.get("joueur")
            if etat.get("en_piste") and j:
                return "vert", f"En piste : P{j['position']}, tour {j['tours_completes'] + 1}, {etat['session']['circuit']}"
            return "orange", "Jeu connecté. Va en piste pour que l'ingénieur ait des données."
        return sans_donnees()


def verifier_claude(cle_api, modele):
    """Vérifie la clé et l'accès au modèle, SANS frais (simple lecture de la fiche du modèle)."""
    import anthropic

    from ingenieur.cerveau import creer_client, message_erreur
    try:
        fiche = creer_client(cle_api).models.retrieve(modele)
        return "vert", f"Connecté : {getattr(fiche, 'display_name', modele)}"
    except anthropic.APIError as err:
        return "rouge", message_erreur(err)
    except Exception as err:  # aucune clé trouvée, etc.
        return "rouge", message_erreur(err)


def modele_ecoute_present(modele):
    try:
        from faster_whisper.utils import download_model
        download_model(modele, local_files_only=True)
        return True
    except Exception:
        return False


def telecharger_modele_ecoute(modele):
    from faster_whisper.utils import download_model
    download_model(modele)


TAILLES_MODELES = {"tiny": "75 Mo", "base": "145 Mo", "small": "480 Mo", "medium": "1,5 Go"}
