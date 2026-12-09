import unittest

from ingenieur.manettes import genre, marque, vendeur_usb


class TestMarques(unittest.TestCase):
    def test_par_nom(self):
        self.assertEqual(marque("FANATEC CSL DD")[0], "Fanatec")
        self.assertEqual(marque("Gudsen MOZA R9 Base")[0], "Moza")
        self.assertEqual(marque("Thrustmaster T300RS")[0], "Thrustmaster")
        self.assertEqual(marque("Simucube 2 Pro")[0], "Simucube")
        self.assertEqual(marque("Volant mystère")[0], "Autre marque")

    def test_par_identifiant_usb(self):
        guid = "030000006d0400001bc2000000000000"  # Logitech (046d)
        self.assertEqual(vendeur_usb(guid), "046d")
        self.assertEqual(marque("Wheel", guid)[0], "Logitech")

    def test_genre(self):
        self.assertEqual(genre("Simagic P1000 Pedals"), "pédalier")
        self.assertEqual(genre("Xbox Wireless Controller"), "manette")
        self.assertEqual(genre("Fanatec Podium Button Module"), "boîtier de boutons")
        self.assertEqual(genre("MOZA R9 Base"), "volant")


if __name__ == "__main__":
    unittest.main()
