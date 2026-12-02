import asyncio, json, os, tracemalloc, logging, sqlite3
from pipeline.stats import build_listing_context_str, build_market_tension_str
from scrapers.leboncoin import LeboncoinScraper
from scrapers.lacentrale import LacentraleScraper
from scrapers.autoscout24 import Autoscout24Scraper
from domain.models import *
import sys, time
import faulthandler, signal
import pipeline.matcher as matcher
from core.settings import Settings
from storage.db import DB
from storage.repo import *
from datetime import datetime as dt
from zoneinfo import ZoneInfo
from pipeline.emailNotify import build_email

# cfg = Settings()

logger = logging.getLogger(__name__)

# Dump automatique de toutes les stacks toutes les 30 secondes
# faulthandler.enable()  # active le module
# faulthandler.dump_traceback_later(30, repeat=True, file=sys.stderr)


def _get_scrapers():
    """Retourne la liste des scrapers actifs selon ACTIVE_SOURCES."""
    active_names = [s.strip().lower() for s in cfg.ACTIVE_SOURCES.split(",")]
    scrapers = []
    
    if "leboncoin" in active_names:
        scrapers.append(LeboncoinScraper())
    if "lacentrale" in active_names:
        scrapers.append(LacentraleScraper())
    if "autoscout24" in active_names:
        scrapers.append(Autoscout24Scraper())
    
    if not scrapers:
        raise ValueError(f"No active scrapers configured. ACTIVE_SOURCES={cfg.ACTIVE_SOURCES}")
    
    return scrapers


async def consume_scraper(scraper, query, job_id: str, semaphore, known_ids=None):
    """
    Pipeline producteur/consommateur : scrape → match → save pour chaque annonce.

    Args:
        known_ids: Si fourni (set), le scraper enrichit seulement les annonces
                   NON présentes dans ce set (FOLLOWUP single-pass).
                   Si None, comportement FULL (toutes les annonces enrichies).
    """
    count_processed = 0
    count_notified = 0
    count_abandoned = 0
    active_ad_ids: set[str] = set()

    async for listing in scraper.search(query, job_id=job_id, known_ids=known_ids):
        async with semaphore:  # limite la concurrence sur les sauvegardes DB
            try:
                # Sauvegarder / mettre à jour l'annonce (last_seen, price, etc.)
                is_duplicate = await ListingRepo.check_duplicates_cross_source(listing)
                if is_duplicate:
                    logging.info(f"[SKIP] Annonce {listing.ad_id} est un doublon cross-source")
                    continue

                await ListingRepo.save(listing)

                # Évaluer l'annonce (toujours — pour comps + trim_ok)
                match_report = matcher.evaluate_listing(listing, query)

                count_processed += 1

                # Sauvegarder le match_report toujours — même trim_ok=False
                # → mémorise l'annonce comme "vue" pour éviter re-enrichissement en FOLLOWUP
                await MatchReportRepo.save(match_report)

                if match_report.trim_ok:
                    logging.info(
                        f"✅ {scraper.name}: {listing.ad_id} | {listing.title[:50]} | "
                        f"Score: {match_report.score}% | Passed: {match_report.passed_hard_filters} | trim_ok: {match_report.trim_ok}"
                    )
                    active_ad_ids.add(listing.ad_id)

                    # Notification si trim_ok et score suffisant
                    if match_report.score >= query.threshold_notify:
                        already_notified = await SearchListingRepo.check_already_linked(query.id, listing.ad_id)
                        logging.debug(f"[DEBUG] check_already_linked({query.id}, {listing.ad_id}) = {already_notified}")

                        if already_notified:
                            logging.info(f"[SKIP NOTIF] Déjà notifié run précédent: {listing.ad_id}")
                            continue
                        else:
                            count_notified += 1
                            logging.info(
                                f"🔔 NOTIFICATION: annonce {listing.ad_id} (score {match_report.score}% >= {query.threshold_notify}%)"
                            )
                            await SearchListingRepo.link(query.id, listing.ad_id, query.user_id)
                            logging.info(f"✅ SearchListing créé pour user {query.user_id}, search {query.id}, listing {listing.ad_id}")

            except Exception as e:
                logging.error(f"❌ Erreur traitement annonce {listing.ad_id}: {e}", exc_info=True)

    if hasattr(scraper, 'abandoned_count'):
        count_abandoned = scraper.abandoned_count

    logging.info(
        f"🏁 {scraper.name} terminé: {count_processed} annonces traitées, "
        f"{count_notified} notifications générées, {count_abandoned} annonces abandonnées"
    )
    return count_processed, count_notified, count_abandoned, active_ad_ids


