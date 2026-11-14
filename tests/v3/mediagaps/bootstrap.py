"""Load pure plugin modules without initializing a MoviePilot runtime."""
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if 'mediagaps' not in sys.modules:
    package = types.ModuleType('mediagaps')
    package.__path__ = [str(ROOT/'plugins.v3'/'mediagaps')]
    sys.modules['mediagaps'] = package
