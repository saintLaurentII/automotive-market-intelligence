 # pipeline/matcher.py
from __future__ import annotations
from domain.models import Listing, SearchRequest, MatchReport
from core.settings import Settings
from typing import Any, Callable, Dict, List, Optional, Protocol, Tuple
import json
import logging
import math
import re
from datetime import datetime
from groq import Groq

cfg=Settings()
logger = logging.getLogger(__name__)

class LLMClient:
    def __init__(self, api_key: str):
        self.client = Groq(api_key=api_key)

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        completion = self.client.chat.completions.create(
            model=cfg.GROQ_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=1,
            max_completion_tokens=65536,
            top_p=1,
            reasoning_effort="high",
            stream=False,
            response_format={"type": "json_object"},
        )
        return completion.choices[0].message.content

# Optionnel: adaptateur fonctionnel si tu préfères passer un callable simple
LLMCallable = Callable[[str, str], str]

llm_client = LLMClient(api_key=cfg.GROQ_API_KEY)

# ------------------ Non-négociables -------------------
def check_hard_filters(listing: Listing, search: SearchRequest) -> Tuple[bool, List[str]]:
    """Vérifie les contraintes dures (non-négociables). Retourne (ok, raisons_échec)."""
    reasons = []

    def ne(val):  # helper: is not empty
        return val is not None and val != ""

    # if ne(search.brand) and (listing.brand or "").lower() != search.brand.lower():
    #     reasons.append("brand mismatch")

    # if ne(search.model) and (listing.model or "").lower() != search.model.lower():
    #     reasons.append("model mismatch")

    if ne(search.price_max_eur) and listing.price_eur and listing.price_eur > int(search.price_max_eur):
        reasons.append("too expensive")

    if ne(search.mileage_max_km) and listing.mileage_km and listing.mileage_km > int(search.mileage_max_km):
        reasons.append("too many km")

    if ne(search.year_min) and listing.year and listing.year < int(search.year_min):
        reasons.append("too old (year < min)")

    if ne(search.year_max) and listing.year and listing.year > int(search.year_max):
        reasons.append("too new (year > max)")
    
    # if ne(search.color_ext) and listing.color_ext and listing.color_ext != search.color_ext:
    #     reasons.append("mismatching paint")
    
    # if ne(search.color_int) and listing.color_int and listing.color_int != search.color_int:
    #     reasons.append("mismatching interior color")

    return (len(reasons) == 0), reasons

# ------------------- Prompting LLM --------------------
_LLM_SYSTEM = """Tu es un expert automobile. 
Tu dois évaluer la pertinence d'une annonce par rapport à une demande client.
Ne donne pas ton avis sur le prix ou le kilométrage, concentre-toi sur
la qualité de l'annonce et sa correspondance avec les attentes du client.
Parle en langue française, pas de vocabulaire technique, sois concis et clair."
Réponds exclusivement en français et en JSON valide, sans texte hors JSON.
Clés attendues: { "score": int 0-100, "trim_ok": bool, "explanation": str courte,
"extracted": str, de la forme : "options:..., defauts:..., points_forts:..." }.
"""

