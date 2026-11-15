from pydantic_settings import SettingsConfigDict, BaseSettings
from sqlalchemy import create_engine, text
import os
from dotenv import load_dotenv
from sqlalchemy.orm import sessionmaker, declarative_base
from pathlib import Path

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent

class DatabaseSettings(BaseSettings):
    db_password: str
    db_user: str
    db_host: str
    db_port: int
    db_name: str

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = DatabaseSettings()

DATABASE_URL = (
    f"mysql+pymysql://{settings.db_user}:"
    f"{settings.db_password.replace('@', '%40')}"
    f"@{settings.db_host}:{settings.db_port}/{settings.db_name}"
)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    echo=False
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()