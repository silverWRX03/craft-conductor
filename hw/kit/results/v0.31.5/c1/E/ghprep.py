"""First in every job on GitHub's computers: what this PC has already. python ghprep.py [server name...]: also makes those servers of prep.py."""
import os, subprocess, sys
if os.environ.get("GITHUB_ACTIONS") != "true": raise SystemExit("only for GitHub's computers")
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "PySide6-Essentials", "cryptography", "pywinauto", "pillow"], check=True)
from elib import *  # noqa: E402 (makes the tools)
say("tools:", sorted(p.name for p in TOOLS.iterdir()), "| java", subprocess.run([str(JDK / "java.exe"), "-version"], capture_output=True, text=True).stderr.split("\n")[0])
