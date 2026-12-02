class AuthException(Exception):
    """Exception de base pour l'authentification"""
    pass

class InvalidTokenException(AuthException):
    """Token JWT invalide ou expiré"""
    pass

class UserNotFoundException(AuthException):
    """Utilisateur non trouvé"""
    pass

class InvalidPasswordException(AuthException):
    """Mot de passe incorrect"""
    pass

class InactiveUserException(AuthException):
    """Compte utilisateur désactivé"""
    pass

class UnauthorizedException(AuthException):
    """Accès non autorisé (générique)"""
    pass

class UserAlreadyExistsException(AuthException):
    """Tentative de création d'un utilisateur déjà existant"""
    pass