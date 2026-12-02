# app/services/auth_service.py

import datetime
import hmac
from typing import Optional
from core.security import verify_password, create_access_token
from storage.repo import UserRepo
from core.settings import Settings
from core.exceptions import *
from core.security import *
from schemas.auth import Token
from domain.models import User

cfg = Settings()

class AuthService:
    @staticmethod
    async def login(email: str, password: str) -> Optional[Token]:
        """
        Vérifie les credentials et retourne un token JWT si OK.
        Retourne None si échec.
        """

        # 1) Récupérer l'utilisateur en DB
        user = await UserRepo.read_by_email(email)
        if not user:
            raise UserNotFoundException(f"Utilisateur non trouvé: {email}")

        # 2) Vérifier que le compte est actif
        if not user.is_active:
            raise InactiveUserException("Compte utilisateur désactivé") 

        # 2) Vérifier le mot de passe
        if not verify_password(password, user.hashed_pwd):
            raise InvalidPasswordException("Mot de passe incorrect")
        
        # 3) Créer le token JWT
        access_token = create_access_token(
            subject=str(user.id),
            expires_minutes=cfg.JWT_EXPIRATION_MINUTES,
        )

        # 4) Retourner le payload attendu par l'API
        return Token(
            access_token=access_token,
            token_type="bearer",
        )

    @staticmethod
    async def register(email: str, password: str) -> Optional[Token]:
        """
        Enregistre un nouvel utilisateur et retourne un token JWT.
        """
 
        existing_user = await UserRepo.read_by_email(email)
        if existing_user:
            raise UserAlreadyExistsException(f"Utilisateur déjà existant: {email}")

        hashed_password = get_password_hash(password)
        new_user = User(
            email=email,
            hashed_pwd=hashed_password,
            role="user",
            search_limit=cfg.DEFAULT_SEARCH_LIMIT,
            is_active=True,
            created_at=datetime.now()
        )
        user_id = await UserRepo.save(new_user)

        access_token = create_access_token(
            subject=str(user_id),
            expires_minutes=cfg.JWT_EXPIRATION_MINUTES,
        )

        return Token(
            access_token=access_token,
            token_type="bearer",
        )

    @staticmethod
    async def setup_admin(email: str, password: str, setup_token: str) -> Optional[Token]:
        """
        Crée le premier admin avec un token de setup sécurisé.
        """
        # Vérifier que le setup_token est correct (stocké en env)
        if not cfg.ADMIN_SETUP_TOKEN or not hmac.compare_digest(setup_token, cfg.ADMIN_SETUP_TOKEN):
            raise InvalidPasswordException("Setup token invalide")
        
        # Vérifier qu'aucun admin n'existe déjà
        existing_admin = await UserRepo.read_admin()
        if existing_admin:
            raise Exception("Un admin existe déjà.")
        
        existing_user = await UserRepo.read_by_email(email)
        if existing_user:
            raise UserAlreadyExistsException(f"Utilisateur déjà existant: {email}")

        hashed_password = get_password_hash(password)
        new_admin = User(
            email=email,
            hashed_pwd=hashed_password,
            role="admin",
            search_limit=cfg.ADMIN_SEARCH_LIMIT,
            is_active=True,
            created_at=datetime.now()
        )
        user_id = await UserRepo.save(new_admin)

        access_token = create_access_token(
            subject=str(user_id),
            expires_minutes=cfg.JWT_EXPIRATION_MINUTES,
        )

        return Token(
            access_token=access_token,
            token_type="bearer",
        )
