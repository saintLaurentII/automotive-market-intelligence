from concurrent.futures import ThreadPoolExecutor
import unicodedata

from storage.repo import ListingRepo, ScrapingJobRepo, SearchListingRepo
from .base import BaseScraper
from .utils import _exp_backoff, _make_http_client, _format_makes_models, _first, _join, _dict_to_listing
import asyncio, logging
from zoneinfo import ZoneInfo
import os, json, re, random
from typing import Any, Dict, Optional, List, AsyncIterator
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, urljoin
from bs4 import BeautifulSoup
from scrapingbee import ScrapingBeeClient
from core.settings import Settings
from domain.models import SearchRequest, Listing
from typing import Union
from pathlib import Path
import httpx
import time
from datetime import datetime, timedelta
from html import unescape
from groq import Groq
import yaml
import random


logger = logging.getLogger("scrapers.lacentrale")
cfg = Settings()


FUEL_TO_CENT = {
    "essence": "ess",
    "diesel": "dies",
    "electrique": "elec",
    "hybride": "hyb",
    "hybride rechargeable":"plug_hyb",
    "hybride non rechargeable":"not_plug_hyb",
    "autre":"alt",
}
GEARBOX_TO_CENT = {
    "manuelle": "MANUAL",
    "automatique": "AUTO",
}

with open('storage/catalog.yaml', 'r', encoding='utf-8') as file:
    catalog = yaml.safe_load(file)

