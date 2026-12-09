"""Choix de la source de télémétrie : vrai jeu (LMU) ou fausse course (simulation réaliste)."""

from ingenieur import config


def ouvrir_source(nom):
    if nom == "lmu":
        from telemetrie.lecteur_lmu import SourceLMU
        return SourceLMU()
    from ingenieur.simulateur import SimulateurCourse
    return SimulateurCourse()  # temps réel ; le début de course est rejoué en accéléré


def ouvrir_suivi(nom, demarrer=True):
    """Source + suivi de course (historique des tours, analyses, alertes), lancé en tâche de fond.
    Les tours du pilote sont enregistrés dans le dossier des réglages, sous « historique »."""
    from telemetrie.suivi import SuiviCourse
    suivi = SuiviCourse(ouvrir_source(nom), dossier_historique=config.dossier() / "historique")
    try:
        suivi.seuil_pluie_pct = float(config.charger().get("telemetrie", "seuil_pluie_pct", fallback="5"))
    except ValueError:
        pass
    return suivi.demarrer() if demarrer else suivi
