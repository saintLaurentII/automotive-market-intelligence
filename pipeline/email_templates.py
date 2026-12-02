"""
Système de templates Jinja2 pour les emails.
Permet de générer dinamiquement les emails HTML et texte.
"""

from jinja2 import Template

from domain.models import MatchReport
from schemas.listing import ListingResponse

# ============= MAPPING LOGOS DES SOURCES =============

SOURCE_LOGOS = {
    "leboncoin": "https://www.leboncoin.fr/favicon.ico",
    "lacentrale": "https://www.lacentrale.fr/favicon.ico",
    "autoscout24": "https://www.autoscout24.com/favicon.ico",
}

def get_source_logo(source: str) -> str:
    """Retourne l'URL du logo de la source"""
    return SOURCE_LOGOS.get(source.lower(), "")

# ============= TEMPLATES JINJA2 =============

# Template de bienvenue
WELCOME_EMAIL_HTML = """
<html>
    <body style="font-family: Arial, sans-serif; color: #333;">
        <h1>Bienvenue, {{ user_name }}! 🎉</h1>
        <p>Votre compte a été créé avec succès.</p>
        <p>Email: <strong>{{ user_email }}</strong></p>
        <p><a href="{{ activation_link }}" style="background-color: #007bff; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px;">
            Activer mon compte
        </a></p>
        <br>
        <small>Si vous n'avez pas créé ce compte, ignorez cet email.</small>
    </body>
</html>
"""

WELCOME_EMAIL_TEXT = """
Bienvenue, {{ user_name }}!

Votre compte a été créé avec succès.
Email: {{ user_email }}

Lien d'activation: {{ activation_link }}

Si vous n'avez pas créé ce compte, ignorez cet email.
"""

# Template de notification de recherche
SEARCH_ALERT_HTML = """
<html>
    <body style="font-family: Arial, sans-serif;">
        <h2>{{ search_name }} - Nouvelles annonces! 🔔</h2>
        <p>{{ listings | length }} nouvelle(s) annonce(s) trouvée(s)</p>

        {% if market_tension %}
        <div style="background-color: #e3f2fd; border-left: 4px solid #1976d2; padding: 10px 16px; margin: 12px 0; font-size: 14px; color: #0d47a1; border-radius: 0 6px 6px 0;">
            {{ market_tension }}
        </div>
        {% endif %}

        {% for listing in listings %}
        <div style="border: 1px solid #ddd; border-radius: 8px; padding: 15px; margin: 15px 0; background-color: #f9f9f9;">
            <!-- Header avec logo source et score -->
            <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; border-bottom: 1px solid #eee; padding-bottom: 10px;">
                <div style="display: flex; align-items: center;">
                    {% if listing.source_logo %}
                    <img src="{{ listing.source_logo }}" alt="{{ listing.source }}" style="width: 24px; height: 24px; margin-right: 10px;">
                    {% endif %}
                    <span style="font-size: 12px; color: #666;">{{ listing.source }}</span>
                </div>
                {% if listing.score is not none %}
                <div style="background-color: #4caf50; color: white; padding: 4px 12px; border-radius: 20px; font-size: 14px; font-weight: bold; margin-left: auto;">
                    {{ listing.score }}%
                </div>
                {% endif %}
            </div>
            
            <!-- Image de l'annonce -->
            {% if listing.image_url %}
            <img src="{{ listing.image_url }}" alt="{{ listing.title }}" style="width: 100%; max-height: 300px; object-fit: cover; border-radius: 5px; margin-bottom: 10px;">
            {% endif %}
            
            <!-- Titre et détails -->
            <h3 style="margin: 10px 0; color: #333;">{{ listing.title }}</h3>
            
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin: 10px 0; font-size: 14px;">
                <div>
                    <strong style="color: #d32f2f;">{{ listing.price_eur }}€</strong>
                </div>
                {% if listing.year %}
                <div>Année: <strong>{{ listing.year }}</strong></div>
                {% endif %}
                {% if listing.mileage_km %}
                <div>Kilométrage: <strong>{{ listing.mileage_km }} km</strong></div>
                {% endif %}
                {% if listing.location %}
                <div>Lieu: <strong>{{ listing.location }}</strong></div>
                {% endif %}
            </div>
            
            <!-- Date de publication -->
            {% if listing.pub_date %}
            <div style="font-size: 12px; color: #999; margin-bottom: 10px;">
                Publié: {{ listing.pub_date.strftime('%d/%m/%Y %H:%M') }}
            </div>
            {% endif %}
            
            <!-- Contexte marché -->
            {% if listing.market_context %}
            <div style="background-color: #e8f5e9; border-left: 4px solid #4caf50; padding: 8px 12px; margin: 10px 0; font-size: 13px; color: #2e7d32; border-radius: 0 4px 4px 0;">
                 {{ listing.market_context }}
            </div>
            {% endif %}
            
            <!-- Interprétation -->
            {% if listing.explanation %}
            <div style="background-color: #fff8e1; border-left: 4px solid #ffc107; padding: 8px 12px; margin: 10px 0; font-size: 13px; color: #5d4037; border-radius: 0 4px 4px 0;">
                🔍 <em>{{ listing.explanation }}</em>
            </div>
            {% endif %}
            
            <!-- Bouton d'action -->
            <a href="{{ listing.href }}" style="display: inline-block; background-color: #007bff; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px; margin-top: 10px; font-weight: bold;">
                Voir l'annonce
            </a>
        </div>
        {% endfor %}
        
        {% if frontend_url %}
        <p style="margin-top: 20px; font-size: 14px; color: #555; background-color: #f0f4ff; border: 1px solid #c5d0e8; border-radius: 6px; padding: 12px 16px;">
            📋 <strong>D'autres annonces correspondant à votre recherche sont disponibles directement sur le site.</strong><br>
            <a href="{{ frontend_url }}" style="color: #007bff;">Consultez votre espace pour voir toutes les annonces →</a>
        </p>
        {% endif %}
        <p style="margin-top: 20px; font-size: 12px; color: #999;">
            <em>Vous recevez cet email car vous avez une alerte active pour "{{ search_name }}".</em>
        </p>
    </body>
</html>
"""

