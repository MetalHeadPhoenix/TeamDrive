from fastapi import APIRouter, Request, HTTPException, Form
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path
from datetime import datetime, timedelta

from src.config import settings
from src.database.models import User
from src.utils.auth import (
    authenticate_user,
    create_access_token,
    get_current_user_from_cookie,
    validate_password_strength
)
from src.utils.hashing import verify_password
router = APIRouter()

# Setup templates
TEMPLATES_DIR = Path(__file__).parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@router.get("/login")
async def login_page(request: Request, error: str = None):
    """Login page"""
    current_user = get_current_user_from_cookie(request)

    # If already logged in, redirect to home
    if current_user:
        return RedirectResponse(url="/", status_code=303)

    return templates.TemplateResponse(
        name="login.html",
        request=request,
        context={"error": error, "request": request}
    )


@router.post("/login")
async def login(request: Request, username: str = Form(...), password: str = Form(...)):
    """Handle login form submission"""
    # Authenticate user
    user = authenticate_user(username, password)

    if not user:
        pending_user = User.get_by_username(username)
        if (
            pending_user
            and not pending_user.is_active
            and verify_password(password, pending_user.password)
        ):
            return templates.TemplateResponse(
                name="login.html",
                request=request,
                context={
                    "error": "Your account is waiting for administrator approval.",
                    "request": request,
                },
                status_code=403,
            )
        return templates.TemplateResponse(
            name="login.html",
            request=request,
            context={"error": "Invalid username or password",
                     "request": request},
            status_code=401
        )

    # Create JWT token
    access_token_expires = timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": username},
        expires_delta=access_token_expires
    )

    # Redirect to home with cookie
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        key="access_token",
        value=f"Bearer {access_token}",
        httponly=True,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        secure=False,
        samesite="lax",
        path="/"
    )
    return response


@router.post("/login/guest")
async def login_as_guest():
    """Create a restricted session that can access Public Files only."""
    token = create_access_token(data={"sub": "__guest__"}, expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    response = RedirectResponse(url="/public", status_code=303)
    response.set_cookie("access_token", f"Bearer {token}", httponly=True, max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60, secure=False, samesite="lax", path="/")
    return response


@router.get("/signup")
async def signup_page(request: Request, error: str = None, success: str = None):
    """Signup page"""
    current_user = get_current_user_from_cookie(request)

    # If already logged in, redirect to home
    if current_user:
        return RedirectResponse(url="/", status_code=303)

    return templates.TemplateResponse(
        name="signup.html",
        request=request,
        context={"error": error, "success": success, "request": request}
    )


@router.post("/signup")
async def signup(
    request: Request,
    username: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(...)
):

    # Check if passwords match
    if password != confirm_password:
        return templates.TemplateResponse(
            name="signup.html",
            request=request,
            context={"error": "Passwords do not match", "request": request},
            status_code=400
        )

    # Check password strength
    is_valid, strength_message = validate_password_strength(password)
    if not is_valid:
        return templates.TemplateResponse(
            name="signup.html",
            request=request,
            context={"error": strength_message, "request": request},
            status_code=400
        )

    # Check if username already exists
    if User.get_by_username(username) != None:
        return templates.TemplateResponse(
            name="signup.html",
            request=request,
            context={"error": "Username already exists", "request": request},
            status_code=400
        )

    # Check if email already exists
    if User.get_by_email(email) != None:
        return templates.TemplateResponse(
            name="signup.html",
            request=request,
            context={"error": "email already exists", "request": request},
            status_code=400
        )

    # Create new user
    User.create_user(
        username=username,
        password=password,
        email=email,
        is_active=False,
        role="user",
    )

    # Render login page with success message
    return templates.TemplateResponse(
        name="login.html",
        request=request,
        context={
            "success": "Account created. Please wait for an administrator to approve your access.",
            "request": request
        }
    )


@router.get("/logout")
async def logout():
    """Logout user by deleting the JWT cookie"""
    response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie("access_token", path="/")
    return response
