"""Choix de l'IA qui sert de cerveau : Claude, ChatGPT, Gemini, Mistral, Grok ou DeepSeek.

Toutes les IA s'utilisent de la même façon (méthode repondre(question, telemetrie, ...)) et reçoivent
exactement les mêmes consignes, le même tableau de bord et le même savoir LMU : questions, annonces
et tableaux lus par l'IA marchent pareil quelle que soit l'IA choisie.

Abonnement ou clé API ? (règles des fournisseurs vérifiées en décembre 2026)
- Claude : abonnement via Claude Code, le programme officiel d'Anthropic connecté par le pilote (claude_code.py).
- ChatGPT : abonnement via Codex, le programme officiel d'OpenAI connecté par le pilote (codex_cli.py).
  OpenAI autorise « codex exec » dans tes propres scripts avec ta connexion ChatGPT.
- Gemini : PAS d'abonnement. Google indique que faire tourner son programme officiel dans une autre
  application n'est pas permis avec les offres grand public (risque de suspension du compte).
  Mais la clé API de Google AI Studio a une offre gratuite.
- Mistral, Grok, DeepSeek : clé API.

Les clés API sont gardées dans config.ini, sur le PC du pilote, et ne partent que vers leur fournisseur.
"""

import json
import time

import httpx

# Prix en dollars par million de jetons (entrée, sortie), décembre 2026, à titre indicatif.
FOURNISSEURS = {
    "claude": {
        "nom": "Claude (Anthropic)",
        "abonnement": "Claude Code",
        "page_cle": "https://platform.claude.com/settings/keys",
        "prefixe": "sk-ant-",
    },
    "openai": {
        "nom": "ChatGPT (OpenAI)",
        "abonnement": "Codex",
        "url": "https://api.openai.com/v1",
        "page_cle": "https://platform.openai.com/api-keys",
        "prefixe": "sk-",
        "modeles": {
            "gpt-6-luna": ("GPT-6 Luna (rapide, conseillé)", 0.10, 0.50),
            "gpt-6.1-terra": ("GPT-6.1 Terra (rapide)", None, None),
            "gpt-6.1-sol": ("GPT-6.1 Sol (plus lent)", None, None),
        },
        "effort": "low",
        "jetons_max": "max_completion_tokens",
        "jetons": 2000,  # la réflexion compte dans la limite : 500 couperait des réponses
    },
    "gemini": {
        "nom": "Gemini (Google)",
        "abonnement": None,
        "raison_sans_abonnement": "Google n'autorise pas l'abonnement Gemini dans une autre application. "
                                  "La clé de Google AI Studio est gratuite (compte Google, sans carte bancaire).",
        "tarif": "gratuite jusqu'à une limite par jour (Google AI Studio), puis facturée à l'usage",
        "url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "page_cle": "https://aistudio.google.com/apikey",
        "prefixe": "AI",
        "modeles": {
            "gemini-3.8-flash": ("Gemini 3.8 Flash (conseillé)", 0.30, 2.50),
            "gemini-3.5-flash-lite": ("Gemini 3.5 Flash-Lite (le plus rapide)", 0.10, 0.40),
            "gemini-3.6-flash": ("Gemini 3.6 Flash", 0.30, 2.50),
        },
        "effort": "low",
        "jetons": 2000,
        # Offre gratuite : chaque modèle a sa propre limite. Quand l'un est épuisé, on passe au suivant.
        "secours": ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
    },
    "mistral": {
        "nom": "Le Chat (Mistral AI)",
        "abonnement": None,
        "raison_sans_abonnement": "Mistral ne propose pas d'utiliser l'abonnement Le Chat dans une autre "
                                  "application : il faut une clé API (offre d'essai gratuite).",
        "url": "https://api.mistral.ai/v1",
        "page_cle": "https://console.mistral.ai/api-keys",
        "prefixe": "",
        "modeles": {
            "mistral-small-latest": ("Mistral Small (rapide, conseillé)", 0.10, 0.30),
            "mistral-medium-latest": ("Mistral Medium", 0.40, 2.00),
            "mistral-large-latest": ("Mistral Large (plus lent)", 2.00, 6.00),
        },
    },
    "grok": {
        "nom": "Grok (xAI)",
        "abonnement": None,
        "raison_sans_abonnement": "xAI ne propose pas d'utiliser l'abonnement Grok dans une autre application : "
                                  "il faut une clé API.",
        "url": "https://api.x.ai/v1",
        "page_cle": "https://console.x.ai",
        "prefixe": "xai-",
        "modeles": {
            "grok-4.6": ("Grok 4.6 (conseillé)", None, None),
            "grok-4.5": ("Grok 4.5", None, None),
        },
    },
    "deepseek": {
        "nom": "DeepSeek",
        "abonnement": None,
        "raison_sans_abonnement": "DeepSeek ne propose qu'une clé API (très bon marché).",
        "url": "https://api.deepseek.com/v1",
        "page_cle": "https://platform.deepseek.com/api_keys",
        "prefixe": "sk-",
        "modeles": {
            "deepseek-flash": ("DeepSeek V4.1 Flash (conseillé)", None, None),
            "deepseek-v4-pro": ("DeepSeek V4 Pro (plus lent)", None, None),
        },
    },
}
ORDRE = ["claude", "openai", "gemini", "mistral", "grok", "deepseek"]
MODELES_CLAUDE = {"claude-haiku-5-5": "Haiku 5.5 (le plus rapide, conseillé)",
                  "claude-sonnet-5-5": "Sonnet 5.5 (plus lent en course)",
                  "claude-opus-5-5": "Opus 5.5 (lent, pour analyser)"}

