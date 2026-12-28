"""« Stop » s'adapte : ce qu'il vise, ce qui mérite encore d'être dit, et quand la radio reparle."""

import unittest

from ingenieur.cadence import Cadence
from ingenieur.memoire_pilote import MemoirePilote
from ingenieur.silence import duree


class Course:
    """Une course qu'on pilote à la main : l'heure, le tour, la bagarre et les annonces du suivi."""

    def __init__(self):
        self.t, self.tour, self.arrets, self.ecart, self.alertes, self.stands = 1000.0, 5, 0, 8.0, [], False
        self.memoire = MemoirePilote()
        self.memoire.silence.horloge = lambda: self.t
        self.memoire.silence.suivi = self
        self.cadence = Cadence(self, max_par_tour=10, horloge=lambda: self.t)
        self.cadence.pilote = self.memoire
        self.dits = []

    def instantane(self):
        return {"joueur": {"tours_completes": self.tour, "arrets": self.arrets, "vitesse_kmh": 200, "aux_stands": self.stands}}

    def analyse(self):
        return {"session": {"categorie": "course"}, "rivaux": {"classe": [{"role": "derrière (classe)", "ecart_s": self.ecart}]}}

    def prendre_alerte(self, niveau_max, details=False):
        return self.alertes.pop(0) if self.alertes else None

    def annonce(self, priorite, categorie, texte):
        self.alertes.append((priorite, categorie, texte))
        return self.avancer(0)

    def avancer(self, secondes):
        """La radio tourne ; renvoie ce qui a été dit pendant ce temps."""
        dits = []
        for _ in range(int(secondes) + 1):
            self.memoire.silence.observer()
            a = self.cadence.prochaine(3)
            if a:
                dits.append(a[2])
                self.memoire.silence.parole(a[1], a[0])
            self.t += 1
        return dits

    def dire(self, phrase):
        self.memoire.silence.ecoute()
        r = self.memoire.entendre(phrase)
        assert r.reponse == "Reçu.", r.reponse
        return self.memoire.silence.portee


class TestCeQueStopVise(unittest.TestCase):
    def setUp(self):
        self.c = Course()

    def test_une_annonce(self):
        """Il coupe « P6. » : on se tait une minute, puis la radio reprend, mais pas sur ce sujet."""
        self.assertEqual(self.c.annonce(3, "position", "P6."), ["P6."])
        self.assertEqual(self.c.dire("Stop."), "phrase")
        self.assertEqual(self.c.annonce(3, "rivaux", "Ça revient derrière."), [])
        self.c.avancer(61)
        self.assertEqual(self.c.memoire.volume, "normal")
        self.assertEqual(self.c.annonce(3, "rivaux", "Ça colle derrière."), ["Ça colle derrière."])
        self.assertEqual(self.c.annonce(3, "position", "P7."), [])
        self.c.avancer(300)
        self.assertEqual(self.c.annonce(3, "position", "P8."), ["P8."])

    def test_le_meme_sujet_coupe_deux_fois(self):
        for texte in ("P6.", "P7."):
            self.assertEqual(self.c.annonce(3, "position", texte), [texte])
            self.assertEqual(self.c.dire("Stop."), "phrase")
            self.c.avancer(400)
        self.assertEqual(self.c.memoire.muets, {"position"})
        self.c.memoire.nouvelle_session()
        self.assertEqual(self.c.memoire.muets, set())

    def test_redit_c_est_toute_la_radio(self):
        self.c.annonce(3, "position", "P6.")
        self.assertEqual(self.c.dire("Stop."), "phrase")
        self.c.avancer(10)
        self.assertEqual(self.c.dire("Stop !"), "radio")
        self.c.avancer(2000)
        self.assertEqual(self.c.memoire.volume, "urgences")

    def test_annonce_ancienne_pas_visee(self):
        """Une annonce coupée pour poser une question ne compte plus si « stop » vient plus tard."""
        self.c.annonce(3, "position", "P6.")
        self.c.avancer(30)
        self.assertEqual(self.c.dire("Stop."), "radio")

    def test_annonce_ancienne_pas_visee(self):
        """Une annonce coupée pour poser une question ne compte plus si « stop » vient plus tard."""
        self.c.annonce(3, "position", "P6.")
        self.c.avancer(30)
        self.assertEqual(self.c.dire("Stop."), "radio")

    def test_a_froid_toute_la_radio(self):
        self.assertEqual(self.c.dire("Stop."), "radio")
        self.c.avancer(2000)
        self.assertEqual(self.c.annonce(3, "rivaux", "Ça revient."), [])
        self.c.dire("Tu peux parler.")
        self.assertEqual(self.c.annonce(3, "rivaux", "Ça colle."), ["Ça colle."])

    def test_ordre_net_meme_pendant_une_annonce(self):
        self.c.annonce(3, "position", "P6.")
        self.assertEqual(self.c.dire("Tais-toi."), "radio")

    def test_en_bagarre_jusqu_au_calme(self):
        self.c.ecart = 0.3
        self.c.avancer(5)
        self.assertEqual(self.c.dire("Stop."), "moment")
        self.c.avancer(300)
        self.assertEqual(self.c.memoire.volume, "urgences")     # toujours roue dans roue
        self.c.ecart = 5.0
        self.c.avancer(25)
        self.assertEqual(self.c.memoire.volume, "normal")

    def test_se_concentrer(self):
        self.assertEqual(self.c.dire("Laisse-moi me concentrer."), "moment")
        self.c.avancer(125)
        self.assertEqual(self.c.memoire.volume, "normal")
        self.assertEqual(Course().dire("Pas maintenant."), "moment")

    def test_duree_dite(self):
        for phrase, d in (("stop pendant deux tours", ("tours", 2)), ("silence jusqu'a l'arret", ("arret", 0)),
                          ("tais-toi jusqu'a la fin du tour", ("tours", 1)), ("stop pendant 5 minutes", ("minutes", 5)), ("stop", None)):
            self.assertEqual(duree(phrase), d, phrase)
        self.assertEqual(self.c.dire("Stop pendant deux tours."), "duree")
        self.c.tour += 1
        self.assertEqual(self.c.memoire.volume, "urgences")
        self.c.tour += 1
        self.assertEqual(self.c.memoire.volume, "normal")
        self.assertEqual(self.c.dire("Silence jusqu'à l'arrêt."), "duree")
        self.c.stands = True
        self.assertEqual(self.c.memoire.volume, "normal")

    def test_parle_moins_revient_apres(self):
        self.c.memoire.entendre("Parle moins.")
        self.c.annonce(2, "meteo", "Il pleut.")
        self.assertEqual(self.c.dire("Stop."), "phrase")
        self.c.avancer(61)
        self.assertEqual(self.c.memoire.volume, "moins")