async def _refresh_all_market_stats(search_request: SearchRequest) -> None:
    """
    Recalcule les stats marché après chaque run et met à jour :
      - market_tension sur la SearchRequest (signal global)
      - market_context sur TOUTES les annonces trim_ok de la search (pas seulement le top-10)

    Doit être appelé après mark_stale pour que les annonces vendues soient déjà marquées
    is_active=0 et contribuent au calcul de avg_days_online.
    """
    stats = await MatchReportRepo.get_comps_stats(search_request.id)
    logging.info(
        f"📊 Stats globales: {stats['nb_comps']} comps actives, "
        f"médiane {stats['median_price']}€, ~{stats['avg_days_online']}j en ligne"
    )

    # 1) Mettre à jour la tension marché globale sur la SearchRequest
    tension_text = build_market_tension_str(stats)
    await SearchRequestRepo.update_market_tension(search_request.id, tension_text)
    logging.info(f"📈 Tension marché mise à jour: {tension_text}")

    # 2) Recalculer le market_context pour TOUTES les annonces trim_ok
    pairs = await MatchReportRepo.get_all_trim_ok_with_prices(search_request.id)
    if pairs:
        updates = [
            (build_listing_context_str(price, stats), ad_id, search_request.id)
            for ad_id, price in pairs
        ]
        await MatchReportRepo.bulk_update_market_context(updates)
        logging.info(f"🔄 market_context mis à jour pour {len(updates)} annonces trim_ok")
    else:
        logging.info("ℹ️ Aucune annonce trim_ok — market_context non mis à jour")


async def _run_full_workflow(
    search_request: SearchRequest,
    job_id: str,
    user_email: str,
    semaphore: asyncio.Semaphore,
    cfg: Settings
) -> None:
    """
    Workflow FULL (Run 1) : scraping complet + LLM-scoring + email.
    Set first_run_completed=True à la fin (via save() pour bypass l'auto-reset de update()).
    """
    logging.info("🚀 Démarrage FULL workflow (Run 1)...")
    if cfg.MAX_LISTINGS_LIMIT:
        logging.info(f"Limite d'annonces(s) fixée à {cfg.MAX_LISTINGS_LIMIT}")
    else:
        logging.info("Aucune limite d'annonces fixée, recherche complète activée")
    scrapers = _get_scrapers()

    for scraper in scrapers:
        logging.info(
            f"{scraper.name} | Scraper concurrency: {scraper.max_concurrency}, "
            f"Batch size: {scraper.size_of_batch}"
        )

    tasks = [consume_scraper(scraper, search_request, job_id, semaphore) for scraper in scrapers]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    total_processed = 0
    total_notified = 0
    total_abandoned = 0
    all_seen_ad_ids: set[str] = set()
    all_active_ad_ids: set[str] = set()

    for i, result in enumerate(results):
        if isinstance(result, Exception):
            logging.error(f"❌ Scraper {scrapers[i].name} a échoué: {result}")
        else:
            processed, notified, abandoned, active_ad_ids = result
            total_processed += processed
            total_notified += notified
            total_abandoned += abandoned
            all_active_ad_ids.update(active_ad_ids)
            all_seen_ad_ids.update(scrapers[i].enriched_ids)

    await ListingRepo.save_seen_ids(search_request.id, all_seen_ad_ids) # tous les vus, pas seulement les enrichis
    logging.info(f"💾 {len(all_seen_ad_ids)} IDs vus sauvegardés pour FOLLOWUP")

    stale_ids = await ListingRepo.mark_stale(search_request.id, all_active_ad_ids)
    logging.info(f"🔖 {len(stale_ids)} annonces marquées inactives (stale) pour SearchRequest {search_request.id} : {list(stale_ids)}")

    await _refresh_all_market_stats(search_request)

    # Re-lire search_request pour avoir market_tension à jour
    search_request = await SearchRequestRepo.read(search_request.id)

    top_reports = await MatchReportRepo.get_top_score_full(search_request.id, search_request.threshold_notify, n=10)
    logging.info(f"📊 Top reports email : {len(top_reports)}")

    if not top_reports:
        logging.info("✅ Aucun nouveau listing qualifié — Run FULL terminé sans email")
        return
    
    email_data = []
    for match_report in top_reports:
        listing = await ListingRepo.read(match_report.ad_id)
        email_data.append((listing, match_report))

    # Email avec 10 tuples seulement
    if email_data:
        await build_email(user_email, email_data, search_request.name, market_tension=search_request.market_tension)
        logging.info(f"✅ Email envoyé avec {len(email_data)} annonces.")

    if total_processed == 0:
        logging.warning("⚠️ Aucune annonce traitée en FULL workflow.")
    else:
        logging.info(
            f"✅ FULL terminé : {total_processed} traitées, {total_notified} pertinentes, "
            f"{total_abandoned} abandonnées"
        )

    # Marquer le premier run comme complété — utiliser save() et non update()
    # car update() force first_run_completed=False (reset automatique voulu pour les modifs utilisateur)
    search_request.first_run_completed = True
    await SearchRequestRepo.save(search_request)
    logging.info(f"✅ first_run_completed=True sauvegardé pour SearchRequest {search_request.id}")


