from fastapi import APIRouter, Request, HTTPException, Form, Depends, UploadFile, File
from fastapi.responses import FileResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from src.utils.path_safe import safe_join
import shutil
from pathlib import Path
from src.config import (
    get_project_logo,
    get_shared_directory,
    get_public_directory,
    get_user_directory,
    get_user_storage_limit_bytes,
    settings,
)


from src.database.models import User
from src.utils.auth import (
    get_current_user,
    get_current_user_or_redirect,
    get_current_user_from_cookie
    , is_guest_session
)
from src.services.directory_service import (
    get_file_info,
    read_text_file,
    is_text_file,
    is_image_file,
    is_video_file,
    is_audio_file,
    format_file_size,
    get_directory_size,
    list_directory_contents,
    search_directory_contents,
)
from src.services.audit_log import log_file_transfer

router = APIRouter()

# Setup templates
TEMPLATES_DIR = Path(__file__).parent.parent / "templates"
STATIC_DIR = Path(__file__).parent.parent / "static"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def ensure_user_storage_quota(user_dir: Path, additional_bytes: int) -> None:
    """Reject an upload when it would exceed the configured per-user quota."""
    used_bytes = get_directory_size(user_dir)
    limit_bytes = get_user_storage_limit_bytes()
    if used_bytes + additional_bytes > limit_bytes:
        limit_gb = settings.USER_STORAGE_LIMIT_GB
        used_gb = used_bytes / 1024**3
        raise HTTPException(
            status_code=413,
            detail=(
                f"Storage limit exceeded. You are using {used_gb:.2f} GB of "
                f"your {limit_gb:g} GB limit."
            ),
        )


def is_valid_upload_id(file_uid: str) -> bool:
    """Allow safe client upload IDs while rejecting path-like values."""
    return (
        bool(file_uid)
        and len(file_uid) <= 200
        and all(character.isalnum() or character in "._-" for character in file_uid)
    )


def ensure_shared_access(user: User, subpath: str = "") -> set[str] | None:
    """Return permitted shared roots or reject an unauthorized shared request."""
    if user.is_admin or user.role == "content_manager" or "*" in (user.allowed_directories or []):
        return None

    permitted_directories = set(user.allowed_directories or [])
    if not subpath:
        return permitted_directories

    top_level_directory = Path(subpath).parts[0] if Path(subpath).parts else ""
    if top_level_directory not in permitted_directories:
        raise HTTPException(403, "You do not have access to this shared directory")
    return permitted_directories

def can_manage_content(user: User | None) -> bool:
    return bool(user and (user.is_admin or user.role == "content_manager"))


@router.get("/")
async def home(request: Request):
    """Home page - shows user's personal directory with stats"""
    current_user = get_current_user_from_cookie(request)

    if not current_user:
        return RedirectResponse(url="/login", status_code=303)

    # Get user's personal directory
    user_dir = get_user_directory(current_user.username)

    # Calculate statistics
    file_count = 0
    folder_count = 0
    total_size = 0

    if user_dir.exists():
        for item in user_dir.rglob("*"):
            if item.is_file():
                file_count += 1
                total_size += item.stat().st_size
            elif item.is_dir():
                folder_count += 1

    total_size_mb = round(total_size / (1024 * 1024), 2)
    storage_limit_bytes = get_user_storage_limit_bytes()
    storage_usage_percent = min(100, round(total_size / storage_limit_bytes * 100, 1))

    return templates.TemplateResponse(
        name="index.html",
        request=request,
        context={
            "user": current_user.username,
            "is_admin": current_user.is_admin if hasattr(current_user, 'is_admin') else False,
            "file_count": file_count,
            "folder_count": folder_count - 1,  # Subtract the root folder itself
            "total_size_mb": total_size_mb,
            "storage_used_human": format_file_size(total_size),
            "storage_limit_human": format_file_size(storage_limit_bytes),
            "storage_usage_percent": storage_usage_percent,
            "request": request
        }
    )


