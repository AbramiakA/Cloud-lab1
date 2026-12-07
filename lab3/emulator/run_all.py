import subprocess
import sys
from pathlib import Path


if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    processes = []
    try:
        for script in ('emulator.py', 'camera.py'):
            processes.append(subprocess.Popen([sys.executable, str(root / script)]))
        codes = [process.wait() for process in processes]
        sys.exit(max(codes))
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            process.wait()
