import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "local-development-key-change-before-deploying")
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{INSTANCE_DIR / 'swifthaul.db'}",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    DEBUG = os.getenv("FLASK_DEBUG", "true").lower() == "true"
    AWS_REGION = os.getenv("AWS_REGION", "eu-north-1")
    S3_BUCKET = os.getenv("S3_BUCKET", "swifthaul-storage")