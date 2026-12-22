"""DUEL : comparer deux versions de l'IA réponse contre réponse, sur les mêmes questions.

Plus fiable qu'une note sur 100 : le juge voit les deux réponses côte à côte (dans un ordre tiré au sort,
pour ne pas favoriser la première) et dit laquelle un pilote préférerait entendre à la radio.

  python -m banc.duel exporter A.json B.json DIR   → DIR/duel_systeme.txt, DIR/a_departager.json
  (quelqu'un écrit DIR/duel.json : {cle: texte JSON du juge})
  python -m banc.duel noter DIR                    → DIR/duel.md et le score B contre A
A.json et B.json : deux résultats du banc (fichiers banc-*.json).
"""

import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from banc import scenarios  # noqa: E402
from banc.ia import tableau  # noqa: E402

SYSTEME = """Tu es pilote d'endurance. Tu as roulé des milliers de tours avec un ingénieur dans l'oreille et tu sais ce qui
aide vraiment à 300 km/h. Pour chaque question d'un pilote, deux versions d'une radio ont répondu. Dis laquelle tu
préférerais entendre dans ton casque.

1. Élimine ce qui est FAUX : chiffre inventé, mauvais sens, mauvaise décision, danger réel passé sous silence. Un chiffre
   arrondi ou une situation dite en mots est juste si le sens est vrai : ne préfère JAMAIS une réponse parce qu'elle est
   plus précise ou plus complète.
2. Ensuite, laquelle répond à ce que le pilote cherchait DERRIÈRE sa question (être rassuré, décider, savoir où agir,
   être écouté) et sonne comme un humain qui le connaît, plutôt que comme un écran lu à voix haute ?
3. Une réponse qui ne donne pas l'information PRÉCISE demandée perd, même si elle est agréable. Si l'information n'existe
   pas dans la situation, « Je n'ai pas ça. » seul est la bonne réponse.
« 0 » seulement si elles se valent vraiment.

Réponds UNIQUEMENT par un tableau JSON : [{"id": "...", "meilleure": 1 | 2 | 0, "raison": "une phrase courte"}]"""


def _ordre(i):
    return int(hashlib.sha1(i.encode()).hexdigest(), 16) % 2 == 0  # True : A en réponse 1


def cle(texte):
    return hashlib.sha1(texte.encode("utf-8")).hexdigest()[:12]


def exporter(fa, fb, d):
    A, B = (json.loads(Path(f).read_text(encoding="utf-8")) for f in (fa, fb))
    ra = {r["id"]: r for r in A["resultats"] if r.get("reponse")}
    rb = {r["id"]: r for r in B["resultats"] if r.get("reponse")}
    paquets, carte = [], {}
    for nom in scenarios.SCENARIOS:
        ids = [i for i in ra if i in rb and ra[i]["scenario"] == nom and ra[i]["reponse"] != rb[i]["reponse"]]
        if not ids:
            continue
        suivi, _ = scenarios.construire(nom)
        from ingenieur import scenarios as sc
        situation = tableau(suivi, None, pretraitement_actif=False) + ("\n\n" + sc.bloc(suivi) if sc.bloc(suivi) else "")
        for k in range(0, len(ids), 12):
            blocs = []
            for i in ids[k:k + 12]:
                un, deux = (ra[i], rb[i]) if _ordre(i) else (rb[i], ra[i])
                blocs.append(f"[{i}] Pilote : {ra[i]['question']}\nRéponse 1 : {un['reponse']}\nRéponse 2 : {deux['reponse']}")
            message = "<situation>\n" + situation + "\n</situation>\n\n<duels>\n" + "\n\n".join(blocs) + "\n</duels>"
            paquets.append({"cle": cle(message), "message": message})
    for i in ra:
        if i in rb:
            carte[i] = {"validation": ra[i]["validation"], "identiques": ra[i]["reponse"] == rb[i]["reponse"],
                        "question": ra[i]["question"], "a": ra[i]["reponse"], "b": rb[i]["reponse"]}
    d.mkdir(parents=True, exist_ok=True)
    (d / "duel_systeme.txt").write_text(SYSTEME, encoding="utf-8")
    (d / "a_departager.json").write_text(json.dumps(paquets, ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "carte.json").write_text(json.dumps(carte, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(paquets)} paquets, {sum(1 for c in carte.values() if not c['identiques'])} duels.")


def noter(d):
    carte = json.loads((d / "carte.json").read_text(encoding="utf-8"))
    brut = json.loads((d / "duel.json").read_text(encoding="utf-8"))
    verdicts = {}
    for texte in brut.values():
        m = re.search(r"\[.*\]", texte, flags=re.S)
        for x in json.loads(m.group(0)) if m else []:
            if isinstance(x, dict) and x.get("id") in carte:
                v = int(x.get("meilleure") or 0)
                gagnant = 0 if v == 0 else ("a" if (v == 1) == _ordre(x["id"]) else "b")
                verdicts[x["id"]] = (gagnant, x.get("raison", ""))
    def score(filtre):
        ids = [i for i, c in carte.items() if filtre(c)]
        b = sum(1 for i in ids if (verdicts.get(i) or (0,))[0] == "b") + 0.5 * sum(
            1 for i in ids if carte[i]["identiques"] or (verdicts.get(i) or (0,))[0] == 0)
        a = sum(1 for i in ids if (verdicts.get(i) or (0,))[0] == "a")
        return b, a, len(ids)
    L = ["# Duel : nouvelle version (B) contre ancienne (A), sur les mêmes questions", ""]
    for nom, f in (("Toutes", lambda c: True), ("Validation", lambda c: c["validation"]),
                   ("Entraînement", lambda c: not c["validation"])):
        b, a, n = score(f)
        L.append(f"- **{nom}** : score de B {b:g} sur {n} (A préférée {a} fois) "
                 f"(égalités comptées pour moitié) → **B gagne {100 * b / max(1, n):.0f} %**")
    L += ["", "## Détail", ""]
    for i, c in carte.items():
        g, raison = verdicts.get(i, (0, "identiques" if c["identiques"] else "pas de verdict"))
        L.append(f"- {i}{' (validation)' if c['validation'] else ''} : **{ {'a': 'A', 'b': 'B', 0: 'égal'}[g] }** · "
                 f"{c['question']}  \n  A : {c['a']}  \n  B : {c['b']}  \n  _{raison}_")
    (d / "duel.md").write_text("\n".join(L), encoding="utf-8")
    b, a, n = score(lambda c: c["validation"])
    bt, at, nt = score(lambda c: True)
    print(json.dumps({"b_gagne_pct": round(100 * bt / max(1, nt)), "b_gagne_validation_pct": round(100 * b / max(1, n)),
                      "a": at, "b": bt, "n": nt}))


if __name__ == "__main__":
    if sys.argv[1] == "exporter":
        exporter(sys.argv[2], sys.argv[3], Path(sys.argv[4]))
    else:
        noter(Path(sys.argv[2]))
