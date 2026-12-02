import yaml

from services.catalog_service import CatalogService
from .base import BaseScraper
from domain.models import CarData, Listing
from storage.repo import ListingRepo, ScrapingJobRepo, SearchListingRepo
import asyncio, logging
from zoneinfo import ZoneInfo
import os, json, re, random
from typing import Any, Dict, Optional, List, AsyncIterator
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, urljoin
from bs4 import BeautifulSoup
from scrapingbee import ScrapingBeeClient
from core.settings import Settings
from domain.models import SearchRequest
from typing import Union
from pathlib import Path
import httpx
import time
from datetime import datetime
from html import unescape
from groq import AsyncGroq
from .utils import _exp_backoff, _make_http_client, _rng, _fuel_code, _gearbox_code, _dict_to_listing, _safe_loads_json, _str_to_int_or_none, _str_to_int_or_none_clean

logger = logging.getLogger("scrapers.autoscout24")
cfg = Settings()

RETRYABLE = {408, 423, 429, 500, 502, 503, 504, 599}

FUEL_TO_AS24 = {
    "essence": 'B',
    "diesel": 'D',
    "hev": 2,       
    "phev": 2,
    "electrique": 'E',
}

GEARBOX_TO_AS24 = {
    "manuelle": 'M',
    "automatique": 'A',
}

with open('storage/catalog.yaml', 'r', encoding='utf-8') as file:
    catalog = yaml.safe_load(file)

