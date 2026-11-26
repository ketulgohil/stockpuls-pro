"""Pytest configuration for tests."""
import os
from dotenv import load_dotenv

# Load .env before any module imports
load_dotenv()

# Ensure test environment
os.environ.setdefault("TESTING", "1")