@router.get("/search")
async def search_all_accessible_files(request: Request, search: str = ""):
    user = get_current_user_from_cookie(request)
    if not user: return RedirectResponse(url="/login", status_code=303)
    query = search.strip()[:100]
    results = []
    for item in search_directory_contents(get_user_directory(user.username), query):
        item["source"] = "Private"; item["url"] = f"/browse/{user.username}?subpath={item['path']}" if item["is_dir"] else f"/download/{user.username}?file_path={item['path']}"; results.append(item)
    allowed = ensure_shared_access(user)
    for item in search_directory_contents(get_shared_directory(), query, allowed):
        item["source"] = "Shared"; item["url"] = f"/shared?subpath={item['path']}" if item["is_dir"] else f"/shared/download?file_path={item['path']}"; results.append(item)
    for item in search_directory_contents(get_public_directory(), query):
        item["source"] = "Public"; item["url"] = f"/public?subpath={item['path']}" if item["is_dir"] else f"/public/download?file_path={item['path']}"; results.append(item)
    return templates.TemplateResponse(name="search_results.html", request=request, context={"user": user.username, "search": query, "results": results[:200]})


@router.get("/logo", include_in_schema=False)
async def project_logo():
    """Serve the optional project-root logo without exposing project files."""
    logo_path = get_project_logo()
    if not logo_path:
        raise HTTPException(404, "Logo not found")
    return FileResponse(logo_path)


@router.get("/favicon.ico", include_in_schema=False)
async def favicon():
    """Serve the browser's conventional favicon URL without a 404."""
    return FileResponse(
        STATIC_DIR / "favicon.svg",
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=604800"},
    )


@router.get("/shared")
async def browse_shared(request: Request, subpath: str = "", search: str = ""):
    """Browse the read-only directory shared by all signed-in users."""
    current_user = get_current_user_from_cookie(request)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)

    shared_dir = get_shared_directory()
    permitted_directories = ensure_shared_access(current_user, subpath)
    if subpath:
        requested_path = safe_join(shared_dir, subpath)
        if not requested_path.exists():
            raise HTTPException(404, "Path not found")
        if requested_path.is_file():
            return RedirectResponse(
                url=f"/shared/download?file_path={subpath}", status_code=303
            )

    search = search.strip()[:100]
    items = search_directory_contents(shared_dir, search, permitted_directories) if search else list_directory_contents(shared_dir, subpath)
    if not search and permitted_directories is not None and not subpath:
        items = [
            item for item in items
            if item["is_dir"] and item["name"] in permitted_directories
        ]

    return templates.TemplateResponse(
        name="shared_browse.html",
        request=request,
        context={
            "items": items,
            "subpath": subpath,
            "user": current_user.username,
            "is_admin": current_user.is_admin,
            "can_manage_content": can_manage_content(current_user),
            "search": search,
            "request": request,
        },
    )


@router.get("/public")
async def browse_public(request: Request, subpath: str = "", search: str = ""):
    """Browse public files as an approved user or restricted guest."""
    current_user = get_current_user_from_cookie(request)
    guest = is_guest_session(request)
    if not current_user and not guest:
        return RedirectResponse(url="/login", status_code=303)
    public_dir = get_public_directory()
    if subpath:
        requested = safe_join(public_dir, subpath)
        if not requested.exists():
            raise HTTPException(404, "Path not found")
        if requested.is_file():
            return RedirectResponse(url=f"/public/download?file_path={subpath}", status_code=303)
    search = search.strip()[:100]
    return templates.TemplateResponse(
        name="public_browse.html",
        request=request,
        context={
            "items": search_directory_contents(public_dir, search) if search else list_directory_contents(public_dir, subpath),
            "subpath": subpath,
            "search": search,
            "user": current_user.username if current_user else "Guest",
            "is_guest": guest,
            "is_admin": can_manage_content(current_user),
            "can_manage_content": can_manage_content(current_user),
        },
    )


@router.get("/public/download")
async def download_public(request: Request, file_path: str):
    current_user = get_current_user_from_cookie(request)
    if not current_user and not is_guest_session(request):
        return RedirectResponse(url="/login", status_code=303)
    file = safe_join(get_public_directory(), file_path)
    if not file.is_file():
        raise HTTPException(404, "File not found")
    return FileResponse(file, filename=file.name)


@router.get("/public/view")
async def view_public_text(request: Request, file_path: str):
    user = get_current_user_from_cookie(request)
    if not user and not is_guest_session(request): return RedirectResponse(url="/login", status_code=303)
    file = safe_join(get_public_directory(), file_path)
    if not file.is_file() or not is_text_file(file): raise HTTPException(404, "Text file not found")
    return templates.TemplateResponse(name="view_text.html", request=request, context={"username": user.username if user else "guest", "user": user.username if user else "Guest", "file_path": file_path, "file_name": file.name, "file_info": get_file_info(file), "content": read_text_file(file), "back_url": "/public", "download_url": f"/public/download?file_path={file_path}"})

