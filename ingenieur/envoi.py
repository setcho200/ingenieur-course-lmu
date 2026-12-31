"""« Nettoyer mes données » : envoyer le dossier de la course, vérifier qu'il est arrivé, puis libérer la place.

SEUL endroit de l'appli qui envoie des données de course ailleurs qu'à l'IA, et seulement quand le pilote le confirme.
- Ce qui part : le même « 1-a-envoyer » que « Télécharger les données » (ingenieur/dossier.py), rien d'autre.
- Où : l'espace privé « donnees » (service/donnees.sql). Avec son code, le pilote dépose un fichier ; personne ne peut en
  lire un depuis l'appli, même avec un code.
- Ce qui est effacé, APRÈS avoir vérifié l'empreinte du fichier reçu : les carnets envoyés et la boîte noire. La boîte
  noire n'est pas envoyée (des centaines de Mo, l'espace gratuit fait 1 Go) : la fenêtre le dit avant de confirmer.
- Ce qui reste : courses, mémoire des essais, circuits, historique, radio, réglages. Les prévisions s'en servent, et le pilote
  veut retrouver ses temps et ses arrêts à son retour sur un circuit. courses/ garde TOUS les tours, même lents : le coût de
  la chauffe et des tours de sortie en est recalculé. Une mesure utile plus tard ne va donc jamais seulement dans le carnet.
"""

import hashlib
import re
import tempfile
import time
import unicodedata
from pathlib import Path

from ingenieur import carnet as C
from ingenieur import dossier as D
from telemetrie.boite_noire import EXTENSION

# Faites pour être publiques : les règles de service/donnees.sql protègent l'espace. JAMAIS de clé « secret » ici.
URL = "https://vqvzwithsfbuhgkvjrcy.supabase.co"
CLE = "sb_publishable_z8m8C_vIEP8JKzxMznloaA_84V0yYAA"
ESPACE = "donnees"
PART = 45_000_000           # 50 Mo par fichier au plus : au-delà, le dossier part en morceaux (.001, .002...)
REPOS_S = 60                # un enregistrement écrit il y a moins d'une minute est encore en cours : on n'y touche pas
CODE = re.compile(r"[A-Z0-9]{12}")


class ErreurEnvoi(Exception):
    """Un problème expliqué en français, affichable tel quel."""


def lire_code(texte):
    """Le code tel que le service l'attend, ou None. Espaces, tirets et minuscules acceptés."""
    code = re.sub(r"[\s-]+", "", str(texte or "")).upper()
    return code if CODE.fullmatch(code) else None


def _client(transport=None):
    import httpx
    return httpx.Client(base_url=URL, headers={"apikey": CLE}, transport=transport, timeout=httpx.Timeout(180, connect=10))


def _demander(client, adresse, **plus):
    import httpx
    try:
        r = client.post(adresse, **plus)
    except httpx.HTTPError as err:
        raise ErreurEnvoi("Pas de connexion à l'espace en ligne.") from err
    if r.status_code >= 300:
        raise ErreurEnvoi(f"L'espace en ligne a refusé la demande ({r.status_code}).")
    return r


def verifier_code(client, code):
    etat = _demander(client, "/rest/v1/rpc/depot_possible", json={"p_code": code}).json()
    if etat == "plein":
        raise ErreurEnvoi("L'espace en ligne est plein. Préviens la personne qui t'a donné ton code.")
    if etat != "oui":
        raise ErreurEnvoi("Ce code n'est pas reconnu.")


def nom_en_ligne(nom):
    """Le service n'accepte que des lettres sans accent."""
    simple = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9._-]+", "-", simple)[:120]


def _md5(b):
    return hashlib.md5(b, usedforsecurity=False)


def meme_empreinte(bloc, empreinte):
    """L'empreinte donnée par le service est-elle celle de ce bloc ? Au-delà de quelques Mo, il range le fichier en n parts
    et donne « empreinte des empreintes-n », sans dire la taille des parts : on essaie celles qui donnent n parts."""
    brut, _, n = str(empreinte or "").partition("-")
    if not n:
        return brut == _md5(bloc).hexdigest()
    for mio in range(1, 65):
        part = mio << 20
        if str(-(-len(bloc) // part)) == n and brut == _md5(
                b"".join(_md5(bloc[i:i + part]).digest() for i in range(0, len(bloc), part))).hexdigest():
            return True
    return False


def envoyer(client, fichier, code):
    """Dépose le fichier et vérifie chaque morceau reçu. Lève ErreurEnvoi au moindre doute."""
    nom = f"{time.strftime('%Y-%m-%d_%Hh%Mm%S')}_{nom_en_ligne(fichier.name)}"
    entier = fichier.stat().st_size <= PART
    with open(fichier, "rb") as f:
        n = 0
        while bloc := f.read(PART):
            n += 1
            chemin = f"{code}/{nom}" + ("" if entier else f".{n:03d}")
            _demander(client, f"/storage/v1/object/{ESPACE}/{chemin}", content=bloc,
                      headers={"Content-Type": "application/octet-stream"})
            recu = _demander(client, "/rest/v1/rpc/depot_arrive", json={"p_chemin": chemin}).json() or {}
            if recu.get("taille") != len(bloc) or not meme_empreinte(bloc, recu.get("empreinte")):
                raise ErreurEnvoi("Le fichier est mal arrivé.")


def a_nettoyer(dossier, sauf=None):
    """(carnets, boîte noire) : les fichiers finis. sauf : le carnet en train d'être écrit."""
    dossier = Path(dossier)

    def fini(f):
        try:
            return f.is_file() and time.time() - f.stat().st_mtime > REPOS_S
        except OSError:
            return False
    carnets = [f for f in sorted((dossier / C.DOSSIER).glob("*.jsonl*"))       # *.jsonl et *.telemetrie.jsonl.gz
               if not (sauf and f.name.split(".")[0] == Path(sauf).stem)]
    return carnets, [f for f in sorted((dossier / "boite_noire").glob(f"*{EXTENSION}")) if fini(f)]


def taille_mo(fichiers):
    total = 0
    for f in fichiers:
        try:
            total += f.stat().st_size
        except OSError:
            pass
    return total / 1e6


def nettoyer(version, dossier, code, sauf=None, controle=None, transport=None):
    """Prépare, envoie, vérifie, puis efface. Renvoie {envoye_mo, libere_mo}. Rien n'est effacé si l'envoi échoue."""
    carnets, bruts = a_nettoyer(dossier, sauf)
    with _client(transport) as client, tempfile.TemporaryDirectory() as tmp:
        verifier_code(client, code)
        r = D.preparer(version, dossier, sortie=tmp, en_course=True, controle=controle, carnets=carnets, avec_jeu=True)
        envoyer(client, r["leger"], code)
        libere = 0
        for f in [f for f in carnets if f in r["carnets"]] + bruts:
            try:
                taille = f.stat().st_size
                f.unlink()
                libere += taille
            except OSError:
                pass            # encore ouvert par Windows : il partira au prochain nettoyage
    return {"envoye_mo": r["leger_mo"], "libere_mo": libere / 1e6}
