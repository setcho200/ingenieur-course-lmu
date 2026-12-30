"""Quelle édition de l'appli est fabriquée par cette branche. Deux éditions vivent côte à côte sur le même PC :

- hors ligne (branche main)  : tout reste sur le PC ;
- en équipe (branche equipe) : la même appli, avec la connexion et les tableaux partagés.

Chacune a son nom, son dossier d'installation, ses réglages et ses versions publiées : installer l'une ne touche
jamais à l'autre. Ce fichier est le SEUL qui dit laquelle on fabrique ; la branche equipe change seulement les valeurs
ci-dessous. Il est aussi lu par la fabrication Windows (.github/workflows/exe-windows.yml).
"""

CODE = "IngenieurCourseIA-Equipe"   # exe, dossier d'installation et dossier des réglages (%APPDATA%)
NOM = "suboptimal (équipe)"         # menu Démarrer, Bureau, titre de la fenêtre
ANCIEN_NOM = "Ingénieur de course IA (équipe)"   # nom jusqu'à la V0.10 : l'installeur retire ses raccourcis
IDENTIFIANT = "B0F4C8D2-3E71-4A9B-8C56-71D2A9E4F03B"    # pour Windows : le même = une mise à jour, un autre = une autre appli
BRANCHE = "equipe"                    # la seule branche qui publie cette édition
ETIQUETTE = "equipe-v"                     # versions publiées : v0.10.0
PRINCIPALE = True                    # affichée comme « dernière version » sur la page de téléchargement

# Le service en ligne de l'équipe (Supabase). Ces deux valeurs sont faites pour être publiques : les règles d'accès de
# service/supabase.sql protègent les données. Ne JAMAIS mettre ici une clé « secret » ou « service_role ».
SERVICE_URL = "https://vqvzwithsfbuhgkvjrcy.supabase.co"  # https://xxxx.supabase.co ; vide = la page Équipe dit que le service n'est pas prêt
SERVICE_CLE = "sb_publishable_z8m8C_vIEP8JKzxMznloaA_84V0yYAA"  # clé « publishable » (ou « anon »)


if __name__ == "__main__":          # python edition.py >> $GITHUB_ENV
    for cle in ("CODE", "NOM", "ANCIEN_NOM", "IDENTIFIANT", "BRANCHE", "ETIQUETTE", "PRINCIPALE"):
        valeur = globals()[cle]
        print(f"EDITION_{cle}={str(valeur).lower() if isinstance(valeur, bool) else valeur}")
