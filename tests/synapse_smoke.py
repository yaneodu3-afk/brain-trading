"""The circuit page on the same disposable server as the arena page."""
from pathlib import Path
import os
import runpy

os.environ['PAGE']='synapse'
runpy.run_path(str(Path(__file__).with_name('arena_smoke.py')),run_name='__main__')
