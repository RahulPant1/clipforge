#!/usr/bin/env python3
"""Teen Taal workflow commands (docs/teen-taal.md). The code is app.social.teen_taal; this wrapper runs it from the
backend folder so the paths and .env match the app: python scripts/teen_taal.py <command> <episode>."""
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
args = [str(Path(a).resolve()) if Path(a).exists() and i > 1 else a for i, a in enumerate(sys.argv[1:], 1)]
os.chdir(BACKEND)
sys.path.insert(0, str(BACKEND))
sys.argv = [sys.argv[0], *args]

from app.social.teen_taal import main  # noqa: E402

raise SystemExit(main())
