"""Comment le banc parle aux IA.

- Les AGENTS (stratège, ingénieur) répondent exactement comme dans l'application : même fournisseur,
  même modèle, mêmes consignes, même tableau de bord (réglages de config.ini).
- Le JUGE et l'OPTIMISEUR sont toujours Claude : avec ton abonnement via Claude Code (`claude -p`, comme
  l'application), ou avec une clé API si tu as choisi le mode « api » pour Claude.
"""

import json
import os
import subprocess
import tempfile
import time

from ingenieur import agents
from ingenieur.contexte import construire_contexte

SANS_FENETRE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ALIAS = {"claude-haiku-5-5": "haiku", "claude-sonnet-5-5": "sonnet", "claude-opus-5-5": "opus"}
COMPLET = {v: k for k, v in ALIAS.items()}


class ErreurBanc(Exception):
    pass


def tableau(suivi, question, agent=None, pretraitement_actif=False):
    """Le tableau de bord envoyé à l'agent, construit comme dans la radio (ingenieur/moteur.py, Radio.tableau)."""
    from ingenieur import scenarios
    try:
        texte = construire_contexte(suivi, question, agent=agent) if agent else construire_contexte(suivi, question)
    except TypeError:
        texte = construire_contexte(suivi, question)
    if pretraitement_actif:
        from ingenieur import pretraitement
        texte = pretraitement.enrichir(texte, question, suivi)
    if agent:
        texte += f"\nAGENT : {'stratège' if agent == agents.STRATEGIE else 'ingénieur'}"
    if agent == agents.STRATEGIE:
        bloc = scenarios.bloc(suivi)
        if bloc:
            texte += "\n\n" + bloc
    return texte


def consignes(agent, cfg, candidat=None):
    """Les consignes d'un agent ; candidat = dict de textes de remplacement (STYLE_RADIO, ROLE_STRATEGE,
    ROLE_INGENIEUR) que l'optimiseur veut essayer."""
    from ingenieur.cerveau import preferences_pilote
    c = candidat or {}
    role = c.get("ROLE_STRATEGE" if agent == agents.STRATEGIE else "ROLE_INGENIEUR") or agents.ROLES[agent]
    return role + "\n" + (c.get("STYLE_RADIO") or agents.STYLE_RADIO) + preferences_pilote(cfg)


def creer_agents(cfg, candidat=None):
    from ingenieur.fournisseurs import creer
    prenom = cfg.get("ingenieur", "prenom", fallback="").strip() if cfg.has_section("ingenieur") else ""
    return {a: creer(cfg, consignes(a, cfg, candidat), prenom=prenom) for a in (agents.STRATEGIE, agents.INGENIEUR)}


def fermer_agents(cerveaux):
    for c in cerveaux.values():
        if hasattr(c, "fermer"):
            try:
                c.fermer()
            except Exception:
                pass


def interroger(cerveau, question, texte_tableau):
    """(réponse, secondes avant le premier mot, secondes au total). Chaque question est indépendante."""
    if hasattr(cerveau, "oublier"):
        cerveau.oublier()
    debut = time.monotonic()
    reponse = cerveau.repondre(question, texte_tableau, au_fil=lambda morceau: None)
    return reponse.strip(), getattr(cerveau, "premier_mot_s", None), time.monotonic() - debut


# ---------------------------------------------------------------------- juge et optimiseur (Claude)
def _cle_api(cfg):
    from ingenieur.fournisseurs import cle, mode_choisi
    if cfg.has_section("cerveau") and mode_choisi(cfg, "claude") == "api":
        return cle(cfg, "claude") or os.environ.get("ANTHROPIC_API_KEY", "")
    return ""


def appeleur(cfg):
    """Une fonction appeler(systeme, message, modele) -> texte, ou une ErreurBanc si Claude est injoignable."""
    cle = _cle_api(cfg)
    if cle:
        import anthropic
        client = anthropic.Anthropic(api_key=cle)

        def par_api(systeme, message, modele):
            r = client.messages.create(model=COMPLET.get(modele, modele), max_tokens=8000, system=systeme,
                                       messages=[{"role": "user", "content": message}])
            return "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        return par_api

    from ingenieur.claude_code import trouver_claude
    exe = trouver_claude()
    if not exe:
        raise ErreurBanc("Claude Code n'est pas installé : le juge ne peut pas noter (lance avec --sec).")

    def par_abonnement(systeme, message, modele):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
            f.write(systeme)
            fichier = f.name
        try:
            r = subprocess.run([exe, "-p", "--model", ALIAS.get(modele, modele), "--system-prompt-file", fichier,
                                "--tools", "", "--strict-mcp-config", "--no-session-persistence",
                                "--output-format", "json"],
                               input=message, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=600, cwd=tempfile.gettempdir(), creationflags=SANS_FENETRE)
        finally:
            os.unlink(fichier)
        try:
            res = json.loads(r.stdout or "{}")
        except ValueError:
            raise ErreurBanc(f"Réponse illisible de Claude Code : {(r.stderr or r.stdout)[:300]}")
        if res.get("is_error") or r.returncode != 0:
            raise ErreurBanc(f"Claude Code : {str(res.get('result') or r.stderr)[:300]}")
        return res.get("result") or ""
    return par_abonnement
