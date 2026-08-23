from fastapi import HTTPException
from pathlib import Path

def safe_join(base: Path, target: str) -> Path:
    target_path = (base / target).resolve()

    try:
        target_path.relative_to(base.resolve())
    except ValueError:
        raise HTTPException(status_code=403, detail="Access denied")

    return target_path
