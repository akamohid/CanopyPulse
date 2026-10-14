"""Shared setup for the CanopyPulse tests: puts pipeline/ on the import path."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
