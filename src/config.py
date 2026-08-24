from pathlib import Path
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings
import os
from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = Path(__file__).resolve().with_name(".env")

# Load the project's configuration file regardless of the current directory.
load_dotenv(ENV_FILE)


class Settings(BaseSettings):
    # Directory settings
    ALLOWED_DIRS: dict[str, Path] = {"name" : "mahmoud"}
    # ALLOWED_DIRS: dict[str, Path] = Field(default_factory=lambda: {
    #     "files": Path("/home/ptc/playground/python_file_manager/files"),
    #     "documents": Path("/home/ptc/playground/python_file_manager/documents"),
    #     "media": Path("/home/ptc/playground/python_file_manager/media"),
    # })
    
    # JWT Authentication settings
    SECRET_KEY: str = Field(
        default=os.getenv("SECRET_KEY", "dididiidididid")
    )
    ALGORITHM: str = Field(default=os.getenv("ALGORITHM", "HS256"))
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(
        default=int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
    )

    DATABASE_URL: str
    USER_FILES_DIR: Path = Field(default=PROJECT_DIR / "private_files")
    SHARED_FILES_DIR: Path = Field(default=PROJECT_DIR / "shared_files")
    PUBLIC_FILES_DIR: Path = Field(default=PROJECT_DIR / "public_files")
    USER_STORAGE_LIMIT_GB: float = Field(default=10)
    LOG_DIR: Path = Field(default=PROJECT_DIR / "logs")
    
    # User database (temporary - replace with real database in production)
    USERS_DB: dict = Field(default_factory=dict)
    
    # Application settings
    APP_NAME: str = Field(default="TeamDrive")
    APP_VERSION: str = Field(default="1.0.0")
    DEBUG: bool = Field(default=os.getenv("DEBUG", "False").lower() == "true")

    @field_validator("DEBUG", mode="before")
    @classmethod
    def parse_debug_mode(cls, value):
        """Accept conventional environment labels as well as boolean values."""
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"development", "dev"}:
                return True
            if normalized in {"production", "prod", "release"}:
                return False
        return value

    @field_validator("USER_STORAGE_LIMIT_GB")
    @classmethod
    def validate_storage_limit(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("USER_STORAGE_LIMIT_GB must be greater than zero")
        return value
    
    # Security settings
    BCRYPT_ROUNDS: int = Field(default=12)  # Number of rounds for bcrypt hashing
    COOKIE_SECURE: bool = Field(default=os.getenv("COOKIE_SECURE", "False").lower() == "true")
    COOKIE_SAMESITE: str = Field(default="lax")
    
    # Session settings
    SESSION_EXPIRE_MINUTES: int = Field(default=30)
    
    class Config:
        env_file = str(ENV_FILE)
        env_file_encoding = "utf-8"
        case_sensitive = False
        extra = "ignore"  # Ignore extra fields from .env


# Create global settings instance
settings = Settings()

# Project storage directories.  Keeping these relative to this file makes the
# application work when the project is moved to another machine.
LOGO_FILENAMES = ("logo.svg", "logo.png", "logo.jpeg")

# Function to validate required directories exist
def validate_directories() -> None:
    """Validate that all configured directories exist"""
    for name, path in settings.ALLOWED_DIRS.items():
        if not path.exists():
            print(f"⚠ Warning: Directory '{name}' at {path} does not exist")
            # Optionally create the directory
            # path.mkdir(parents=True, exist_ok=True)
        else:
            print(f"✓ Directory '{name}': {path}")


def get_user_directory(username: str) -> Path:
    """
    Get the personal directory path for a user.
    Creates the directory if it doesn't exist.
    """
    user_dir = settings.USER_FILES_DIR / username
    # Create directory if it doesn't exist
    user_dir.mkdir(parents=True, exist_ok=True)
    return user_dir


def get_shared_directory() -> Path:
    """Get the directory whose contents are readable by every signed-in user."""
    settings.SHARED_FILES_DIR.mkdir(parents=True, exist_ok=True)
    return settings.SHARED_FILES_DIR


def get_public_directory() -> Path:
    """Get the read-only-to-guests public storage directory."""
    settings.PUBLIC_FILES_DIR.mkdir(parents=True, exist_ok=True)
    return settings.PUBLIC_FILES_DIR


def get_user_storage_limit_bytes() -> int:
    """Return the configured quota that applies to each user's private storage."""
    return int(settings.USER_STORAGE_LIMIT_GB * 1024**3)


def get_project_logo() -> Path | None:
    """Return the first supported logo file found at the project root."""
    for filename in LOGO_FILENAMES:
        logo_path = PROJECT_DIR / filename
        if logo_path.is_file():
            return logo_path
    return None


def get_log_directory() -> Path:
    """Get the local audit-log directory."""
    settings.LOG_DIR.mkdir(parents=True, exist_ok=True)
    return settings.LOG_DIR



# Function to add a new allowed directory at runtime
def add_allowed_directory(name: str, path: Path) -> bool:
    """
    Add a new allowed directory at runtime
    
    Args:
        name: The directory key/name
        path: The Path object for the directory
    
    Returns:
        True if added successfully, False otherwise
    """
    if name in settings.ALLOWED_DIRS:
        return False
    
    settings.ALLOWED_DIRS[name] = path
    return True


# Function to remove an allowed directory
def remove_allowed_directory(name: str) -> bool:
    """
    Remove an allowed directory at runtime
    
    Args:
        name: The directory key/name to remove
    
    Returns:
        True if removed successfully, False otherwise
    """
    if name not in settings.ALLOWED_DIRS:
        return False
    
    del settings.ALLOWED_DIRS[name]
    return True


# Function to get directory by name
def get_directory_path(name: str) -> Path | None:
    """
    Get the path for a named directory
    
    Args:
        name: The directory key/name
    
    Returns:
        Path object if found, None otherwise
    """
    return settings.ALLOWED_DIRS.get(name)


# Function to list all available directories
def list_available_directories() -> dict[str, str]:
    """
    Get a dictionary of available directories with string paths
    
    Returns:
        Dictionary mapping directory names to string paths
    """
    return {name: str(path) for name, path in settings.ALLOWED_DIRS.items()}


# Print configuration on import (for debugging)
if __name__ != "__main__":
    # Only print in development mode
    if settings.DEBUG:
        print(f"📁 Loaded {len(settings.ALLOWED_DIRS)} allowed directories")
        print(f"🔐 JWT Authentication: {'Enabled' if settings.SECRET_KEY else 'Disabled'}")
        print(f"⏱ Token expiry: {settings.ACCESS_TOKEN_EXPIRE_MINUTES} minutes")
