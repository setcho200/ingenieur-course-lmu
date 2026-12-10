"""Faire passer le banc SANS appel direct à l'IA, par fichiers : utile quand ce sont d'autres outils
(par exemple des sous-agents de Claude Code) qui jouent l'agent et le juge.

  python -m banc.echange exporter DIR [--maxi 4] [--candidat consignes.json]
      → DIR/systeme_strategie.txt, DIR/systeme_ingenieur.txt, DIR/a_repondre.json [{cle, agent, message}]
  (quelqu'un écrit DIR/reponses.json : {cle: réponse})
  python -m banc.echange juger DIR      → DIR/juge_systeme.txt, DIR/a_juger.json [{cle, message}]
  (quelqu'un écrit DIR/juge.json : {cle: le tableau JSON du juge, en texte})
  python -m banc.echange noter DIR      → rapport Markdown + JSON dans DIR, résumé à l'écran

Les messages sont exactement ceux de l'application (consignes, tableau, savoir LMU) : construire_message.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingenieur import agents, config  # noqa: E402
from ingenieur.cerveau import construire_message  # noqa: E402
from banc import banc, juge, rapport  # noqa: E402
from banc.ia import consignes  # noqa: E402


def cle(texte):
    return hashlib.sha1(texte.encode("utf-8")).hexdigest()[:12]


class CerveauFichier:
    """Un cerveau qui note la question (mode export) ou relit la réponse écrite (mode relecture)."""

    def __init__(self, agent, cfg, reponses=None):
        self.agent, self.cfg, self.reponses = agent, cfg, reponses
        self.echanges, self.premier_mot_s, self.vus = [], None, []
        self.prenom = cfg.get("ingenieur", "prenom", fallback="").strip() if cfg.has_section("ingenieur") else ""

    def oublier(self):
        self.echanges.clear()

    def repondre(self, question, telemetrie, afficher=print, au_fil=None):
        message = construire_message(question, telemetrie, [], self.prenom, self.cfg)
        k = cle(message)
        self.vus.append({"cle": k, "agent": self.agent, "message": message})
        if self.reponses is None:
            return "(en attente)"
        if k not in self.reponses:
            raise RuntimeError(f"pas de réponse pour {k}")
        return self.reponses[k]


def appeleur_fichier(notes=None, vus=None):
    """notes[cle] : le texte du juge, ou une liste de textes (une notation par répétition)."""
    compteur = {}

    def appeler(systeme, message, modele):
        k = cle(message)
        i = compteur.get(k, 0)
        compteur[k] = i + 1
        if vus is not None and i == 0:
            vus.append({"cle": k, "message": message})
        n = (notes or {}).get(k, "[]")
        if isinstance(n, list):
            return n[i] if i < len(n) else "[]"
        return n if i == 0 else "[]"
    return appeler


def main():
    p = argparse.ArgumentParser()
    p.add_argument("etape", choices=["exporter", "juger", "noter"])
    p.add_argument("dossier")
    p.add_argument("--maxi", type=int, default=None)
    p.add_argument("--candidat", default=None)
    p.add_argument("--pretraitement", action="store_true", help="essai : chiffres préparés + index en tête")
    p.add_argument("--sans-pretraitement", action="store_true", help="comme la v0.8.0 (défaut)")
    p.add_argument("--repetitions", type=int, default=1, help="nombre de notations du juge, moyennées")
    a = p.parse_args()
    d = Path(a.dossier)
    d.mkdir(parents=True, exist_ok=True)
    reglages = d / "reglages.json"
    if a.etape == "exporter":
        reglages.write_text(json.dumps({"maxi": a.maxi, "candidat": a.candidat,
                                         "pretraitement": a.pretraitement and not a.sans_pretraitement, "repetitions": a.repetitions}), encoding="utf-8")
    r = json.loads(reglages.read_text(encoding="utf-8"))
    candidat = json.loads(Path(r["candidat"]).read_text(encoding="utf-8")) if r.get("candidat") else None
    cfg = config.charger()
    reponses = json.loads((d / "reponses.json").read_text(encoding="utf-8")) if a.etape != "exporter" else None
    cerveaux = {x: CerveauFichier(x, cfg, reponses) for x in (agents.STRATEGIE, agents.INGENIEUR)}
    notes = json.loads((d / "juge.json").read_text(encoding="utf-8")) if a.etape == "noter" else None
    vus_juge = []
    res = banc.passer(cfg, cerveaux=cerveaux, maxi=r.get("maxi"), journal=lambda *x: None,
                      pretraitement_actif=r.get("pretraitement", False), repetitions_juge=r.get("repetitions", 1),
                      appeler=appeleur_fichier(notes, vus_juge) if a.etape != "exporter" else None,
                      avec_juge=a.etape != "exporter")
    if a.etape == "exporter":
        for x in (agents.STRATEGIE, agents.INGENIEUR):
            (d / f"systeme_{x}.txt").write_text(consignes(x, cfg, candidat), encoding="utf-8")
        liste = cerveaux[agents.STRATEGIE].vus + cerveaux[agents.INGENIEUR].vus
        (d / "a_repondre.json").write_text(json.dumps(liste, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{len(liste)} questions à faire répondre ({sum(1 for x in res['resultats'] if x['source'] == 'locale')} "
              "répondues en local, sans IA).")
    elif a.etape == "juger":
        (d / "juge_systeme.txt").write_text(juge.SYSTEME + juge.exemples_pilote(), encoding="utf-8")
        (d / "a_juger.json").write_text(json.dumps(vus_juge, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{len(vus_juge)} paquets à faire noter par le juge.")
    else:
        chemin = rapport.enregistrer(res, d)
        s = res["resume"]
        print(json.dumps(s, ensure_ascii=False))
        print(f"Rapport : {chemin}")


if __name__ == "__main__":
    main()