@router.get("/public/pdf")
async def view_public_pdf(request: Request, file_path: str):
    user = get_current_user_from_cookie(request)
    if not user and not is_guest_session(request): return RedirectResponse(url="/login", status_code=303)
    file = safe_join(get_public_directory(), file_path)
    if not file.is_file() or file.suffix.lower() != ".pdf": raise HTTPException(404, "PDF not found")
    return templates.TemplateResponse(name="view_pdf.html", request=request, context={"file_name":file.name,"back_url":"/public","download_url":f"/public/download?file_path={file_path}","preview_url":f"/public/download?file_path={file_path}"})


@router.get("/shared/view")
async def view_shared_text(request: Request, file_path: str):
    user = get_current_user_from_cookie(request)
    if not user: return RedirectResponse(url="/login", status_code=303)
    ensure_shared_access(user, file_path)
    file = safe_join(get_shared_directory(), file_path)
    if not file.is_file() or not is_text_file(file): raise HTTPException(404, "Text file not found")
    return templates.TemplateResponse(name="view_text.html", request=request, context={"username": user.username, "user": user.username, "file_path": file_path, "file_name": file.name, "file_info": get_file_info(file), "content": read_text_file(file), "back_url": "/shared", "download_url": f"/shared/download?file_path={file_path}"})

@router.get("/shared/pdf")
async def view_shared_pdf(request: Request, file_path: str):
    user = get_current_user_from_cookie(request)
    if not user: return RedirectResponse(url="/login", status_code=303)
    ensure_shared_access(user, file_path); file = safe_join(get_shared_directory(), file_path)
    if not file.is_file() or file.suffix.lower() != ".pdf": raise HTTPException(404, "PDF not found")
    return templates.TemplateResponse(name="view_pdf.html", request=request, context={"file_name":file.name,"back_url":"/shared","download_url":f"/shared/download?file_path={file_path}","preview_url":f"/shared/download?file_path={file_path}"})


def require_public_admin(request: Request) -> User:
    user = get_current_user_from_cookie(request)
    if not user:
        raise HTTPException(401, "Sign in as an administrator to manage public files")
    if not can_manage_content(user):
        raise HTTPException(403, "Content manager privileges required")
    return user


@router.post("/public/upload")
async def upload_public(request: Request, file: UploadFile = File(...), subpath: str = Form("")):
    require_public_admin(request)
    directory = safe_join(get_public_directory(), subpath) if subpath else get_public_directory()
    name = (file.filename or "").replace("/", "").replace("\\", "").strip()
    if not name or name in {".", ".."} or not directory.is_dir():
        raise HTTPException(400, "Invalid upload destination or filename")
    target = safe_join(directory, name)
    if target.exists():
        raise HTTPException(400, "An item with this name already exists")
    try:
        with target.open("wb") as output:
            shutil.copyfileobj(file.file, output)
    finally:
        await file.close()
    return RedirectResponse(url=f"/public?subpath={subpath}" if subpath else "/public", status_code=303)


@router.post("/public/create-folder")
async def create_public_folder(request: Request, folder_name: str = Form(...), subpath: str = Form("")):
    require_public_admin(request)
    name = folder_name.strip()
    if not name or name in {".", ".."} or Path(name).name != name:
        raise HTTPException(400, "Invalid folder name")
    directory = safe_join(get_public_directory(), subpath) if subpath else get_public_directory()
    target = safe_join(directory, name)
    if not directory.is_dir() or target.exists():
        raise HTTPException(400, "Folder already exists or destination is invalid")
    target.mkdir()
    return RedirectResponse(url=f"/public?subpath={subpath}" if subpath else "/public", status_code=303)


@router.post("/public/delete")
async def delete_public_item(request: Request, item_name: str = Form(...), subpath: str = Form("")):
    require_public_admin(request)
    if not item_name or item_name in {".", ".."} or Path(item_name).name != item_name:
        raise HTTPException(400, "Invalid item name")
    directory = safe_join(get_public_directory(), subpath) if subpath else get_public_directory()
    target = safe_join(directory, item_name)
    if target.is_file(): target.unlink()
    elif target.is_dir(): shutil.rmtree(target)
    else: raise HTTPException(404, "Item not found")
    return RedirectResponse(url=f"/public?subpath={subpath}" if subpath else "/public", status_code=303)