async def _run_followup_workflow(
    search_request: SearchRequest,
    job_id: str,
    user_email: str,
    semaphore: asyncio.Semaphore,
    cfg: Settings
) -> None:
    """
    Workflow FOLLOWUP (Run 2+) : single-pass — une seule requête HTTP par page.
    Pour chaque page LBC :
      - Tous les IDs vus sont accumulés dans scraper.current_run_ids (pour mark_stale)
      - Seules les annonces NON présentes dans known_ids sont enrichies (LLM)
    Coût : même nombre de credits pages que le FULL, mais LLM seulement sur les nouvelles.
    """
    logging.info("⚡ Démarrage FOLLOWUP workflow (Run 2+) — single-pass...")
    if cfg.MAX_LISTINGS_LIMIT:
        logging.info(f"Limite d'annonces(s) fixée à {cfg.MAX_LISTINGS_LIMIT}")
    else:
        logging.info("Aucune limite d'annonces fixée, recherche complète activée")
    scrapers = _get_scrapers()

    # Récupérer les IDs déjà connus AVANT de scraper
    known_ids = await ListingRepo.get_seen_ids(search_request.id)
    logging.info(f"🔍 FOLLOWUP : {len(known_ids)} IDs déjà vus en base (lors du FULL run)")

    # Single-pass : scrape + diff + enrichissement en une seule passe par page
    tasks = [
        consume_scraper(scraper, search_request, job_id, semaphore, known_ids=known_ids)
        for scraper in scrapers
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    total_processed = 0
    total_notified = 0
    total_abandoned = 0
    current_run_ids: set[str] = set()       # tous les vus → mark_stale
    current_enriched_ids: set[str] = set()  # enrichis seulement → save_seen_ids + new_ad_ids

    for i, result in enumerate(results):
        if isinstance(result, Exception):
            logging.error(f"❌ Scraper {scrapers[i].name} a échoué: {result}", exc_info=result)
        else:
            processed, notified, abandoned, active_ad_ids = result
            total_processed += processed
            total_notified += notified
            total_abandoned += abandoned
            current_run_ids.update(scrapers[i].current_run_ids)
            current_enriched_ids.update(scrapers[i].enriched_ids)

    new_count = len(current_enriched_ids - known_ids)
    logging.info(
        f"📋 FOLLOWUP terminé : {len(current_run_ids)} IDs vus, {len(current_enriched_ids)} enrichis, "
        f"{new_count} nouveaux, {total_processed} traités"
    )

    stale_ids = await ListingRepo.mark_stale(search_request.id, current_run_ids)
    logging.info(f"🔖 {len(stale_ids)} annonces marquées stale pour SearchRequest {search_request.id} : {list(stale_ids)}")

    await ListingRepo.save_seen_ids(search_request.id, current_enriched_ids)

    await _refresh_all_market_stats(search_request)

    # Re-lire search_request pour avoir market_tension à jour
    search_request = await SearchRequestRepo.read(search_request.id)

    # ✅ En FOLLOWUP, récupérer top 10 seulement parmi les NOUVELLES trouvées cette run
    new_ad_ids = current_enriched_ids - known_ids
    logging.info(f"📊 Nouvelles annonces enrichies dans cette run: {len(new_ad_ids)}")
    

    top_reports = await MatchReportRepo.get_top_score_followup(search_request.id, search_request.threshold_notify, n=10, limit_to_ad_ids=new_ad_ids) if new_ad_ids else None

    if not top_reports:
        logging.info("✅ Aucun nouveau listing qualifié — FOLLOWUP terminé sans email")
        return

    # ✅ Construction de l'email avec top 10 seulement
    email_data = []
    for match_report in top_reports:
        listing = await ListingRepo.read(match_report.ad_id)
        email_data.append((listing, match_report))
    
    if email_data:
        await build_email(user_email, email_data, search_request.name, market_tension=search_request.market_tension)
        logging.info(f"✅ Email envoyé avec {len(email_data)} annonces.")

    logging.info(
        f"✅ FOLLOWUP : {total_processed} nouvelles enrichies, {total_notified} pertinentes, "
        f"{total_abandoned} abandonnées"
    )

# for proto
async def launch_scrapers_streaming(query: SearchRequest, job_id: str, max_db_concurrency: int = 5):
    """
    [Compatibilité] Lance le workflow FULL en mode streaming.
    Délégue à _run_full_workflow sans post-processing (mark_stale, stats, email sont internes).
    Utilisé par les prototypes et tests existants.
    """
    logging.info("🚀 Démarrage scrapers en mode streaming (producteur/consommateur)...")
    semaphore = asyncio.Semaphore(max_db_concurrency)
    scrapers = _get_scrapers()

    tasks = [consume_scraper(scraper, query, job_id, semaphore) for scraper in scrapers]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    total_processed = 0
    total_notified = 0
    total_abandoned = 0
    all_active_ad_ids: set[str] = set()

    for i, result in enumerate(results):
        if isinstance(result, Exception):
            logging.error(f"❌ Scraper {scrapers[i].name} a échoué: {result}", exc_info=result)
        else:
            processed, notified, abandoned, active_ad_ids = result
            total_processed += processed
            total_notified += notified
            total_abandoned += abandoned
            all_active_ad_ids.update(active_ad_ids)

    logging.info(
        f"✅ TOTAL: {total_processed} annonces traitées, {total_notified} notifications générées, "
        f"{total_abandoned} annonces abandonnées"
    )
    return total_processed, total_notified, total_abandoned, all_active_ad_ids


async def run_job_once(user_email: str, job_id: str, search_request: SearchRequest, cfg = Settings()):
    """
    Lance un job de scraping avec gestion des timeouts et erreurs.
    Orchestre FULL (Run 1, first_run_completed=False) vs FOLLOWUP (Run 2+, first_run_completed=True).
    Met à jour le statut du job dans la DB à chaque étape.
    """
    start = time.perf_counter()
    job = await ScrapingJobRepo.read(job_id)
    if not job:
        logging.error(f"❌ Job non trouvé: {job_id}")
        return

    job.status = "running"
    job.started_at = dt.now(tz=ZoneInfo("UTC"))
    await ScrapingJobRepo.save(job)
    logging.info(f"🏃 Job {job_id} status : running")

    db_semaphore = asyncio.Semaphore(10)
    timeout_seconds = getattr(cfg, 'JOB_TIMEOUT_SECONDS', 3500)

    try:
        if not search_request.first_run_completed:
            logging.info(f"🚀 Run 1 (FULL) pour SearchRequest {search_request.id} - {search_request.name}")
            await asyncio.wait_for(
                _run_full_workflow(search_request, job_id, user_email, db_semaphore, cfg),
                timeout=timeout_seconds
            )
        else:
            logging.info(f"⚡ Run 2+ (FOLLOWUP) pour SearchRequest {search_request.id} - {search_request.name}")
            await asyncio.wait_for(
                _run_followup_workflow(search_request, job_id, user_email, db_semaphore, cfg),
                timeout=timeout_seconds
            )

        end = time.perf_counter()
        elapsed = end - start

        job.status = "completed"
        job.completed_at = dt.now(tz=ZoneInfo("UTC"))
        await ScrapingJobRepo.save(job)
        logging.info(f"✅ Job {job_id} terminé avec succès | ⏱️ {elapsed:.2f}s")

    except asyncio.TimeoutError:
        logging.error(f"⏱️ TIMEOUT: Job {job_id} a dépassé le délai limite ({timeout_seconds}s)")
        end = time.perf_counter()
        elapsed = end - start

        job.status = "failed"
        job.completed_at = dt.now(tz=ZoneInfo("UTC"))
        job.error_message = f"Job timeout after {timeout_seconds}s ({elapsed:.2f}s elapsed)"
        await ScrapingJobRepo.save(job)

    except Exception as e:
        logging.error(f"❌ ERREUR: Job {job_id} a échoué: {e}", exc_info=True)
        end = time.perf_counter()
        elapsed = end - start

        job.status = "failed"
        job.completed_at = dt.now(tz=ZoneInfo("UTC"))
        job.error_message = str(e)
        await ScrapingJobRepo.save(job)