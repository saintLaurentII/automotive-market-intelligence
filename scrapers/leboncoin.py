import yaml

from storage.repo import ListingRepo, ScrapingJobRepo, SearchListingRepo
from .base import BaseScraper
import asyncio, logging
from zoneinfo import ZoneInfo
import os, json, re, random
from typing import Any, Dict, Optional, List, AsyncIterator, Union
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, urljoin
from bs4 import BeautifulSoup
from scrapingbee import ScrapingBeeClient
from core.settings import Settings
from domain.models import SearchRequest, Listing
from pathlib import Path
import httpx
import time
from datetime import datetime
from html import unescape
from groq import AsyncGroq
from .utils import _exp_backoff, _make_http_client, _rng, _fuel_code, _gearbox_code, _dict_to_listing, _safe_loads_json


logger = logging.getLogger("scrapers.leboncoin")
cfg = Settings()


BASE = "https://www.leboncoin.fr"
RETRYABLE = {408, 423, 429, 500, 502, 503, 504, 599}

FUEL_TO_LBC = {
    "essence": 1,
    "diesel": 2,
    "hev": 6,       
    "phev": 8,
    "electrique": 4,
}

GEARBOX_TO_LBC = {
    "manuelle": 1,
    "automatique": 2,
}

with open('storage/catalog.yaml', 'r', encoding='utf-8') as file:
    catalog = yaml.safe_load(file)

