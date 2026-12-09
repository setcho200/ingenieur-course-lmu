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
    cfg = config.charger()
    memoire = ouvrir_memoire(cfg, simulation=(nom != "lmu"))
    suivi = SuiviCourse(ouvrir_source(nom), dossier_historique=config.dossier() / "historique", memoire=memoire)
    try:
        suivi.seuil_pluie_pct = float(cfg.get("telemetrie", "seuil_pluie_pct", fallback="5"))
    except ValueError:
        pass
    return suivi.demarrer() if demarrer else suivi


def ouvrir_memoire(cfg, simulation=False):
    """Mémoire longue (base locale SQLite) : références, conso, habitudes d'une session à l'autre.
    La fausse course a sa propre base pour ne pas mélanger ses tours avec les vrais.
    Au démarrage, les résultats XML de LMU sont importés en tâche de fond (sans doublon)."""
    if cfg.get("memoire", "actif", fallback="oui").strip().lower() not in ("oui", "1", "true", "on"):
        return None
    try:
        from telemetrie.memoire_longue import MemoireLongue
        nom = "memoire_simulation.sqlite" if simulation else "memoire.sqlite"
        memoire = MemoireLongue(config.dossier() / nom,
                                seuil_humide_pct=float(cfg.get("telemetrie", "seuil_pluie_pct", fallback="5")))
    except Exception:
        return None
    if not simulation:
        import threading
        dossier = cfg.get("memoire", "dossier_resultats", fallback="").strip() or None
        threading.Thread(target=lambda: _importer(memoire, dossier), daemon=True, name="import-resultats").start()
    return memoire


def _importer(memoire, dossier):
    try:
        memoire.importer_dossier(dossier)
    except Exception:
        pass