def _build_user_prompt(listing: Listing, search: SearchRequest) -> str:
    wanted = {
        "marque": search.brand,
        "modèle": search.model,
        "version/fintion et options/équipements obligatoires": search.must_have,
        "options/équipements appréciables": search.nice_to_have,
    }
    payload = {
        "préférences": wanted,
        "annonce": {
            "titre": listing.title,
            "marque": listing.brand, "modèle": listing.model, "version": listing.trims,
            "année": listing.year, "kilométrage": listing.mileage_km, "prix": listing.price_eur,
            "couleur extérieure": listing.color_ext, "couleur intérieure": listing.color_int,
            "lieu": listing.location,
            "description": listing.description,
        },
        "instructions": (
            "Étape préliminaire très importante : vérifie que TOUS les options/équipements présents dans le champ 'options/équipements obligatoires' "
            "sont bien présents dans les caractéristiques de l'annonce,"
            "MAIS ATTENTION : Il se peut que les options/équipements précisés dans le champ 'options/équipements obligatoires' ne soient pas explicitement indiqués tels quels dans les caractéristiques de l'annonce."
            "C'est donc à toi d'analyser et d'interpréter l'annonce pour vérifier la présence des options/équipements précisés dans le champ 'options/équipements obligatoires'."
            "Après analyse, s'il en manque un ou plusieurs, attribue immédiatement un score de 0 et arrête l'évaluation. "
            "\n\n"
            "Si les 'options/équipements obligatoires' sont respectés, poursuit sur ces 2 étapes :"
            "\n\n"
            "Étape 1 : Si le champ 'version/finition' n'est pas renseigné dans les préférences, attribue trim_ok = True et passe directement à l'étape 2."
            "\n Si le champ 'version/finition' est renseigné, tu dois interpréter"
            "si la 'version/finition' de la voiture de l'annonce respecte exactement la 'version/finition' souhaitée dans les préférences :"
            "\n- Si la 'version/finition' de l'annonce ne correspond pas à la 'version/finition' souhaitée, tu dois attribuer un score de 0 et arrêter l'évaluation."
            "\n- Si la 'version/finition' de l'annonce correspond à la 'version/finition' souhaitée, tu dois attribuer la valeur trim_ok = True et passer à l'étape 2."
            "\n\n"
            "Étape 2 : Analyse la qualité globale de l'annonce automobile "
            "et donne un score de 0 à 100 selon les critères suivants :"
            "\n- Cohérence des options, équipements et finitions avec les attentes de l'utilisateur."
            "Attention : les informations présentes dans le titre sont prioritaires par rapport à la description"
            "\n- Pertinence des éléments 'nice-to-have' retrouvés dans la description."
            "\n- Présence de points positifs qualitatifs (faible kilométrage, bon entretien, 1ère main, etc.)."
            "\n- Absence d'éléments rédhibitoires implicites (accident, tuning, état moyen, etc.)."
            "\n\n"
            "un score élevé (>85) ne doit être attribué que si l'annonce correspond "
            "quasiment parfaitement à la recherche et se démarque positivement par ses caractéristiques ou son état."
            "\n\n"
            "Ne pénalise pas les informations manquantes si les critères essentiels (non-négociables) "
            "sont déjà respectés. "
            "Ta réponse doit rester OBJECTIVE, CONCISE et en JSON strictement valide. "
            "En cas de doute, il vaut mieux attribuer un score plus élevé que de pénaliser à tort une annonce qui pourrait correspondre aux attentes de l'utilisateur. "
        )
    }
    return json.dumps(payload, ensure_ascii=False)

def run_llm_scoring(
    listing: Listing,
    search: SearchRequest,
    # llm: Optional[LLMClient | LLMCallable] = llm_client,
    llm = llm_client,
) -> Tuple[bool, int, str, str]:
    """
    Appelle un LLM (si fourni) pour obtenir un score de match.
    Retourne (trim_ok, score, extracted, explanation).
    """
    if llm is None:
        raise ValueError("An LLM client is required for scoring")
    
    system = _LLM_SYSTEM
    user = _build_user_prompt(listing, search)

    try:
        raw = llm.complete(system, user) if hasattr(llm, "complete") else llm(system, user)
        data = json.loads(_extract_json(raw))
        trim_ok = data.get("trim_ok", False)
        score = int(max(0, min(100, data.get("score", 0))))
        explanation = str(data.get("explanation") or "").strip()
        extracted = str(data.get("extracted") or "")
        return trim_ok is True or str(trim_ok).lower() == "true", score, extracted, explanation or "LLM provided no explanation"
    except Exception as e:
        logger.exception("LLM scoring failed for listing %s", listing.ad_id)
        raise RuntimeError(f"LLM scoring failed for listing {listing.ad_id}") from e

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)
def _extract_json(s: str) -> str:
    m = _JSON_BLOCK_RE.search(s)
    return m.group(0) if m else s  # tente brut

# --------------- Orchestrateur par annonce ------------
def evaluate_listing(
    listing: Listing,
    search: SearchRequest,
    llm: Optional[LLMClient | LLMCallable] = llm_client,
) -> MatchReport:
    """
    1) Vérifie les non-négociables
    2) Comapre et calcule un score 
    """
    ok, reasons = check_hard_filters(listing, search)
    if not ok:
        return MatchReport(
            ad_id=listing.ad_id,
            search_request_id=search.id,
            ad_title=listing.title,
            passed_hard_filters=False,
            trim_ok=False,
            hard_fail_reasons=", " .join(reasons), # liste des raisons en STRING (gérable en db SQL)
            score=0,
            explanation="Non-négociables non respectés",
            market_context=None,
            extracted="N/A - filtres non respectés",
        )

    trim_ok, llm_score, extracted, llm_expl = run_llm_scoring(listing, search, llm=llm)

    return MatchReport(
        ad_id=listing.ad_id,
        search_request_id=search.id,
        ad_title=listing.title,
        passed_hard_filters=True,
        trim_ok=trim_ok == "True" or trim_ok == "true" or trim_ok is True,   # normaliser str/bool
        hard_fail_reasons=None,
        score=llm_score,
        explanation=llm_expl,
        market_context=None,  # à enrichir plus tard avec des données de marché (prix moyen, etc)
        extracted=extracted
    )

# ------------------ Utilitaire d’intégration -----------
def should_notify(report: MatchReport, threshold: int) -> bool:
    """Décide si on notifie en se basant sur le score final."""
    return report.passed_hard_filters and report.final_score >= int(threshold)