SEARCH_ALERT_TEXT = """
{{ search_name }} - Nouvelles annonces!

{{ listings | length }} nouvelle(s) annonce(s) trouvée(s)

{% if market_tension %}
📈 {{ market_tension }}
{% endif %}

{% for listing in listings %}
=== {{ listing.title }} ===
Source: {{ listing.source }}
{% if listing.score is not none %}Score: {{ listing.score }}%{% endif %}
Prix: {{ listing.price_eur }}€
{% if listing.year %}Année: {{ listing.year }}{% endif %}
{% if listing.mileage_km %}Kilométrage: {{ listing.mileage_km }} km{% endif %}
{% if listing.location %}Lieu: {{ listing.location }}{% endif %}
{% if listing.pub_date %}Publié: {{ listing.pub_date.strftime('%d/%m/%Y %H:%M') }}{% endif %}
{% if listing.market_context %}Contexte marché: {{ listing.market_context }}{% endif %}
{% if listing.explanation %}Interprétation: {{ listing.explanation }}{% endif %}

Lien: {{ listing.href }}

{% endfor %}

D'autres annonces correspondant à votre recherche sont disponibles sur le site.
Consultez votre espace pour voir toutes les annonces.

Vous recevez cet email car vous avez une alerte active pour "{{ search_name }}".
"""

# Template d'erreur
ERROR_EMAIL_HTML = """
<html>
    <body style="font-family: Arial, sans-serif;">
        <h2 style="color: #d32f2f;">❌ Erreur d'exécution</h2>
        <p><strong>Service:</strong> {{ service_name }}</p>
        <p><strong>Erreur:</strong> {{ error_message }}</p>
        <p><strong>Timestamp:</strong> {{ timestamp }}</p>
        {% if details %}
        <details>
            <summary>Détails techniques</summary>
            <pre style="background-color: #f0f0f0; padding: 10px; border-radius: 5px; overflow-x: auto;">{{ details }}</pre>
        </details>
        {% endif %}
    </body>
</html>
"""

# ============= FONCTIONS D'UTILISATION =============

def render_template(template_str: str, **kwargs) -> str:
    """
    Rend un template Jinja2 avec les données fournies.
    
    Args:
        template_str: Template en string
        **kwargs: Variables pour le template
    
    Returns:
        HTML/Texte rendu
    """
    template = Template(template_str)
    return template.render(**kwargs)


# ============= EXEMPLES D'UTILISATION =============

def get_welcome_email(user_name: str, user_email: str, activation_link: str):
    """Génère un email de bienvenue"""
    html = render_template(WELCOME_EMAIL_HTML, 
        user_name=user_name,
        user_email=user_email,
        activation_link=activation_link
    )
    text = render_template(WELCOME_EMAIL_TEXT,
        user_name=user_name,
        user_email=user_email,
        activation_link=activation_link
    )
    return html, text


def get_search_alert_email(search_name: str, listings: list[tuple[ListingResponse, MatchReport]], market_tension: str = None, frontend_url: str = ""):
    """
    Génère un email de notification de recherche avec annonces formatées.
    
    Args:
        search_name: Nom de la recherche (ex: "BMW 320")
        listings: Liste de ListingResponse objects ou liste de tuples (ListingResponse, MatchReport)
        market_tension: Texte de tension marché global (affiché une seule fois en en-tête)
    
    Returns:
        Tuple (html, text)
    """
    import logging
    logger = logging.getLogger(__name__)
    
    # Enrichir les listings avec logo de source, score et market_context
    enriched_listings = []
    for item in listings:
        # Gérer les tuples (listing, match_report) ou juste les listings
        if isinstance(item, tuple) and len(item) == 2:
            listing, match_report = item
            score = match_report.score if match_report else None
            explanation = match_report.explanation if match_report else None
            market_context = match_report.market_context if match_report else None
            logger.debug(f"[EMAIL] Tuple détecté: score={score}, market_context={market_context}")
        else:
            listing = item
            score = None
            explanation = None
            market_context = None
            logger.debug(f"[EMAIL] Pas de tuple détecté")
        
        listing_dict = listing.model_dump() if hasattr(listing, 'model_dump') else listing.__dict__
        listing_dict['source_logo'] = get_source_logo(listing.source if hasattr(listing, 'source') else listing_dict.get('source', ''))
        listing_dict['explanation'] = explanation
        listing_dict['score'] = score
        listing_dict['market_context'] = market_context
        logger.info(f"[EMAIL] Listing {listing_dict.get('ad_id')} - Score: {score}")
        enriched_listings.append(listing_dict)
    
    html = render_template(SEARCH_ALERT_HTML,
        search_name=search_name,
        listings=enriched_listings,
        market_tension=market_tension,
        frontend_url=frontend_url
    )
    text = render_template(SEARCH_ALERT_TEXT,
        search_name=search_name,
        listings=enriched_listings,
        market_tension=market_tension
    )
    return html, text


def get_error_email(service_name: str, error_message: str, timestamp: str, details: str = None):
    """Génère un email d'erreur"""
    html = render_template(ERROR_EMAIL_HTML,
        service_name=service_name,
        error_message=error_message,
        timestamp=timestamp,
        details=details
    )
    return html