@router.post("/public/rename")
async def rename_public_item(request: Request, item_name: str = Form(...), new_name: str = Form(...), subpath: str = Form("")):
    require_public_admin(request)
    if any(not name.strip() or name.strip() in {".", ".."} or Path(name.strip()).name != name.strip() for name in (item_name, new_name)):
        raise HTTPException(400, "Invalid item name")
    directory = safe_join(get_public_directory(), subpath) if subpath else get_public_directory()
    source, destination = safe_join(directory, item_name.strip()), safe_join(directory, new_name.strip())
    if not source.exists() or destination.exists(): raise HTTPException(400, "Source not found or destination already exists")
    source.rename(destination)
    return RedirectResponse(url=f"/public?subpath={subpath}" if subpath else "/public", status_code=303)


@router.post("/shared/upload")
async def upload_shared_file(
    request: Request,
    file: UploadFile = File(...),
    subpath: str = Form(""),
):
    """Allow administrators to upload a file to the shared directory."""
    current_user = get_current_user_from_cookie(request)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not can_manage_content(current_user):
        raise HTTPException(403, "Content manager privileges required")

    shared_dir = get_shared_directory()
    upload_dir = safe_join(shared_dir, subpath) if subpath else shared_dir
    if not upload_dir.is_dir():
        raise HTTPException(404, "Destination folder not found")

    filename = (file.filename or "").replace("/", "").replace("\\", "").strip()
    if filename in {"", ".", ".."}:
        raise HTTPException(400, "Invalid filename")

    destination = safe_join(upload_dir, filename)
    if destination.exists():
        raise HTTPException(400, f"File '{filename}' already exists")

    try:
        with destination.open("wb") as output:
            shutil.copyfileobj(file.file, output)
    except OSError as error:
        raise HTTPException(500, f"Error uploading file: {error}")
    finally:
        await file.close()

    log_file_transfer(request, current_user.username, "shared_upload", destination)

    redirect_url = "/shared"
    if subpath:
        redirect_url += f"?subpath={subpath}"
    return RedirectResponse(url=redirect_url, status_code=303)


@router.post("/shared/delete")
async def delete_shared_item(
    request: Request,
    item_name: str = Form(...),
    subpath: str = Form(""),
):
    """Allow administrators to remove a file or directory from shared storage."""
    current_user = get_current_user_from_cookie(request)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not can_manage_content(current_user):
        raise HTTPException(403, "Content manager privileges required")

    # This endpoint intentionally accepts a single item name, never a path.
    if item_name in {"", ".", ".."} or Path(item_name).name != item_name:
        raise HTTPException(400, "Invalid filename")

    shared_dir = get_shared_directory()
    parent_dir = safe_join(shared_dir, subpath) if subpath else shared_dir
    if not parent_dir.is_dir():
        raise HTTPException(404, "Folder not found")

    target = safe_join(parent_dir, item_name)
    try:
        if target.is_file():
            target.unlink()
        elif target.is_dir():
            shutil.rmtree(target)
        else:
            raise HTTPException(404, "File or folder not found")
    except OSError as error:
        raise HTTPException(500, f"Error deleting file or folder: {error}")

    redirect_url = "/shared"
    if subpath:
        redirect_url += f"?subpath={subpath}"
    return RedirectResponse(url=redirect_url, status_code=303)


@router.post("/shared/create-folder")
async def create_shared_folder(
    request: Request,
    folder_name: str = Form(...),
    subpath: str = Form(""),
):
    """Allow administrators to create a folder in the shared directory."""
    current_user = get_current_user_from_cookie(request)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not can_manage_content(current_user):
        raise HTTPException(403, "Content manager privileges required")

    folder_name = folder_name.strip()
    if folder_name in {"", ".", ".."} or Path(folder_name).name != folder_name:
        raise HTTPException(400, "Invalid folder name")

    shared_dir = get_shared_directory()
    parent_dir = safe_join(shared_dir, subpath) if subpath else shared_dir
    if not parent_dir.is_dir():
        raise HTTPException(404, "Destination folder not found")

    new_folder = safe_join(parent_dir, folder_name)
    if new_folder.exists():
        raise HTTPException(400, "A file or folder with that name already exists")

    try:
        new_folder.mkdir()
    except OSError as error:
        raise HTTPException(500, f"Error creating folder: {error}")

    redirect_url = "/shared"
    if subpath:
        redirect_url += f"?subpath={subpath}"
    return RedirectResponse(url=redirect_url, status_code=303)