class Autoscout24Scraper(BaseScraper):
    name = "autoscout24"
    supported_countries = ["DE", "FR", "IT", "ES", "NL", "BE", "AT"]

    def __init__(
        self,
        api_key: Optional[str] = None,
        cache_dir: Optional[str] = None,
        size_of_batch: int = 10,
        max_concurrency: int = cfg.SCRAPINGBEE_MAX_CONCURRENCY,
        retries: int=5,
    ):
        self.api_key = api_key or cfg.SCRAPINGBEE_API_KEY
        if not self.api_key:
            raise RuntimeError("SCRAPINGBEE_API_KEY manquante (settings ou param).")
        self.cache_dir = cache_dir
        self.size_of_batch = size_of_batch
        self.max_concurrency = max_concurrency
        self.retries = retries
        self._bee_sem = asyncio.BoundedSemaphore(max_concurrency)
        self._llm_sem = asyncio.BoundedSemaphore(max_concurrency)
        self.http = _make_http_client(max_concurrency, connect=30.0, read=60.0, write=30.0)
        self.abandoned_count = 0  # compteur d'annonces abandonnées
        self.total_listings_yielded = 0  # compteur d'annonces enrichies/yielded
        self.max_listings_limit = cfg.MAX_LISTINGS_LIMIT  # limite dynamique
        self.current_run_ids: set = set()  # tous les IDs vus sur les pages (pour mark_stale)
        self.enriched_ids: set = set()    # IDs effectivement enrichis (pour save_seen_ids / known_ids)

        if self.cache_dir:
            os.makedirs(self.cache_dir, exist_ok=True)

    # ---------- helpers ----------

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.http.aclose()

    async def _bee_get(self, target_url: str, extra_params: Dict[str, Any], headers: Optional[Dict[str, str]] = None) -> httpx.Response:
        """
        Appel asynchrone à ScrapingBee (sans SDK), avec retries et backoff.
        """
        assert self.api_key, "SCRAPINGBEE_API_KEY manquant."
        params = {
            "api_key": self.api_key,
            "url": target_url
            }
        params.update(extra_params or {})

        for attempt in range(1, self.retries + 1):
            t0 = time.perf_counter()
            try:
                logger.debug(f"[REQ] GET {target_url} attempt={attempt}/{self.retries} params={ {k:v for k,v in params.items() if k!='api_key'} }")
                async with self._bee_sem:
                    # logger.debug("[HTTP SEM] acquired")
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

        logger.debug(f"[FAIL] Exhausted retries for {target_url}")
        return httpx.Response(status_code=599, request=httpx.Request("GET", cfg.SCRAPINGBEE_ENDPOINT))
    
    async def _fetch_search_page(self, url: str) -> str:
        """Fetch une page de liste de résultats AS24 avec wait_for article selector."""
        headers = {
            "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36",
            "Upgrade-Insecure-Requests": "1",
        }
        bee_params = {
            "render_js": "True",
            "block_ads": "True",
            "block_resources": "True",
            "country_code": "fr",
            "wait_browser": "load",
        }

        logger.debug(f"[SEARCH_PAGE] _fetch_search_page({url})")
        resp = await self._bee_get(url, extra_params=bee_params, headers=headers)
        if resp.status_code == 200 and resp.text:
            ok = resp.text.count('data-testid="list-item"') > 0 and "0 Offres pour votre recherche" not in resp.text
            logger.debug(f"[SEARCH_PAGE] 200 ok_selector={ok} len={len(resp.text)}")
            return resp.text if ok else ""
        logger.warning(f"[SEARCH_PAGE] non-200: {resp.status_code}")
        return ""

    async def _fetch_listing_detail_page(self, url: str) -> str:
        """Fetch une page de détail d'annonce AS24 avec wait_for __NEXT_DATA__ script."""
        headers = {
            "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36",
            "Upgrade-Insecure-Requests": "1",
        }
        bee_params = {
            "render_js": "True",
            "block_ads": "True",
            "block_resources": "True",
            "country_code": "fr",
            "wait_for": "script#__NEXT_DATA__",
        }

        logger.debug(f"[DETAIL_PAGE] _fetch_listing_detail_page({url})")
        resp = await self._bee_get(url, extra_params=bee_params, headers=headers)
        if resp.status_code == 200 and resp.text:
            ok = "\"__NEXT_DATA__\"" in resp.text or "__NEXT_DATA__" in resp.text
            logger.debug(f"[DETAIL_PAGE] 200 ok_selector={ok} len={len(resp.text)}")
            return resp.text if ok else ""
        logger.warning(f"[DETAIL_PAGE] non-200: {resp.status_code}")
        return ""
    
    def _parse_listings(self, html: str) -> List[Dict[str, str]]:
        """
        Parse les annonces AutoScout24 depuis le HTML de la liste.
        Récupère uniquement les annonces DeclutteredListItem (annonces principales).
        Exclut les ListItem_article (annonces suggérées/ads).
        """
        t0 = time.perf_counter()
        soup = BeautifulSoup(html, "html.parser")
        results: List[Dict[str, str]] = []
        seen = set()
        
        # Sélectionne tous les articles d'annonces par data-testid (stable)
        cards = soup.select("article[data-testid='list-item']")
        
        for idx, card in enumerate(cards):
            # Récupère l'ID depuis l'attribut id de l'article
            ad_id = card.get("id")
            if not ad_id or ad_id in seen:
                continue
            seen.add(ad_id)
            
            href = f"https://www.autoscout24.fr/offres/{ad_id}"
            
            # Récupère le titre (marque + modèle)
            h2 = card.select_one("h2")
            if h2:
                spans = h2.find_all("span", recursive=False)  # direct children only
                # extract title + subtitle
                brand_model = spans[0].get_text(strip=True) if spans else ""
                subtitle = spans[1].get_text(strip=True) if len(spans) > 1 else ""
                title = f"{brand_model} {subtitle}".strip() if subtitle else brand_model
            else:
                title = ""
            
            # Récupère l'image par data-testid (robuste)
            img = card.select_one("[data-testid='list-item-image']")
            image_url = img.get("src", "").strip() if img else ""
            
            source = self.name
            results.append({
                "ad_id": ad_id,
                "source": source,
                "title": title,
                "href": href,
                "image_url": image_url
            })
        
        dt = (time.perf_counter() - t0) * 1000
        logger.info(f"[PARSE] cards={len(cards)} results={len(results)} in {dt:.1f}ms")
        return results
    
    def _parse_listings_light(self, html: str) -> List[CarData]:
        """
        Parse les annonces AutoScout24 depuis le HTML de la liste.
        Récupère uniquement les annonces DeclutteredListItem (annonces principales).
        Exclut les ListItem_article (annonces suggérées/ads).
        Extrait plus d'infos que _parse_listings pour alimenter CarData, mais sans faire le parsing complet du JSON __NEXT_DATA__.
        """
        t0 = time.perf_counter()
        soup = BeautifulSoup(html, "html.parser")
        results: List[CarData] = []
        seen = set()

        # Sélectionne tous les articles d'annonces par data-testid (stable)
        cards = soup.select("article[data-testid='list-item']")
        
        for idx, card in enumerate(cards):
            # Récupère l'ID depuis l'attribut id de l'article
            ad_id = card.get("id")
            if not ad_id or ad_id in seen:
                continue
            seen.add(ad_id)

            # Récupère le titre (marque + modèle)
            brand = ""
            model = ""
            title = ""
            h2 = card.select_one("h2")
            if h2:
                spans = h2.find_all("span", recursive=False)  # direct children only
                # extract title + subtitle
                brand_model = spans[0].get_text(strip=True) if spans else ""
                subtitle = spans[1].get_text(strip=True) if len(spans) > 1 else ""
                title = f"{brand_model} {subtitle}".strip() if subtitle else brand_model
            else:
                title = ""
            
            # Récupère le prix (data-testid stable)
            price_elem = card.select_one("[data-testid='regular-price']")
            price_eur = price_elem.get_text(strip=True) if price_elem else ""
            
            # Récupère le kilométrage (data-testid stable)
            mileage_elem = card.select_one("[data-testid='VehicleDetails-mileage_odometer']")
            mileage_km = mileage_elem.get_text(strip=True) if mileage_elem else ""
            
            # Récupère l'année (date de première immatriculation) (data-testid stable)
            year_elem = card.select_one("[data-testid='VehicleDetails-calendar']")
            year = year_elem.get_text(strip=True) if year_elem else ""
            
            # Récupère la localisation (data-testid stable)
            is_pro = False
            location_elem = card.select_one("[data-testid='dealer-address']")
            if location_elem:
                is_pro = True
            if location_elem is None:
                location_elem = card.select_one("[data-testid='private-seller-address']")
            location = location_elem.get_text(strip=True) if location_elem else ""

            source = self.name

            results.append(CarData(
                ad_id=ad_id,
                title=title,
                source=source,
                brand=brand,
                model=model,
                price_eur=_str_to_int_or_none_clean(price_eur),
                mileage_km=_str_to_int_or_none_clean(mileage_km),
                year=_str_to_int_or_none(year),
                location=location,
                is_pro=bool(is_pro)
            ))
        
        dt = (time.perf_counter() - t0) * 1000
        logger.info(f"[PARSE] cards={len(cards)} results={len(results)} in {dt:.1f}ms")
        return results
    
    def _parse_listing_detail(self, html: str) -> Optional[Listing]:
        """
        Parse une page de détail AutoScout24 et retourne un objet Listing enrichi.
        Extrait le JSON __NEXT_DATA__ et navigue sa structure.
        """
        t0 = time.perf_counter()
        soup = BeautifulSoup(html, "html.parser")
        
        # Extrait le JSON __NEXT_DATA__
        script_tag = soup.find("script", {"id": "__NEXT_DATA__"})
        if not script_tag:
            logger.warning("[DETAIL] Pas de __NEXT_DATA__ trouvé")
            return None
        
        try:
            data = json.loads(script_tag.string)
            listing_details = data.get("props", {}).get("pageProps", {}).get("listingDetails", {})
            
            if not listing_details:
                logger.warning("[DETAIL] listingDetails vide")
                return None
            
            # Extraction des champs
            ad_id = listing_details.get("id", "")
            source = self.name
            
            # Titre: brand + model
            vehicle = listing_details.get("vehicle", {})
            brand = vehicle.get("make", "")
            model = vehicle.get("model", "")
            title = f"{brand} {model}" if brand and model else ""
            
            # URL et image
            href = listing_details.get("webPage", "")
            images = listing_details.get("images", [])
            image_url = images[0] if images else listing_details.get("headerImage", "")
            
            # Prix
            prices = listing_details.get("prices", {})
            price_eur = prices.get("public", {}).get("priceRaw")
            
            # Données techniques
            mileage_km = vehicle.get("mileageInKmRaw")
            
            # Année (parse la date)
            year = None
            first_reg_raw = vehicle.get("firstRegistrationDateRaw")
            if first_reg_raw:
                try:
                    year = int(first_reg_raw.split("-")[0])
                except:
                    pass
            
            horse_power_ch = vehicle.get("rawPowerInHp")
            gearbox = vehicle.get("transmissionType")
            
            # Couleurs
            color_ext = vehicle.get("bodyColor")
            color_int = vehicle.get("upholsteryColor")
            
            # Carburant
            fuel_info = vehicle.get("fuelCategory", {})
            energy = fuel_info.get("formatted") if isinstance(fuel_info, dict) else None
            
            # Localisation
            location = listing_details.get("location", {}).get("city")
            
            # Trim/version
            trims = vehicle.get("modelVersionInput")
            
            # Description
            description = listing_details.get("description", "")
            
            # Infos sur le vendeur
            is_pro = listing_details.get("isDealer")
            if is_pro:
                company_name = listing_details.get("companyName")
            else:
                company_name = None
            
            # Équipements (exhaustive)
            equipment_dict = vehicle.get("equipment", {})
            equipment_lines = []
            
            # Catégories d'équipements
            categories = ["comfortAndConvenience", "entertainmentAndMedia", "safetyAndSecurity", "extras"]
            
            for category_key in categories:
                category_items = equipment_dict.get(category_key, [])
                if category_items:
                    # Détermine le nom de la catégorie en français
                    category_names = {
                        "comfortAndConvenience": "Confort",
                        "entertainmentAndMedia": "Divertissement/Médias",
                        "safetyAndSecurity": "Sécurité",
                        "extras": "Autres"
                    }
                    cat_name = category_names.get(category_key, category_key)
                    equipment_lines.append(f"\n{cat_name}:")
                    
                    # Extraie les IDs/noms des équipements
                    for item in category_items:
                        item_id = item.get("id")
                        if isinstance(item_id, dict):
                            item_name = item_id.get("formatted", item_id.get("raw", ""))
                        else:
                            item_name = item_id
                        if item_name:
                            equipment_lines.append(f"  • {item_name}")
            
            # Ajoute les équipements à la description
            if equipment_lines:
                equipment_section = "\n\n=== ÉQUIPEMENTS LISTÉS ===" + "".join(equipment_lines)
                description = (description or "") + equipment_section
            
            # Date de publication
            pub_date = None
            created_ts = listing_details.get("createdTimestampWithOffset")
            if created_ts:
                try:
                    pub_date = datetime.fromisoformat(created_ts.replace("Z", "+00:00"))
                except:
                    pass
            
            # Crée l'objet Listing
            listing = Listing(
                ad_id=ad_id,
                title=title,
                source=source,
                href=href,
                image_url=image_url or "",
                brand=brand,
                model=model,
                trims=trims,
                price_eur=price_eur,
                mileage_km=mileage_km,
                year=year,
                horse_power_ch=horse_power_ch,
                gearbox=gearbox,
                color_ext=color_ext,
                color_int=color_int,
                energy=energy,
                location=location,
                pub_date=pub_date,
                description=description,
                is_pro=is_pro,
                company_name=company_name,
            )
            
            dt = (time.perf_counter() - t0) * 1000
            logger.debug(f"[DETAIL] {brand} {model} parsed in {dt:.1f}ms")
            return listing
            
        except Exception as e:
            logger.exception(f"[DETAIL] Erreur parsing: {e}")
            return None
    
    def _build_url_page(self, base_url: str, page_num: int) -> str:
        """Ajoute le numéro de page à l'URL de recherche AS24."""
        parts = urlsplit(base_url)
        params = dict(parse_qsl(parts.query))
        if page_num > 1:
            params["page"] = str(page_num)
        else:
            params.pop("page", None)
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), parts.fragment))

    
    def _build_as24_url_from_filters(self, q: Union[Dict[str, Any], SearchRequest]) -> str:
        """
        Crée une URL de recherche filtrée pour AutoScout24.fr
        Format: /lst/{brand}/{model}?param1=val1&param2=val2...
        """
        if isinstance(q, SearchRequest):
            q = q.model_dump()

        # Récupère brand et model, avec le slug du catalog si disponible
        brand = q.get("brand", "").lower()
        model = q.get("model", "").lower()
        model_slug = model
        
        catalog = None
        if catalog: 
            if brand and model:
                brand_data = catalog.get(brand, {})
                for m in brand_data.get('models', []):
                    if m.get('name', "").lower() == model:
                        model_slug = m.get('sources', {}).get('autoscout24', {}).get('slug', model)
                        break

        if brand and model_slug:
            path = f"/lst/{brand}/{model_slug}"
        else:
            path = f"/lst/{brand}"
        
        # Paramètres de requête
        params: Dict[str, Any] = {
            "atype": "C",  # Type véhicule: C = voiture
            "damaged_listing": "exclude",  # Exclure les épaves
            "desc": "1",  # Ordre de tri
            "sort": "age",  # Tri standard
        }

        # Pays (cy) - récupère du champ countries ou défaut FR
        # Nota: AutoScout24 utilise un seul caractère (F pour France, D pour Allemagne, etc.)
        countries = q.get("countries", "FR") # IL EXISTE EU : L'ADDITION DE TOUS LES PAYS DISPO SUR AS24 -> A GÉRER
        if countries:
            if countries!="NL":
                cy_code = countries[0].upper()  # Prendre le premier caractère
                params["cy"] = cy_code
            else:
                params["cy"] = "NL"

        # État du véhicule (neuf N / utilisé U)
        params["ustate"] = "N,U"  # Les deux par défaut

        # Prix (pricefrom, priceto)
        # price_from = q.get("price_min_eur")
        # if price_from:
        #     params["pricefrom"] = str(price_from)
        
        price_to = q.get("price_max_eur")
        if price_to:
            price_to = price_to + price_to * 0.20 # buffer pour la base de comps
            params["priceto"] = str(int(price_to))

        # Kilométrage (kmto = kilométrage max)
        km_max = q.get("mileage_max_km")
        if km_max:
            km_max = km_max + km_max * 0.30 # buffer pour la base de comps
            params["kmto"] = str(int(km_max))

        # Année (année min et max)
        year_min = q.get("year_min")
        year_max = q.get("year_max")
        if year_min:
            params["fregfrom"] = str(year_min)
        if year_max:
            params["fregto"] = str(year_max)

        # Puissance (powerfrom, powerto) en hp -> convertir en kW
        hp_min = q.get("horsepower_min")
        hp_max = q.get("horsepower_max")
        
        # Conversion safe HP -> kW (1 HP = 0.7355 kW)
        def _safe_hp_to_kw(hp_value):
            """Convertit HP en kW de manière safe"""
            if hp_value is None:
                return None
            try:
                kw = float(hp_value) * 0.7355
                return int(round(kw))
            except (TypeError, ValueError):
                return None
        
        kw_min = _safe_hp_to_kw(hp_min)
        kw_max = _safe_hp_to_kw(hp_max)
        
        if kw_min:
            params["powerfrom"] = str(kw_min)
        if kw_max:
            params["powerto"] = str(kw_max)
        if hp_min or hp_max:
            params["powertype"] = "hp"  # Type de puissance

        # Carburant (fuel) - peut être plusieurs séparés par des virgules
        fuel_str = q.get("fuel")
        if fuel_str:
            # Si c'est une liste, la joindre
            if isinstance(fuel_str, list):
                fuel_str = ",".join(fuel_str)
            # Mapper chaque carburant via FUEL_TO_AS24
            fuels = [f.strip() for f in fuel_str.split(",")]
            fuel_codes = []
            for f in fuels:
                code = _fuel_code(f, FUEL_TO_AS24)
                if code is not None:
                    fuel_codes.append(str(code))
            if fuel_codes:
                params["fuel"] = ",".join(fuel_codes)

        # Boîte de vitesse (gear = M pour manuelle, A pour automatique)
        gearbox = q.get("gearbox")
        if gearbox:
            gcode = _gearbox_code(gearbox, GEARBOX_TO_AS24)
            if gcode is not None:
                params["gear"] = str(gcode)
        
        # # Ajoute les trims au path si présents (format: ve_gt3)
        # trims_explicit = q.get("trims_explicit")
        # if trims_explicit:
        #     path += f"/ve_{trims_explicit}"

        # Construit l'URL
        base = ("https", "www.autoscout24.fr", path, "", "")
        query = urlencode(params, doseq=True)
        return urlunsplit((base[0], base[1], base[2], query, base[4]))

    async def _enrich_and_stream(
        self,
        search_request_id: str,
        items: List[Dict[str, Any]],
    ) -> AsyncIterator["Listing"]:
        """Enrichit les listings en parallèle via _parse_listing_detail() et yield les Listing valides."""
        logger.info(f"[ENRICH] batch_size={len(items)}")

        count_ok = 0
        count_err = 0

        async def one(it: Dict[str, Any]) -> "Listing|None":
            nonlocal count_err
            try:
                # Fetch la page détail et parse via _parse_listing_detail
                detail_html = await self._fetch_listing_detail_page(it["href"])
                if not detail_html:
                    count_err += 1
                    self.abandoned_count += 1
                    logger.warning(f"[ENRICH][ABANDONED] HTML vide après retries href={it.get('href')}")
                    return None
                
                listing = self._parse_listing_detail(detail_html)
                return listing

            except asyncio.TimeoutError:
                count_err += 1
                self.abandoned_count += 1
                logger.warning(f"[ENRICH][TIMEOUT] href={it.get('href')} after timeout")
                return None
            except asyncio.CancelledError:
                # respect cancellation propagation
                raise
            except Exception:
                count_err += 1
                self.abandoned_count += 1
                logger.exception(f"[ENRICH][ERR] href={it.get('href')}")
                return None

        # Lance les tâches puis yield au fil de l'eau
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
            logger.info(f"[ENRICH] ✓ ok={count_ok}, err={count_err}, skipped_duplicates={(len(items)-count_ok-count_err)}, total={len(items)}")
    
    
    # ---------- API standard du scraper ----------

    async def search(self, query: "SearchRequest", known_ids: Optional[set] = None, job_id: Optional[str] = None) -> AsyncIterator["Listing"]:
        """
        Async generator avec prefetching :
        - Pagine sur la liste de résultats AS24
        - Lance le fetch de page N+1 pendant le traitement de page N (optimisation)
        - Enrichit par batch page-par-page
        - Stream chaque annonce enrichie (Listing valide)
        - Vérifie régulièrement si le job a été annulé (DELETE de la SearchRequest)
        """
        self.current_run_ids = set()  # réinitialiser à chaque appel search()
        self.enriched_ids = set()     # réinitialiser à chaque appel search()
        self.total_listings_yielded = 0  # reset à chaque search()
        base_url = self._build_as24_url_from_filters(query)
        logger.info(f"[AS24][Custom search] URL recherche: {base_url}")

        page = 1
        passive_scan = False  # True après avoir trouvé la première annonce connue
        found_known: set = set()           # IDs connus confirmés pendant le scan passif
        consecutive_no_new_known = 0       # pages consécutives sans NOUVEAU connu
        MAX_PASSIVE_EMPTY = 3              # seuil d'arrêt anticipé du scan passif
        next_task = asyncio.create_task(self._fetch_search_page(self._build_url_page(base_url, page)))

        try:
            while True:
                # Vérifier si le job a été annulé
                if job_id:
                    job = await ScrapingJobRepo.read(job_id)
                    if job and job.status == "cancelled":
                        logger.warning(f"[AS24] Job annulé: {job_id}. Arrêt du scraping.")
                        break

                logger.info(f"[PAGE] Fetch page {page}...")
                html = await next_task  # page N

                if not html:
                    logger.info(f"[PAGE] Page {page} HTML vide. Fin de pagination")
                    break

                listings: List[Dict[str, Any]] = self._parse_listings(html)
                if not listings:
                    logger.info(f"[PAGE] Page {page} pas de listings. Fin de pagination")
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
                        next_task = asyncio.create_task(self._fetch_search_page(self._build_url_page(base_url, page)))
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
                        next_task = asyncio.create_task(self._fetch_search_page(self._build_url_page(base_url, page)))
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
                        next_task = asyncio.create_task(self._fetch_search_page(self._build_url_page(base_url, page)))

                else:  # FULL : enrichissement complet de toutes les annonces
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
                        next_task = asyncio.create_task(self._fetch_search_page(self._build_url_page(base_url, page)))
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

