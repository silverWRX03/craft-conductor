"""Reads Prism's instance.cfg the way Prism does (Qt's own reader). ini.py <file>  (run by a Python with PySide6)"""
import json, sys
from PySide6.QtCore import QSettings
s = QSettings(sys.argv[1], QSettings.Format.IniFormat)
print(json.dumps({"status": str(s.status()), **{k: s.value(k) for k in s.allKeys()}}))
