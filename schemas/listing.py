from datetime import datetime
from pydantic import BaseModel
from typing import Optional

class ListingResponse(BaseModel):
    title: str
    source: str
    href: str
    image_url: str
    brand: str
    model: str
    price: int
    year: Optional[int] = None
    mileage: Optional[int] = None
    location: Optional[str] = None
    posted_date: Optional[datetime] = None