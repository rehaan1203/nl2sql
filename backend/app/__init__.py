"""NL2SQL Enterprise Application Package."""
import os
from dotenv import load_dotenv

# Ensure .env is loaded into os.environ for all legacy utilities
load_dotenv()
if os.path.exists("backend/.env"):
    load_dotenv("backend/.env")
