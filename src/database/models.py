from sqlalchemy import Boolean, Column, DateTime, Integer, JSON, String
from sqlalchemy.sql import func
from src.database import Base, get_session
from datetime import datetime
from src.utils.hashing import get_password_hash, verify_password


class CRUDMixin:
    """Mixin class providing CRUD operations"""
    
    @classmethod
    def create(cls, **kwargs):
        session = get_session()
        try:
            obj = cls(**kwargs)
            session.add(obj)
            session.commit()
            session.refresh(obj)
            return obj
        finally:
            session.close()
    
    @classmethod
    def get(cls, id: int):
        session = get_session()
        try:
            return session.query(cls).filter(cls.id == id).first()
        finally:
            session.close()
    
    @classmethod
    def get_by(cls, **kwargs):
        session = get_session()
        try:
            return session.query(cls).filter_by(**kwargs).first()
        finally:
            session.close()
    
    @classmethod
    def get_all(cls):
        session = get_session()
        try:
            return session.query(cls).all()
        finally:
            session.close()
    
    def save(self):
        session = get_session()
        try:
            session.add(self)
            session.commit()
            session.refresh(self)
            return self
        finally:
            session.close()
    
    def update(self, **kwargs):
        for key, value in kwargs.items():
            if hasattr(self, key):
                setattr(self, key, value)
        return self.save()
    
    def delete(self):
        session = get_session()
        try:
            session.delete(self)
            session.commit()
        finally:
            session.close()


class User(CRUDMixin, Base):
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(100), unique=True, nullable=False)
    email = Column(String(200), unique=True, nullable=True)
    full_name = Column(String(200), nullable=True)
    password = Column(String(255), nullable=False)
    role = Column(String(50), default="user")
    is_admin = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    allowed_directories = Column(JSON, default=list, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    last_login = Column(DateTime(timezone=True), nullable=True)
    
    @classmethod
    def create_user(cls, username: str, password: str, email: str = None, 
                    full_name: str = None, role: str = "user", is_admin: bool = False,
                    is_active: bool = True):
        """Create a new user"""
        return cls.create(
            username=username,
            email=email,
            full_name=full_name,
            password=get_password_hash(password),
            role=role,
            is_admin=is_admin,
            is_active=is_active
        )
    
    @classmethod
    def authenticate(cls, username: str, password: str):
        """Authenticate a user"""
        session = get_session()
        try:
            user = session.query(cls).filter(cls.username == username).first()
            if user and user.is_active and verify_password(password, user.password):
                user.last_login = datetime.utcnow()
                session.commit()
                session.refresh(user)
                return user
            return None
        finally:
            session.close()
    
    @classmethod
    def get_by_username(cls, username: str):
        """Get user by username"""
        return cls.get_by(username=username)
    
    @classmethod
    def get_by_email(cls, email: str):
        """Get user by email"""
        return cls.get_by(email=email)
    
    def change_password(self, new_password: str):
        """Change user's password"""
        self.password = get_password_hash(new_password)
        return self.save()
    
    def to_dict(self):
        """Convert user to dictionary"""
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "full_name": self.full_name,
            "role": self.role,
            "allowed_directories": self.allowed_directories,
            "is_admin": self.is_admin,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "last_login": self.last_login.isoformat() if self.last_login else None,
        }
    
    def __repr__(self):
        return f"<User(id={self.id}, username='{self.username}', is_admin={self.is_admin})>"
