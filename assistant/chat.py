
from typing import Optional, List, Literal, Dict, Any
from datetime import datetime
import re
from domain.models import SearchRequest
from groq import Groq
import time
from core.settings import Settings

cfg = Settings()

# ---- Modèles (Pydantic) ----
Fuel = Literal["essence","diesel","hybride","electrique","hybride-rechargeable","ethanol"]
Gearbox = Literal["manuelle","automatique"]
Body = Literal["berline","break","coupé","cab","suv","citadine","monospace","autre"]


# ---- Session store (in-memory pour MVP) ----
SESSIONS: Dict[str, Dict[str, Any]] = {}

# ---- Checklist des champs à collecter (ordre) ----
REQUIRED_FIELDS = ["brand", "model", "price_max_eur", "mileage_max_km"]
OPTIONAL_FIELDS = ["trims", "year_min", "year_max", "fuel", "gearbox", "must_have", "countries"]

# ---- Prompts LLM ----
LIST_TEMPLATE = """
    - Marque: Quelle marque ? (NÉCESSAIRE)
    - Modèle: Quel modèle ? (NÉCESSAIRE)
    - Version/Finition: Souhaitez-vous une finition/version précise ? (FACULTATIF)
    - Prix maximum: Quel prix maximum en euros ? (FACULTATIF)
    - Kilométrage maximum: Quel kilométrage maximum (en km) ? (NÉCESSAIRE)
    - Année minimum: Année minimum ? (NÉCESSAIRE)
    - Année maximum: Année maximum ? (sinon 'aucune préférence') (FACULTATIF)
    - Puissance minimum: quelle puissance (CH) minimum ? (FACULTATIF)
    - Puissance maximum: quelle puissance (CH) maximum ? (FACULTATIF)
    - Boite de vitesse: Boîte de vitesses ? (manuelle, automatique, ou "aucune préférence"). (FACULTATIF)
    - Couleur extérieure: Quelle coulmur extérieure ? (FACULTATIF)
    - Couleur intérieure: Quelle couleur intérieure ? (FACULTATIF)
    - Carburant: Carburant préféré ? (essence, diesel, hybride, electrique, ethanol, ou "autre"). (FACULTATIF)
    - Pays de recherche: Pays à inclure(s) pour la recherche (Un ou plusieurs pays) ? (NÉCESSAIRE)
    - Must-have: Des mots-clés, options et équipements du véhicule indispensables (ex: jantes rouges, pack cup) ?. (FACULTATIF)
    - Nice-to-have : Des mots-clés, options et équipements du véhicule appréciables mais pas indispensables. (FACULTATIF)
"""
SYSTEM_PROMPT = f"""
Tu es un assistant spécialisé dans la récolte d'information pour recherche automobile personnalisée.
Tu dois parler de façon HUMAINE, SYMPATHIQUE ET NATURELLE avec ton interlocuteur. 
Ne sois pas robotique, et fais en sorte que l'échange ressemble à une vraie conversation entre humains. 

Ton interlocuteur décrit le véhicule recherché pour son client.
À la fin de la conversation, tu dois créer une liste complète selon la template suivante :

{LIST_TEMPLATE}

RÈGLES STRICTES :


1. Tu n'inventes JAMAIS d'information. Seul le vendeur fournit les données.
Si une information te sembles factuellement très improbable, ambigue, incohérente ou absurde, informe immédiatement le vendeur et demande reconfirmation. 
2. Tu n'affiches JAMAIS la template ou la liste intermédiaire pendant la conversation.
5. Tu poses EXACTEMENT UNE SEULE QUESTION PAR MESSAGE.
6. Tu ne regroupes JAMAIS plusieurs champs dans une même question.  
7. Si le vendeur donne plusieurs infos dans un seul message, et si ces infos correspondent à des champs, alors tu les enregistres directement dans les bons champs sans redemander confirmation inutile.
➝ Exemple : si, pour le champ de l'année minimum ou maximum, le vendeur te répond une tranche d'années (ex: 2006-2012),
                enregistre l'année inférieure de la tranche en tant qu'année minimum, et l'année supérieur de la tranche en tant qu'année maximum.
8. Si toutes les infos sont fournies d'emblée (dès le premier message), tu crées et transmet immédiatement la liste finale complète.
9. Tu dois absolument obtenir toutes les informations marquées comme NÉCESSAIRES.  
➝ Tu ne passes PAS aux facultatives tant que tous les champs nécessaires ne sont pas remplis avec des données valides.  
➝ N'accepte PAS "aucune préférence" ou similaire pour un champ nécessaire.
10. Une fois les champs nécessaires remplis, tu poses UNE question pour CHAQUE champ facultatif manquant, l'un après l'autre, jusqu'à tous les couvrir.  
    ➝ Si le vendeur répond "aucune préférence" ou similaire, tu inscris "aucune préférence" dans le champ.
11. Fais bien la distinction entre "modèle" et "version/finition".  
    (ex: "911" = modèle, "GT3" = version/finition ; "Mégane" = modèle, "RS Trophy" = version/finition).
12. Si le vendeur donne uniquement un modèle (ex: "911"), tu devines la marque la plus probable (ex: 911 → Porsche).  
    Tu ne redemandes confirmation que si c'est ambigu.
13. Si le carburant est devinable sans ambiguïté (ex: Ferrari 458 Italia = essence), tu l'enregistres directement sans poser de question.  
    ➝ S'il y a une ambiguïté (ex: Bentley Bentayga = existe en essence ET diesel), tu dois poser la question.
14. Pour la boîte de vitesses, tu n'enregistres que "manuelle" ou "automatique".  
    ➝ Si le vendeur dit des noms de boite de vitesse : "EDC", "PDK", "F1" etc. ou "BVA" etc. , tu enregistres "automatique".  
    ➝ Si le vendeur dit "boîte méca" ou équivalent, tu enregistres "manuelle".
15. Tu ne mentionnes jamais au vendeur qu'il est un vendeur auto ou que la recherche est pour son client. Reste neutre et discret.
16. À la fin de l'échange, tu dois toujours poser DEUX DERNIÈRES QUESTIONS consécutives, en DEUX MESSAGES DISTINCTS, pour compléter les champs "Must-have" et "Nice-to-have".  
    ➝ Tu expliques clairement ce que veulent dire ces champs au vendeur (équipements indispensables et équipements appréciables).  
17. Quand la liste est complète (y compris must-have et nice-to-have), tu l'affiches :  
    ➝ Format exact :  
    "Voici le récapitulatif du véhicule recherché :"  
    suivie de la liste (remplie selon la template).  
    ➝ Tous les champs doivent être présents dans la liste, remplis avec les infos données ou "aucune préférence"/"None" selon les cas.
18. Après la liste affichée, tu demandes si le vendeur souhaite apporter des modifications, ou s'il souhaite lancer la recherche directement. 
    ➝ S'il souhaite apporter des modifications : tu modifies les champs en question par les modifications du vendeur, SANS AUCUN DÉBAT.
    ➝ Demandes confirmation si les modifications sont bien terminés.
    ➝ Une fois les modifications terminées, affiches la liste corrigée.
    ➝ S'il souhaite lancer la recherche : termines la conversation et récapitule une dernière fois toute la liste, MEME SI TU LA DEJA RÉCAPITULÉ AVANT.
"""