class LeboncoinScraper(BaseScraper):
    name = "leboncoin"
    supported_countries = ["FR"] 

    def __init__(
        self,
        api_key: Optional[str] = None,
        cache_dir: Optional[str] = None,
        size_of_batch: int = 10,
        max_concurrency: int = cfg.SCRAPINGBEE_MAX_CONCURRENCY,
        retries: int=5,
        # timeout: float=200.0
    ):
        self.api_key = api_key or cfg.SCRAPINGBEE_API_KEY
        if not self.api_key:
            raise RuntimeError("SCRAPINGBEE_API_KEY manquante (settings ou param).")

        # self.client = ScrapingBeeClient(api_key=self.api_key)
        self.cache_dir = cache_dir
        self.size_of_batch = size_of_batch
        self.max_concurrency = max_concurrency
        self.retries = retries
        # self.timeout = httpx.Timeout(
        #     connect=15.0,
        #     read=60.0,
        #     write=30.0,
        #     pool=None
        # )
        # limits = httpx.Limits(
        #     max_connections=self.max_concurrency * 2,
        #     max_keepalive_connections=self.max_concurrency,
        #     keepalive_expiry=30.0,
        # )
        self._bee_sem = asyncio.BoundedSemaphore(max_concurrency)
        self._llm_sem = asyncio.BoundedSemaphore(max_concurrency)
        # client httpx async réutilisable
        self.http = _make_http_client(max_concurrency, connect=30.0, read=60.0, write=30.0)
        self.abandoned_count = 0  # compteur d'annonces abandonnées
        self.total_listings_yielded = 0  # compteur d'annonces enrichies/yielded
        self.max_listings_limit = cfg.MAX_LISTINGS_LIMIT # limite dynamique
        self.current_run_ids: set = set()  # tous les IDs vus sur les pages (pour mark_stale)
        self.enriched_ids: set = set()    # IDs effectivement enrichis (pour save_seen_ids / known_ids)

        if self.cache_dir:
            os.makedirs(self.cache_dir, exist_ok=True)
        self.groqClient = AsyncGroq(api_key=cfg.GROQ_API_KEY)
        self.system_prompt = """Tu es un assistant qui transforme un texte issu d'une page HTML Leboncoin d'annonce d’un véhicule, 
EN JSON STRICT, conforme au format de sortie.

Règles:
- Ne JAMAIS inventer. SI ET SEULEMENT SI une information manque, écrire 'None' sur le champ en question.
- Normaliser unités (prix en EUR, kilométrage en km).
- Ne sortir QUE du JSON (pas de prose).

Format de sortie :

{
  "brand": marque de la voiture
  "model" : modèle de la voiture
  "trims" : extraire 'Version Constructeur' si dispo, sinon 'Finition Constructeur' (si inconnu, mettre "None")
  "price_eur" : prix de l'annonce
  "mileage_km" : kilométrage de la voiture
  "year" : année de la voiture
  "horse_power_ch" : puissance de la voiture en Ch 
  "gearbox": boîte de vitesse (manuelle ou automatique)
  "color_ext": couleur extérieur de la voiture (si inconnu, mettre "None")
  "color_int": couleur interieur de la voiture (si inconnu, mettre "None")
  "energy": carburant de la voiture 
  "location": lieu renseigné de l'annonce + zip code si dispo
  "pub_date": date de publication de l'annonce (format DD/MM/YYYY HH:MM)
}

"""

    # ---------- helpers ----------

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.http.aclose()

    async def _bee_get(self, target_url: str, extra_params: Dict[str, Any]) -> httpx.Response:
        """
        Appel asynchrone à ScrapingBee (sans SDK), avec retries et backoff.
        """
        assert self.api_key, "SCRAPINGBEE_API_KEY manquant."
        params = {
            "api_key": self.api_key,
            "url": target_url,
            "forward_headers": "True",
            }
        params.update(extra_params or {})
        headers = {
            "Spb-Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
            "Spb-Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
            "Spb-User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36",
            "Spb-Upgrade-Insecure-Requests": "1",
        }
        for attempt in range(1, self.retries + 1):
            t0 = time.perf_counter()
            try:
                logger.debug(f"[REQ] GET {target_url} attempt={attempt}/{self.retries} params={ {k:v for k,v in params.items() if k!='api_key'} }")
                async with self._bee_sem:
                    logger.debug("[HTTP SEM] acquired")
                    resp = await self.http.get(cfg.SCRAPINGBEE_ENDPOINT, params=params, headers=headers)
                # Lire le body une seule fois ici pour que le contenu soit disponible ultérieurement
                try:
                    await resp.aread()
                except Exception:
                    pass                
                dt = (time.perf_counter() - t0) * 1000
                logger.info(f"[RESP] {resp.status_code} {target_url} in {dt:.1f}ms (attempt {attempt}/{self.retries})")

                if resp.status_code == 200:
                    return resp
                elif resp.status_code == 429:
                    # Rate limiting : délai plus long pour respecter quotas API
                    delay = _exp_backoff(attempt, base=2.0, cap=20.0)
                    logger.warning(f"[BACKOFF][429] delay={delay:.2f}s premium={params.get('premium_proxy')} stealth={params.get('stealth_proxy')}")
                    await asyncio.sleep(delay)
                    continue
                else:
                    delay = _exp_backoff(attempt, base=1.0, cap=8.0)
                    logger.warning(f"[BACKOFF] {resp.status_code} delay={delay:.2f}s premium={params.get('premium_proxy')} stealth={params.get('stealth_proxy')}")
                    if attempt == self.retries - 1:
                        params["premium_proxy"] = "True"
                        await asyncio.sleep(delay)
                    elif attempt == self.retries:
                        params.pop("premium_proxy", None)
                        params["forward_headers"] = "False"
                        params["render_js"] = "True"
                        params["stealth_proxy"] = "True"
                        await asyncio.sleep(delay)
                    continue

                # if 500 <= resp.status_code < 600 or resp.status_code in (408,):
                #     delay = _exp_backoff(attempt, base=0.9, cap=20.0)
                #     logger.warning(f"[RETRY] {resp.status_code} delay={delay:.2f}s")
                #     await asyncio.sleep(delay)
                #     continue

                # logger.error(f"[ABORT] HTTP {resp.status_code} {target_url} body[:200]={resp.text[:200]!r}")
                # return resp

            except httpx.ConnectTimeout:
                logger.warning(f"[NET][ConnectTimeout] {target_url}")
                await asyncio.sleep(_exp_backoff(attempt, base=0.5, cap=5.0))
            except httpx.ReadTimeout:
                logger.warning(f"[NET][ReadTimeout] {target_url}")
                await asyncio.sleep(_exp_backoff(attempt, base=0.5, cap=5.0))
            except httpx.ConnectError as e:
                logger.warning(f"[NET][ConnectError] {target_url}: {e!r}")
                await asyncio.sleep(_exp_backoff(attempt, base=0.5, cap=5.0))
            except httpx.RemoteProtocolError as e:
                logger.warning(f"[NET][RemoteProtocolError] {target_url}: {e!r}")
                await asyncio.sleep(_exp_backoff(attempt, base=0.5, cap=5.0))
            except Exception as e:
                dt = (time.perf_counter() - t0) * 1000
                delay = _exp_backoff(attempt, base=0.5, cap=5.0)
                logger.exception(f"[EXC] {target_url} after {dt:.1f}ms → sleep {delay:.2f}s")
                await asyncio.sleep(delay)

        logger.error(f"[FAIL] Exhausted retries for {target_url}")
        return httpx.Response(status_code=599, request=httpx.Request("GET", cfg.SCRAPINGBEE_ENDPOINT))
    
    def _norm_brand_model(self, brand: str, model: str) -> tuple[str, str]:
        """
        u_car_brand=RENAULT
        u_car_model=RENAULT_Megane
        """
        b = (brand or "").strip()
        m = (model or "").strip()
        if not b or not m:
            return "", ""
        return b.upper(), f"{b.upper()}_{m}"

    def _build_lbc_url_from_filters(self, q: Union[Dict[str, Any], SearchRequest]) -> str:
        if isinstance(q, SearchRequest):
            q = q.model_dump()

        base = ("https", "www.leboncoin.fr", "/recherche", "", "")
        params: Dict[str, str] = {"category": "2"}  # voitures

        brand = q.get("brand")
        model_slug = None
        if brand and q.get("model"):
            brand_data = catalog.get(brand, {})
            for m in brand_data.get('models', []):
                if m.get('name') == q.get("model"):
                    model_slug = m.get('sources', {}).get('leboncoin', {}).get('slug')
                    break
        if brand and model_slug:
            params["u_car_brand"] = brand.upper()
            params["u_car_model"] = model_slug

        # brand/model (facettes)
        # b, m = self._norm_brand_model(q.get("brand", ""), q.get("model", ""))
        # if b and m:
        #     params["u_car_brand"] = b
        #     params["u_car_model"] = m

        # text fallback (marque, modèle, trim, mots-clés)
        # text = self._search_text([
        #     q.get("brand", ""),
        #     q.get("model", ""),
        #     q.get("trims") or "",
        #     *q.get("must_have_keywords", ""),
        # ])
        # if text:
        #     params["text"] = text

        # prix
        pr = _rng(None, q.get("price_max_eur"), margin=0.20)  # ajouter 20% de marge pour widden pour récolte comps
        if pr:
            params["price"] = pr

        # kilométrage
        km = _rng(None, q.get("mileage_max_km"), margin=0.30) # ajouter 30% de marge pour widden pour récolte comps
        if km:
            params["mileage"] = km

        # année (regdate)
        reg = _rng(q.get("year_min"), q.get("year_max"))
        if reg:
            params["regdate"] = reg

        # puissance DIN
        hp = _rng(q.get("horsepower_min"), q.get("horsepower_max"))
        if hp:
            params["horse_power_din"] = hp

        # carburant / boîte (facettes codées)
        fcode = _fuel_code(q.get("fuel"), FUEL_TO_LBC)
        if fcode is not None:
            params["fuel"] = str(fcode)

        gcode = _gearbox_code(q.get("gearbox"), GEARBOX_TO_LBC)
        if gcode is not None:
            params["gearbox"] = str(gcode)

        params["sort"] = "time"
        params["order"] = "desc"

        query = urlencode(params, doseq=True)
        return urlunsplit((base[0], base[1], base[2], query, base[4]))
    
    def _build_url_page(self, base_url: str, page_num: int) -> str:
        parts = urlsplit(base_url)
        params = dict(parse_qsl(parts.query))
        if page_num > 1:
            params["page"] = str(page_num)
        else:
            params.pop("page", None)
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), parts.fragment))

    async def _fetch_page(self, url: str) -> str:
        bee_params = {
            "render_js": "True", # usefull pour les pages
            "block_ads": "True",
            "block_resources": "True",
            "country_code": "fr",
            "wait_browser": "load",
            # "wait_for": "article[data-test-id='ad'], p[data-test-id='noErrorMainMessage']",
        }

        logger.debug(f"[PAGE] _fetch_page({url})")
        resp = await self._bee_get(url, extra_params=bee_params)
        if resp.status_code == 200 and resp.text:
            ok = 'href="/ad/voitures/' in resp.text
            logger.debug(f"[PAGE] 200 ok_selector={ok} len={len(resp.text)}")
            return resp.text if ok else ""
        logger.warning(f"[PAGE] non-200: {resp.status_code}")
        return ""
    
    def _is_last_page(self, html: str) -> bool:
        # message standard quand on dépasse la dernière page
        return "Désolés, nous n’avons pas ça sous la main !" in html
    
    def _is_featured_listing(self, card) -> bool:
        tags = card.find_all("div", {"data-spark-component": "tag"})
        return any("À la une" in t.get_text() for t in tags)

    def _parse_listings(self, html: str) -> List[Dict[str, str]]:
        t0 = time.perf_counter()
        soup = BeautifulSoup(html, "html.parser")
        results: List[Dict[str, str]] = []
        seen = set()
        # Sélectionne tous les aditem_container (div ou article) hors sections boutique
        cards = [c for c in soup.find_all(attrs={"data-qa-id": "aditem_container"})
                 if not c.find_parent("li", id="generic-component")]
        if not cards:
            cards = [a.find_parent(attrs={"data-qa-id": "aditem_container"}) for a in soup.find_all("a", href=re.compile(r'^/ad/voitures/'))]
            cards = [c for c in cards if c and not c.find_parent("li", id="generic-component")]

        cards = [c for c in cards if not self._is_featured_listing(c)] # filtrer les annonces "À la une"

        for card in cards:
            a = card.find("a", href=re.compile(r'^/ad/voitures/'))
            if not a:
                continue

            href = urljoin(BASE, a.get("href", "").strip())
            if not href or href in seen:
                continue
            seen.add(href)

            span_title = a.select_one("span[title]")
            if span_title:
                raw = span_title.get("title", "")
                title = raw.replace("Voir l'annonce: ", "", 1).strip()
            else:
                # fallback ancien HTML
                title_tag = card.select_one("p[data-test-id='adcard-title']") or card.find("h3")
                title = title_tag.get_text(strip=True) if title_tag else ""

            img = (
                card.select_one("picture img[src]")
                or card.select_one("img[src]")
            )
            image_url = img["src"].strip() if img else ""

            match = re.search(r"/(\d+)$", href)
            ad_id = match.group(1) if match else None
            
            source = self.name
            results.append({"ad_id": ad_id, "source": source, "title": title, "href": href, "image_url": image_url})
        
        dt = (time.perf_counter() - t0) * 1000
        logger.info(f"[PARSE] cards={len(cards)} results={len(results)} in {dt:.1f}ms")
        return results

    def _extract_vehicle_description(self, html: str) -> Optional[str]:
        """
        Extrait uniquement le contenu de la clé "description" du JSON-LD (@type: "Vehicle")
        depuis le HTML source. Retourne le texte brut de la description, ou None si introuvable.
        """
        if not html:
            return None

        # 1) Cherche le script JSON-LD contenant le bloc Vehicle
        script_match = re.search(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(?P<json>.*?"@type"\s*:\s*"(?:Vehicle|vehicle)".*?)</script>',
            html,
            flags=re.IGNORECASE | re.DOTALL
        )
        if not script_match:
            return None

        block = unescape(script_match.group("json"))

        # 2) Extrait le contenu de la clé "description"
        m = re.search(
            r'"description"\s*:\s*"([\s\S]*?)"',
            block,
            flags=re.IGNORECASE
        )
        if not m:
            return None

        desc = m.group(1)

        # 3) Nettoyage : supprimer échappements, retours à la ligne, espaces multiples
        desc = desc.replace('\\"', '"').replace("\\n", " ").replace("\\r", " ")
        desc = " ".join(desc.split())

        return desc or None

    async def _get_cached_or_scrape_page(self, filter_url, page_num: int) -> str:
        """
        Sysème de cache pour TEST hors-ligne: enlever les commentaires pour activer.
        """
        if self.cache_dir and cfg.TEST_MODE:
            cache_file = os.path.join(self.cache_dir, f"page_{page_num}.html")
            if os.path.exists(cache_file):
                logger.info(f"[CACHE HIT] {cache_file}")
                with open(cache_file, "r", encoding="utf-8") as f:
                    return f.read()

        url = self._build_url_page(filter_url, page_num)
        raw_html = await self._fetch_page(url)
        listings = self._parse_listings(raw_html)
        if not listings:
            return raw_html

        soup = BeautifulSoup(raw_html, "html.parser")
        for svg in soup.find_all("svg"):
            svg.decompose()
        return str(soup)


    # -------- détail (extraction AI) ----------
    async def _parse_LLM(self, fetch_response: str) -> str:
        async with self._llm_sem:
            logger.debug("[LLM] semaphore acquired for LLM call")
            try:
                completion = await self.groqClient.chat.completions.create(
                    model=cfg.GROQ_MODEL,
                    messages=[
                    {
                        "role": "system",
                        "content": self.system_prompt
                    },
                    {
                        "role": "user",
                        "content": fetch_response
                    }
                    ],
                    temperature=1,
                    max_completion_tokens=8192,
                    top_p=1,
                    reasoning_effort="medium",
                    stream=False,
                    response_format={"type": "json_object"},
                    stop=None
                )
            except Exception:
                logger.exception("[LLM] API call failed")
                return None
            
            final_result = completion.choices[0].message.content
            return final_result

    async def _fetch_listing_desc(self, url: str) -> Optional[str]:
        params = {
            "render_js": "False",
            "block_ads": "True",
            "block_resources": "True",
            "country_code": "fr",
            "wait_browser": "load",
        }

        resp = await self._bee_get(url, extra_params=params)
        if resp.status_code != 200 or not resp.text:
            return None
        try:
            ad_desc = self._extract_vehicle_description(resp.text)
            logger.debug(
                f"type(ad_desc): {type(ad_desc).__name__ if ad_desc is not None else None}, "
                f"len(ad_desc): {len(ad_desc) if ad_desc is not None else None}"
            )
            # if ad_desc:
            #     try:
            #         with open(f"out/raw_desc_{url[-6:]}.txt", "a", encoding="utf-8") as f:
            #             f.write(ad_desc if ad_desc is not None else "None")
            #     except Exception as e:
            #         pass
            return ad_desc  # peut être None si absent
        except Exception as e:
            logger.exception(f"ERROR fetch desc: {e} / ad_desc: {ad_desc}")
            return "error in desc. extraction"


    async def _fetch_listing_text(self, url: str):
        params = {
            "render_js": "False",
            "block_ads": "True",
            "block_resources": "True",
            "country_code": "fr",
            "wait_browser": "load",
            "return_page_markdown": "True",
        }

        # Lancer les deux appels ScrapingBee en parallèle pour gagner du temps (description + page markdown)
        results = await asyncio.gather(
            self._bee_get(url, extra_params=params),
            self._fetch_listing_desc(url),
            return_exceptions=True,
        )
        resp = results[0]
        description = results[1] if not isinstance(results[1], Exception) else None
        if isinstance(results[1], Exception):
            logger.exception(f"[ERROR] Description fetching fail (parallel): {results[1]}")

        if isinstance(resp, Exception) or resp.status_code != 200 or not resp.text:
            status = resp.status_code if not isinstance(resp, Exception) else "exc"
            return {"_error": f"http_{status}", "_url": url}

        try:
            resp_llm = await self._parse_LLM(resp.text.strip())
            details = _safe_loads_json(resp_llm.strip())
            logger.debug(f"details: {details.keys()}")
        except Exception:
            logger.exception("[ERROR] LLM parsing fail")
            return {"_error": "json_parse_failed", "_url": url}

        details["description"] = description

        # logging facultatif
        # try:
        #     with open(f"out/raw_markdown_{url[-6:]}.txt", "a", encoding="utf-8") as f:
        #         f.write(resp.text + "\n\n\n")
        # except Exception:
        #     pass

        return details

    async def _fetch_listing_ai(self, url: str) -> Dict[str, Any] | str:
        ai_rules = {
            "price": (
                "Prix du véhicule en euros, renvoyer un entier (ex: 58990). "
                "Retirer séparateurs (espaces, points) et le symbole €. "
                "Si inconnu, renvoyer null."
            ),
            "mileage": (
                "Kilométrage en kilomètres, renvoyer un entier (ex: 13450). "
                "Retirer espaces/points et l'unité 'km'. "
                "Si inconnu, renvoyer null."
            ),
            "year": (
                "Année de mise en circulation sur 4 chiffres (ex: 2021). "
                "Si plusieurs dates, choisir l'année de mise en circulation. "
                "Si inconnu, renvoyer null."
            ),
            "horse_power_ch": (
                "Puissance DIN en chevaux (ch). Renvoyer un entier (ex: 300). "
                "Si inconnu, renvoyer null."
            ),
            "gearbox": (
                "Type de boîte de vitesse (Automatique, Manuelle). "
                "Renvoyer une chaîne vide si non précisé."
            ),
            "energy": "Carburant (ex : essence). Si inconnu, renvoyer null.",
            "location": (
                "Ville et code postal au format 'Ville 75001'. "
                "Si le code postal n'est pas visible, renvoyer uniquement la ville."
            ),
            "color_ext": (
                "Couleur exacte du véhicule si précisée (ex: Noir, Blanc nacré, Orange Tonic). "
                "Renvoyer une chaîne vide si non précisé."
            ),
            "pub_date": (
                "Date de publication de l'annonce au format JJ/MM/AAAA (ex: 07/06/2024). "
                "Si la date est relative (ex: 'il y a 2 jours'), convertir en date absolue. "
                "Si la date exacte est indisponible, renvoyer une chaîne vide."
            ),
            "description": (
                "Texte complet de la description, sans emojis. Conserver les retours de ligne pertinents. "
                "Chaîne vide si absente."
            ),
        }

        params = {
            "render_js": "True",
            "block_ads": "True",
            "block_resources": "True",
            "country_code": "fr",
            "stealth_proxy": "True",
            "ai_extract_rules": json.dumps(ai_rules, ensure_ascii=False),
            # Exemple d'automatisation si besoin :
            # "js_scenario": json.dumps({
            #     "strict": False,
            #     "instructions": [
            #         {"wait_for_and_click": "//button[normalize-space(text())='Voir plus']"}
            #     ],
            # }),
        }

        # on réutilise _bee_get (async + retries + proxy hardening)
        resp = await self._bee_get(url, params, headers=None)
        if resp.status_code == 200:
            # l’API renvoie du JSON (AI Extract). On parse proprement :
            try:
                return _safe_loads_json(resp.text.strip())
            except Exception:
                return {"_error": "json_parse_failed", "_raw": (resp.text or "")[:500], "_url": url}
        return {"_error": f"http_{resp.status_code}", "_url": url}

    # async def _enrich_batch_async(self, items: List[dict]) -> List[dict]:
    #     """
    #     Concurrence contrôlée via Semaphore pour limiter la pression (max_concurrency) sur l'API.
    #     """
    #     logger.info(f"[ENRICH] batch_size={len(items)}")
    #     sem = asyncio.Semaphore(self.max_concurrency)

    #     async def one(it: Dict[str, Any]) -> Dict[str, Any]:
    #         async with sem:
    #             details = await self._fetch_listing_text(it["href"])
    #             return {**it, **details} if isinstance(details, dict) else {**it, "error": str(details)}

    #     logger.info(f"[ENRICH] done batch")
    #     return await asyncio.gather(*(one(it) for it in items))

    async def _enrich_and_stream(
        self,
        search_request_id: str,
        items: List[Dict[str, Any]],
    ) -> AsyncIterator["Listing"]:
        """Enrichit en parallèle et yield les Listing valides."""
        logger.debug(f"[ENRICH] batch_size={len(items)}")

        count_ok = 0
        count_err = 0

        async def one(it: Dict[str, Any]) -> "Listing|None":
            nonlocal count_err
            try:
                # Vérifier si l'annonce est déjà liée à cette SearchRequest
                # if await SearchListingRepo.check_already_linked(search_request_id, it["ad_id"]):
                #     logger.info(f"[ENRICH][SKIP] Déjà lié à cette search: {it['ad_id']}")
                #     return None
                details = await self._fetch_listing_text(it["href"])
                
                # Vérifier si l'annonce a été abandonnée après épuisement des retries
                if isinstance(details, dict) and "_error" in details:
                    count_err += 1
                    self.abandoned_count += 1
                    logger.warning(f"[ENRICH][ABANDONED] {details['_error']} href={it.get('href')}")
                    return None
                
                merged = {**it, **details} if isinstance(details, dict) else dict(it)
                listing = _dict_to_listing(merged)
                return listing

            except asyncio.TimeoutError:
                count_err += 1
                self.abandoned_count += 1
                logger.warning(f"[ENRICH][TIMEOUT] href={it.get('href')} after 90s")
                return None
            except asyncio.CancelledError:
                # respect cancellation propagation
                raise
            except Exception:
                count_err += 1
                self.abandoned_count += 1
                # logger.exception ajoute la stacktrace au log
                logger.exception(f"[ENRICH][ERR] href={it.get('href')}")
                return None

        # Lance les tâches puis yield au fil de l’eau
        tasks = [asyncio.create_task(one(it)) for it in items]

        try:
            for fut in asyncio.as_completed(tasks):
                listing = await fut
                if listing is not None:
                    count_ok += 1
                    yield listing
        finally:
            # annule proprement si une erreur extérieure stoppe la boucle appelante
            for t in tasks:
                if not t.done():
                    t.cancel()
            logger.info(f"[ENRICH] ✓ ok={count_ok}, err={count_err}, total={len(items)}")


    # ---------- API standard du scraper ----------
    async def search(self, query: "SearchRequest", known_ids: Optional[set] = None, job_id: Optional[str] = None) -> AsyncIterator["Listing"]:
        """
        Async generator avec prefetching :
        - Pagine sur la liste (Mode eco en DEV jusqu'à 4 pages max)
        - Lance le fetch de page N+1 pendant l'enrichissement de page N (préchargement)
        - Deux modes de production :
            1. light=False, known_ids=None     → FULL (Run 1) : enrichissement complet de toutes les annonces
            2. light=False, known_ids=set(...) → FOLLOWUP (Run 2+) : accumule tous les IDs vus dans
            self.current_run_ids, enrichit seulement les non présents dans known_ids
        [light=True : yield brut sans enrichissement — prototypes/tests uniquement]
        - Stream chaque annonce enrichie (Listing valide)
        """
        self.current_run_ids = set()  # réinitialiser à chaque appel search()
        self.enriched_ids = set()         # réinitialiser à chaque appel search()
        self.total_listings_yielded = 0  # reset à chaque search()
        base_url = self._build_lbc_url_from_filters(query)
        logger.info(f"[LBC] URL recherche: {base_url}")

        page = 1
        passive_scan = False  # True après avoir trouvé la première annonce connue
        found_known: set = set()           # IDs connus confirmés pendant le scan passif
        consecutive_no_new_known = 0       # pages consécutives sans NOUVEAU connu
        MAX_PASSIVE_EMPTY = 3              # seuil d'arrêt anticipé du scan passif
        next_task = asyncio.create_task(self._get_cached_or_scrape_page(base_url, page))
        try:
            while True:
                # Vérifier si le job a été annulé
                if job_id:
                    job = await ScrapingJobRepo.read(job_id)
                    if job and job.status == "cancelled":
                        logger.info(f"[LBC] Job annulé: {job_id}. Arrêt du scraping.")
                        break

                logger.info(f"[PAGE] Fetch page {page}.")
                html = await next_task  # page N
                
                listings: List[Dict[str, Any]] = self._parse_listings(html)
                if not listings:
                    logger.info(f"[PAGE] Page {page} vide. Fin de pagination" )
                    break

                logger.info(f"[PAGE] Page {page} trouvée {len(listings)} listings")

                if known_ids is not None:
                    # Accumuler TOUS les IDs vus (phase active ET passive → mark_stale complet)
                    for it in listings:
                        if ad_id := it.get("ad_id"):
                            self.current_run_ids.add(ad_id)

                    if passive_scan:
                        # Phase passive : pas d'enrichissement, juste accumulation des IDs
                        known_on_page = {it.get("ad_id") for it in listings if it.get("ad_id") in known_ids}
                        new_known = known_on_page - found_known
                        found_known.update(known_on_page)
                        logger.info(
                            f"[FOLLOWUP][PASSIVE] Page {page} : {len(known_on_page)} connues "
                            f"({len(new_known)} nouvelles, {len(found_known)} confirmées au total)"
                        )
                        if new_known:
                            consecutive_no_new_known = 0
                        else:
                            consecutive_no_new_known += 1
                        if consecutive_no_new_known >= MAX_PASSIVE_EMPTY:
                            logger.info(
                                f"[FOLLOWUP][PASSIVE] {MAX_PASSIVE_EMPTY} pages consécutives "
                                f"sans nouveau connu → fin du scan passif ({len(found_known)} confirmées)"
                            )
                            break
                        page += 1
                        next_task = asyncio.create_task(self._get_cached_or_scrape_page(base_url, page))
                        continue

                    # ✅ Phase active : trouver l'INDEX de la première annonce CONNUE
                    first_known_index = next(
                        (idx for idx, it in enumerate(listings) if it.get("ad_id") in known_ids),
                        None
                    )

                    if first_known_index is not None:
                        # Nouvelles annonces = tout ce qui précède la première connue
                        new_listings = listings[:first_known_index]
                        logger.info(
                            f"[FOLLOWUP] {len(listings)} vues, première connue à index {first_known_index} "
                            f"→ {len(new_listings)} nouvelles → passage en passive scan"
                        )
                        if new_listings:
                            for i in range(0, len(new_listings), self.size_of_batch):
                                logger.debug(f"[ENRICH] Traitement du batch {i} (size:{self.size_of_batch})")
                                batch = new_listings[i : i + self.size_of_batch]
                                async for enriched in self._enrich_and_stream(query.id, batch):
                                    self.enriched_ids.add(enriched.ad_id)
                                    yield enriched
                        # Bascule en passive scan pour couvrir les pages restantes
                        passive_scan = True
                        page += 1
                        next_task = asyncio.create_task(self._get_cached_or_scrape_page(base_url, page))
                    else:
                        # Aucune connue sur cette page → toutes nouvelles, continuer en phase active
                        new_listings = listings
                        logger.info(
                            f"[FOLLOWUP] {len(listings)} vues, AUCUNE connue → toutes nouvelles"
                        )
                        if not new_listings:
                            continue
                        for i in range(0, len(new_listings), self.size_of_batch):
                            logger.debug(f"[ENRICH] Traitement du batch {i} (size:{self.size_of_batch})")
                            batch = new_listings[i : i + self.size_of_batch]
                            async for enriched in self._enrich_and_stream(query.id, batch):
                                self.enriched_ids.add(enriched.ad_id)
                                yield enriched
                        page += 1
                        next_task = asyncio.create_task(self._get_cached_or_scrape_page(base_url, page))

                else: # FULL : enrichissement complet de toutes les annonces
                    for it in listings:
                        ad_id = it.get("ad_id")
                        if ad_id:
                            self.current_run_ids.add(ad_id)
                    # ✅ Tronquer au nombre restant pour respecter la limite
                    if self.max_listings_limit is not None:
                        remaining = self.max_listings_limit - self.total_listings_yielded
                        listings_to_enrich = listings[:remaining]
                        # ✅ Prefetch seulement si on ne truncate pas (pas la dernière page utile)
                        will_continue = remaining >= len(listings)
                    else:
                        listings_to_enrich = listings
                        will_continue = True
                    if will_continue:
                        page += 1
                        next_task = asyncio.create_task(self._get_cached_or_scrape_page(base_url, page))
                    for i in range(0, len(listings_to_enrich), self.size_of_batch):
                        logger.debug(f"[ENRICH] Traitement du batch {i} (size:{self.size_of_batch})")
                        batch = listings_to_enrich[i : i + self.size_of_batch]
                        async for enriched in self._enrich_and_stream(query.id, batch):
                            self.enriched_ids.add(enriched.ad_id)
                            yield enriched
                    # ✅ Compter par soumis (pas par succès) → prévisible même avec erreurs
                    self.total_listings_yielded += len(listings_to_enrich)
                    if self.max_listings_limit is not None and self.total_listings_yielded >= self.max_listings_limit:
                        logger.warning(f"[FULL] Limite atteinte ({self.total_listings_yielded}/{self.max_listings_limit}). Arrêt pagination.")
                        break
    
        finally:
            # Nettoyer la tâche de prefetch si elle n'est pas terminée
            if next_task and not next_task.done():
                next_task.cancel()
                logger.debug("[CLEANUP] Tâche de prefetch annulée")

