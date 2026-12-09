"""Choix de la source de télémétrie : vrai jeu (LMU) ou fausse course (simulation)."""


def ouvrir_source(nom):
    if nom == "lmu":
        from telemetrie.lecteur_lmu import SourceLMU
        return SourceLMU()
    from ingenieur.simulateur import SimulateurCourse
    return SimulateurCourse(acceleration=10)  # 1 s réelle = 10 s de course