# Pas à pas affiché dans la fenêtre principale, selon l'IA et le mode.
AIDES = {
    ("claude", "abonnement"): (
        "1. Clique sur « Se connecter » : si Claude Code manque, une fenêtre l'installe d'abord (une minute), "
        "puis reclique.\n2. Connecte-toi à ton compte Claude dans le navigateur.\n3. La lampe s'allume toute seule.\n"
        "Il faut Claude Pro ou plus. L'appli ne voit jamais ton mot de passe."),
    ("openai", "abonnement"): (
        "1. Clique sur « Se connecter » : si Codex manque, une fenêtre installe Node.js puis Codex (quelques minutes), "
        "puis reclique.\n2. Choisis « Sign in with ChatGPT » et connecte-toi dans le navigateur.\n"
        "3. La lampe s'allume toute seule.\nIl faut ChatGPT Plus ou plus (Codex n'est pas dans Free ni Go). "
        "OpenAI permet d'utiliser Codex dans tes propres scripts ; l'appli ne voit jamais tes identifiants. "
        "Réponses d'un bloc : une ou deux secondes de plus qu'avec Claude."),
    ("gemini", "api"): (
        "Google n'autorise pas l'abonnement Gemini dans une autre appli, mais sa clé est GRATUITE :\n"
        "1. Clique sur « Créer une clé gratuite » et connecte-toi avec ton compte Google (pas de carte bancaire).\n"
        "2. « Create API key », puis copie la clé (elle commence par AI).\n3. Colle-la ici et clique sur « Enregistrer ».\n"
        "L'offre gratuite a une limite par jour : en endurance, lis les tableaux avec le bouton plutôt qu'à chaque tour. "
        "Si un modèle atteint sa limite, l'appli passe toute seule au suivant."),
}


def aide(f, mode):
    if (f, mode) in AIDES:
        return AIDES[(f, mode)]
    nom = FOURNISSEURS[f]["nom"].split(" (")[0]
    return (f"1. Clique sur « Créer une clé » et connecte-toi à ton compte {nom}.\n2. Crée une clé et copie-la.\n"
            "3. Colle-la ici et clique sur « Enregistrer ».\nFacturé à l'usage par le fournisseur : quelques centimes "
            "par course avec le modèle conseillé. La clé reste sur ce PC.")


def modeles_choix(cfg, f, mode):
    """[(identifiant, libellé)] pour le menu « Modèle »."""
    if f == "claude":
        return list(MODELES_CLAUDE.items())
    if f == "openai" and mode == "abonnement":
        return [("", "GPT-6 Luna, le plus rapide (conseillé)"), ("gpt-6.2-sol", "GPT-6.2 Sol (plus lent)"),
                ("gpt-6.3-astra", "GPT-6.3 Astra (le plus lent)")]
    choix = [(m, libelle) for m, (libelle, *_p) in FOURNISSEURS[f].get("modeles", {}).items()]
    for m in cfg.get("cerveau", f"liste_{f}", fallback="").split(","):
        if m.strip() and m.strip() not in [c[0] for c in choix]:
            choix.append((m.strip(), m.strip()))
    return choix