@router.post("/shared/rename")
async def rename_shared_item(
    request: Request,
    item_name: str = Form(...),
    new_name: str = Form(...),
    subpath: str = Form(""),
):
    """Allow administrators to rename a file or folder in shared storage."""
    current_user = get_current_user_from_cookie(request)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not can_manage_content(current_user):
        raise HTTPException(403, "Content manager privileges required")

    item_name = item_name.strip()
    new_name = new_name.strip()
    for name in (item_name, new_name):
        if (
            name in {"", ".", ".."}
            or Path(name).name != name
            or "/" in name
            or "\\" in name
        ):
            raise HTTPException(400, "Invalid file or folder name")

    shared_dir = get_shared_directory()
    parent_dir = safe_join(shared_dir, subpath) if subpath else shared_dir
    if not parent_dir.is_dir():
        raise HTTPException(404, "Folder not found")

    old_path = safe_join(parent_dir, item_name)
    new_path = safe_join(parent_dir, new_name)
    if not old_path.exists():
        raise HTTPException(404, "File or folder not found")
    if old_path != new_path and new_path.exists():
        raise HTTPException(400, "A file or folder with that name already exists")

    try:
        if old_path != new_path:
            old_path.rename(new_path)
    except OSError as error:
        raise HTTPException(500, f"Error renaming item: {error}")

    redirect_url = "/shared"
    if subpath:
        redirect_url += f"?subpath={subpath}"
    return RedirectResponse(url=redirect_url, status_code=303)


@router.get("/shared/download")
async def download_shared_file(request: Request, file_path: str):
    """Download a file from the shared directory for any signed-in user."""
    current_user = get_current_user_from_cookie(request)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)

    ensure_shared_access(current_user, file_path)
    full_path = safe_join(get_shared_directory(), file_path)
    if not full_path.is_file():
        raise HTTPException(404, "File not found")
    log_file_transfer(request, current_user.username, "shared_download", full_path)
    return FileResponse(full_path, filename=full_path.name)


@router.get("/browse/{username}")
async def browse_user(
    request: Request,
    username: str,
    subpath: str = "",
    search: str = "",
):
    """Browse files and directories for a specific user"""

    # Check if user is logged in
    current_user = get_current_user_from_cookie(request)

    if not current_user:
        return RedirectResponse(url="/login", status_code=303)

    # Security: Users can only browse their own directory
    if username != current_user.username:
        raise HTTPException(
            403, "Access denied! You can only access your own files.")

    # Get user's personal directory
    user_dir = get_user_directory(current_user.username)

    # Security: Prevent path traversal attacks
    if subpath:
        requested_path = safe_join(user_dir, subpath)

        # Check if path exists
        if not requested_path.exists():
            raise HTTPException(404, "Path not found")

        # If it's a file, redirect to view or download
        if requested_path.is_file():
            return RedirectResponse(url=f"/view/{username}?file_path={subpath}", status_code=303)

    search = search.strip()[:100]
    items = search_directory_contents(user_dir, search) if search else list_directory_contents(user_dir, subpath)

    # Get current directory name for display
    current_dir = subpath.split("/")[-1] if subpath else "My Files"

    return templates.TemplateResponse(
        name="browse.html",
        request=request,
        context={
            "username": current_user.username,
            "items": items,
            "subpath": subpath,
            "current_dir": current_dir,
            "user": current_user.username,
            "search": search,
            "request": request
        }
    )


@router.post("/delete/{username}")
async def delete_item(
    request: Request,
    username: str,
    item_path: str = Form(...),
    subpath: str = Form("")
):
    """Delete a file or folder"""

    current_user = get_current_user_from_cookie(request)

    if not current_user:
        return RedirectResponse(url="/login", status_code=303)

    # Security check
    if username != current_user.username:
        raise HTTPException(403, "Access denied")

    user_dir = get_user_directory(current_user.username)

    # Build full path
    if subpath:
        full_path = user_dir / subpath / item_path
    else:
        full_path = user_dir / item_path

    # Security: Ensure path is within user directory
    try:
        full_path.resolve().relative_to(user_dir.resolve())
    except ValueError:
        raise HTTPException(403, "Access denied")

    # Check if path exists
    if not full_path.exists():
        raise HTTPException(404, "Item not found")

    # Delete item
    try:
        if full_path.is_file():
            full_path.unlink()
        elif full_path.is_dir():
            shutil.rmtree(full_path)
    except Exception as e:
        raise HTTPException(500, f"Error deleting item: {str(e)}")

    # Redirect back
    redirect_path = f"/browse/{username}"
    if subpath:
        redirect_path += f"?subpath={subpath}"

    return RedirectResponse(url=redirect_path, status_code=303)


