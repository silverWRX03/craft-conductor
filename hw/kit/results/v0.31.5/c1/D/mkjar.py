"""mkjar.py <file.jar> <id> <name>: a Fabric mod with nothing in it but its description, for a mod "added by hand" (test 1227)."""
import json, sys, zipfile
out, mid, name = sys.argv[1:4]
with zipfile.ZipFile(out, "w") as z:
    z.writestr("fabric.mod.json", json.dumps({"schemaVersion": 1, "id": mid, "version": "1.0.0", "name": name, "environment": "*"}))
