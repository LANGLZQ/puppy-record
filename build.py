#!/usr/bin/env python3
import subprocess, sys
cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
       "--name", "puppy-record", "--collect-all", "recordcore", "puppy_record.py"]
print("Running:", " ".join(cmd)); raise SystemExit(subprocess.call(cmd))
