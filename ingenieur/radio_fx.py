"""Effet « radio d'équipe » et bruits d'ouverture / fermeture du micro, fabriqués ici en calcul.

Aucun son n'est copié d'une vraie radio : tout est généré (bruit filtré, petits clics),
dans l'esprit des radios de stand en F1 / endurance.

Tout travaille sur des tableaux numpy float32 mono, entre -1 et 1.
"""

import numpy as np

_alea = np.random.default_rng()


def _passe_bande(x, sr, bas, haut, pente=0.15):
    """Filtre passe-bande doux par FFT (pas besoin de scipy)."""
    if len(x) < 8:
        return x
    n = int(2 ** np.ceil(np.log2(len(x))))
    spectre = np.fft.rfft(x, n)
    f = np.fft.rfftfreq(n, 1 / sr)
    # Montées et descentes douces (forme en cosinus) pour éviter les résonances métalliques.
    def rampe(z):
        return np.clip(z, 0, 1)
    gain = rampe((f - bas * (1 - pente)) / (bas * 2 * pente)) * rampe((haut * (1 + pente) - f) / (haut * 2 * pente))
    gain = 0.5 - 0.5 * np.cos(np.pi * gain)
    return np.fft.irfft(spectre * gain, n)[: len(x)].astype(np.float32)


def _normaliser(x, crete=0.9):
    m = float(np.max(np.abs(x))) if len(x) else 0.0
    return (x * (crete / m)).astype(np.float32) if m > 1e-6 else x.astype(np.float32)


def appliquer_effet(x, sr, pourcentage):
    """Mélange la voix propre et une version « radio » : 0 = propre, 100 = radio franche."""
    a = max(0.0, min(1.0, float(pourcentage) / 100))
    x = np.asarray(x, dtype=np.float32)
    if a <= 0 or len(x) == 0:
        return x
    crete = float(np.max(np.abs(x))) or 1.0
    # 1. Bande étroite du micro radio : on perd les graves et les aigus (plus étroit quand a monte).
    bas = 250 + 250 * a
    haut = 4200 - 1200 * a
    radio = _passe_bande(x / crete, sr, bas, haut)
    # 2. Saturation douce (micro poussé, compresseur de la radio).
    g = 1 + 7 * a
    radio = np.tanh(g * radio) / np.tanh(g)
    # 3. Petite perte de définition (comme un codec numérique), seulement vers le haut du réglage.
    if a > 0.5:
        niveaux = 2 ** (12 - int(5 * (a - 0.5) * 2))
        radio = np.round(radio * niveaux) / niveaux
    # 4. Souffle de fond + légers grésillements, eux aussi dans la bande radio.
    souffle = _passe_bande(_alea.normal(0, 1, len(x)).astype(np.float32), sr, 500, 5000)
    souffle *= 0.015 * a / (float(np.std(souffle)) or 1.0)
    craquements = np.zeros(len(x), dtype=np.float32)
    nb = int(len(x) / sr * 6 * a)
    if nb:
        pos = _alea.integers(0, len(x), nb)
        craquements[pos] = _alea.uniform(-0.25, 0.25, nb) * a
        craquements = _passe_bande(craquements, sr, 800, 4000)
    radio = radio + souffle + craquements
    sortie = (1 - a) * (x / crete) + a * _normaliser(radio, 0.95)
    return _normaliser(sortie, 0.9)


def _clic(sr, duree=0.006, aigu=True):
    n = int(sr * duree)
    t = np.arange(n) / sr
    f = 2600 if aigu else 1700
    return (np.sin(2 * np.pi * f * t) * np.exp(-t / (duree / 5))).astype(np.float32)


def _rafale(sr, duree, attaque=0.004, chute=None, bas=700, haut=4500):
    """Courte rafale de bruit filtré (le « kshh » de la radio)."""
    n = int(sr * duree)
    bruit = _passe_bande(_alea.normal(0, 1, n).astype(np.float32), sr, bas, haut)
    t = np.arange(n) / sr
    env = np.minimum(1, t / attaque) * np.exp(-t / (chute or duree / 3))
    # Le bruit « hache » un peu, comme un squelch numérique.
    hachage = 0.75 + 0.25 * np.sign(np.sin(2 * np.pi * 55 * t))
    return _normaliser(bruit * env * hachage, 1.0)


def son_ouverture(sr):
    """Ouverture du micro : clic sec, petit « kshh », puis un très court silence."""
    clic = _clic(sr, aigu=True)
    rafale = _rafale(sr, 0.11, chute=0.035) * 0.55
    son = np.concatenate([clic * 0.8, np.zeros(int(sr * 0.004), np.float32), rafale,
                          np.zeros(int(sr * 0.02), np.float32)])
    return _normaliser(son, 0.5)


def son_fermeture(sr):
    """Fermeture du micro : « kshh » plus long qui retombe, puis double clic grave."""
    rafale = _rafale(sr, 0.16, chute=0.06, bas=500, haut=3800) * 0.6
    clic = _clic(sr, aigu=False)
    son = np.concatenate([rafale, clic * 0.9, np.zeros(int(sr * 0.012), np.float32), clic * 0.5])
    return _normaliser(son, 0.5)


def bip(sr, aigu=True):
    """L'ancien bip, pour ceux qui le préfèrent."""
    t = np.arange(int(sr * 0.08)) / sr
    return (np.sin(2 * np.pi * (1200 if aigu else 700) * t) * 0.25).astype(np.float32)
