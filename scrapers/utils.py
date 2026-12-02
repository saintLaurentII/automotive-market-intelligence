import json
import random
import re
from typing import Any, Dict, List, Optional
import unicodedata
import httpx
import logging
import time
from datetime import datetime

from domain.models import Listing

logger = logging.getLogger("scrapers.utils")

def _exp_backoff(attempt: int, base: float = 0.3, cap: float = 3.0) -> float:
    """Calcule un délai d'attente exponentiel avec jitter pour la gestion des retries."""
    # exponentiel + petit jitter
    # return min(cap, base * (2 ** (attempt - 1))) + random.random() * min(0.1 * attempt, 0.5)
    return attempt

def _make_http_client(max_concurrency: int, connect: float, read: float, write: float) -> httpx.AsyncClient:
    """Crée un client HTTPX asynchrone avec des limites de connexion et des timeouts personnalisés."""
    limits = httpx.Limits(
        max_connections=max_concurrency,
        max_keepalive_connections=max_concurrency,
        keepalive_expiry=30.0,
    )

    # timeouts par phase: augmenter read pour pages rendues JS
    timeout = httpx.Timeout(connect=connect, read=read, write=write, pool=None)

    async def on_request(request: httpx.Request):
        # horodatage pour mesurer le TTLB
        request.extensions["t0"] = time.perf_counter()
        logger.debug(f"[HTTPX][REQ] {request.method} {request.url}")

    async def on_response(response: httpx.Response):
        t0 = response.request.extensions.get("t0")
        try:
            size = int(response.headers.get("content-length") or 0)
        except Exception:
            size = 0
            dt_ms = (time.perf_counter() - t0) * 1000 if t0 else -1
            logger.info(
                f"[HTTPX][RESP] {response.status_code} {response.request.url} "
                f"ttlb={dt_ms:.1f}ms size={size}B http={response.http_version}"
            )

    return httpx.AsyncClient(
        http2=False,  # HTTP/1.1 : évite les WriteError en cascade sur connexions HTTP/2 partagées
        timeout=timeout,
        limits=limits,
        event_hooks={"request": [on_request], "response": [on_response]},
    )