@router.post("/rename/{username}")
async def rename_file(
    request: Request,
    username: str,
    old_name: str = Form(...),
    new_name: str = Form(...),
    subpath: str = Form(""),
):
    """Rename an item in the signed-in user's personal directory."""
    current_user = get_current_user_from_cookie(request)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if username != current_user.username:
        raise HTTPException(403, "Access denied")

    old_name = old_name.strip()
    new_name = new_name.strip()
    for name in (old_name, new_name):
        if (
            name in {"", ".", ".."}
            or Path(name).name != name
            or "/" in name
            or "\\" in name
        ):
            raise HTTPException(400, "Invalid filename")

    user_dir = get_user_directory(current_user.username)
    parent_dir = safe_join(user_dir, subpath) if subpath else user_dir
    if not parent_dir.is_dir():
        raise HTTPException(404, "Folder not found")

    old_path = safe_join(parent_dir, old_name)
    new_path = safe_join(parent_dir, new_name)
    if not old_path.exists():
        raise HTTPException(404, "File or folder not found")
    if old_path != new_path and new_path.exists():
        raise HTTPException(400, "A file or folder with that name already exists")

    try:
        if old_path != new_path:
            old_path.rename(new_path)
    except OSError as error:
        raise HTTPException(500, f"Error renaming file: {error}")

    redirect_url = f"/browse/{username}"
    if subpath:
        redirect_url += f"?subpath={subpath}"
    return RedirectResponse(url=redirect_url, status_code=303)


@router.get("/download/{username}")
async def download_file(
    request: Request,
    username: str,
    file_path: str
):
    """Download a file"""
    current_user = get_current_user_from_cookie(request)

    if not current_user:
        return RedirectResponse(url="/login", status_code=303)

    # Security check
    if username != current_user.username:
        raise HTTPException(403, "Access denied")

    user_dir = get_user_directory(current_user.username)

    # Security: Prevent path traversal
    full_path = user_dir / file_path
    try:
        full_path.resolve().relative_to(user_dir.resolve())
    except ValueError:
        raise HTTPException(403, "Access denied")

    if not full_path.exists() or not full_path.is_file():
        raise HTTPException(404, "File not found")

    log_file_transfer(request, current_user.username, "private_download", full_path)
    return FileResponse(
        full_path,
        filename=full_path.name,
        media_type="application/octet-stream"
    )


