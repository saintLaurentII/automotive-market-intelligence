# from settings import Settings
import yaml
from typing import Optional, List, Literal, Dict, Any
from domain.models import SearchRequest

# valeurs autorisées
FUEL = Literal["essence","diesel","hybride","electrique","hybride-rechargeable","ethanol"]
GEARBOX = Literal["manuelle","automatique"]

# Charger le fichier YAML
with open('storage/catalog.yaml', 'r', encoding='utf-8') as file:
    catalog = yaml.safe_load(file)

def validate_choice(prompt: str, valid_values: tuple) -> str:
    while True:
        choice = input(prompt).strip()
        if choice in valid_values:
            return choice
        print(f"Choix invalide. Options: {', '.join(valid_values)}")

def client_form_to_search_request(user_id: int) -> SearchRequest:
    """formulaire de saisie client simple dans la console"""
    search_request = SearchRequest(user_id=user_id)
    
    print("========== Catalogue des marques disponibles ==========")
    for brand_name in catalog.keys():
        print(f"- {brand_name}")
    
    brand = input("\nVeuillez choisir une marque : ").strip()
    if brand not in catalog:
        print(f"Marque '{brand}' non trouvée.")
        return search_request
    
    search_request.brand = brand
    
    models = catalog[brand].get('models', [])
    print(f"\nModèles disponibles pour {brand} :")
    for model_choice in models:
        print(f"- {model_choice['name']}")
    
    model = input("\nVeuillez choisir un modèle : ").strip()
    if not any(m['name'] == model for m in models):
        print(f"Modèle '{model}' non disponible.")
        return search_request
    
    search_request.model = model
    
    search_request.trims = input("Finition / version (optionnel) : ").strip() or None
    search_request.price_max_eur = int(input("\nPrix maximum (€) : ").strip() or 0) or None
    search_request.mileage_max_km = int(input("Kilométrage maximum (km) : ").strip() or 0) or None
    search_request.year_min = int(input("Année minimum : ").strip() or 0) or None
    search_request.year_max = int(input("Année maximum : ").strip() or 0) or None
    search_request.horsepower_min = int(input("Puissance minimum (ch) : ").strip() or 0) or None
    search_request.horsepower_max = int(input("Puissance maximum (ch) : ").strip() or 0) or None
    
    search_request.gearbox = validate_choice("Type de boîte (manuelle/automatique) : ", GEARBOX.__args__)
    search_request.color_ext = input("Couleur extérieure : ").strip()
    search_request.color_int = input("Couleur intérieure : ").strip()
    search_request.fuel = validate_choice("Type de carburant : ", FUEL.__args__)
    search_request.must_have_text = input("Éléments obligatoires : ").strip()
    search_request.nice_to_have = input("Éléments souhaitables : ").strip()
    
    print("\n✓ Formulaire complété ! Récap :")
    print(search_request.model_dump_json(indent=2))

    return search_request