def cle_reglage_modele(f, mode):
    if f == "claude":
        return "modele"
    return "modele_codex" if (f == "openai" and mode == "abonnement") else f"modele_{f}"


def cle_reglage_cle(f):
    return "cle_api" if f == "claude" else f"cle_{f}"
JETONS_REPONSE = 500  # réponses radio courtes
DELAI_S = 60
REESSAI_LIMITE_S = 600


class ErreurIA(Exception):
    """Erreur déjà traduite en une phrase courte en français (affichée et dite à voix haute)."""


# ---------------------------------------------------------------------- réglages
def fournisseur_choisi(cfg):
    f = cfg.get("cerveau", "fournisseur", fallback="claude")
    return f if f in FOURNISSEURS else "claude"


def mode_choisi(cfg, f=None):
    """abonnement ou api, pour le fournisseur donné (abonnement seulement s'il est possible)."""
    f = f or fournisseur_choisi(cfg)
    if f == "claude":
        return cfg.get("cerveau", "mode", fallback="abonnement")
    if not FOURNISSEURS[f]["abonnement"]:
        return "api"
    return cfg.get("cerveau", f"mode_{f}", fallback="abonnement")


def cle(cfg, f=None):
    f = f or fournisseur_choisi(cfg)
    return cfg.get("cerveau", "cle_api" if f == "claude" else f"cle_{f}", fallback="").strip()


def modele_par_defaut(f):
    return next(iter(FOURNISSEURS[f].get("modeles", {})), "")


def modele(cfg, f=None):
    f = f or fournisseur_choisi(cfg)
    if f == "claude":
        return cfg.get("cerveau", "modele", fallback="claude-haiku-5-5")
    return cfg.get("cerveau", f"modele_{f}", fallback="") or modele_par_defaut(f)


def nom_court(cfg):
    """« Claude », « ChatGPT », « Gemini »... pour les messages de l'appli."""
    return FOURNISSEURS[fournisseur_choisi(cfg)]["nom"].split(" (")[0]


# ---------------------------------------------------------------------- création
def creer(cfg, consignes, prenom="", modele_force=None, effort=None, avec_cfg=True):
    """Le cerveau choisi dans les réglages, prêt à répondre. avec_cfg : passer cfg (savoir LMU, prénom)."""
    f = fournisseur_choisi(cfg)
    c = cfg["cerveau"]
    effort = effort or c.get("effort", "low")
    extra = {"prenom": prenom, "cfg": cfg} if avec_cfg else {}
    if f == "claude":
        m = modele_force or modele(cfg, f)
        if mode_choisi(cfg, f) == "abonnement":
            from ingenieur.claude_code import IngenieurClaudeCode
            return IngenieurClaudeCode(m, effort, consignes=consignes, **extra)
        from ingenieur.cerveau import IngenieurCourse
        return IngenieurCourse(m, effort, cle_api=cle(cfg, f), consignes=consignes, **extra)
    m = modele_force if (modele_force and not modele_force.startswith("claude-")) else modele(cfg, f)
    if mode_choisi(cfg, f) == "abonnement" and f == "openai":
        from ingenieur.codex_cli import IngenieurCodex
        modele_codex = cfg.get("cerveau", "modele_codex", fallback="")
        return IngenieurCodex(modele_codex, consignes=consignes, **extra)
    return IngenieurCompatible(f, m, cle(cfg, f), consignes=consignes, **extra)


# ---------------------------------------------------------------------- API compatibles OpenAI
def _entetes(cle_api):
    return {"Authorization": f"Bearer {cle_api}", "Content-Type": "application/json"}