class TestCeQuiMeriteDEtreDit(unittest.TestCase):
    def setUp(self):
        self.c = Course()

    def test_urgence_toujours(self):
        for phrase in ("Stop.", "Tais-toi.", "Stop pendant deux tours."):
            c = Course()
            c.dire(phrase)
            self.assertEqual(c.annonce(1, "carburant", "Box, box."), ["Box, box."])
            self.assertEqual(c.annonce(1, "analyse", "Box, je crois."), [])     # l'IA ne décide pas de l'urgence

    def test_urgence_coupee_jamais_mise_de_cote(self):
        self.c.annonce(1, "carburant", "Box, box.")
        self.c.dire("Stop.")
        self.assertEqual(self.c.memoire.silence.pauses, {})

    def test_info_utile_attend_puis_se_dit_une_fois(self):
        self.c.dire("Tais-toi.")
        self.assertEqual(self.c.annonce(2, "meteo", "Il pleut."), [])
        self.assertEqual(self.c.avancer(25), ["Il pleut."])
        self.c.tour += 1
        self.assertEqual(self.c.annonce(2, "meteo", "Il pleut encore.") + self.c.avancer(100), [])

    def test_une_par_tour(self):
        self.c.dire("Tais-toi.")
        self.c.avancer(25)
        self.assertEqual(self.c.annonce(2, "meteo", "Il pleut."), ["Il pleut."])
        self.assertEqual(self.c.annonce(2, "carburant", "Encore deux tours d'énergie."), [])
        self.c.tour += 1
        self.assertEqual(self.c.avancer(1), ["Encore deux tours d'énergie."])

    def test_rien_en_pleine_bagarre(self):
        self.c.ecart = 0.3
        self.c.avancer(30)
        self.c.dire("Stop.")
        self.c.avancer(30)
        self.assertEqual(self.c.annonce(2, "carburant", "Encore deux tours d'énergie."), [])
        self.c.ecart = 5.0
        self.assertEqual(self.c.avancer(30), ["Encore deux tours d'énergie."])

    def test_info_perimee_oubliee(self):
        self.c.ecart = 0.3
        self.c.avancer(5)
        self.c.dire("Stop.")
        self.c.annonce(2, "carburant", "Encore deux tours d'énergie.")
        self.c.avancer(100)
        self.c.ecart = 5.0
        self.assertEqual(self.c.avancer(60), [])

    def test_le_reste_se_tait(self):
        self.c.dire("Tais-toi.")
        self.c.avancer(25)
        for a in ((2, "coaching", "Freine plus tôt."), (3, "position", "P6."), (2, "strategie", "Lève un peu."), (3, "carburant", "Trois tours.")):
            self.assertEqual(self.c.annonce(*a) + self.c.avancer(3), [])


if __name__ == "__main__":
    unittest.main()
