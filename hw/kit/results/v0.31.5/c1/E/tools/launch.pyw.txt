"""Starts a program as a double-click does: no console, no output handles. launch.pyw <pid file> <folder to start in> <program> <arguments...>"""
import subprocess, sys
p = subprocess.Popen(sys.argv[3:], cwd=sys.argv[2])
open(sys.argv[1], "w").write(str(p.pid))
