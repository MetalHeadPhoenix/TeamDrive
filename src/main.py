from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware

from src.routers import pages, auth, admin
from src.database import init_db, close_db
from src.config import settings

# Add custom filter for file size formatting
def format_size_filter(size):
    if size == 0:
        return "0 B"
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size < 1024.0:
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} PB"



@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handle startup and shutdown events"""
    # Startup
    print("Starting up...")
    init_db()  # Initialize database tables
    print("✓ Database initialized")
    yield
    # Shutdown
    print("Shutting down...")
    close_db()



def create_app() -> FastAPI:
    app = FastAPI(
        title="TeamDrive",
        description="Secure, self-hosted file management for teams.",
        version="1.0.0",
        lifespan=lifespan
    )

    # --- Static files ---
    app.mount("/static", StaticFiles(directory="src/static"), name="static")

    # --- Template engine ---
    templates = Jinja2Templates(directory="src/templates")
    templates.env.filters['format_size'] = format_size_filter

    app.state.templates = templates

    # --- Middleware (optional CORS for web clients) ---
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # --- Routers ---
    app.include_router(pages.router)
    app.include_router(auth.router)
    app.include_router(admin.router)



    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.main:app", host="0.0.0.0", port=8000, reload=True)
