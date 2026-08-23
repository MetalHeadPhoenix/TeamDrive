from fastapi import APIRouter, Request, HTTPException, Form, Depends, UploadFile, File
from fastapi.responses import FileResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from src.utils.path_safe import safe_join
import shutil
from pathlib import Path
from src.config import get_shared_directory, get_user_storage_limit_bytes, settings
from src.services.directory_service import get_directory_size
from src.utils.auth import validate_password_strength


from src.database.models import User
from src.utils.auth import (
    get_current_user,
    get_current_user_or_redirect,
    get_current_user_from_cookie
)


router = APIRouter()
USERS_PER_PAGE = 10

# Setup templates
TEMPLATES_DIR = Path(__file__).parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

def format_size(size: int) -> str:
    """Format bytes for display in the admin storage overview."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"


def get_storage_stats(directory: Path) -> dict:
    """Return directory usage and the capacity of its backing filesystem."""
    directory.mkdir(parents=True, exist_ok=True)
    used_bytes = file_count = folder_count = 0
    for item in directory.rglob("*"):
        try:
            if item.is_file():
                file_count += 1
                used_bytes += item.stat().st_size
            elif item.is_dir():
                folder_count += 1
        except OSError:
            # A file can disappear or become unreadable during the scan.
            continue

    disk = shutil.disk_usage(directory)
    return {
        "path": str(directory),
        "used_bytes": used_bytes,
        "used_human": format_size(used_bytes),
        "file_count": file_count,
        "folder_count": folder_count,
        "disk_used_human": format_size(disk.used),
        "disk_total_human": format_size(disk.total),
        "disk_percent": round(disk.used / disk.total * 100) if disk.total else 0,
    }


def get_user_storage_stats(users: list[User], limit_bytes: int) -> dict[str, dict]:
    """Return quota usage for each account without creating missing folders."""
    stats = {}
    for user in users:
        used_bytes = get_directory_size(settings.USER_FILES_DIR / user.username)
        stats[user.username] = {
            "used_bytes": used_bytes,
            "used_human": format_size(used_bytes),
            "percent": min(100, round(used_bytes / limit_bytes * 100, 1)),
        }
    return stats


def get_shared_directories() -> list[str]:
    """List top-level shared folders that an administrator can grant access to."""
    shared_dir = get_shared_directory()
    return sorted(
        item.name
        for item in shared_dir.iterdir()
        if item.is_dir() and item.name != ".uploads"
    )

# ============ ADMIN ROUTES ============

@router.get("/admin")
async def admin_panel(request: Request, search: str = "", page: int = 1):
    """Admin Panel - User management"""
    current_user = get_current_user_from_cookie(request)
    
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    # Check if user is admin
    if not current_user.is_admin:
        raise HTTPException(403, "Admin privileges required")
    
    # Load, filter, and paginate users for the management list.
    all_users = User.get_all()
    search = search.strip()
    if search:
        search_term = search.casefold()
        filtered_users = [
            user
            for user in all_users
            if search_term in user.username.casefold()
            or search_term in (user.email or "").casefold()
            or search_term in (user.full_name or "").casefold()
        ]
    else:
        filtered_users = all_users

    total_pages = max(1, (len(filtered_users) + USERS_PER_PAGE - 1) // USERS_PER_PAGE)
    page = max(1, min(page, total_pages))
    start_index = (page - 1) * USERS_PER_PAGE
    users = filtered_users[start_index:start_index + USERS_PER_PAGE]
    page_numbers = range(max(1, page - 2), min(total_pages, page + 2) + 1)
    
    # Get directory list for permission assignment
    directories = get_shared_directories()
    private_storage = get_storage_stats(settings.USER_FILES_DIR)
    shared_storage = get_storage_stats(get_shared_directory())
    user_limit_bytes = get_user_storage_limit_bytes()
    user_storage = get_user_storage_stats(users, user_limit_bytes)
    
    return templates.TemplateResponse(
        name="admin.html",
        request=request,
        context={
            "user": current_user.username,
            "current_user_id": current_user.id,
            "is_admin": current_user.is_admin,
            "users": all_users,
            "paged_users": users,
            "directories": directories,
            "private_storage": private_storage,
            "shared_storage": shared_storage,
            "user_storage": user_storage,
            "user_storage_limit_human": format_size(user_limit_bytes),
            "search": search,
            "page": page,
            "total_pages": total_pages,
            "page_numbers": page_numbers,
            "matching_user_count": len(filtered_users),
            "request": request
        }
    )


@router.get("/admin/users/{user_id}/edit")
async def edit_user_page(request: Request, user_id: int):
    """Edit user page"""
    current_user = get_current_user_from_cookie(request)
    
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    if not current_user.is_admin:
        raise HTTPException(403, "Admin privileges required")
    
    user = User.get(user_id)
    if not user:
        raise HTTPException(404, "User not found")
    
    directories = get_shared_directories()
    
    return templates.TemplateResponse(
        name="edit_user.html",
        request=request,
        context={
            "user": current_user.username,
            "edit_user": user,
            "directories": directories,
            "request": request
        }
    )


@router.post("/admin/users/{user_id}/update")
async def update_user(
    request: Request,
    user_id: int,
    full_name: str = Form(None),
    email: str = Form(None),
    role: str = Form(None),
    is_active: bool = Form(False),
    shared_access_mode: str = Form("selected"),
    directories: list[str] = Form([]),
):
    """Update user information"""
    current_user = get_current_user_from_cookie(request)
    
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    if not current_user.is_admin:
        raise HTTPException(403, "Admin privileges required")
    
    user = User.get(user_id)
    if not user:
        raise HTTPException(404, "User not found")
    
    # Update user fields
    if full_name:
        user.full_name = full_name
    if email:
        user.email = email
    if role:
        user.role = role
        user.is_admin = role == "admin"
    if is_active is not None:
        user.is_active = is_active
    
    available_directories = set(get_shared_directories())
    if shared_access_mode == "all":
        user.allowed_directories = ["*"]
    elif shared_access_mode == "selected":
        user.allowed_directories = [
            directory for directory in directories if directory in available_directories
        ]
    else:
        raise HTTPException(400, "Invalid shared access mode")
    
    user.save()
    
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/users/{user_id}/delete")
async def delete_user(request: Request, user_id: int):
    """Delete a user"""
    current_user = get_current_user_from_cookie(request)
    
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    if not current_user.is_admin:
        raise HTTPException(403, "Admin privileges required")
    
    user = User.get(user_id)
    if not user:
        raise HTTPException(404, "User not found")
    
    # Prevent deleting yourself
    if user.id == current_user.id:
        raise HTTPException(400, "You cannot delete your own account")
    
    user.delete()
    
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/users/{user_id}/toggle-status")
async def toggle_user_status(request: Request, user_id: int):
    """Enable/disable user account"""
    current_user = get_current_user_from_cookie(request)
    
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    if not current_user.is_admin:
        raise HTTPException(403, "Admin privileges required")
    
    user = User.get(user_id)
    if not user:
        raise HTTPException(404, "User not found")
    
    # Prevent disabling yourself
    if user.id == current_user.id:
        raise HTTPException(400, "You cannot disable your own account")
    
    user.is_active = not user.is_active
    user.save()
    
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/users/{user_id}/change-password")
async def change_user_password(
    request: Request,
    user_id: int,
    new_password: str = Form(...)
):
    """Change user password (admin only)"""
    current_user = get_current_user_from_cookie(request)
    
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    if not current_user.is_admin:
        raise HTTPException(403, "Admin privileges required")
    
    user = User.get(user_id)
    if not user:
        raise HTTPException(404, "User not found")
    
    # Validate password strength
    is_valid, message = validate_password_strength(new_password)
    if not is_valid:
        raise HTTPException(400, message)
    
    user.change_password(new_password)
    
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/users/create")
async def create_user_admin(
    request: Request,
    username: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    role: str = Form("user"),
    is_active: bool = Form(True)
):
    """Create a new user (admin only)"""
    current_user = get_current_user_from_cookie(request)
    
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    
    if not current_user.is_admin:
        raise HTTPException(403, "Admin privileges required")
    
    # Check if username exists
    if User.get_by_username(username):
        raise HTTPException(400, "Username already exists")
    
    # Validate password
    is_valid, message = validate_password_strength(password)
    if not is_valid:
        raise HTTPException(400, message)
    
    # Create user
    User.create_user(
        username=username,
        password=password,
        email=email,
        role=role,
        is_admin=role == "admin",
        is_active=is_active
    )
    
    return RedirectResponse(url="/admin", status_code=303)


@router.get("/admin/api/users/{user_id}")
async def get_user_api(request: Request, user_id: int):
    """Get user data as JSON for admin panel"""
    current_user = get_current_user_from_cookie(request)
    
    if not current_user:
        return JSONResponse({"error": "Not authenticated"}, status_code=401)
    
    if not current_user.is_admin:
        return JSONResponse({"error": "Admin privileges required"}, status_code=403)
    
    user = User.get(user_id)
    if not user:
        return JSONResponse({"error": "User not found"}, status_code=404)
    
    return JSONResponse({
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": user.is_active,
        "allowed_directories": getattr(user, 'allowed_directories', []),
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "last_login": user.last_login.isoformat() if user.last_login else None
    })
