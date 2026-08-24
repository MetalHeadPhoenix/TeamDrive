from datetime import datetime, timedelta
from typing import Optional, Tuple
from jose import JWTError, jwt
from fastapi import Request, HTTPException, status, Depends
from fastapi.responses import RedirectResponse

from sqlalchemy.orm import Session
from src.config import settings
from src.utils.hashing import verify_password
from src.database.models import User
from src.database import get_session

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    
    return encoded_jwt


def decode_access_token(token: str) -> Optional[str]:
    try:
        # Remove "Bearer " prefix if present
        if token.startswith("Bearer "):
            token = token[7:]
        
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        username: str = payload.get("sub")
        return username
    except JWTError:
        return None


async def get_current_user_optional(
    request: Request, 
    db: Session = Depends(get_session)
) -> Optional[User]:
    """Get current user if authenticated, return None otherwise"""
    return get_current_user_from_cookie(request, db)


async def get_current_user_or_redirect(
    request: Request, 
    db: Session = Depends(get_session)
):
    """Get current user or redirect to login"""
    user = get_current_user_from_cookie(request, db)
    
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled"
        )
    
    return user

def get_current_user(
    request: Request, 
    db: Session = Depends(get_session)
) -> User:
    """Dependency to get current authenticated user for protected routes"""
    user = get_current_user_from_cookie(request, db)
    
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled"
        )
    
    return user

def get_current_user_from_cookie(request: Request, db: Session = None) -> Optional[User]:
    """Extract and validate JWT from cookie, return User object if valid"""
    token = request.cookies.get("access_token")
    if not token:
        return None
    
    username = decode_access_token(token)
    if not username:
        return None
    
    user = User.get_by_username(username)
    return user if user and user.is_active else None


def is_guest_session(request: Request) -> bool:
    """Return whether the request uses the limited public-files guest session."""
    token = request.cookies.get("access_token")
    return bool(token and decode_access_token(token) == "__guest__")


def authenticate_user(username: str, password: str) -> Optional[dict]:
    user = User.get_by_username(username)

    if not user:
        return None

    if not user.is_active:
        return None
    
    if not verify_password(password, user.password):
        return None
    
    return user


def validate_password_strength(password: str) -> Tuple[bool, str]:
    # Check minimum length
    if len(password) < 6:
        return False, "Password must be at least 6 characters long"
    
    # Check for at least one number
    if not any(char.isdigit() for char in password):
        return False, "Password must contain at least one number"
    
    # Check for at least one uppercase letter
    if not any(char.isupper() for char in password):
        return False, "Password must contain at least one uppercase letter"
    
    # Check for at least one lowercase letter
    if not any(char.islower() for char in password):
        return False, "Password must contain at least one lowercase letter"
    
    # Check for at least one special character
    special_chars = "!@#$%^&*()_+-=[]{}|;:,.<>?"
    if not any(char in special_chars for char in password):
        return False, "Password must contain at least one special character (!@#$%^&* etc.)"
    
    return True, "Password is strong"


def require_auth(request: Request) -> str:
    username = get_current_user_from_cookie(request)
    
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"}
        )
    
    return username


def require_admin(request: Request) -> str:
    username = get_current_user_from_cookie(request)
    
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"}
        )
    
    user = User.get_by_username(username)
    
    if not user or not user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required"
        )
    
    return username


def update_user(username: str, user_data: dict) -> bool:
    if username not in settings.USERS_DB:
        return False
    
    settings.USERS_DB[username].update(user_data)
    return True


def delete_user(username: str) -> bool:
    """
    Delete a user
    
    Args:
        username: The username to delete
    
    Returns:
        True if deletion successful, False otherwise
    """
    if username not in settings.USERS_DB:
        return False
    
    del settings.USERS_DB[username]
    return True
