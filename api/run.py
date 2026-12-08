"""Vercel serverless entry point: POST /api/run -> newsroom_kit.web.run()."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from newsroom_kit.web import Handler as handler  # noqa: E402,F401  (Vercel looks for a class named "handler")
