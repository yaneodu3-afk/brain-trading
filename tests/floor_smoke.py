"""The 3D office on the same disposable server as the eight-fly pages. Looking and touching run side by side, each on its own server."""
from pathlib import Path
import os
import runpy
import subprocess
import sys

if os.environ.get('FLOOR_PART'):
    os.environ['CREW_PAGE']='floor'
    runpy.run_path(str(Path(__file__).with_name('crew_smoke.py')),run_name='__main__')
else:
    jobs=[subprocess.Popen([sys.executable,'-B',__file__],env=dict(os.environ,FLOOR_PART=part)) for part in ('look','touch')]
    raise SystemExit(max([job.wait() for job in jobs],key=abs))
