from pydantic import BaseModel, Field
from typing import Optional

class SearchCriteria(BaseModel):
    name: str = "Ma recherche"
    trims: Optional[str] = Field(None, examples=[None])
    price_max_eur: Optional[int] = Field(None, examples=[None])
    mileage_max_km: Optional[int] = Field(None, examples=[None])
    year_min: Optional[int] = Field(None, examples=[None])
    year_max: Optional[int] = Field(None, examples=[None])
    horsepower_min: Optional[int] = Field(None, examples=[None])
    horsepower_max: Optional[int] = Field(None, examples=[None])
    gearbox: Optional[str] = Field(None, examples=["automatique"])
    color_ext: Optional[str] = Field(None, examples=[None])
    color_int: Optional[str] = Field(None, examples=[None])
    fuel: Optional[str] = Field(None, examples=["essence"])
    countries: str = Field("FR", examples=["FR"])
    must_have_text: Optional[str] = Field(None, examples=[None])
    nice_to_have: Optional[str] = Field(None, examples=[None])
    threshold_notify: int = Field(70, examples=[70])

class SearchHeader(BaseModel):
    id: str
    name: str
    brand: str
    model: str
    trims: Optional[str] = None
    is_active: bool

class SearchRequestUpdate(BaseModel):
    """Schema pour mettre à jour partiellement une recherche (tous les champs optionnels)"""
    is_active: Optional[bool] = Field(None, examples=[True, False])
    name: Optional[str] = Field(None, examples=[None])
    trims: Optional[str] = Field(None, examples=[None])
    price_max_eur: Optional[int] = Field(None, examples=[None])
    mileage_max_km: Optional[int] = Field(None, examples=[None])
    year_min: Optional[int] = Field(None, examples=[None])
    year_max: Optional[int] = Field(None, examples=[None])
    horsepower_min: Optional[int] = Field(None, examples=[None])
    horsepower_max: Optional[int] = Field(None, examples=[None])
    gearbox: Optional[str] = Field(None, examples=["automatique", "manuelle"])
    color_ext: Optional[str] = Field(None, examples=[None])
    color_int: Optional[str] = Field(None, examples=[None])
    fuel: Optional[str] = Field(None, examples=["essence"])
    countries: Optional[str] = Field(None, examples=[None])
    must_have_text: Optional[str] = Field(None, examples=[None])
    nice_to_have: Optional[str] = Field(None, examples=[None])
    threshold_notify: Optional[float] = Field(None, examples=[None])