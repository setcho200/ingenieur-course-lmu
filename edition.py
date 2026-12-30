"""Quelle édition de l'appli est fabriquée par cette branche. Deux éditions vivent côte à côte sur le même PC :

- hors ligne (branche main)  : tout reste sur le PC ;
- en équipe (branche equipe) : la même appli, avec la connexion et les tableaux partagés.

Chacune a son nom, son dossier d'installation, ses réglages et ses versions publiées : installer l'une ne touche
jamais à l'autre. Ce fichier est le SEUL qui dit laquelle on fabrique ; la branche equipe change seulement les valeurs
ci-dessous. Il est aussi lu par la fabrication Windows (.github/workflows/exe-windows.yml).
"""

CODE = "IngenieurCourseIA"          # exe, dossier d'installation et dossier des réglages (%APPDATA%) : ne jamais changer
NOM = "suboptimal"                  # menu Démarrer, Bureau, titre de la fenêtre
ANCIEN_NOM = "Ingénieur de course IA"   # nom jusqu'à la V0.10 : l'installeur retire ses raccourcis
IDENTIFIANT = "6E2C4B1A-6A55-4C1E-9B7E-2B9F3E1D7A42"    # pour Windows : le même = une mise à jour, un autre = une autre appli
BRANCHE = "main"                    # la seule branche qui publie cette édition
ETIQUETTE = "v"                     # versions publiées : v0.10.0
PRINCIPALE = True                   # affichée comme « dernière version » sur la page de téléchargement


if __name__ == "__main__":          # python edition.py >> $GITHUB_ENV
    for cle in ("CODE", "NOM", "ANCIEN_NOM", "IDENTIFIANT", "BRANCHE", "ETIQUETTE", "PRINCIPALE"):
        valeur = globals()[cle]
        print(f"EDITION_{cle}={str(valeur).lower() if isinstance(valeur, bool) else valeur}")
