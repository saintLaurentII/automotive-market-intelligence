from pydantic import BaseModel, Field
from typing import Optional

class UserCreate(BaseModel):
    email: str = Field(None, examples=["monadresse@example.com"])
    password: str
    
class UserResponse(BaseModel):
    id: int
    email: str
    role: str
    search_limit: int
    is_active: bool

    class Config:
        from_attributes = True

class UserLogin(BaseModel):
    email: str
    password: str

class UserUpdateAdmin(BaseModel):
    email: Optional[str] = Field(None, examples=[None])
    role: Optional[str] = Field("user", examples=["user"])
    search_limit: Optional[int] = Field(10, examples=[10])
    is_active: Optional[bool] = Field(True, examples=[True])

class UserUpdate(BaseModel):
    current_password: str
    new_email: Optional[str] = None
    new_password: Optional[str] = None

class UserDelete(BaseModel):
    current_password: str
