import logging
import aiosmtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from core.settings import Settings
from domain.models import MatchReport, SearchRequest
from pipeline.email_templates import get_search_alert_email
from schemas.listing import ListingResponse

cfg = Settings()
logger = logging.getLogger(__name__)

async def send_email(to_email: str, subject: str, body: str, html_body: str = None):
    """
    Envoie un email via SMTP.
    
    Args:
        to_email: Adresse email du destinataire
        subject: Sujet de l'email
        body: Contenu en texte brut
        html_body: Contenu en HTML (optionnel)
    """
    message = MIMEMultipart("alternative")
    message["Subject"] = subject
    message["From"] = cfg.SMTP_FROM_EMAIL
    message["To"] = to_email
    
    # Ajouter le texte brut
    message.attach(MIMEText(body, "plain"))
    
    # Ajouter le HTML si fourni
    if html_body:
        message.attach(MIMEText(html_body, "html"))
    
    async with aiosmtplib.SMTP(
        hostname=cfg.SMTP_HOST,
        port=cfg.SMTP_PORT,
        use_tls=cfg.SMTP_USE_TLS and cfg.SMTP_PORT == 465,
        start_tls=cfg.SMTP_USE_TLS and cfg.SMTP_PORT != 465,
    ) as smtp:
        await smtp.login(cfg.SMTP_USERNAME, cfg.SMTP_PASSWORD)
        await smtp.send_message(message)

async def build_email(to_email: str, listings:list[tuple[ListingResponse, MatchReport]], search_request_name: str, market_tension: str = None):
    """Construit le contenu de l'email à partir des listings et de la SearchRequest et l'envoie."""
    # Générer l'email avec toutes les annonces
    logging.debug(f"[BUILD_EMAIL] Reçu {len(listings)} listings")
    for idx, item in enumerate(listings):
        logging.debug(f"[BUILD_EMAIL] Item {idx}: type={type(item)}, len={len(item) if isinstance(item, tuple) else 'N/A'}")
        if isinstance(item, tuple) and len(item) == 2:
            listing, match_report = item
            score=match_report.score if match_report else 'N/A'
            logging.debug(f"[BUILD_EMAIL] Item {idx}: listing type={type(listing)}, score={score}")
    
    html, text = get_search_alert_email(
        search_name=search_request_name,
        listings=listings,
        market_tension=market_tension,
        frontend_url=cfg.FRONTEND_URL
    )
    
    plus = '+' if len(listings) == 10 else '' #SOLUTION TACTIQUE POUR DIRE QU'IL PEUT Y EN AVOIR PLUS QUE 10 DANS LA BASE
    # Envoyer l'email
    await send_email(
        to_email=to_email,
        subject=f"Alerte: {len(listings)}{plus} nouvelles annonces pour la recherche '{search_request_name}'",
        body=text,
        html_body=html
    )
    logger.info(f"✅ Email envoyé avec succès! ({len(listings)}{plus} annonces)")