@router.post("/upload/{username}")
async def upload_file_route(
    request: Request,
    username: str,
    file: UploadFile = File(...),
    subpath: str = Form(""),
    chunk_index: int = Form(0),
    total_chunks: int = Form(1),
    file_uid: str = Form("")
):
    """
    Upload a file with support for partial/chunked uploads

    - For small files: total_chunks = 1 (default)
    - For large files: split into multiple chunks and send sequentially
    """
    current_user = get_current_user_from_cookie(request)

    if not current_user:
        return RedirectResponse(url="/login", status_code=303)

    # Security check
    if username != current_user.username:
        raise HTTPException(403, "Access denied")

    user_dir = get_user_directory(current_user.username)

    upload_path = safe_join(user_dir, subpath) if subpath else user_dir
    if not upload_path.is_dir():
        raise HTTPException(404, "Destination folder not found")

    # Sanitize filename
    safe_filename = (file.filename or "").strip()
    if (
        safe_filename in {"", ".", ".."}
        or Path(safe_filename).name != safe_filename
        or "/" in safe_filename
        or "\\" in safe_filename
    ):
        raise HTTPException(400, "Invalid filename")

    # For single file upload (no chunking)
    if total_chunks <= 1:
        file_path = safe_join(upload_path, safe_filename)

        # Check if file already exists
        if file_path.exists():
            raise HTTPException(400, f"File '{safe_filename}' already exists")

        content = await file.read()
        ensure_user_storage_quota(user_dir, len(content))

        # Save file
        try:
            with open(file_path, "wb") as buffer:
                buffer.write(content)
        except Exception as e:
            raise HTTPException(500, f"Error uploading file: {str(e)}")

        log_file_transfer(request, current_user.username, "private_upload", file_path)
        redirect_path = f"/browse/{username}?subpath={subpath}" if subpath else f"/browse/{username}"
        return RedirectResponse(url=redirect_path, status_code=303)

    # For chunked uploads
    else:
        # Create temporary directory for chunks if it doesn't exist
        if not is_valid_upload_id(file_uid):
            raise HTTPException(400, "Invalid upload identifier")
        if chunk_index < 0 or total_chunks < 1 or chunk_index >= total_chunks:
            raise HTTPException(400, "Invalid chunk information")
        content = await file.read()
        ensure_user_storage_quota(user_dir, len(content))
        temp_dir = safe_join(safe_join(upload_path, ".uploads"), file_uid)
        temp_dir.mkdir(parents=True, exist_ok=True)

        # Save chunk
        chunk_path = temp_dir / f"chunk_{chunk_index}"
        try:
            with open(chunk_path, "wb") as buffer:
                buffer.write(content)
        except Exception as e:
            raise HTTPException(500, f"Error uploading chunk: {str(e)}")

        # Check if this is the last chunk
        if chunk_index + 1 == total_chunks:
            # All chunks received, assemble the file
            final_file_path = safe_join(upload_path, safe_filename)

            # Check if file already exists
            if final_file_path.exists():
                # Clean up temp directory
                shutil.rmtree(temp_dir, ignore_errors=True)
                raise HTTPException(
                    400, f"File '{safe_filename}' already exists")

            try:
                # Assemble chunks in order
                with open(final_file_path, "wb") as outfile:
                    for i in range(total_chunks):
                        chunk_file = temp_dir / f"chunk_{i}"
                        if chunk_file.exists():
                            with open(chunk_file, "rb") as infile:
                                outfile.write(infile.read())
                        else:
                            raise Exception(f"Missing chunk {i}")

                # Clean up temp directory
                shutil.rmtree(temp_dir, ignore_errors=True)

                log_file_transfer(request, current_user.username, "private_upload", final_file_path)
                redirect_path = f"/browse/{username}?subpath={subpath}" if subpath else f"/browse/{username}"
                return RedirectResponse(url=redirect_path, status_code=303)

            except Exception as e:
                # Clean up on error
                shutil.rmtree(temp_dir, ignore_errors=True)
                if final_file_path.exists():
                    final_file_path.unlink()
                raise HTTPException(500, f"Error assembling file: {str(e)}")

        # Not the last chunk, return success for this chunk
        return JSONResponse({
            "status": "success",
            "message": f"Chunk {chunk_index + 1}/{total_chunks} uploaded",
            "chunk_index": chunk_index,
            "total_chunks": total_chunks
        })


@router.post("/create-folder/{username}")
async def create_folder(
    request: Request,
    username: str,
    folder_name: str = Form(...),
    subpath: str = Form("")
):
    """Create a new folder"""

    current_user = get_current_user_from_cookie(request)

    if not current_user:
        return RedirectResponse(url="/login", status_code=303)

    # Security check
    if username != current_user.username:
        raise HTTPException(403, "Access denied")

    # Validate folder name
    if not folder_name or folder_name.strip() == "":
        raise HTTPException(400, "Folder name cannot be empty")

    folder_name = folder_name.strip()
    if (
        folder_name in {".", ".."}
        or Path(folder_name).name != folder_name
        or "/" in folder_name
        or "\\" in folder_name
    ):
        raise HTTPException(400, "Invalid folder name")

    user_dir = get_user_directory(current_user.username)

    parent_dir = safe_join(user_dir, subpath) if subpath else user_dir
    if not parent_dir.is_dir():
        raise HTTPException(404, "Destination folder not found")
    folder_path = safe_join(parent_dir, folder_name)

    # Check if folder already exists
    if folder_path.exists():
        raise HTTPException(400, "Folder already exists")

    # Create folder
    try:
        folder_path.mkdir()
    except Exception as e:
        raise HTTPException(500, f"Error creating folder: {str(e)}")

    # Redirect back to the same directory
    redirect_path = f"/browse/{username}"
    if subpath:
        redirect_path += f"?subpath={subpath}"

    return RedirectResponse(url=redirect_path, status_code=303)


