# domains/models.py => objets métiers

from pydantic import BaseModel, Field, HttpUrl, computed_field, model_validator
from typing import Optional, List, Dict, Literal, Any
from datetime import datetime
from zoneinfo import ZoneInfo
from core.settings import Settings

cfg = Settings()

# Fuel = Literal["essence","diesel","hybride","electrique","hybride-rechargeable","ethanol"]
# Gearbox = Literal["manuelle","automatique"]
# Body = Literal["berline","break","coupé","cab","suv","citadine","monospace","autre"]

class SearchRequest(BaseModel):
    id: Optional[str] = None
    name: str
    user_id: int
    is_active: bool = True
    job_id: Optional[str] = None   # id du job de scraping associé
    brand: Optional[str] = None
    model: Optional[str] = None
    trims: Optional[str] = None       # == finition, version..
    price_max_eur: Optional[int] = None
    # price_min_eur: Optional[int] = None
    mileage_max_km: Optional[int] = None
    year_min: Optional[int] = None
    year_max: Optional[int] = None
    horsepower_min: Optional[int] = None
    horsepower_max: Optional[int] = None
    gearbox: Optional[str] = None
    color_ext: Optional[str] = None
    color_int: Optional[str] = None
    fuel: Optional[str] = None
    countries: str = "FR"        # codes pays à cibler par site
    must_have_text: Optional[str] = None
    nice_to_have: Optional[str] = None
    threshold_notify: int = Field(90, ge=0, le=100)
    first_run_completed: bool = False
    market_tension: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(tz=ZoneInfo("UTC")))
    # must_not_have: Optional[str] = None
    # exclude_keywords: List[str] = []

    @computed_field
    @property
    def must_have(self) -> Optional[str]:
        parts = []
        if self.trims:
            parts.append(f"trim : {self.trims}")
        if self.color_ext:
            parts.append(f"couleur extérieur : {self.color_ext}")
        if self.must_have_text:
            parts.append(f"équipements requis : {self.must_have_text}")
        return ", ".join(parts) or None
    
    @model_validator(mode="after") # génère l’id si pas fourni
    def _generate_id(self):
        if not self.id:  # si id n'est pas fourni
            ts = datetime.now(tz=ZoneInfo("UTC")).strftime("%Y%m%d%H%M%S")
            object.__setattr__(self, "id", f"{self.user_id}_{ts}")
        return self

# class RadarRequest(BaseModel):
#     brand: str
#     model: str
#     trims_explicit: Optional[str] = None
#     fuel: Optional[str] = "essence"
#     gearbox: Optional[str] = "automatique"
#     year_min: Optional[int] = None
#     year_max: Optional[int] = None

class ScrapingJob(BaseModel):
    job_id: str
    search_request_id: str
    source: str              # "lacentrale" | "leboncoin" | ...
    status: str              # "pending" | "running" | "completed" | "failed"
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    claimed_by: Optional[str] = None
    retry_count: int = 0

class Listing(BaseModel):
    ad_id: str                 # id dans href
    title: str
    source: str              # "lacentrale" | "leboncoin" | ...
    href: HttpUrl
    image_url: str
    brand: str
    model: str
    trims: Optional[str] = None
    price_eur: Optional[int] = None
    mileage_km: Optional[int] = None
    year: Optional[int] = None
    horse_power_ch: Optional[int] = None
    gearbox: Optional[str] = None
    color_ext: Optional[str] = None
    color_int: Optional[str] = None
    energy: Optional[str] = None
    location: Optional[str] = None
    pub_date: Optional[datetime] = None   # date de publication de l’annonce
    description: Optional[str] = None
    is_pro: Optional[bool] = None
    company_name: Optional[str] = None
    first_seen: datetime = Field(default_factory=datetime.now)
    last_seen: datetime = Field(default_factory=datetime.now)
    is_active: bool = True
    inactive_at: Optional[datetime] = None

    def to_short_response(self):
        from schemas.listing import ListingResponse
        return ListingResponse(
            title=self.title,
            source=self.source,
            href=str(self.href),
            image_url=self.image_url,
            brand=self.brand,
            model=self.model,
            price=self.price_eur,
            year=self.year,
            mileage=self.mileage_km,
            location=self.location,
            posted_date=self.pub_date
        )

class CarData(BaseModel): # data limitée par annonce, obtenue seulement par survole de page
    ad_id: str
    title: str
    source: str              # "lacentrale" | "leboncoin" | ...
    brand: str
    model: str
    price_eur: Optional[int] = None
    mileage_km: Optional[int] = None
    year: Optional[int] = None
    location: Optional[str] = None
    is_pro: Optional[bool] = None
    scraped_at: datetime=Field(default_factory=datetime.now)

class MatchReport(BaseModel):
    ad_id: str
    search_request_id: Optional[str] = None
    ad_title: str
    passed_hard_filters: bool
    hard_fail_reasons: Optional[str] = None
    trim_ok: Optional[bool] = None
    score: Optional[int] = None         # 0-100 
    explanation: str                 # résumé humain
    extracted: Optional[str] = None # détails: mots-clés trouvés, pénalités…
    market_context: Optional[str] = None    # stats du marché pour ce modèle
    created_at: datetime=Field(default_factory=datetime.now)

# class NotifySpec(BaseModel):
#     email_to: str
#     threshold: int = Field(70, ge=0, le=100)

class ListingSnapshot(BaseModel):
    listing_key: str          # "{source}:{ad_id}"
    seen_at: datetime = Field(default_factory=datetime.now)
    price_eur: Optional[int] = None
    mileage_km: Optional[int] = None

class User(BaseModel):
    id: Optional[int] = None
    email: str
    hashed_pwd: str
    role: str = "user"
    search_limit: Optional[int] = cfg.DEFAULT_SEARCH_LIMIT
    is_active: bool = True
    created_at: datetime=Field(default_factory=datetime.now)
