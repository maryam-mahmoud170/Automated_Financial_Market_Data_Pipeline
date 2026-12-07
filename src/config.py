import os
import logging
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DOCS_DIR = BASE_DIR / "docs"
LOGS_DIR = BASE_DIR / "logs"
DOCS_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)

API_KEY = os.getenv("ALPHA_VANTAGE_API_KEY", "demo")
SYMBOLS = [s.strip() for s in os.getenv("TRACKED_SYMBOLS", "IBM").split(",") if s.strip()]

IN_DOCKER = os.path.exists("/.dockerenv")
DATABASE_URL = os.getenv("DATABASE_URL") if IN_DOCKER else os.getenv("LOCAL_DATABASE_URL", os.getenv("DATABASE_URL"))
MONGO_URI = os.getenv("MONGO_URI") if IN_DOCKER else os.getenv("LOCAL_MONGO_URI", os.getenv("MONGO_URI"))


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s - %(message)s")

        fh = logging.FileHandler(LOGS_DIR / "pipeline.log")
        fh.setFormatter(fmt)
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)

        logger.addHandler(fh)
        logger.addHandler(sh)
    return logger