def traduire(f, statut, texte):
    """Message d'erreur HTTP d'un fournisseur -> phrase courte en français."""
    nom = FOURNISSEURS[f]["nom"].split(" (")[0]
    t = (texte or "").lower()
    if f == "gemini" and statut == 429:
        return ("Limite gratuite de Gemini atteinte pour l'instant. Attends une minute, ou choisis un autre modèle "
                "(Flash-Lite a sa propre limite).")
    if statut in (401, 403) or "api key" in t or "api_key" in t:
        return f"Clé API {nom} refusée. Vérifie ta clé dans l'étape 1."
    if statut == 402 or "credit" in t or "billing" in t or "quota" in t or "insufficient" in t:
        return f"Plus de crédit ou quota atteint sur ton compte {nom}."
    if statut == 429:
        return f"{nom} : trop de requêtes, réessaie dans quelques secondes."
    if statut == 404 or ("model" in t and ("not found" in t or "does not exist" in t)):
        return f"Ce modèle n'existe pas chez {nom} : choisis-en un autre (bouton « Actualiser »)."
    if statut and statut >= 500:
        return f"{nom} a un souci de son côté ({statut}). Réessaie dans un instant."
    return f"Erreur {nom} ({statut}) : {(texte or '')[:150]}"


def _detail_erreur(reponse):
    try:
        corps = reponse.json()
        if isinstance(corps, list):
            corps = corps[0] if corps else {}
        e = corps.get("error", corps)
        return e.get("message", str(e)) if isinstance(e, dict) else str(e)
    except Exception:
        return reponse.text[:300]


def lister_modeles(f, cle_api):
    """Les modèles de discussion disponibles avec cette clé (lecture gratuite)."""
    url = FOURNISSEURS[f]["url"] + "/models"
    try:
        r = httpx.get(url, headers=_entetes(cle_api), timeout=20)
    except httpx.HTTPError as err:
        raise ErreurIA(f"Pas de connexion à {FOURNISSEURS[f]['nom']} : {err}") from err
    if r.status_code != 200:
        raise ErreurIA(traduire(f, r.status_code, _detail_erreur(r)))
    ids = []
    for m in r.json().get("data", []):
        i = str(m.get("id", "")).removeprefix("models/")
        if not i or any(x in i for x in ("embed", "image", "tts", "whisper", "audio", "realtime", "moderation",
                                          "transcribe", "dall-e", "imagen", "veo", "ocr", "search")):
            continue
        ids.append(i)
    return sorted(set(ids))


def verifier_cle(f, cle_api, nom_modele):
    """(couleur, texte) : la clé marche-t-elle, et le modèle existe-t-il ? Sans frais."""
    nom = FOURNISSEURS[f]["nom"].split(" (")[0]
    if not cle_api:
        return "rouge", f"Pas de clé API {nom}. Clique sur « Créer une clé », puis « Entrer ma clé »."
    try:
        ids = lister_modeles(f, cle_api)
    except ErreurIA as err:
        return "rouge", str(err)
    if ids and nom_modele not in ids:
        return "orange", (f"Clé {nom} acceptée, mais le modèle « {nom_modele} » n'est pas dans ta liste : "
                          "clique sur « Actualiser » et choisis-en un.")
    return "vert", f"Connecté à {nom} avec ta clé API ({nom_modele})."


