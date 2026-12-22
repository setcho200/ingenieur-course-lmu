"""« Personne derrière » alors qu'une voiture colle le pilote : la radio ne doit jamais le dire."""

import types
import unittest

from ingenieur import reponses_rapides, voisins
from ingenieur.discipline import Discipline, tenir

LONGUEUR, TOUR = 6000.0, 100.0     # 60 m/s de moyenne


def suivi(derriere_m=None, devant_m=None, moi_m=3000.0, **autre):
    """Une piste avec moi, et peut-être une voiture d'une AUTRE catégorie, à un tour de retard."""
    cl = [{"est_joueur": True, "distance_tour_m": moi_m, "classe": "Hypercar"}]
    for m in ([moi_m - derriere_m] if derriere_m is not None else []) + ([moi_m + devant_m] if devant_m is not None else []):
        cl.append({"est_joueur": False, "distance_tour_m": m % LONGUEUR, "classe": "LMGT3", "tours": 8, **autre})
    e = {"joueur": {"distance_tour_m": moi_m}, "session": {"longueur_circuit_m": LONGUEUR}, "classement": cl}
    a = {"rythme": {"moyenne_3": TOUR}, "rivaux": {"classe": []}}
    return types.SimpleNamespace(analyse=lambda: a, instantane=lambda: e)


FAUX = ["Personne derrière, aucun dépassement en vue.", "Derrière, personne.", "Il n'y a personne derrière toi.", "Rien derrière.",
        "Derrière, c'est libre.", "Tu es seul en piste.", "T'es tout seul derrière.", "Aucune voiture juste derrière.",
        "Derrière, personne ne te menace.", "Personne ne te menace derrière.", "Tranquille derrière.", "Derrière : rien, attaque.",
        "Sixième, rythme régulier, et personne derrière."]
VRAI = ["Derrière, personne ne te double.", "Garde-le derrière, sans t'user : il est plus lent.", "Ça colle derrière.",
        "Rien de cassé, continue.", "Tes pneus tiennent, tu peux attaquer.", "Deux dixièmes derrière.",
        "Personne ne s'arrête ce tour."]


def flux(texte, s, taille):
    morceaux = []
    d = Discipline(morceaux.append, 40, lambda t: voisins.corriger(t, s))
    for i in range(0, len(texte), taille):
        d(texte[i:i + taille])
    d.terminer()
    return "".join(morceaux).strip()


class TestJamaisPersonneDerriere(unittest.TestCase):
    def verifier(self, dit):
        self.assertRegex(dit.lower(), "ça colle derrière|voiture juste derrière")
        self.assertNotRegex(dit.lower(), r"personne|\brien\b|libre|seul|aucune voiture|tranquille")

    def test_phrases_fausses_corrigees(self):
        for texte in FAUX:
            for taille in (1, 3, 7, 500):   # morceau par morceau, comme l'IA écrit
                with self.subTest(texte=texte, taille=taille):
                    self.verifier(flux(texte, suivi(derriere_m=12), taille))

    def test_phrases_justes_intactes(self):
        for texte in VRAI:
            for taille in (1, 5, 500):
                with self.subTest(texte=texte):
                    self.assertEqual(flux(texte, suivi(derriere_m=12), taille), texte)

    def test_vraiment_personne(self):
        """Piste vraiment vide : la phrase est juste, on la laisse."""
        for texte in FAUX:
            self.assertEqual(flux(texte, suivi(derriere_m=1500), 4), texte)

    def test_ligne_de_depart_entre_les_deux(self):
        self.verifier(tenir("Personne derrière.", 8, lambda t: voisins.corriger(t, suivi(derriere_m=20, moi_m=5.0))))

    def test_voiture_aux_stands_ignoree(self):
        self.assertEqual(voisins.corriger("Personne derrière.", suivi(derriere_m=12, aux_stands=True)), "Personne derrière.")

    def test_devant(self):
        self.assertEqual(voisins.corriger("Personne devant.", suivi(devant_m=40)), "Une voiture juste devant.")

    def test_reponse_immediate_autre_categorie(self):
        """Aucun rival de sa catégorie, mais une GT3 dans ses roues : « Personne. » serait faux."""
        self.assertEqual(reponses_rapides.repondre("Écart avec celui derrière ?", suivi(derriere_m=12)), "2 dixièmes, autre catégorie.")
        self.assertEqual(reponses_rapides.repondre("Écart avec celui derrière ?", suivi(derriere_m=1500)), "Personne.")

    def test_la_voix_part_sans_attendre(self):
        """Une phrase qui ne parle pas des voisins n'est pas retenue jusqu'au point."""
        morceaux = []
        d = Discipline(morceaux.append, 40, lambda t: t)
        d("Tes pneus tiennent encore bien, continue comme ça jusqu'au bout")
        self.assertTrue(morceaux)

    def test_sans_donnees(self):
        self.assertEqual(voisins.corriger("Personne derrière.", None), "Personne derrière.")


if __name__ == "__main__":
    unittest.main()