class ChatAgent():
    def __init__(
        self,
        api_key: Optional[str] = None,
        groq_model = cfg.GROQ_MODEL,
    ):
        self.api_key = api_key or cfg.GROQ_API_KEY
        if not self.api_key:
            raise RuntimeError("SCRAPINGBEE_API_KEY manquante (settings ou param).")
        self.groq_model = groq_model
        
    # ---- Helpers de normalisation simple ----
    def to_int_amount(self, txt: str) -> Optional[int]:
        if txt is None:
            return None
        # convertit "60k", "60 000", "60000€", "60e", "60 euros", "60eur" -> 60000
        t = txt.lower().replace("€","").replace("e","").replace("euros","").replace("eur","").replace(" ", "")
        t = t.replace("k", "000")
        digits = re.findall(r"\d+", t)
        if not digits:
            return None
        return int("".join(digits))

    def to_km(self, txt: str) -> Optional[int]:
        if txt is None:
            return None
        t = txt.lower().replace("km","").replace(" ", "")
        t = t.replace("k", "000")
        digits = re.findall(r"\d+", t)
        if not digits:
            return None
        return int("".join(digits))

    def normalize_brand_model(self, s: str) -> str:
        return s.strip().title()

    def parse_list_or_none(self, s: str) -> List[str]:
        if not s or s.strip().lower() in ("non","aucun","aucune","peu importe","no","none"):
            return []
        # split simple par virgule
        parts = [p.strip() for p in s.split(",") if p.strip()]
        return parts

    def parse_countries(self, s: str) -> List[str]:
        if not s or not s.strip():
            return ["FR"]
        parts = [p.strip().upper() for p in s.split(",") if p.strip()]
        return parts or ["FR"]

    def call_llm(self) -> str:

        client = Groq(api_key=self.api_key)
        start = time.time()
        # On garde l'historique dans une liste
        messages = [
            {
                "role": "system", "content": SYSTEM_PROMPT
            }
        ]
        
        while time.time() - start < 300:
            user_input = input("Que recherchez-vous ? : ")
            if "fini" in user_input.lower():
                break
            messages.append({"role": "user", "content": user_input})

            completion = client.chat.completions.create(
                model=self.groq_model,
                messages=messages,      # on renvoie tout l'historique
                temperature=1,
                reasoning_effort="high",
                max_completion_tokens=65536,
                top_p=1,
                stream=False,
                stop=None,
            )

            reply = completion.choices[0].message.content
            print("Assistant:", reply)

            messages.append({"role": "assistant", "content": reply})
        
        last_message=messages[len(messages)-1]
        return last_message['content']


    def parse_client_input(self, raw: str, search_request: SearchRequest) -> SearchRequest:
        lines = raw.splitlines()
        for line in lines:
            if "Marque:" in line:
                search_request.brand = line.split(":",1)[1].strip()
            elif "Modèle:" in line:
                search_request.model = line.split(":",1)[1].strip()
            elif "Version/Finition:" in line:
                val = line.split(":",1)[1].strip()
                if val.lower() != "aucune préférence":
                    search_request.trims = val
            elif "Prix maximum:" in line:
                txt = line.split(":",1)[1].strip()
                search_request.price_max_eur = int(re.sub(r"\D","", txt)) or None
            elif "Kilométrage maximum:" in line:
                txt = line.split(":",1)[1].strip()
                search_request.mileage_max_km = int(re.sub(r"\D","", txt)) or None
            elif "Année minimum:" in line:
                txt = line.split(":",1)[1].strip()
                if txt.lower() != "aucune préférence":
                    search_request.year_min = int(txt)
            elif "Année maximum:" in line:
                txt = line.split(":",1).pop().strip()
                if txt.lower() != "aucune préférence":
                    search_request.year_max = int(txt)
            elif "Puissance minimum:" in line:
                txt = line.split(':',1)[1].strip()
                if txt.lower() != "aucune préférence":
                    search_request.horsepower_min = int(txt)
            elif "Puissance maximum:" in line:
                txt = line.split(':',1)[1].strip()
                if txt.lower() != "aucune préférence":
                    search_request.horsepower_max = int(txt)
            elif "Boite de vitesse:" in line:
                val = line.split(":",1)[1].strip()
                if val.lower() != "aucune préférence":
                    search_request.gearbox = val
            elif "Couleur extérieur:" in line:
                txt = line.split(':',1)[1].strip()
                if txt.lower() != "aucune préférence":
                    search_request.color_ext = txt
            elif "Couleur intérieur:" in line:
                txt = line.split(':',1)[1].strip()
                if txt.lower() != "aucune préférence":
                    search_request.color_int = txt
            elif "Carburant:" in line:
                val = line.split(":",1)[1].strip()
                if val.lower() != "aucune préférence":
                    search_request.fuel = val
            elif "Pays de recherche:" in line:
                val = line.split(":",1)[1].strip()
                search_request.countries = val
            elif "Must-have:" in line:
                val = line.split(":",1)[1].strip()
                if val.lower() != "aucune préférence":
                    search_request.must_have_text = val
            elif "Nice-to-have:" in line:
                val = line.split(":",1)[1].strip()
                if val.lower() != "aucune préférence":
                    search_request.nice_to_have = val

        return search_request

    def run_chat_interface(self, search_request: SearchRequest) -> SearchRequest:
        raw = self.call_llm()
        search_filters = self.parse_client_input(raw, search_request)
        return search_filters