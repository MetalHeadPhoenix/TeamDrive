import os
import shutil
from pathlib import Path
from typing import Iterable
from typing import List, Dict, Any
from datetime import datetime
import mimetypes
from datetime import datetime
from pathlib import Path


def format_file_size(size: int) -> str:
    """Format file size in human readable format"""
    if size == 0:
        return "0 B"
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size < 1024.0:
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} PB"


def get_directory_size(directory: Path) -> int:
    """Calculate the total size of all files below a directory."""
    if not directory.exists():
        return 0

    total_size = 0
    for item in directory.rglob("*"):
        try:
            if item.is_file():
                total_size += item.stat().st_size
        except OSError:
            # Ignore files that disappear or cannot be read during the scan.
            continue
    return total_size


def list_directory_contents(base_path: Path, subpath: str = ""):
    """List contents of a directory"""
    if subpath:
        full_path = base_path / subpath
    else:
        full_path = base_path

    items = []

    try:
        # Add parent directory link if not at root
        if subpath:
            parent_path = "/".join(subpath.split("/")[:-1]) if subpath else ""
            items.append({
                "name": "..",
                "is_dir": True,
                "is_parent": True,
                "path": parent_path,
                "parent_path": "",
                "size": 0,
                "size_human": "",
                "modified": "",
                "extension": None
            })

        # List all items in directory
        for item in sorted(full_path.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            # Internal staging directory used for chunked uploads. It is not
            # user content and should never appear in the file browser.
            if item.name == ".uploads":
                continue
            stat = item.stat()

            if item.is_dir():
                items.append({
                    "name": item.name,
                    "is_dir": True,
                    "is_parent": False,
                    "path": str(item.relative_to(base_path)) if subpath else item.name,
                    "parent_path": str(item.relative_to(base_path).parent) if subpath and item.relative_to(base_path).parent != Path(".") else "",
                    "size": 0,
                    "size_human": "",
                    "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                    "extension": None
                })
            else:
                # For files
                size_bytes = stat.st_size
                size_human = format_file_size(size_bytes)

                items.append({
                    "name": item.name,
                    "is_dir": False,
                    "is_parent": False,
                    "path": str(item.relative_to(base_path)),
                    "parent_path": str(item.relative_to(base_path).parent) if item.relative_to(base_path).parent != Path(".") else "",
                    "size": size_bytes,
                    "size_human": size_human,
                    "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                    "extension": item.suffix.lower()
                })
    except Exception as e:
        print(f"Error listing directory: {e}")

    return items


def search_directory_contents(
    base_path: Path, query: str, allowed_roots: set[str] | None = None, limit: int = 200
) -> list[Dict[str, Any]]:
    """Recursively find user-visible files and folders whose names match query."""
    query = query.strip().casefold()
    if not query or not base_path.is_dir():
        return []

    results = []
    try:
        candidates = sorted(base_path.rglob("*"), key=lambda item: (not item.is_dir(), item.name.casefold()))
        for item in candidates:
            relative_path = item.relative_to(base_path)
            if ".uploads" in relative_path.parts or query not in item.name.casefold():
                continue
            if allowed_roots is not None and (not relative_path.parts or relative_path.parts[0] not in allowed_roots):
                continue
            try:
                stat = item.stat()
            except OSError:
                continue
            results.append({
                "name": item.name,
                "is_dir": item.is_dir(),
                "is_parent": False,
                "path": str(relative_path),
                "parent_path": "" if relative_path.parent == Path(".") else str(relative_path.parent),
                "size": 0 if item.is_dir() else stat.st_size,
                "size_human": "" if item.is_dir() else format_file_size(stat.st_size),
                "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                "extension": None if item.is_dir() else item.suffix.lower(),
            })
            if len(results) >= limit:
                break
    except OSError:
        pass
    return results


def get_file_info(file_path: Path) -> Dict[str, Any]:
    """Get detailed information about a file"""
    stat = file_path.stat()

    # Get MIME type
    mime_type, encoding = mimetypes.guess_type(file_path)

    return {
        "name": file_path.name,
        "size": stat.st_size,
        "size_human": format_file_size(stat.st_size),
        "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        "created": datetime.fromtimestamp(stat.st_ctime).strftime("%Y-%m-%d %H:%M:%S"),
        "extension": file_path.suffix.lower(),
        "mime_type": mime_type or "application/octet-stream",
        "is_text": is_text_file(file_path),
        "is_image": is_image_file(file_path),
        "is_video": is_video_file(file_path),
        "is_audio": is_audio_file(file_path),
        "is_pdf": file_path.suffix.lower() == ".pdf",
    }


def is_text_file(file_path: Path) -> bool:
    """Check if file is a text file"""
    text_extensions = {'.txt', '.py', '.js', '.html', '.css', '.json', '.xml',
                       '.md', '.csv', '.log', '.ini', '.cfg', '.conf', '.yaml', '.yml', '.sh', '.bat'}
    return file_path.suffix.lower() in text_extensions


def is_image_file(file_path: Path) -> bool:
    """Check if file is an image"""
    image_extensions = {'.jpg', '.jpeg', '.png',
                        '.gif', '.bmp', '.svg', '.ico', '.webp'}
    return file_path.suffix.lower() in image_extensions


def is_video_file(file_path: Path) -> bool:
    """Check if file is a video"""
    video_extensions = {'.mp4', '.avi', '.mkv',
                        '.mov', '.wmv', '.flv', '.webm', '.m4v'}
    return file_path.suffix.lower() in video_extensions


def is_audio_file(file_path: Path) -> bool:
    """Check if file is an audio file"""
    audio_extensions = {'.mp3', '.wav', '.ogg',
                        '.m4a', '.flac', '.aac', '.wma'}
    return file_path.suffix.lower() in audio_extensions


def read_text_file(file_path: Path, max_size_mb: int = 5) -> str:
    """Read text file content with size limit"""
    if file_path.stat().st_size > max_size_mb * 1024 * 1024:
        raise ValueError(f"File too large to preview (max {max_size_mb}MB)")

    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return f.read()
    except UnicodeDecodeError:
        # Try with different encoding
        try:
            with open(file_path, 'r', encoding='latin-1') as f:
                return f.read()
        except:
            raise ValueError(
                "Cannot display file content (binary or unsupported encoding)")


def create_directory(base_path: Path, dir_name: str) -> bool:
    """Create a new directory"""
    try:
        new_dir = base_path / dir_name
        new_dir.mkdir(parents=True, exist_ok=False)
        return True
    except Exception:
        return False


def upload_file(base_path: Path, file, filename: str) -> bool:
    """Upload a file to the directory"""
    try:
        file_path = base_path / filename
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        return True
    except Exception:
        return False


def delete_item(base_path: Path, item_path: str) -> bool:
    """Delete a file or directory"""
    try:
        full_path = base_path / item_path
        if full_path.is_file():
            full_path.unlink()
        elif full_path.is_dir():
            shutil.rmtree(full_path)
        return True
    except Exception:
        return False


def rename_item(base_path: Path, old_name: str, new_name: str) -> bool:
    """Rename a file or directory"""
    try:
        old_path = base_path / old_name
        new_path = base_path / new_name
        old_path.rename(new_path)
        return True
    except Exception:
        return False
