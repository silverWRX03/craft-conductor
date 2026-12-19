"""Build step: bake optional keys of the project's own into the executables.

- **CurseForge**: like Prism Launcher, craft-conductor's release builds can carry the project's own CurseForge key
  (from the CURSEFORGE_API_KEY repository secret), so people can use CurseForge mods without getting a key
  themselves. A key someone enters in craft-conductor settings (or craft-conductor.toml, or
  CRAFT_CONDUCTOR_CURSEFORGE_API_KEY) always wins over the built-in one.
- **Google Drive**: Craft Conductor's own Google client, a "Desktop app" OAuth client asking only for drive.file
  (from the GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET repository secrets), so cloud backups sign in to Google
  through it rather than rclone's shared one, which Google limits for everyone at once (#473). Like rclone's, a
  desktop app's client secret can't be kept secret: Google says so for installed apps. Your own client
  (Advanced, under Connect) wins over it.

They're written to src/craft_conductor/_buildkeys.py, which git ignores; without the secrets nothing is written and
builds work as before (CurseForge needs your own key, Google Drive uses rclone's client).
"""

import os
import re
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "src" / "craft_conductor" / "_buildkeys.py"
# (the same shapes cloud.py accepts: GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET there)
GOOGLE_ID = re.compile(r"[0-9]{5,30}-[a-z0-9]{8,64}\.apps\.googleusercontent\.com")
GOOGLE_SECRET = re.compile(r"[A-Za-z0-9_-]{10,100}")


def keys(env: dict) -> dict:
    """The keys to bake in, from the build's environment (a malformed one stops the build)."""
    out = {}
    key = env.get("CURSEFORGE_API_KEY", "").strip()
    if not key:
        print("no CURSEFORGE_API_KEY secret: building without a built-in CurseForge key")
    elif not re.fullmatch(r"[A-Za-z0-9$./_+=-]{20,120}", key):
        raise SystemExit("CURSEFORGE_API_KEY doesn't look like a CurseForge API key")
    else:
        out["CURSEFORGE_API_KEY"] = key
        print("built-in CurseForge key added")
    client_id, secret = env.get("GOOGLE_CLIENT_ID", "").strip(), env.get("GOOGLE_CLIENT_SECRET", "").strip()
    if not client_id and not secret:
        print("no GOOGLE_CLIENT_ID secret: Google Drive signs in through rclone's client")
    elif not GOOGLE_ID.fullmatch(client_id):
        raise SystemExit("GOOGLE_CLIENT_ID isn't a Google client ID (it ends in .apps.googleusercontent.com)")
    elif not GOOGLE_SECRET.fullmatch(secret):
        raise SystemExit("GOOGLE_CLIENT_SECRET isn't a Google client secret (or it's missing)")
    else:
        out["GOOGLE_CLIENT_ID"], out["GOOGLE_CLIENT_SECRET"] = client_id, secret
        print("built-in Google client added")
    return out


def main(env: dict, target: Path = TARGET) -> None:
    found = keys(env)
    if found:
        target.write_text("# Written by packaging/write_build_keys.py during release builds. Not in git.\n"
                          + "".join(f"{name} = {value!r}\n" for name, value in found.items()))


if __name__ == "__main__":
    main(dict(os.environ))
    sys.exit(0)