class LacentraleScraper(BaseScraper):
    name = "lacentrale"
    supported_countries = ["FR"] 

    def __init__(
        self,
        api_key: Optional[str] = None,
        cache_dir: Optional[str] = None, # pour activer le cache: paramétrer lors de l'appel
        size_of_batch: int = 10,
        max_concurrency: int = cfg.SCRAPINGBEE_MAX_CONCURRENCY,
        retries: int=8,
        session_id: int = random.randint(0, 10000000)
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
        self.session_id = session_id
        self._bee_sem = asyncio.BoundedSemaphore(max_concurrency)
        self.http = _make_http_client(max_concurrency, connect=60.0, read=180.0, write=30.0)
        self.abandoned_count = 0  # compteur d'annonces abandonnées
        self.total_listings_yielded = 0  # compteur d'annonces enrichies/yielded
        self.max_listings_limit = cfg.MAX_LISTINGS_LIMIT  # limite dynamique
        self.current_run_ids: set = set()  # tous les IDs vus sur les pages (pour mark_stale)
        self.enriched_ids: set = set()    # IDs effectivement enrichis (pour save_seen_ids / known_ids)
        
        if self.cache_dir:
            os.makedirs(self.cache_dir, exist_ok=True)

        
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.http.aclose()

    async def _bee_get(self, target_url: str, extra_params: Optional[Dict[str, Any]] = None, extra_headers: Optional[Dict[str, str]] = None) -> httpx.Response:
        """
        Appel asynchrone à ScrapingBee (sans SDK), avec retries et backoff.
        """
        assert self.api_key, "SCRAPINGBEE_API_KEY manquant."
        headers = {   #NOT SUPPORTED WITH STEALTH_PROXY
            'accept-language': 'fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7',
            'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
            'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36 OPR/122.0.0.0',
            'upgrade-insecure-requests': '1',
            }
        params = {
            "render_js": "True", #forced with stealth_proxy
            "block_ads": "True",
            "block_resources": "True",
            "country_code": "fr",
            "stealth_proxy": "True",
            # "premium_proxy": "True",
            "api_key": self.api_key,
            "url": target_url,
            "session_id": self.session_id,
            }
        params.update(extra_params or {})
        if extra_headers:
            headers = extra_headers
        for attempt in range(1, self.retries + 1):
            t0 = time.perf_counter()
            try:
                logger.debug(f"[REQ] GET {target_url} attempt={attempt}/{self.retries} params={ {k:v for k,v in params.items() if k!='api_key'} }")
                async with self._bee_sem:
                    # logger.debug("[HTTP SEM] acquired")
                    if params.get("stealth_proxy") == "True":
                        resp = await self.http.get(cfg.SCRAPINGBEE_ENDPOINT, params=params)
                    else:
                        resp = await self.http.get(cfg.SCRAPINGBEE_ENDPOINT, params=params, headers=headers)
                # Lire le body une seule fois ici pour que le contenu soit disponible ultérieurement
                try:
                    await resp.aread()
                except Exception:
                    pass                
                dt = (time.perf_counter() - t0) * 1000
                logger.info(f"[RESP] {resp.status_code} {target_url} in {dt:.1f}ms (attempt {attempt}/{self.retries}) (session_id: {params.get('session_id')})") # body: {resp.text[:400]!r}...")

                if resp.status_code == 200:
                    return resp
                else:
                    delay = _exp_backoff(attempt, base=0.5, cap=5.0)
                    logger.warning(f"[BACKOFF] {resp.status_code} delay={delay:.2f}s premium={params.get('premium_proxy')} stealth={params.get('stealth_proxy')}")
                    await asyncio.sleep(delay)

            except httpx.ConnectTimeout:
                logger.warning(f"[NET][ConnectTimeout] {target_url}")
                await asyncio.sleep(_exp_backoff(attempt, base=1.0, cap=20.0))
            except httpx.ReadTimeout:
                logger.warning(f"[NET][ReadTimeout] {target_url}")
                await asyncio.sleep(_exp_backoff(attempt, base=1.0, cap=20.0))
            except httpx.ConnectError as e:
                logger.warning(f"[NET][ConnectError] {target_url}: {e!r}")
                await asyncio.sleep(_exp_backoff(attempt, base=1.0, cap=20.0))
            except httpx.RemoteProtocolError as e:
                logger.warning(f"[NET][RemoteProtocolError] {target_url}: {e!r}")
                await asyncio.sleep(_exp_backoff(attempt, base=1.0, cap=20.0))
            except Exception as e:
                dt = (time.perf_counter() - t0) * 1000
                delay = _exp_backoff(attempt, base=1.0, cap=20.0)
                logger.exception(f"[EXC] {target_url} after {dt:.1f}ms → sleep {delay:.2f}s")
                await asyncio.sleep(delay)

        logger.error(f"[FAIL] Exhausted retries for {target_url}")
        return httpx.Response(status_code=599, request=httpx.Request("GET", cfg.SCRAPINGBEE_ENDPOINT))
    
    def _extract_classified_gallery(self, html: str) -> Optional[dict]:
        """
        Récupère l'objet JS 'CLASSIFIED_GALLERY' depuis le HTML.
        """
        m = re.search(
            r"var\s+CLASSIFIED_GALLERY\s*=\s*(\{.*?\})\s*;?\s*</script>",
            html, flags=re.DOTALL | re.IGNORECASE
        )
        if not m:
            logger.debug("CLASSIFIED_GALLERY non trouvé dans le HTML. Fallback.")
            m = re.search(
                r"var\s+CLASSIFIED_GALLERY\s*=\s*(\{.*?\});",
                html, flags=re.DOTALL | re.IGNORECASE
            )
        if not m:
            logger.debug("CLASSIFIED_GALLERY non trouvé dans le HTML.")
            return None

        raw = m.group(1)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            logger.debug("CLASSIFIED_GALLERY JSON decode error, tentative de nettoyage.")
            cleaned = re.sub(r",\s*([\]}])", r"\1", raw)  # retire virgules traînantes
            return json.loads(cleaned)

    def _extract_summary_information_data(self, html: str) -> Optional[dict]:
        """
        Récupère l'objet JS 'SummaryInformationData' depuis le HTML.
        Contient des infos complémentaires comme city et zipCode
        """
        m = re.search(
            r"var\s+SummaryInformationData\s*=\s*(\{.*?\})\s*;",
            html, flags=re.DOTALL | re.IGNORECASE
        )
        if not m:
            logger.debug("SummaryInformationData non trouvé dans le HTML.")
            return None

        raw = m.group(1)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            logger.debug("SummaryInformationData JSON decode error, tentative de nettoyage.")
            cleaned = re.sub(r",\s*([\]}])", r"\1", raw)  # retire virgules traînantes
            try:
                return json.loads(cleaned)
            except Exception:
                return None
    
    def _build_cent_url_from_filters(self, q: SearchRequest) -> str:
        """
        Construit une URL de recherche LaCentrale à partir des filtres.
        """
        # exemple d'url : https://www.lacentrale.fr/listing
        # energies=ess
        # &gearbox=AUTO
        # &makesModelsCommercialNames=RENAULT%3AMEGANE%3AMEGANE%204%20RS
        # &mileageMax=100
        # &mileageMin=0
        # &powerDINMax=300
        # &powerDINMin=250
        # &priceMax=100000
        # &priceMin=20000
        # &versions=ultime
        # &yearMax=2025
        # &yearMin=2018

        if isinstance(q, SearchRequest):
            q = q.model_dump()
        base = ("https", "www.lacentrale.fr", "/listing", "", "")
        params: Dict[str, str] = {}

        # marque/modèle
        brand = q.get("brand")
        model_slug = None
        if brand and q.get("model"):
            brand_data = catalog.get(brand, {})
            for m in brand_data.get('models', []):
                if m.get('name') == q.get("model"):
                    model_slug = m.get('sources', {}).get('lacentrale', {}).get('slug')
                    break
        
        mm = model_slug if model_slug else brand
        if mm:
            params["makesModelsCommercialNames"] = mm
        
        #prix
        pr_max = int(q.get("price_max_eur")) if q.get("price_max_eur") is not None else None
        if pr_max is not None:
            pr_max = pr_max + pr_max * 0.20 # ajouter 20% de marge pour comps
            params["priceMax"] = str(pr_max)
        pr_min = int(q.get("price_min_eur")) if q.get("price_min_eur") is not None else None
        if pr_min is not None:
            params["priceMin"] = str(pr_min)

        # kilométrage
        km_max = int(q.get("mileage_max_km")) if q.get("mileage_max_km") is not None else None
        if km_max is not None:
            km_max = km_max + km_max * 0.30 # ajouter 30% de marge pour comps
            params["mileageMax"] = str(km_max)
        km_min = int(q.get("mileage_min_km")) if q.get("mileage_min_km") is not None else None
        if km_min is not None:
            params["mileageMin"] = str(km_min)

        # année
        yr_max = q.get("year_max")
        if yr_max is not None:
            params["yearMax"] = str(yr_max)
        yr_min = q.get("year_min")
        if yr_min is not None:
            params["yearMin"] = str(yr_min)

        # puissance
        hp_max = q.get("horsepower_max")    
        if hp_max is not None:
            params["powerDINMax"] = str(hp_max)
        hp_min = q.get("horsepower_min")
        if hp_min is not None:
            params["powerDINMin"] = str(hp_min)

        # carburant
        fuel = q.get("fuel").replace("é", "e") if q.get("fuel") else None
        if fuel is not None:
            params["energies"] = FUEL_TO_CENT.get(fuel.lower(), "")
        
        # boîte de vitesse
        gearbox = q.get("gearbox")
        if gearbox is not None:
            params["gearbox"] = GEARBOX_TO_CENT.get(gearbox.lower(), "")

        # tri par date de publication
        params["sortBy"] = "firstOnlineDateDesc"

        query = urlencode(params, doseq=True)
        return urlunsplit((base[0], base[1], base[2], query, base[4]))

    def _build_url_page(self, base_url: str, page_num: int) -> str:
        parts = urlsplit(base_url)
        params = dict(parse_qsl(parts.query))

        # Ajouter page seulement si > 1
        if page_num > 1:
            params["page"] = str(page_num)
        else:
            params.pop("page", None)  # supprime si présent

        return urlunsplit((
            parts.scheme,
            parts.netloc,
            parts.path,
            urlencode(params),
            parts.fragment
        ))
    
    async def _fetch_page(self, url: str) -> str:
        """Fetch page HTML via ScrapingBee, retourne string."""
        t0 = time.perf_counter()
        logger.info(f"[FETCH PAGE] Started at {t0:.3f} for URL: {url}")
        bee_params = {
            # Utiliser wait_browser au lieu de wait_for XPath pour éviter timeouts
            "wait_browser": "load",
        }
        
        logger.debug(f"[PAGE] _fetch_page({url})")
        resp = await self._bee_get(url, extra_params=bee_params)
        if resp.status_code == 200 and resp.text:
            # vérifier présence d'annonces
            ok = "data-testid=\"vehicleCardV2\"" in resp.text or "data-testid='vehicleCardV2'" in resp.text
            logger.debug(f"[PAGE] 200 ok_selector={ok} len={len(resp.text)}")
            return resp.text if ok else ""
        logger.warning(f"[PAGE] non-200: {resp.status_code}")
        dt = (time.perf_counter() - t0) * 1000
        logger.info(f"[FETCH PAGE] {resp.status_code} {url} in {dt:.1f}ms")
        return ""
    
    def _parse_listings(self, html: str) -> list[dict[str, str]]:
        t0 = time.perf_counter()
        soup = BeautifulSoup(html, "html.parser")
        results = []
        seen = set()
        cards = soup.select("div.searchCard")
        for card in cards:
            a = card.select_one("a[href^='/auto-occasion-annonce']")
            if not a:
                logger.debug("Parse linstings: Aucune annonce non trouvé dans la page.")
                continue

            href = urljoin("https://www.lacentrale.fr", a["href"])
            if not href or href in seen:
                continue
            seen.add(href)
            h2 = a.find("h2")
            title = h2.get_text(strip=True) if h2 else ""

            img_tag = card.select_one("div.vehiclecardV2_pictureContainer__cggHi img[src]")
            if not img_tag:
                img_tag = card.find("img", src=True)
            image_url = img_tag["src"] if img_tag else ""
            match = re.search(r"/(\d+)(?:\.html)?$", href)
            ad_id = match.group(1) if match else "unknown"
            results.append({
                "ad_id": ad_id,
                "title": title,
                "source": self.name,
                "href": href,
                "image_url": image_url,
            })
        # Fallback si jamais les classes changent: ancre par data-testid
        if not results:
            logger.debug("Parse listings: Aucune annonce trouvée avec la méthode principale, tentative fallback.")
            for a in soup.select("a[data-testid='vehicleCardV2'][href^='/auto-occasion-annonce']"):
                href = urljoin("https://www.lacentrale.fr", a["href"])
                h2 = a.find("h2")
                title = h2.get_text(strip=True) if h2 else ""
                img_tag = a.find("img", src=True)
                image_url = img_tag["src"] if img_tag else ""
                # match = re.search(r"/(\d+)(?:\.html)?$", href)
                # ad_id = match.group(1) if match else "unknown"
                results.append({
                    # "ad_id": ad_id,
                    "title": title,
                    "source": self.name,
                    "href": href,
                    "image_url": image_url,
                })

        dt = (time.perf_counter() - t0) * 1000
        logger.info(f"[PARSE] cards={len(cards)} results={len(results)} in {dt:.1f}ms")
        return results

    async def _fetch_listing_criteria_html(self, url: str) -> Dict[str, str]:
        """
        Version simplifiée (sans images) :
        - Extrait CLASSIFIED_GALLERY
        - Mappe les infos clés annonce + véhicule
        - Retourne dict[str, str]
        """
        params = {
            # Attendre directement le script contenant les données (plus rapide que networkidle)
            "wait_for": "script:contains('CLASSIFIED_GALLERY')",
            "wait_browser": "domcontentloaded",  # fallback si wait_for échoue
        }
        
        html = await self._bee_get(url, extra_params=params)
        if html.status_code != 200 or not html.text:
            return {"_error": f"http_{html.status_code}", "_url": url}
        
        gallery = self._extract_classified_gallery(html.text)
        if not gallery:
            return {"error": "CLASSIFIED_GALLERY introuvable dans la page."}

        # Extraction de SummaryInformationData pour récupérer city et zipCode
        summary_data = self._extract_summary_information_data(html.text)

        data = gallery.get("data", {})
        cfg = data.get("classified", {})     # infos annonce
        veh = data.get("vehicle", {})        # infos véhicule
        # prices = (cfg.get("priceVariation") or {}).get("prices") or {}
        # co2 = veh.get("co2") or {}
        # cons = veh.get("consumption") or {}

        # Options & équipements
        options = _join([opt.get("name", "") for opt in (veh.get("options") or [])])
        equipments = _join([eq.get("label", "") for eq in (veh.get("equipments") or [])])

        # Concatène la description avec options et équipements pour les inclure dans le champ description
        raw_description = _first(cfg, "description", "content")
        desc_parts = []
        if raw_description:
            desc_parts.append(raw_description)
        if options:
            desc_parts.append(f"Options: {options}")
        if equipments:
            desc_parts.append(f"Equipments: {equipments}")
        combined_description = "\n".join(desc_parts).strip()
 
        soup = BeautifulSoup(html.text, "html.parser")

        # --- Location (ville + code postal) ---
        # Priorité 1 : extraire depuis SummaryInformationData (city + zipCode)
        city = None
        zipcode = None
        if summary_data:
            # Essayer sellerInfos.city et zipCode
            seller_infos = summary_data.get("sellerInfos", {})
            city = seller_infos.get("city") or None
            zipcode = seller_infos.get("zipCode") or None
            
            # Fallback: classified.city et classified.zipCode
            if not city or not zipcode:
                classified_info = summary_data.get("classified", {})
                if isinstance(classified_info, dict):
                    city = city or classified_info.get("city")
                    zipcode = zipcode or classified_info.get("zipCode")
        
        # Priorité 2 : fallback sur CLASSIFIED_GALLERY
        if not city:
            city = _first(cfg, "visitCity") or _first(cfg, "visitPlaceLabel") or _first(cfg, "visitPlace")
        
        # Priorité 3 : fallback HTML
        if not city:
            el = soup.select_one("[data-testid='reference-locality'], .reference-locality, .ad-locality, #reference-locality")
            if el:
                city = el.get_text(strip=True)
        
        # Concaténer city + zipCode pour former location
        location_parts = []
        if city:
            location_parts.append(str(city).strip())
        if zipcode:
            location_parts.append(str(zipcode).strip())
        location = " ".join(location_parts) if location_parts else ""

        # --- Publication date ---
        # Priorité 1 : priceHistory[0].date depuis SummaryInformationData (date ISO exacte)
        pub_date_str = None
        if summary_data:
            price_history = summary_data.get("priceHistory", [])
            if price_history and len(price_history) > 0:
                pub_date_str = price_history[0].get("date")
        
        # Priorité 2 : champs date explicites dans CLASSIFIED_GALLERY
        if not pub_date_str:
            for key in ("publicationDate", "publicationStartDate", "publishedAt", "publicationStartAt"):
                v = _first(cfg, key)
                if v:
                    pub_date_str = v
                    break

        # Priorité 3 : calculer depuis displayedAge (en jours) si présent
        if not pub_date_str:
            # priceVariation.displayedAge se trouve souvent dans cfg["priceVariation"]["displayedAge"]
            try:
                days = int(_first(cfg, "priceVariation", "displayedAge") or 0)
            except Exception:
                days = 0
            if days > 0:
                # calculer la date approximative de publication (aujourd'hui - days)
                # utiliser UTC pour cohérence
                pub_dt = datetime.now(tz=ZoneInfo("UTC")) - timedelta(days=days)
                pub_date_str = pub_dt.strftime("%Y-%m-%d")

        # Priorité 4 : dernier fallback, chercher un libellé humain dans le HTML (ex: "Publiée il y a 3 jours")
        if not pub_date_str:
            parent = soup.find(id="container-references-info")
            pub_infos = parent.find_all("div")[1] if parent else None
            publication_age = pub_infos.get_text(strip=True) if pub_infos else ""
            if publication_age:
                # on garde le libellé humain si on ne peut rien calculer
                pub_date_str = publication_age

        out: Dict[str, str] = {
            # --- Annonce ---
            "ad_id":                 _first(cfg, "reference"),
            # "ownerCorrelationId":        _first(cfg, "ownerCorrelationId"),
            # "customerReference":         _first(cfg, "customerReference"),
            # "title":                     _first(cfg, "title"),
            # "customerType":              _first(cfg, "customerType"),
            "location":                location,
            # "firstHand":                 _first(cfg, "firstHand"),
            "mileage_km":                _first(cfg, "mileage"),
            "price_eur":                 _first(cfg, "price"),
            # "price_initial_eur":         _first(prices, "initial"),
            # "price_current_eur":         _first(prices, "current"),
            # "price_drop_percent":        _first(prices, "percentage"),
            # "isPriceCrossed":            _first(prices, "isPriceCrossed"),
            # "isDropping":                _first(prices, "isDropping"),
            "description":               combined_description,
            "year":                      _first(cfg, "year"),
            # "averageMileage":            _first(cfg, "averageMileage"),
            # "mileageBadge":              _first(cfg, "mileageBadge"),
            # "goodDealBadge":             _first(cfg, "goodDealBadge"),
            # "mappingId":                 _first(cfg, "mappingId"),
            "pub_date":            pub_date_str,

            # --- Véhicule ---
            "brand":                      _first(veh, "make"),
            # "model":                     _first(veh, "model"),
            "model":           _first(veh, "commercialModel"),
            "trims":                     _first(veh, "label"),
            # "category":                  _first(veh, "category"),
            "energy":                    _first(veh, "energy"),
            "color_ext":             _first(veh, "externalColor"),
            "color_int":             _first(veh, "internalColor"),
            "gearbox":                   _first(veh, "gearbox"),
            # "cubic_cm3":                 _first(veh, "cubic"),
            "horse_power_ch":               _first(veh, "powerDin"),
            # "fiscalHorsePower_cv":       _first(veh, "fiscalHorsePower"),
            # "nbOfDoors":                 _first(veh, "nbOfDoors"),
            # "seatingCapacity":           _first(veh, "seatingCapacity"),
            # "length_mm":                 _first(veh, "length"),
            # "maxTrunkVolume_l":          _first(veh, "maxTrunkVolume"),
            # "standard":                  _first(veh, "standard"),
            # "critairLevel":              _first(veh, "critair", "critairLevel"),
            # "standardMet":               _first(veh, "critair", "standardMet"),
            # "co2_combined_gkm":          _first(co2, "combined"),
            # "ecoBonusMalus":             _first(co2, "ecoBonusMalus"),
            # "consumption_combined_l100": _first(cons, "combined"),
            # "nbOfOwners":                _first(veh, "nbOfOwners"),
            # "firstTrafficDate":          _first(veh, "firstTrafficDate"),

            # # --- Options/équipements ---
            # "options":                   options,
            # "equipments":                equipments,
        }

        # Normalisation booléens -> "oui"/"non"
        for k, v in list(out.items()):
            if v.lower() == "true":
                out[k] = "oui"
            elif v.lower() == "false":
                out[k] = "non"

        return out

    # def _fetch_listing_criteria_html_retry(self, url, max_retries=3):
    #     failed_once = False
    #     for attempt in range(1, max_retries + 1):
    #         try:
    #             html = self._fetch_listing_criteria_html(url)
    #             if html and "Erreur" not in html:
    #                 if failed_once:
    #                     print(f"✅Succès à la {attempt}e tentative sur {url}")
    #                 return html
    #         except Exception as e:
    #             print(f"⚠️ Tentative {attempt} échouée pour {url} : {e}")
    #         failed_once = True
    #         time.sleep(2)  # Attente entre les tentatives
    #     print(f"❌ Abandon après {max_retries} tentatives : {url}")
    #     return "Erreur ou timeout après plusieurs tentatives"

    async def _get_cached_or_scrape_page(self, filter_url, page_num: int) -> str:
        """
        Sysème de cache pour TEST hors-ligne: enlever les commentaires pour activer.
        """
        # if self.cache_dir:
        #     cache_file = os.path.join(self.cache_dir, f"page_{page_num}.html")
        #     if os.path.exists(cache_file):
        #         logger.debug(f"[CACHE HIT] {cache_file}")
        #         def _read():
        #             with open(cache_file, "r", encoding="utf-8") as f:
        #                 return f.read()
        #         return await asyncio.to_thread(_read)
            
        logger.debug(f"[CACHE MISS] page {page_num} → fetch")

        url = self._build_url_page(filter_url, page_num)
        raw_html = await self._fetch_page(url)
        listings = self._parse_listings(raw_html)
        if not listings:
            return raw_html

        if not self.cache_dir:
            # pas de cache -> renvoyer la version nettoyée directement
            logger.debug("[CACHE MISS] pas de cache_dir, nettoyage et renvoie direct du HTML")
            soup = BeautifulSoup(raw_html, "html.parser")
            for svg in soup.find_all("svg"):
                svg.decompose()
            return str(soup)
        
        # cache_file = os.path.join(self.cache_dir, f"page_{page_num}.html")

        # def _write_cleaned():
        #     soup = BeautifulSoup(raw_html, "html.parser")
        #     for svg in soup.find_all("svg"):
        #         svg.decompose()
        #     cleaned = str(soup)
        #     with open(cache_file, "w", encoding="utf-8") as f:
        #         f.write(cleaned)
        #     return cleaned

        # return await asyncio.to_thread(_write_cleaned)

    async def _enrich_and_stream(
        self,
        search_request_id: str,
        items: List[Dict[str, Any]],
    ) -> AsyncIterator["Listing"]:
        """
        Enrichit en parallèle (concurrence limitée) et stream UNIQUEMENT des Listing valides.
        """
        logger.debug(f"[ENRICH] batch_size={len(items)}")

        count_ok = 0
        count_err = 0

        async def one(it: Dict[str, Any]) -> "Listing|None":
            nonlocal count_err
            try:
                # Laisser httpx/_bee_get gérer les timeouts/retries
                details = await self._fetch_listing_criteria_html(it["href"])
                
                # Vérifier si l'annonce a été abandonnée (retourne None au lieu d'un dict)
                if details is None:
                    count_err += 1
                    self.abandoned_count += 1
                    logger.warning(f"[ENRICH][ABANDONED] Aucune donnée récupérée href={it.get('href')}")
                    return None
                
                merged = {**it, **details} if isinstance(details, dict) else dict(it)
                # Validation ici → garantit que le flux ne contient que des Listing valides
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
            logger.info(f"[ENRICH] done batch ✓ ok={count_ok}, err={count_err}, total={len(items)}")

    # def enrich_listing(self, item: dict) -> dict:
    #     """Va chercher les détails de l'annonce et fusionne dans l'item."""
    #     try:
    #         details = self.fetch_listing_criteria_html(item["href"])     #test sans retry
    #         if isinstance(details, dict):
    #             # fusion non destructive : on garde title/href/image_url et on ajoute les champs
    #             merged = {**item, **details}
    #         else:
    #             merged = {**item, "error": str(details)}
    #     except Exception as e:
    #         merged = {**item, "error": f"detail_fetch_error: {e}"}
    #     return merged
    
    
    # ---------- API standard du scraper ----------
    
    async def search(self, query: "SearchRequest", known_ids: Optional[set] = None, job_id: Optional[str] = None) -> AsyncIterator["Listing"]:
        """
        Async generator avec prefetching :
        - Pagine sur la liste (Mode eco en DEV jusqu'à 4 pages max)
        - Lance le fetch de page N+1 pendant l'enrichissement de page N (préchargement)
        - Deux modes de production :
            1. known_ids=None     → FULL (Run 1) : enrichissement complet de toutes les annonces
            2. known_ids=set(...) → FOLLOWUP (Run 2+) : accumule tous les IDs vus dans
            self.current_run_ids, enrichit seulement les non présents dans known_ids
        - Stream chaque annonce enrichie (Listing valide)
        """
        self.current_run_ids = set()  # réinitialiser à chaque appel search()
        self.enriched_ids = set()     # réinitialiser à chaque appel search()
        self.total_listings_yielded = 0  # reset à chaque search()
        base_url = self._build_cent_url_from_filters(query)
        logger.info(f"[CENT] URL recherche: {base_url}")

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
                        logger.info(f"[CENT] Job annulé: {job_id}. Arrêt du scraping.")
                        break

                logger.info(f"[PAGE] Fetch page {page}.")
                html = await next_task  # page N

                listings: List[Dict[str, Any]] = self._parse_listings(html)
                if not listings:
                    logger.info(f"[PAGE] Page {page} vide. Fin de pagination")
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

                else:
                    # FULL : enrichissement complet de toutes les annonces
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