class IngenieurCompatible:
    """ChatGPT, Gemini, Mistral, Grok, DeepSeek par leur API « chat completions » (même format pour tous).
    S'utilise exactement comme cerveau.IngenieurCourse."""

    def __init__(self, fournisseur, modele, cle_api, consignes=None, prenom="", cfg=None, transport=None):
        from ingenieur.cerveau import CONSIGNES
        if not cle_api:
            raise ErreurIA(f"Pas de clé API {FOURNISSEURS[fournisseur]['nom']} : entre-la dans l'étape 1.")
        self.fournisseur = fournisseur
        self.infos = FOURNISSEURS[fournisseur]
        self.modele = modele
        self.cle_api = cle_api
        self.consignes = consignes or CONSIGNES
        self.prenom = prenom
        self.cfg = cfg
        self.echanges = []
        self.cout_total = 0.0
        self.dernier_cout = 0.0
        self.dernier_usage = {}
        self.premier_mot_s = None
        self._sans_options = False  # le modèle a refusé effort / limite : on ne les renvoie plus
        self._essayes = set()       # modèles dont la limite gratuite est épuisée
        self._modele_choisi, self._limite_a = modele, 0.0
        self._client = httpx.Client(timeout=httpx.Timeout(DELAI_S, connect=10), transport=transport)

    def oublier(self):
        self.echanges.clear()

    def fermer(self):
        self._client.close()

    def _modele_secours(self):
        """Le modèle suivant de l'offre gratuite (Gemini), une seule fois par modèle."""
        self._essayes.add(self.modele)
        self._limite_a = time.monotonic()
        return next((m for m in self.infos.get("secours", []) if m not in self._essayes), None)

    def _corps(self, message):
        corps = {
            "model": self.modele,
            "messages": [{"role": "system", "content": self.consignes}, {"role": "user", "content": message}],
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if not self._sans_options:
            corps[self.infos.get("jetons_max", "max_tokens")] = self.infos.get("jetons", JETONS_REPONSE)
            if self.infos.get("effort"):
                corps["reasoning_effort"] = self.infos["effort"]  # réfléchir le moins possible : plus rapide
        return corps

    def _flux(self, message, au_fil):
        """Envoie la requête et passe chaque morceau de texte à au_fil. Renvoie (texte, usage)."""
        url = self.infos["url"] + "/chat/completions"
        morceaux, usage = [], {}
        debut = time.monotonic()
        with self._client.stream("POST", url, headers=_entetes(self.cle_api), json=self._corps(message)) as r:
            if r.status_code != 200:
                r.read()
                detail = _detail_erreur(r)
                if r.status_code == 400 and not self._sans_options and any(
                        x in detail.lower() for x in ("reasoning", "max_tokens", "max_completion", "unsupported",
                                                      "unrecognized", "not supported", "stream_options")):
                    self._sans_options = True
                    return None, None  # on réessaie sans les options
                suivant = self._modele_secours() if r.status_code == 429 else None
                if suivant:
                    self.modele = suivant
                    return None, None  # limite gratuite de ce modèle épuisée : on réessaie avec le suivant
                raise ErreurIA(traduire(self.fournisseur, r.status_code, detail))
            for ligne in r.iter_lines():
                if not ligne.startswith("data:"):
                    continue
                donnees = ligne[5:].strip()
                if donnees == "[DONE]":
                    break
                try:
                    paquet = json.loads(donnees)
                except ValueError:
                    continue
                if paquet.get("usage"):
                    usage = paquet["usage"]
                for choix in paquet.get("choices") or []:
                    texte = (choix.get("delta") or {}).get("content")
                    if texte:
                        if self.premier_mot_s is None:
                            self.premier_mot_s = time.monotonic() - debut
                        morceaux.append(texte)
                        au_fil(texte)
        return "".join(morceaux), usage

    def repondre(self, question, telemetrie, afficher=print, au_fil=None):
        from ingenieur.cerveau import construire_message
        message = construire_message(question, telemetrie, self.echanges, self.prenom, self.cfg)
        sortie = au_fil or (lambda x: afficher(x, end="", flush=True))
        self.premier_mot_s = None
        if self._essayes and time.monotonic() - self._limite_a > REESSAI_LIMITE_S:
            self._essayes.clear()   # les limites gratuites se rechargent : on revient au modèle choisi
            self.modele = self._modele_choisi
        try:
            texte, usage = self._flux(message, sortie)
            for _ in range(len(self.infos.get("secours", [])) + 1):
                if texte is not None:
                    break
                texte, usage = self._flux(message, sortie)
        except httpx.TimeoutException as err:
            raise ErreurIA(f"{self.infos['nom'].split(' (')[0]} ne répond pas (délai dépassé).") from err
        except httpx.HTTPError as err:
            raise ErreurIA(f"Pas de connexion à {self.infos['nom'].split(' (')[0]} : vérifie Internet.") from err
        if not au_fil:
            afficher()
        usage = usage or {}
        self.dernier_usage = {"input_tokens": usage.get("prompt_tokens") or 0,
                              "output_tokens": usage.get("completion_tokens") or 0}
        _, prix_entree, prix_sortie = self.infos.get("modeles", {}).get(self.modele, ("", None, None))
        self.dernier_cout = ((self.dernier_usage["input_tokens"] * (prix_entree or 0)
                              + self.dernier_usage["output_tokens"] * (prix_sortie or 0)) / 1e6)
        self.cout_total += self.dernier_cout
        reponse = (texte or "").strip()
        if not reponse:
            reponse = "Désolé, je n'ai pas de réponse là-dessus."
            sortie(reponse)
        self.echanges.append((question, reponse))
        return reponse