@router.get("/view/{username}")
async def view_file(
    request: Request,
    username: str,
    file_path: str,
    response=Depends(get_current_user_or_redirect)
):
    """View file content (for text files) or show preview page"""
    if isinstance(response, RedirectResponse):
        return response

    current_user = response

    # Security check
    if username != current_user.username:
        raise HTTPException(403, "Access denied")

    user_dir = get_user_directory(current_user.username)
    full_path = safe_join(user_dir, file_path)

    if not full_path or not full_path.exists() or not full_path.is_file():
        raise HTTPException(404, "File not found")

    # Get file info
    file_info = get_file_info(full_path)

    # Handle different file types
    if is_text_file(full_path):
        try:
            content = read_text_file(full_path)
            return templates.TemplateResponse(
                name="view_text.html",
                request=request,
                context={
                    "username": current_user.username,
                    "file_path": file_path,
                    "file_name": full_path.name,
                    "file_info": file_info,
                    "content": content,
                    "user": current_user.username,
                    "request": request
                }
            )
        except ValueError as e:
            return templates.TemplateResponse(
                name="view_error.html",
                request=request,
                context={
                    "username": current_user.username,
                    "file_path": file_path,
                    "file_name": full_path.name,
                    "error": str(e),
                    "user": current_user.username,
                    "request": request
                }
            )

    elif is_image_file(full_path):
        # Image preview page
        return templates.TemplateResponse(
            name="view_image.html",
            request=request,
            context={
                "username": current_user.username,
                "file_path": file_path,
                "file_name": full_path.name,
                "file_info": file_info,
                "user": current_user.username,
                "request": request
            }
        )

    elif full_path.suffix.lower() == ".pdf":
        return templates.TemplateResponse(name="view_pdf.html", request=request, context={"file_name":full_path.name,"back_url":f"/browse/{username}","download_url":f"/download/{username}?file_path={file_path}","preview_url":f"/preview/{username}?file_path={file_path}"})

    else:
        # Let the browser handle media and other file types instead of routing
        # to templates that are not part of the application.
        return FileResponse(full_path)


@router.get("/preview/{username}")
async def preview_private_pdf(request: Request, username: str, file_path: str):
    user = get_current_user_from_cookie(request)
    if not user: return RedirectResponse(url="/login", status_code=303)
    if user.username != username: raise HTTPException(403, "Access denied")
    file = safe_join(get_user_directory(username), file_path)
    if not file.is_file() or file.suffix.lower() != ".pdf": raise HTTPException(404, "PDF not found")
    return FileResponse(file, media_type="application/pdf")


# @router.get("/download/{dir_name}")
# def download(dir_name: str, file_path: str):
#     base = settings.ALLOWED_DIRS.get(dir_name)
#     file = safe_join(base, file_path)
#     return FileResponse(file, filename=file.name)


@router.get("/upload-status/{username}")
async def get_upload_status(
    request: Request,
    username: str,
    file_uid: str,
    subpath: str = ""
):
    """
    Get upload status for resuming partial uploads
    Returns which chunks have been uploaded
    """
    current_user = get_current_user_from_cookie(request)

    if not current_user:
        return JSONResponse({"error": "Not authenticated"}, status_code=401)

    if username != current_user.username:
        return JSONResponse({"error": "Access denied"}, status_code=403)

    user_dir = get_user_directory(current_user.username)

    if not is_valid_upload_id(file_uid):
        return JSONResponse({"error": "Invalid upload identifier"}, status_code=400)

    upload_path = safe_join(user_dir, subpath) if subpath else user_dir
    if not upload_path.is_dir():
        return JSONResponse({"error": "Folder not found"}, status_code=404)

    temp_dir = safe_join(safe_join(upload_path, ".uploads"), file_uid)

    if not temp_dir.exists():
        return JSONResponse({
            "file_uid": file_uid,
            "uploaded_chunks": [],
            "total_chunks": 0,
            "can_resume": False
        })

    # Get uploaded chunks
    uploaded_chunks = []
    for chunk_file in temp_dir.glob("chunk_*"):
        try:
            chunk_index = int(chunk_file.name.split("_")[1])
            uploaded_chunks.append(chunk_index)
        except:
            pass

    uploaded_chunks.sort()

    return JSONResponse({
        "file_uid": file_uid,
        "uploaded_chunks": uploaded_chunks,
        "total_chunks": max(uploaded_chunks) + 1 if uploaded_chunks else 0,
        "can_resume": True
    })
