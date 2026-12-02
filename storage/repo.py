from storage.db import DB
from domain.models import Listing, MatchReport, SearchRequest, User, ScrapingJob, CarData, ListingSnapshot
from typing import List, Callable, Optional, Tuple, Dict, Any
from core.settings import Settings
from datetime import datetime, timedelta
import asyncio
import statistics

cfg = Settings()

# ------------------- Global Repo -------------------
class GlobalRepo:
    @staticmethod
    async def delete_all_data() -> None:
        """Supprime toutes les données des tables de la base de données."""
        async with DB(cfg) as db:
            await db.execute("DELETE FROM match_reports")
            await db.execute("DELETE FROM search_listings")
            await db.execute("DELETE FROM listings")
            await db.execute("DELETE FROM search_requests")
            await db.execute("DELETE FROM users")

# ------------------- User Repo -------------------
class UserRepo:
    @staticmethod
    async def save(user: User) -> int:
        """Sauvegarde un utilisateur dans la base de données. Retourne l'ID."""
        async with DB(cfg) as db:
            return await db.execute_and_return_id(
                """
                INSERT INTO users (email, hashed_pwd, role, search_limit, is_active, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user.email, user.hashed_pwd, user.role, user.search_limit, int(user.is_active), user.created_at.isoformat())
            )
        
    @staticmethod
    async def update(user_id: int, updated_fields: dict) -> None:
        """Met à jour un utilisateur dans la base de données.
        Accepte un dict des champs à modifier (model_dump avec exclude_unset=True)."""
        async with DB(cfg) as db:
            # Construire dynamiquement la requête UPDATE à partir du dict de champs fournis
            fields = []
            params = []
            protected = {"id"}
            
            # Mapping des champs Pydantic vers colonnes SQL
            field_mapping = {
                "password": "hashed_pwd",
                "role": "role",
                "search_limit": "search_limit",
                "is_active": "is_active",
                "email": "email"
            }
            
            for field, value in updated_fields.items():
                if field in protected:
                    continue
                if field not in field_mapping:
                    continue
                
                sql_field = field_mapping[field]
                fields.append(f"{sql_field} = ?")
                
                if isinstance(value, bool):
                    value = int(value)
                params.append(value)
            
            if not fields:
                return  # Rien à mettre à jour
            params.append(user_id)
            query = f"UPDATE users SET {', '.join(fields)} WHERE id = ?"
            await db.execute(query, tuple(params))

    @staticmethod
    async def read(user_id: int) -> Optional[User]:
        """Lit un utilisateur depuis la base de données par son ID."""
        async with DB(cfg) as db:
            row = await db.fetch_one(
                """
                SELECT id, email, hashed_pwd, role, search_limit, is_active, created_at
                FROM users
                WHERE id = ?
                """,
                (user_id,)
            )
            if row:
                return User(
                    id=row["id"],
                    email=row["email"],
                    hashed_pwd=row["hashed_pwd"],
                    role=row["role"],
                    search_limit=row["search_limit"],
                    is_active=bool(row["is_active"]),
                    created_at=row["created_at"]
                )
            return None

    @staticmethod
    async def read_by_email(email: str) -> Optional[User]:
        """Lit un utilisateur depuis la base de données par son email."""
        async with DB(cfg) as db:
            row = await db.fetch_one(
                """
                SELECT id, email, hashed_pwd, role, search_limit, is_active, created_at
                FROM users
                WHERE email = ?
                """,
                (email,)
            )
            if row:
                return User(
                    id=row["id"],
                    email=row["email"],
                    hashed_pwd=row["hashed_pwd"],
                    role=row["role"],
                    search_limit=row["search_limit"],
                    is_active=bool(row["is_active"]),
                    created_at=row["created_at"]
                )
            return None
    @staticmethod
    async def read_by_id(user_id: int) -> Optional[User]:
        """Lit un utilisateur depuis la base de données par son ID."""
        async with DB(cfg) as db:
            row = await db.fetch_one(
                """
                SELECT id, email, hashed_pwd, role, search_limit, is_active, created_at
                FROM users
                WHERE id = ?
                """,
                (user_id,)
            )
            if row:
                return User(
                    id=row["id"],
                    email=row["email"],
                    hashed_pwd=row["hashed_pwd"],
                    role=row["role"],
                    search_limit=row["search_limit"],
                    is_active=bool(row["is_active"]),
                    created_at=row["created_at"]
                )
            return None

    @staticmethod
    async def read_admin() -> Optional[int]:
        """Renvoie l'id de l'admin"""
        async with DB(cfg) as db:
            row = await db.fetch_one(
                """
                SELECT id, email, hashed_pwd, role, search_limit, is_active, created_at
                FROM users
                WHERE role = 'admin'
                """,
                )
            if row:
                return User(
                    id=row["id"],
                    email=row["email"],
                    hashed_pwd=row["hashed_pwd"],
                    role=row["role"],
                    search_limit=row["search_limit"],
                    is_active=bool(row["is_active"]),
                    created_at=row["created_at"]
                )
            return None
        
    @staticmethod
    async def delete(user_id: int) -> None:
        """Supprime un utilisateur de la base de données par son ID."""
        async with DB(cfg) as db:
            await db.execute(
                """
                DELETE FROM users WHERE id = ?
                """,
                (user_id,)
            )

# ------------------- Listing Repo -------------------
class ListingRepo:
    @staticmethod
    async def save(listing: Listing) -> None:
        """Sauvegarde une annonce dans la base de données."""
        async with DB(cfg) as db:
            listing_params = [
                listing.ad_id, listing.title, listing.source, str(listing.href), listing.image_url,
                listing.brand, listing.model, listing.trims, listing.price_eur, listing.mileage_km,
                listing.year, listing.horse_power_ch, listing.gearbox, listing.color_ext,
                listing.color_int, listing.energy, listing.location,
                listing.pub_date.isoformat() if listing.pub_date else None,
                listing.description, listing.is_pro, listing.company_name,
                listing.first_seen.isoformat() if listing.first_seen else None,
                listing.last_seen.isoformat() if listing.last_seen else None,
                int(listing.is_active),
                listing.inactive_at.isoformat() if listing.inactive_at else None
            ]
            await db.execute(
            """
            INSERT INTO listings (ad_id, title, source, href, image_url, brand,
             model, trims, price_eur, mileage_km, year, horse_power_ch, gearbox, color_ext,
             color_int, energy, location, pub_date, description, is_pro, company_name,
             first_seen, last_seen, is_active, inactive_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(ad_id) DO UPDATE SET
                title=excluded.title,
                source=excluded.source,
                href=excluded.href,
                image_url=excluded.image_url,
                brand=excluded.brand,
                model=excluded.model,
                trims=excluded.trims,
                price_eur=excluded.price_eur,
                mileage_km=excluded.mileage_km,
                year=excluded.year,
                horse_power_ch=excluded.horse_power_ch,
                gearbox=excluded.gearbox,
                color_ext=excluded.color_ext,
                color_int=excluded.color_int,
                energy=excluded.energy,
                location=excluded.location,
                pub_date=excluded.pub_date,
                description=excluded.description,
                is_pro=excluded.is_pro,
                company_name=excluded.company_name,
                last_seen=excluded.last_seen,
                is_active=excluded.is_active,
                inactive_at=excluded.inactive_at
                """,
                listing_params
            )

    @staticmethod
    async def save_many(listings: List[Listing]) -> None:
        """Sauvegarde plusieurs annonces."""
        async with DB(cfg) as db:
            listing_params_list = []
            for listing in listings:
                listing_params = (
                    listing.ad_id, listing.title, listing.source, str(listing.href), listing.image_url,
                    listing.brand, listing.model, listing.trims, listing.price_eur, listing.mileage_km,
                    listing.year, listing.horse_power_ch, listing.gearbox, listing.color_ext,
                    listing.color_int, listing.energy, listing.location,
                    listing.pub_date.isoformat() if listing.pub_date else None,
                    listing.description, listing.is_pro, listing.company_name,
                    listing.first_seen.isoformat() if listing.first_seen else None,
                    listing.last_seen.isoformat() if listing.last_seen else None,
                    int(listing.is_active),
                    listing.inactive_at.isoformat() if listing.inactive_at else None
                )
                listing_params_list.append(listing_params)
            await db.execute_many(
            """
            INSERT INTO listings (ad_id, title, source, href, image_url, brand,
             model, trims, price_eur, mileage_km, year, horse_power_ch, gearbox, color_ext,
             color_int, energy, location, pub_date, description, is_pro, company_name,
             first_seen, last_seen, is_active, inactive_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(ad_id) DO UPDATE SET
                title=excluded.title,
                source=excluded.source,
                href=excluded.href,
                image_url=excluded.image_url,
                brand=excluded.brand,
                model=excluded.model,
                trims=excluded.trims,
                price_eur=excluded.price_eur,
                mileage_km=excluded.mileage_km,
                year=excluded.year,
                horse_power_ch=excluded.horse_power_ch,
                gearbox=excluded.gearbox,
                color_ext=excluded.color_ext,
                color_int=excluded.color_int,
                energy=excluded.energy,
                location=excluded.location,
                pub_date=excluded.pub_date,
                description=excluded.description,
                is_pro=excluded.is_pro,
                company_name=excluded.company_name,
                last_seen=excluded.last_seen,
                is_active=excluded.is_active,
                inactive_at=excluded.inactive_at
                """,
                listing_params_list
            )

    @staticmethod
    async def read(listing_id: str) -> Optional[Listing]:
        """Lit une annonce depuis la base de données par son ID."""
        async with DB(cfg) as db:
            row = await db.fetch_one(
            """
            SELECT ad_id, title, source, href, image_url, brand,
                   model, trims, price_eur, mileage_km,
                   year, horse_power_ch, gearbox, color_ext,
                   color_int, energy, location, pub_date,
                   description, is_pro, company_name, first_seen, last_seen, is_active, inactive_at
                FROM listings
                WHERE ad_id = ?
                """,
                (listing_id,)
            )
            if row:
                return Listing(
                    ad_id=row["ad_id"],
                    title=row["title"],
                    source=row["source"],
                    href=row["href"],
                    image_url=row["image_url"],
                    brand=row["brand"],
                    model=row["model"],
                    trims=row["trims"],
                    price_eur=row["price_eur"],
                    mileage_km=row["mileage_km"],
                    year=row["year"],
                    horse_power_ch=row["horse_power_ch"],
                    gearbox=row["gearbox"],
                    color_ext=row["color_ext"],
                    color_int=row["color_int"],
                    energy=row["energy"],
                    location=row["location"],
                    pub_date=row["pub_date"],
                    description=row["description"],
                    is_pro=row["is_pro"],
                    company_name=row["company_name"],
                    first_seen=row["first_seen"],
                    last_seen=row["last_seen"],
                    is_active=bool(row["is_active"]),
                    inactive_at=row["inactive_at"]
                )
            return None

    @staticmethod
    async def delete(listing_id: str) -> None:
        """Supprime une annonce de la base de données par son ID."""
        async with DB(cfg) as db:
            await db.execute(
                """
                DELETE FROM listings WHERE ad_id = ?
                """,
                (listing_id,)
            )

    @staticmethod
    async def check_duplicates(ad_id: str) -> bool:
        """Vérifie si une annonce se trouve déjà dans la DB par son ad_id"""
        async with DB(cfg) as db:
            query = """
                SELECT COUNT(*) as count FROM listings WHERE ad_id = ?
            """
            result = await db.fetch_one(query, (ad_id,))
            return result['count'] > 0

    @staticmethod
    async def check_duplicates_cross_source(listing: Listing) -> bool:
        """Vérifie si une annonce similaire existe sur une autre source.
        Considère comme doublon si: brand + model + price + mileage + year + company_name identiques.
        Retourne None si doublon trouvé, sinon retourne le listing."""
        async with DB(cfg) as db:
            query = """
                SELECT COUNT(*) as count FROM listings 
                WHERE brand = ? AND model = ? AND price_eur = ? AND mileage_km = ? AND year = ? AND company_name = ?
            """
            result = await db.fetch_one(
                query, 
                (listing.brand, listing.model, listing.price_eur, listing.mileage_km, listing.year, listing.company_name)
            )
            return result['count'] > 0
        
    @staticmethod
    async def save_seen_ids(search_request_id: str, ad_ids: set[str]) -> None:
        """Sauvegarde TOUS les IDs vus (enrichis ou non) pour cette SearchRequest."""
        async with DB(cfg) as db:
            params = [(search_request_id, ad_id) for ad_id in ad_ids]
            await db.execute_many(
                """
                INSERT INTO search_seen_ad_ids (search_request_id, ad_id)
                VALUES (?, ?)
                ON CONFLICT(search_request_id, ad_id) DO NOTHING
                """,
                params
            )

    @staticmethod
    async def get_seen_ids(search_request_id: str) -> set[str]:
        """Récupère TOUS les IDs vus (enrichis ou non) du FULL run."""
        async with DB(cfg) as db:
            rows = await db.fetch_all(
                "SELECT ad_id FROM search_seen_ad_ids WHERE search_request_id = ?",
                (search_request_id,)
            )
            return {r["ad_id"] for r in rows}
           
    @staticmethod
    async def get_previous_run_ids(search_request_id: str) -> set[str]:
        """
        Récupère tous les ad_ids déjà évalués donc déjà vues pour cette SearchRequest.
        Source : match_reports (contient tous les listings évalués par le LLM, indépendamment
        du score ou de la notification).
        Utilisé pour le diff FOLLOWUP : new_ids = current_run_ids - previous_run_ids.
        Toute annonce absente de match_reports sera considérée comme nouvelle → enrichie + scorée.
        """
        async with DB(cfg) as db:
            rows = await db.fetch_all(
                "SELECT DISTINCT ad_id FROM match_reports WHERE search_request_id = ?",
                (search_request_id,)
            )
            return {r["ad_id"] for r in rows}

    @staticmethod
    async def mark_stale(search_request_id: str, active_ad_ids: set[str]) -> set[Any]:
        """
        Passe is_active=0 sur les annonces liées à cette SearchRequest
        qui ne sont pas dans active_ad_ids (absentes du dernier run → probablement vendues).
        
        Retourne le nombre d'annonces marquées stale.
        """
        async with DB(cfg) as db:
            # Récupère tous les ad_ids liés à cette search_request
            rows = await db.fetch_all(
                "SELECT ad_id FROM search_listings WHERE search_request_id = ?",
                (search_request_id,)
            )
            known_ids = {r["ad_id"] for r in rows}
            stale_ids = known_ids - active_ad_ids
            
            if not stale_ids:
                return set()
            
            # Cas où active_ad_ids est vide → tout marquer comme stale
            if not active_ad_ids:
                now = datetime.now().isoformat()
                # UPDATE direct sans NOT IN
                await db.execute(
                    """
                    UPDATE listings
                    SET is_active = 0, last_seen = ?, inactive_at = ?
                    WHERE ad_id IN (SELECT ad_id FROM search_listings WHERE search_request_id = ?)
                    AND is_active = 1
                    """,
                    (now, now, search_request_id)
                )
                return known_ids
            else:
                now = datetime.now().isoformat()
                # Construire placeholders pour les active_ad_ids
                placeholders = ",".join(["?" for _ in active_ad_ids])
                
                await db.execute(
                    f"""
                    UPDATE listings
                    SET is_active = 0, last_seen = ?, inactive_at = ?
                    WHERE ad_id IN (
                        SELECT ad_id FROM search_listings 
                        WHERE search_request_id = ?
                        AND ad_id NOT IN ({placeholders})
                    )
                    AND is_active = 1
                    """,
                    (now, now, search_request_id, *active_ad_ids)
                )
                return stale_ids

# ------------------- SearchListing Repo -------------------
class SearchListingRepo:
    @staticmethod
    async def link(search_request_id: str, listing_id: str, user_id: int) -> None:
        """Associe une annonce à une recherche et un utilisateur (table pivot)."""
        async with DB(cfg) as db:
            await db.execute(
                """
                INSERT INTO search_listings (search_request_id, ad_id, user_id)
                VALUES (?, ?, ?)
                ON CONFLICT(search_request_id, ad_id) DO NOTHING
                """,
                (search_request_id, listing_id, user_id)
            )

    @staticmethod
    async def unlink(search_request_id: str, listing_id: str, user_id: int) -> None:
        """Supprime l'association entre une annonce et une recherche."""
        async with DB(cfg) as db:
            await db.execute(
                """
                DELETE FROM search_listings WHERE search_request_id = ? AND ad_id = ? AND user_id = ?
                """,
                (search_request_id, listing_id, user_id)
            )

    @staticmethod
    async def unlink_all(search_request_id: str, user_id: int) -> None:
        """Supprime tous les liens d'une recherche pour un utilisateur en une seule requête."""
        async with DB(cfg) as db:
            await db.execute(
                """
                DELETE FROM search_listings WHERE search_request_id = ? AND user_id = ?
                """,
                (search_request_id, user_id)
            )

    @staticmethod
    async def list_listing_ids_for_search(search_request_id: str, user_id: int) -> List[str]:
        """Liste les ids d'annonces associées à une recherche."""
        async with DB(cfg) as db:
            rows = await db.fetch_all(
                """
                SELECT DISTINCT ad_id FROM search_listings WHERE search_request_id = ? AND user_id = ?
                """,
                (search_request_id, user_id)
            )
            return [row["ad_id"] for row in rows]

    @staticmethod
    async def read_results_for_search(search_request_id: str, user_id: int) -> List[dict]:
        """Retourne listings + match_reports en une seule requête JOIN."""
        async with DB(cfg) as db:
            rows = await db.fetch_all(
                """
                SELECT
                    l.ad_id, l.title, l.source, l.href, l.image_url,
                    l.brand, l.model, l.trims, l.price_eur, l.mileage_km,
                    l.year, l.horse_power_ch, l.gearbox, l.color_ext, l.color_int,
                    l.energy, l.location, l.pub_date, l.description,
                    l.is_pro, l.company_name, l.first_seen, l.last_seen,
                    l.is_active, l.inactive_at,
                    mr.score, mr.explanation, mr.market_context, mr.extracted
                FROM search_listings sl
                JOIN listings l
                    ON l.ad_id = sl.ad_id
                JOIN match_reports mr
                    ON mr.ad_id = sl.ad_id
                    AND mr.search_request_id = sl.search_request_id
                WHERE sl.search_request_id = ? AND sl.user_id = ?
                """,
                (search_request_id, user_id)
            )
            return rows

    @staticmethod
    async def list_listing_ids_for_user(user_id: int) -> List[str]:
        """Liste les ids d'annonces associées à un utilisateur."""
        async with DB(cfg) as db:
            rows = await db.fetch_all(
                """
                SELECT ad_id FROM search_listings WHERE user_id = ?
                """,
                (user_id,)
            )
            return [row["ad_id"] for row in rows]

    @staticmethod
    async def check_already_linked(search_request_id: str, listing_id: str) -> bool:
        """Vérifie si ce listing est déjà lié à cette SearchRequest."""
        async with DB(cfg) as db:
            import logging
            logging.debug(f"[DEBUG] Checking: search_request_id={repr(search_request_id)}, listing_id={repr(listing_id)}")

            result = await db.fetch_one(
                "SELECT COUNT(*) as count FROM search_listings WHERE search_request_id = ? AND ad_id = ?",
                (search_request_id, listing_id)
            )
            count = result["count"] if result else 0
            logging.debug(f"[DEBUG] check_already_linked result: {result}, count: {count}")
            return count > 0
        
    @staticmethod
    async def count_links(listing_id: str) -> int:
        """Compte combien de searches sont liées à ce listing."""
        async with DB(cfg) as db:
            result = await db.fetch_one(
                "SELECT COUNT(*) as count FROM search_listings WHERE ad_id = ?",
                (listing_id,)
            )
            return result["count"]

# ------------------- MatchReport Repo -------------------
class MatchReportRepo:
    @staticmethod
    async def save(report: MatchReport) -> None:
        """Sauvegarde les rapports de matching dans la base de données."""
        async with DB(cfg) as db:
            report_params = [
                report.ad_id, report.search_request_id, report.ad_title, 
                int(report.passed_hard_filters), report.hard_fail_reasons,
                int(report.trim_ok) if report.trim_ok is not None else None, report.score, report.explanation, report.extracted, 
                report.market_context, report.created_at.isoformat()
            ]
            await db.execute(
            """
            INSERT INTO match_reports (ad_id, search_request_id, ad_title, passed_hard_filters, hard_fail_reasons,
                                       trim_ok, score, explanation, extracted, market_context, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(ad_id, search_request_id) DO UPDATE SET
                search_request_id=excluded.search_request_id,
                ad_title=excluded.ad_title,
                passed_hard_filters=excluded.passed_hard_filters,
                hard_fail_reasons=excluded.hard_fail_reasons,
                trim_ok=excluded.trim_ok,
                score=excluded.score,
                explanation=excluded.explanation,
                extracted=excluded.extracted,
                market_context=excluded.market_context,
                created_at=excluded.created_at
                """,
                report_params
            )

    @staticmethod
    async def save_many(reports: List[MatchReport]) -> None:
        """Sauvegarde les rapports de matching dans la base de données."""
        async with DB(cfg) as db:
            report_params_list = []
            for report in reports:
                report_params = (
                    report.ad_id, report.search_request_id, report.ad_title, 
                    int(report.passed_hard_filters), report.hard_fail_reasons,
                    int(report.trim_ok) if report.trim_ok is not None else None, report.score, report.explanation, report.extracted, 
                    report.market_context, report.created_at.isoformat()
                )
                report_params_list.append(report_params)
            await db.execute_many(
            """
            INSERT INTO match_reports (ad_id, search_request_id, ad_title, passed_hard_filters, hard_fail_reasons,
                                       trim_ok, score, explanation, extracted, market_context, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(ad_id, search_request_id) DO UPDATE SET
                search_request_id=excluded.search_request_id,
                ad_title=excluded.ad_title,
                passed_hard_filters=excluded.passed_hard_filters,
                hard_fail_reasons=excluded.hard_fail_reasons,
                trim_ok=excluded.trim_ok,
                score=excluded.score,
                explanation=excluded.explanation,
                extracted=excluded.extracted,
                market_context=excluded.market_context,
                created_at=excluded.created_at
                """,
                report_params_list
            )

    @staticmethod
    async def read(ad_id: str, search_request_id: str) -> Optional[MatchReport]:
        """Lit un rapport de matching depuis la base de données par l'ID de l'annonce."""
        async with DB(cfg) as db:
            row = await db.fetch_one(
            """
            SELECT ad_id, search_request_id, ad_title, passed_hard_filters, hard_fail_reasons,
                   trim_ok, score, explanation, extracted, market_context, created_at
                FROM match_reports
                WHERE ad_id = ? AND search_request_id = ?
                """,
                (ad_id, search_request_id)
            )
            if row:
                return MatchReport(
                    ad_id=row["ad_id"],
                    search_request_id=row["search_request_id"],
                    ad_title=row["ad_title"],
                    passed_hard_filters=bool(row["passed_hard_filters"]),
                    hard_fail_reasons=row["hard_fail_reasons"],
                    trim_ok=bool(row["trim_ok"]) if row["trim_ok"] is not None else None,
                    score=row["score"],
                    explanation=row["explanation"],
                    extracted=row["extracted"],
                    market_context=row["market_context"],
                    created_at=row["created_at"]
                )
            return None

    @staticmethod
    async def delete(ad_id: str, search_request_id: str) -> None:
        """Supprime un rapport de matching de la base de données par l'ID de l'annonce."""
        async with DB(cfg) as db:
            await db.execute(
                """
                DELETE FROM match_reports WHERE ad_id = ? AND search_request_id = ?
                """,
                (ad_id, search_request_id)
            )

    @staticmethod
    async def delete_all_for_search(search_request_id: str) -> None:
        """Supprime tous les match_reports d'une recherche en une seule requête."""
        async with DB(cfg) as db:
            await db.execute(
                """
                DELETE FROM match_reports WHERE search_request_id = ?
                """,
                (search_request_id,)
            )

    @staticmethod
    async def get_comps_stats(search_request_id: str) -> dict:
        """
        Calcule les stats de marché depuis les comps (trim_ok=True) d'une SearchRequest.
        
        Retourne :
            nb_comps        : int   — volume de comps actives
            median_price    : Optional[int] — médiane des prix des comps actives
            avg_days_online : Optional[float] — tension : jours moyen en ligne des annonces passées is_active=0
        """
        async with DB(cfg) as db:
            # Comps actives pour médiane + volume
            rows = await db.fetch_all(
                """
                SELECT l.price_eur, l.pub_date, l.first_seen, l.last_seen, l.is_active
                FROM match_reports mr
                JOIN listings l ON l.ad_id = mr.ad_id
                WHERE mr.search_request_id = ?
                AND mr.trim_ok = 1
                AND l.price_eur IS NOT NULL
                """,
                (search_request_id,)
            )
            
            if not rows:
                return {"nb_comps": 0, "median_price": None, "avg_days_online": None}
            
            # Toutes les trim_ok — pas seulement is_active=1
            # is_active peut être temporairement faux (bugs passés, relist vendeur) ;
            # on veut la médiane du marché complet, cohérent avec get_all_trim_ok_with_prices.
            all_prices = [r["price_eur"] for r in rows]
            nb_comps = len(all_prices)
            median_price = statistics.median(all_prices) if all_prices else None
            
            # Tension : jours moyen en ligne des annonces marquées is_active=0 (vendues)
            sold_durations = []
            for r in rows:
                start_str = r["pub_date"] or r["first_seen"] # fallback sur first_seen si pub_date mal fetchée
                if r["is_active"] == 0 and start_str and r["last_seen"]:
                    try:
                        first = datetime.fromisoformat(start_str)
                        last = datetime.fromisoformat(r["last_seen"])
                        days = (last - first).days
                        if days >= 0:
                            sold_durations.append(days)
                    except:
                        pass
            
            avg_days_online = round(sum(sold_durations) / len(sold_durations), 1) if sold_durations else None
            
            return {
                "nb_comps": nb_comps,
                "median_price": int(median_price) if median_price else None,
                "avg_days_online": avg_days_online
            }
    @staticmethod
    async def get_all_trim_ok_with_prices(search_request_id: str) -> List[tuple]:
        """Retourne tous les (ad_id, price_eur) pour les annonces trim_ok d'une search_request.
        Utilisé pour le recalcul bulk du market_context après chaque run."""
        async with DB(cfg) as db:
            rows = await db.fetch_all(
                """
                SELECT mr.ad_id, l.price_eur
                FROM match_reports mr
                JOIN listings l ON l.ad_id = mr.ad_id
                WHERE mr.search_request_id = ?
                AND mr.trim_ok = 1
                AND l.price_eur IS NOT NULL
                """,
                (search_request_id,)
            )
            return [(row["ad_id"], row["price_eur"]) for row in rows]

    @staticmethod
    async def bulk_update_market_context(updates: List[tuple]) -> None:
        """Met à jour en masse le market_context de plusieurs MatchReports.
        
        Args:
            updates: liste de (market_context, ad_id, search_request_id)
        """
        async with DB(cfg) as db:
            await db.execute_many(
                """
                UPDATE match_reports
                SET market_context = ?
                WHERE ad_id = ? AND search_request_id = ?
                """,
                updates
            )

    @staticmethod
    async def get_top_score_full(search_request_id: str, threshold: int, n: int = 10) -> List[MatchReport]:
        """
        Récupère les top N MatchReport triés par score décroissant, avec trim_ok=True.
        
        Args:
            search_request_id: ID de la recherche
            threshold: Seuil minimum de score
            n: Nombre max de résultats
        """
        async with DB(cfg) as db:            
            query = f"""
                SELECT mr.ad_id, mr.search_request_id, mr.ad_title, mr.passed_hard_filters, 
                       mr.hard_fail_reasons, mr.trim_ok, mr.score, mr.explanation, mr.extracted, 
                       mr.market_context, mr.created_at
                FROM match_reports mr
                WHERE mr.search_request_id = ? 
                AND mr.trim_ok = 1
                AND mr.score >= ?
                ORDER BY mr.score DESC
                LIMIT ?
            """
            
            rows = await db.fetch_all(query, (search_request_id, threshold, n))
            
            return [
                MatchReport(
                    ad_id=row["ad_id"],
                    search_request_id=row["search_request_id"],
                    ad_title=row["ad_title"],
                    passed_hard_filters=bool(row["passed_hard_filters"]),
                    hard_fail_reasons=row["hard_fail_reasons"],
                    trim_ok=bool(row["trim_ok"]) if row["trim_ok"] else None,
                    score=row["score"],
                    explanation=row["explanation"],
                    extracted=row["extracted"],
                    market_context=row["market_context"],
                    created_at=row["created_at"]
                )
                for row in rows
            ]
           
    @staticmethod
    async def get_top_score_followup(search_request_id: str, threshold: int, n: int = 10, limit_to_ad_ids: Optional[set] = None) -> List[MatchReport]:
        """
        FOLLOWUP mode seulement: retourne les top N parmi les nouvelles annonces trouvées.
        
        Args:
            search_request_id: ID de la recherche
            threshold: Seuil minimum de score
            n: Nombre max de résultats
            limit_to_ad_ids: Set des nouvelles ad_id trouvées en FOLLOWUP (obligatoire).
                            Si None ou empty, délègue à get_top_score_full() (pas de nouvelles).
        
        Retourne les MatchReports des nouvelles annonces indépendamment de search_listings.
        """
        # FOLLOWUP mode: retourner seulement les nouvelles, peu importe search_listings
        async with DB(cfg) as db:
            where_clause = """
                WHERE mr.search_request_id = ? 
                  AND mr.trim_ok = 1
                  AND mr.score >= ?
            """
            params = [search_request_id, threshold]
            
            placeholders = ",".join(["?" for _ in limit_to_ad_ids])
            where_clause += f" AND mr.ad_id IN ({placeholders})"
            params.extend(list(limit_to_ad_ids))
            params.append(n)
            
            query = f"""
                SELECT mr.ad_id, mr.search_request_id, mr.ad_title, mr.passed_hard_filters, 
                       mr.hard_fail_reasons, mr.trim_ok, mr.score, mr.explanation, mr.extracted, 
                       mr.market_context, mr.created_at
                FROM match_reports mr
                {where_clause}
                ORDER BY mr.score DESC
                LIMIT ?
            """
            
            rows = await db.fetch_all(query, tuple(params))
            
            return [
                MatchReport(
                    ad_id=row["ad_id"],
                    search_request_id=row["search_request_id"],
                    ad_title=row["ad_title"],
                    passed_hard_filters=bool(row["passed_hard_filters"]),
                    hard_fail_reasons=row["hard_fail_reasons"],
                    trim_ok=bool(row["trim_ok"]) if row["trim_ok"] else None,
                    score=row["score"],
                    explanation=row["explanation"],
                    extracted=row["extracted"],
                    market_context=row["market_context"],
                    created_at=row["created_at"]
                )
                for row in rows
            ]
# ------------------- SearchRequest Repo -------------------
class SearchRequestRepo:
    @staticmethod
    async def save(filters: SearchRequest) -> None:
        """Sauvegarde ou met à jour les filtres de recherche dans la base de données."""
        async with DB(cfg) as db:
            filters_params = [
                filters.id, filters.name, filters.user_id, int(filters.is_active), filters.job_id, filters.brand, filters.model, filters.trims,
                filters.price_max_eur, filters.mileage_max_km,
                filters.year_min, filters.year_max, filters.horsepower_min,
                filters.horsepower_max, filters.gearbox, filters.color_ext,
                filters.color_int, filters.fuel, filters.countries,
                filters.must_have_text, filters.nice_to_have, filters.threshold_notify,
                int(filters.first_run_completed), filters.market_tension, filters.created_at.isoformat()
            ]
            await db.execute(
            """
            INSERT INTO search_requests (id, name, user_id, is_active, job_id, brand, model, trims,
                                        price_max_eur, mileage_max_km,
                                        year_min, year_max,
                                        horsepower_min, horsepower_max,
                                        gearbox, color_ext, color_int,
                                        fuel, countries,
                                        must_have_text, nice_to_have,
                                        threshold_notify, first_run_completed, market_tension, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name,
                user_id=excluded.user_id,
                is_active=excluded.is_active,
                job_id=excluded.job_id,
                brand=excluded.brand,
                model=excluded.model,
                trims=excluded.trims,
                price_max_eur=excluded.price_max_eur,
                mileage_max_km=excluded.mileage_max_km,
                year_min=excluded.year_min,
                year_max=excluded.year_max,
                horsepower_min=excluded.horsepower_min,
                horsepower_max=excluded.horsepower_max,
                gearbox=excluded.gearbox,
                color_ext=excluded.color_ext,
                color_int=excluded.color_int,
                fuel=excluded.fuel,
                countries=excluded.countries,
                must_have_text=excluded.must_have_text,
                nice_to_have=excluded.nice_to_have,
                threshold_notify=excluded.threshold_notify,
                first_run_completed=excluded.first_run_completed,
                market_tension=excluded.market_tension,
                created_at=excluded.created_at
                """,
                filters_params
            )

    @staticmethod
    async def read(id: str) -> Optional[SearchRequest]:
        """Lit des filtres de recherche depuis la base de données par leur ID."""
        async with DB(cfg) as db:
            row = await db.fetch_one(
            """
            SELECT id, name, user_id, is_active, job_id, brand, model, trims,
                   price_max_eur, mileage_max_km,
                   year_min, year_max,
                   horsepower_min, horsepower_max,
                   gearbox, color_ext, color_int,
                   fuel, countries,
                   must_have_text, nice_to_have, threshold_notify, first_run_completed, market_tension, created_at
                FROM search_requests
                WHERE id = ?
                """,
                (id,)
            )
            if row:
                return SearchRequest(
                    id=row["id"],
                    name=row["name"],
                    user_id=row["user_id"],
                    is_active=bool(row["is_active"]),
                    job_id=row["job_id"],
                    brand=row["brand"],
                    model=row["model"],
                    trims=row["trims"],
                    price_max_eur=row["price_max_eur"],
                    mileage_max_km=row["mileage_max_km"],
                    year_min=row["year_min"],
                    year_max=row["year_max"],
                    horsepower_min=row["horsepower_min"],
                    horsepower_max=row["horsepower_max"],
                    gearbox=row["gearbox"],
                    color_ext=row["color_ext"],
                    color_int=row["color_int"],
                    fuel=row["fuel"],
                    countries=row["countries"],
                    must_have_text=row["must_have_text"],
                    nice_to_have=row["nice_to_have"],
                    threshold_notify=row["threshold_notify"],
                    first_run_completed=bool(row["first_run_completed"]),
                    market_tension=row["market_tension"],
                    created_at=row["created_at"]
                )
            return None
    
    @staticmethod
    async def read_many(user_id: int) -> List[SearchRequest]:
        """Lit toutes les recherches d'un utilisateur."""
        async with DB(cfg) as db:
            rows = await db.fetch_all(
            """
            SELECT id, name, user_id, is_active, job_id, brand, model, trims,
                   price_max_eur, mileage_max_km,
                   year_min, year_max,
                   horsepower_min, horsepower_max,
                   gearbox, color_ext, color_int,
                   fuel, countries,
                   must_have_text, nice_to_have, threshold_notify, first_run_completed, market_tension, created_at
                FROM search_requests
                WHERE user_id = ?
                """,
                (user_id,)
            )
            return [
                SearchRequest(
                    id=row["id"],
                    name=row["name"],
                    user_id=row["user_id"],
                    is_active=bool(row["is_active"]),
                    job_id=row["job_id"],
                    brand=row["brand"],
                    model=row["model"],
                    trims=row["trims"],
                    price_max_eur=row["price_max_eur"],
                    mileage_max_km=row["mileage_max_km"],
                    year_min=row["year_min"],
                    year_max=row["year_max"],
                    horsepower_min=row["horsepower_min"],
                    horsepower_max=row["horsepower_max"],
                    gearbox=row["gearbox"],
                    color_ext=row["color_ext"],
                    color_int=row["color_int"],
                    fuel=row["fuel"],
                    countries=row["countries"],
                    must_have_text=row["must_have_text"],
                    nice_to_have=row["nice_to_have"],
                    threshold_notify=row["threshold_notify"],
                    first_run_completed=bool(row["first_run_completed"]),
                    market_tension=row["market_tension"],
                    created_at=row["created_at"]
                )
                for row in rows
            ]

    @staticmethod
    async def read_all() -> List[SearchRequest]:
        """Lit TOUTES les recherches (admin only)."""
        async with DB(cfg) as db:
            rows = await db.fetch_all(
            """
            SELECT id, name, user_id, is_active, job_id, brand, model, trims,
                   price_max_eur, mileage_max_km,
                   year_min, year_max,
                   horsepower_min, horsepower_max,
                   gearbox, color_ext, color_int,
                   fuel, countries,
                   must_have_text, nice_to_have, threshold_notify, first_run_completed, market_tension, created_at
                FROM search_requests
                ORDER BY created_at DESC
                """
            )
            return [
                SearchRequest(
                    id=row["id"],
                    name=row["name"],
                    user_id=row["user_id"],
                    is_active=bool(row["is_active"]),
                    job_id=row["job_id"],
                    brand=row["brand"],
                    model=row["model"],
                    trims=row["trims"],
                    price_max_eur=row["price_max_eur"],
                    mileage_max_km=row["mileage_max_km"],
                    year_min=row["year_min"],
                    year_max=row["year_max"],
                    horsepower_min=row["horsepower_min"],
                    horsepower_max=row["horsepower_max"],
                    gearbox=row["gearbox"],
                    color_ext=row["color_ext"],
                    color_int=row["color_int"],
                    fuel=row["fuel"],
                    countries=row["countries"],
                    must_have_text=row["must_have_text"],
                    nice_to_have=row["nice_to_have"],
                    threshold_notify=row["threshold_notify"],
                    first_run_completed=bool(row["first_run_completed"]),
                    market_tension=row["market_tension"],
                    created_at=row["created_at"]
                )
                for row in rows
            ]

    @staticmethod
    async def read_many_active(user_id: int = None) -> List[SearchRequest]:
        """Lit toutes les recherches actives (optionnellement filtrées par user_id)."""
        async with DB(cfg) as db:
            if user_id is not None:
                rows = await db.fetch_all(
                """
                SELECT id, name, user_id, is_active, job_id, brand, model, trims,
                       price_max_eur, mileage_max_km,
                       year_min, year_max,
                       horsepower_min, horsepower_max,
                       gearbox, color_ext, color_int,
                       fuel, countries,
                       must_have_text, nice_to_have, threshold_notify, first_run_completed, market_tension, created_at
                    FROM search_requests
                    WHERE user_id = ? AND is_active = 1
                    """,
                    (user_id,)
                )
            else:
                # Toutes les recherches actives (pour le scheduler)
                rows = await db.fetch_all(
                    """
                    SELECT id, name, user_id, is_active, job_id, brand, model, trims,
                           price_max_eur, mileage_max_km,
                           year_min, year_max,
                           horsepower_min, horsepower_max,
                           gearbox, color_ext, color_int,
                           fuel, countries,
                           must_have_text, nice_to_have, threshold_notify, first_run_completed, market_tension, created_at
                    FROM search_requests
                    WHERE is_active = 1
                    """
                )
            
            return [
                SearchRequest(
                    id=row["id"],
                    name=row["name"],
                    user_id=row["user_id"],
                    is_active=bool(row["is_active"]),
                    job_id=row["job_id"],
                    brand=row["brand"],
                    model=row["model"],
                    trims=row["trims"],
                    price_max_eur=row["price_max_eur"],
                    mileage_max_km=row["mileage_max_km"],
                    year_min=row["year_min"],
                    year_max=row["year_max"],
                    horsepower_min=row["horsepower_min"],
                    horsepower_max=row["horsepower_max"],
                    gearbox=row["gearbox"],
                    color_ext=row["color_ext"],
                    color_int=row["color_int"],
                    fuel=row["fuel"],
                    countries=row["countries"],
                    must_have_text=row["must_have_text"],
                    nice_to_have=row["nice_to_have"],
                    threshold_notify=row["threshold_notify"],
                    first_run_completed=bool(row["first_run_completed"]),
                    market_tension=row["market_tension"],
                    created_at=row["created_at"]
                )
                for row in rows
            ]

    @staticmethod
    async def update_market_tension(search_request_id: str, market_tension: str) -> None:
        """Met à jour uniquement la colonne market_tension.
        Méthode dédiée pour éviter de declencher le reset de first_run_completed
        qu'impose la méthode update() générique."""
        async with DB(cfg) as db:
            await db.execute(
                "UPDATE search_requests SET market_tension = ? WHERE id = ?",
                (market_tension, search_request_id)
            )

    @staticmethod
    async def update(id: str, updated_fields: dict) -> None:
        """Met à jour des filtres de recherche dans la base de données.
        Accepte un dict des champs à modifier (None = mise à null explicite).
        Force first_run_completed=False à chaque update."""
        async with DB(cfg) as db:
            # Construire dynamiquement la requête UPDATE à partir du dict de champs fournis
            fields = []
            params = []
            protected = {"id", "user_id"}
            for field, value in updated_fields.items():
                if field in SearchRequest.model_fields and field not in protected:
                    fields.append(f"{field} = ?")
                    if isinstance(value, bool):
                        value = int(value)  # Convertir les booléens en int pour la DB
                    elif isinstance(value, datetime):
                        value = value.isoformat()  # Convertir les datetimes en string ISO
                    params.append(value)
            
            # Forcer first_run_completed=False à chaque update
            fields.append("first_run_completed = ?")
            params.append(0)
            
            if not fields:
                return  # Rien à mettre à jour
            params.append(id)
            query = f"UPDATE search_requests SET {', '.join(fields)} WHERE id = ?"
            await db.execute(query, tuple(params))

    @staticmethod
    async def delete(id: str) -> None:
        """Supprime des filtres de recherche de la base de données par leur ID."""
        async with DB(cfg) as db:
            await db.execute(
                """
                DELETE FROM search_requests WHERE id = ?
                """,
                (id,)
            )

# ------------------- ScrapingJob Repo -------------------
class ScrapingJobRepo:
    @staticmethod
    async def save(job: ScrapingJob) -> None:
        """Sauvegarde un job de scraping dans la base de données."""
        async with DB(cfg) as db:
            job_params = [
                job.job_id, job.search_request_id, job.source, job.status,
                job.started_at.isoformat() if job.started_at else None,
                job.completed_at.isoformat() if job.completed_at else None,
                job.error_message
            ]
            await db.execute(
                """
                INSERT INTO scraping_job (job_id, search_request_id, source, status, started_at, completed_at, error_message)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    search_request_id=excluded.search_request_id,
                    source=excluded.source,
                    status=excluded.status,
                    started_at=excluded.started_at,
                    completed_at=excluded.completed_at,
                    error_message=excluded.error_message
                """,
                job_params
            )

    @staticmethod
    async def update_status(job_id: str, status: str, started_at: Optional[datetime] = None, 
                           completed_at: Optional[datetime] = None, error_message: Optional[str] = None) -> None:
        """Met à jour le statut d'un job de scraping."""
        async with DB(cfg) as db:
            fields = ["status = ?"]
            params = [status]
            
            if started_at is not None:
                fields.append("started_at = ?")
                params.append(started_at.isoformat())
            
            if completed_at is not None:
                fields.append("completed_at = ?")
                params.append(completed_at.isoformat())
            
            if error_message is not None:
                fields.append("error_message = ?")
                params.append(error_message)
            
            params.append(job_id)
            query = f"UPDATE scraping_job SET {', '.join(fields)} WHERE job_id = ?"
            await db.execute(query, tuple(params))

    @staticmethod
    async def read(job_id: str) -> Optional[ScrapingJob]:
        """Lit un job de scraping par son ID."""
        async with DB(cfg) as db:
            row = await db.fetch_one(
                """
                SELECT job_id, search_request_id, source, status, started_at, completed_at, error_message
                FROM scraping_job
                WHERE job_id = ?
                """,
                (job_id,)
            )
            if row:
                return ScrapingJob(
                    job_id=row["job_id"],
                    search_request_id=row["search_request_id"],
                    source=row["source"],
                    status=row["status"],
                    started_at=row["started_at"],
                    completed_at=row["completed_at"],
                    error_message=row["error_message"]
                )
            return None

    @staticmethod
    async def read_many(search_request_id: str) -> List[ScrapingJob]:
        """Lit tous les jobs associés à une recherche."""
        async with DB(cfg) as db:
            rows = await db.fetch_all(
                """
                SELECT job_id, search_request_id, source, status, started_at, completed_at, error_message
                FROM scraping_job
                WHERE search_request_id = ?
                ORDER BY started_at DESC
                """,
                (search_request_id,)
            )
            return [
                ScrapingJob(
                    job_id=row["job_id"],
                    search_request_id=row["search_request_id"],
                    source=row["source"],
                    status=row["status"],
                    started_at=row["started_at"],
                    completed_at=row["completed_at"],
                    error_message=row["error_message"]
                )
                for row in rows
            ]

    @staticmethod
    async def read_many_by_status(status: str, search_request_id: Optional[str] = None) -> List[ScrapingJob]:
        """Lit tous les jobs avec un statut donné (optionnellement filtrés par search_request_id)."""
        async with DB(cfg) as db:
            if search_request_id:
                rows = await db.fetch_all(
                    """
                    SELECT job_id, search_request_id, source, status, started_at, completed_at, error_message
                    FROM scraping_job
                    WHERE status = ? AND search_request_id = ?
                    ORDER BY started_at DESC
                    """,
                    (status, search_request_id)
                )
            else:
                rows = await db.fetch_all(
                    """
                    SELECT job_id, search_request_id, source, status, started_at, completed_at, error_message
                    FROM scraping_job
                    WHERE status = ?
                    ORDER BY started_at DESC
                    """,
                    (status,)
                )
            
            return [
                ScrapingJob(
                    job_id=row["job_id"],
                    search_request_id=row["search_request_id"],
                    source=row["source"],
                    status=row["status"],
                    started_at=row["started_at"],
                    completed_at=row["completed_at"],
                    error_message=row["error_message"]
                )
                for row in rows
            ]

    @staticmethod
    async def delete(job_id: str) -> None:
        """Supprime un job de scraping par son ID."""
        async with DB(cfg) as db:
            await db.execute(
                """
                DELETE FROM scraping_job WHERE job_id = ?
                """,
                (job_id,)
            )

    @staticmethod
    async def find_by_status_first(status: str) -> Optional[ScrapingJob]:
        """Retourne le premier job avec le status donné (FIFO)"""
        async with DB(cfg) as db:
            row = await db.fetch_one(
                "SELECT job_id, search_request_id, source, status, started_at, completed_at, error_message, claimed_by, retry_count FROM scraping_job WHERE status = ? ORDER BY created_at ASC LIMIT 1",
                (status,)
            )
            if row:
                return ScrapingJob(
                    job_id=row["job_id"],
                    search_request_id=row["search_request_id"],
                    source=row["source"],
                    status=row["status"],
                    started_at=row["started_at"],
                    completed_at=row["completed_at"],
                    error_message=row["error_message"],
                    claimed_by=row["claimed_by"],
                    retry_count=row["retry_count"] or 0
                )
            return None
    
    @staticmethod
    async def find_by_status(status: str) -> List[ScrapingJob]:
        """Retourne tous les jobs avec le status donné"""
        async with DB(cfg) as db:
            rows = await db.fetch_all(
                "SELECT job_id, search_request_id, source, status, started_at, completed_at, error_message, claimed_by, retry_count FROM scraping_job WHERE status = ? ORDER BY created_at ASC",
                (status,)
            )
            return [
                ScrapingJob(
                    job_id=row["job_id"],
                    search_request_id=row["search_request_id"],
                    source=row["source"],
                    status=row["status"],
                    started_at=row["started_at"],
                    completed_at=row["completed_at"],
                    error_message=row["error_message"],
                    claimed_by=row["claimed_by"],
                    retry_count=row["retry_count"] or 0
                )
                for row in rows
            ]
    
    @staticmethod
    async def find_by_search(search_request_id: str) -> Optional[ScrapingJob]:
        """Retourne le dernier job pour une SearchRequest"""
        async with DB(cfg) as db:
            row = await db.fetch_one(
                "SELECT job_id, search_request_id, source, status, started_at, completed_at, error_message, claimed_by, retry_count FROM scraping_job WHERE search_request_id = ? ORDER BY created_at DESC LIMIT 1",
                (search_request_id,)
            )
            if row:
                return ScrapingJob(
                    job_id=row["job_id"],
                    search_request_id=row["search_request_id"],
                    source=row["source"],
                    status=row["status"],
                    started_at=row["started_at"],
                    completed_at=row["completed_at"],
                    error_message=row["error_message"]
                )
            return None
    
    @staticmethod
    async def count_by_status(status: str) -> int:
        """Compte les jobs avec le status donné"""
        async with DB(cfg) as db:
            result = await db.fetch_one(
                "SELECT COUNT(*) as cnt FROM scraping_job WHERE status = ?",
                (status,)
            )
            return result["cnt"] if result else 0
    
    @staticmethod
    async def count_recent(status: str, hours: int = 24) -> int:
        """Compte les jobs complétés dans les N dernières heures"""
        async with DB(cfg) as db:
            if cfg.DB_BACKEND == "sqlite":
                # SQLite
                result = await db.fetch_one(
                    "SELECT COUNT(*) as cnt FROM scraping_job WHERE status = ? AND completed_at > datetime('now', '-' || ? || ' hours')",
                    (status, hours)
                )
            else:
                # PostgreSQL - cast TEXT to timestamp for comparison
                result = await db.fetch_one(
                    "SELECT COUNT(*) as cnt FROM scraping_job WHERE status = ? AND completed_at::timestamp > NOW() - MAKE_INTERVAL(hours => ?)",
                    (status, hours)
                )
            return result["cnt"] if result else 0

    @staticmethod
    async def find_stalled_jobs(stalled_minutes: int = 5) -> List[ScrapingJob]:
        """Retourne les jobs 'running' depuis >N minutes (crash detection)"""
        async with DB(cfg) as db:
            if cfg.DB_BACKEND == "sqlite":
                # SQLite
                rows = await db.fetch_all(
                    "SELECT job_id, search_request_id, source, status, started_at, completed_at, error_message, claimed_by, retry_count FROM scraping_job WHERE status = 'running' AND datetime(started_at) < datetime('now', '-' || ? || ' minutes')",
                    (stalled_minutes,)
                )
            else:
                # PostgreSQL - cast TEXT to timestamp for comparison
                rows = await db.fetch_all(
                    "SELECT job_id, search_request_id, source, status, started_at, completed_at, error_message, claimed_by, retry_count FROM scraping_job WHERE status = 'running' AND started_at::timestamp < NOW() - MAKE_INTERVAL(minutes => ?)",
                    (stalled_minutes,)
                )
            return [
                ScrapingJob(
                    job_id=row["job_id"],
                    search_request_id=row["search_request_id"],
                    source=row["source"],
                    status=row["status"],
                    started_at=row["started_at"],
                    completed_at=row["completed_at"],
                    error_message=row["error_message"]
                )
                for row in rows
            ]
    
    @staticmethod
    async def update(job_id: str, updated_fields: dict) -> None:
        """Met à jour les champs d'un job"""
        async with DB(cfg) as db:
            fields = []
            params = []
            
            field_mapping = {
                "status": "status",
                "claimed_by": "claimed_by",
                "started_at": "started_at",
                "completed_at": "completed_at",
                "error_message": "error_message",
                "retry_count": "retry_count"
            }
            
            for field, value in updated_fields.items():
                if field not in field_mapping:
                    continue
                
                sql_field = field_mapping[field]
                fields.append(f"{sql_field} = ?")
                
                if field in ["started_at", "completed_at"] and value:
                    if hasattr(value, 'isoformat'):
                        value = value.isoformat()
                params.append(value)
            
            if not fields:
                return
            
            params.append(job_id)
            query = f"UPDATE scraping_job SET {', '.join(fields)} WHERE job_id = ?"
            await db.execute(query, tuple(params))