def _clean_name(s: Optional[str]) -> str:
    """ Nettoie une chaîne de caractères pour les noms de marques/modèles. """
    if not s:
        return ""
    s = str(s).strip()
    # enlever accents
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    # garder lettres, chiffres, espaces et tirets
    s = re.sub(r"[^A-Za-z0-9\s\-]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s.upper()

def _format_makes_models(brand: Optional[str], model: Optional[str]) -> Optional[str]:
    """ Formate les noms de marques et modèles en une chaîne unique. """
    b = _clean_name(brand)
    m = _clean_name(model)
    if not b and not m:
        return None
    if b and m:
        return f"{b}:{m}"
    return b or m

def _to_str(v: Any) -> str:
    """ Convertit une valeur en chaîne de caractères sûre."""
    if v is None:
        return ""
    if isinstance(v, (int, float, bool)):
        return str(v)
    return str(v).strip()

def _first(d: dict, *path, default: str = "") -> str:
    """Accès sûr dans un dict imbriqué + conversion en str."""
    cur: Any = d
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return _to_str(cur)

def _join(items, sep=" | "):
    """Joint une liste d'éléments en une chaîne, en filtrant les éléments vides."""
    return sep.join(_to_str(x) for x in items if _to_str(x))

def _safe_loads_json(txt: str) -> dict:
    """ Charge une chaîne JSON en dict, en corrigeant certains problèmes courants. """
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        fixed = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', "", txt)
        fixed = re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", fixed)
        return json.loads(fixed)

def _rng(vmin: int | None, vmax: int | None, margin: float = 0) -> str | None:
    """ Formate une plage de valeurs min-max en chaîne. """
    if vmin is None and vmax is None:
        return None
    lo = max(0, int(vmin)) if vmin is not None else None
    hi = int(vmax)+int(vmax)*margin if vmax is not None else None
    if lo is not None and hi is not None and lo > hi:
        lo, hi = hi, lo
    if lo is None: 
        return f"min-{hi}"
    if hi is None:
        return f"{lo}-max"
    return f"{lo}-{hi}"

def _fuel_code(fuel: str, VALID_FUELS: dict) -> int | None:
    """Fromate le code carburant à partir du texte."""
    if fuel is None:
        return None
    key = str(fuel).lower().replace("é", "e")  # “électrique” → “electrique”
    return VALID_FUELS.get(key)

def _gearbox_code(gearbox: str, VALID_GEARBOXES: dict) -> int | None:
    """Formate le code boîte de vitesses à partir du texte."""
    if gearbox is None:
        return None
    key = str(gearbox).lower()
    return VALID_GEARBOXES.get(key)

def _search_text(bits: List[str]) -> str | None:
    """Concatène une liste de chaînes en une seule chaîne de recherche."""
    txt = " ".join(b for b in bits if b).strip()
    return txt or None

def _parse_pub_date(s: Optional[str]) -> Optional[datetime]:
    """Parse une date de publication depuis une chaîne en divers formats."""
    if not s:
        return None                   # si la valeur est vide, on renvoie None
    s = s.strip()                     # on enlève les espaces
    
    # Liste des formats possibles, y compris ISO 8601 avec timezone
    formats = [
        "%Y-%m-%dT%H:%M:%S.%fZ",      # ISO 8601 avec millisecondes et Z (ex: 2025-10-19T17:48:11.000Z)
        "%Y-%m-%dT%H:%M:%SZ",         # ISO 8601 sans millisecondes et Z
        "%Y-%m-%dT%H:%M:%S.%f",       # ISO 8601 avec millisecondes sans Z
        "%Y-%m-%dT%H:%M:%S",          # ISO 8601 sans millisecondes
        "%d/%m/%Y %H:%M",             # Format français avec heure
        "%d/%m/%Y",                   # Format français date seule
        "%Y-%m-%d %H:%M",             # Format standard avec heure
        "%Y-%m-%d",                   # Format standard date seule
    ]
    
    for fmt in formats:
        try:
            # on essaie chaque format possible jusqu'à trouver le bon
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None                       # si aucun format ne marche, on renvoie None

def _str_none_to_none(v: Optional[str]) -> Optional[str]:
    """Convertit les chaînes implictes 'none', 'null' ou vides en None."""
    if isinstance(v, str) and v.strip().lower() in {"none", "null", ""}:
        return None
    return v.strip() if isinstance(v, str) else v

def _str_to_int_or_none(v) -> Optional[int]:
    """Convertit les chaînes 'None', 'null' ou vides en None. Sinon, tente de convertir en int."""
    if v is None:
        return None
    if isinstance(v, str):
        if v.strip().lower() in {"none", "null", ""}:
            return None
        try:
            return int(v.strip())
        except ValueError:
            return None
    if isinstance(v, int):
        return v
    return None

def _str_to_int_or_none_clean(v) -> Optional[int]:
    """Convertit les chaînes en int en nettoyant les symboles et espaces internes.
    Exemples: "€ 179 900" → 179900, "42 990 km" → 42990."""
    if v is None:
        return None
    if isinstance(v, str):
        if v.strip().lower() in {"none", "null", ""}:
            return None
        try:
            # Nettoie: enlève tout sauf les chiffres
            cleaned = re.sub(r'[^\d]', '', v.strip())
            if not cleaned:
                return None
            return int(cleaned)
        except ValueError:
            return None
    if isinstance(v, int):
        return v
    return None

def _dict_to_listing(d: Dict[str, Any]) -> Listing:
    """Convertit un dict brut en instance de Listing."""
    def _lower_safe(value):
        return value.lower() if isinstance(value, str) else value
    
    payload = {
        "ad_id": d.get("ad_id",""),
        "title": d.get("title",""),
        "source": d.get("source",""),
        "href": d.get("href",""),
        "image_url": d.get("image_url",""),
        "brand": d.get("brand",""),
        "model": d.get("model",""),
        "trims": d.get("trims",""),
        "price_eur": _str_to_int_or_none(d.get("price_eur")),
        "mileage_km": _str_to_int_or_none(d.get("mileage_km")),
        "year": _str_to_int_or_none(d.get("year")),
        "horse_power_ch": _str_to_int_or_none(d.get("horse_power_ch")),
        "gearbox": _lower_safe(d.get("gearbox")),
        "color_ext": _str_none_to_none(d.get("color_ext")),
        "color_int": _str_none_to_none(d.get("color_int")),
        "energy": _str_none_to_none(_lower_safe(d.get("energy"))),
        "location": _str_none_to_none(d.get("location")),
        "pub_date": _parse_pub_date(d.get("pub_date")),
        "description": _str_none_to_none(d.get("description")),
        # scraped_at via default_factory
    }
    return Listing(**payload)

def _should_exclude_listing(self, listing_title: str, exclude_keywords: Optional[List[str]] = None) -> bool:
    """
    Vérifie si un listing doit être exclu basé sur des mots-clés.
    Exemple: exclude_keywords=["rs", "turbo"] → exclut "Porsche 911 RS" et "Porsche 911 Turbo"
    """
    if not exclude_keywords:
        return False
    
    title_lower = listing_title.lower()
    for keyword in exclude_keywords:
        if keyword.lower() in title_lower:
            return True
    return False

