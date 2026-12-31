"""Development only: open the page with the developer's own Claude Code login as the AI model. Used to record the video.

  python evals/demo.py [port]
"""
import os
import sys

os.environ["STEP14_MODEL"] = "haiku"
from claude_code import ClaudeCode

from step14 import investigate
from step14.db import DB
from step14.server import serve
from step14.tracing import start_tracing

investigate.OpenAI = lambda **_: ClaudeCode("haiku")
start_tracing()
serve(DB.connect(), int(sys.argv[1]) if len(sys.argv) > 1 else 8014, use_model=True)
