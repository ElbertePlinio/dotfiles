"""Read the PC receiver and saved OBS configuration without opening any device."""
import os
from pathlib import Path
import runpy
import subprocess
import sys

receiver = Path.home() / ".local/bin/ugreen-receive"
if (not receiver.is_file() or not os.access(receiver, os.X_OK) or receiver.stat().st_uid != os.getuid()
        or receiver.stat().st_mode & 0o022):
    sys.exit("Run on the PC with the installed UGREEN receiver.")
settings = runpy.run_path(str(receiver))
dest = settings["DEST"]
if not dest.is_dir() or dest.is_symlink() or not Path("/dev/mapper/dados").exists():
    sys.exit("The encrypted SSD or UGREEN folder is missing.")
if (dest.stat().st_dev != os.stat("/dev/mapper/dados").st_rdev
        or dest.stat().st_uid != os.getuid() or dest.stat().st_mode & 0o077):
    sys.exit("Check the recording folder's mount and privacy settings.")
try:
    settings["space"]()
    settings["recipient"]()
except (KeyError, OSError, RuntimeError, subprocess.CalledProcessError) as error:
    sys.exit(f"Check the encrypted receiver and original recording key on the PC. {error}")
print("PC recording folder:", dest, flush=True)

# Reuse the receiver's SSH settings. Keep host identifiers out of the skill.
check = r"""
from configparser import ConfigParser
import json
import os
from pathlib import Path
import subprocess
import sys

root = Path.home() / "Library/Application Support/obs-studio"
if not os.access("/opt/homebrew/bin/age", os.X_OK):
    sys.exit("The Mac needs age for encrypted recordings.")
def read_ini(name):
    config = ConfigParser(interpolation=None, strict=False)
    config.read(root / name, encoding="utf-8-sig")
    return config

user = read_ini("user.ini")["Basic"]
profile = read_ini("basic/profiles/UGREEN_PC/basic.ini")
socket = Path.home() / ".local/ugreen/obs.sock"
output = profile["AdvOut"]
if (profile["Output"]["Mode"] != "Advanced" or output["RecType"] != "FFmpeg"
        or output.getboolean("FFOutputToFile", True) or output["FFURL"] != "unix://" + str(socket)
        or output["FFFormat"] != "mpegts" or output.getboolean("RecRB", False)):
    sys.exit("SSD output differs from the tested setup. Check the OBS recording settings.")
if user["ProfileDir"] != "UGREEN_PC" or user["SceneCollectionFile"] != "UGREEN":
    sys.exit("Select UGREEN PC SSD and UGREEN HDMI on the Mac.")
scene = json.loads((root / "basic/scenes/UGREEN.json").read_text(encoding="utf-8-sig"))
sources = {s["id"]: s for s in scene["sources"]}
if (scene["current_program_scene"] != "HDMI" or len(scene["sources"]) != 3
        or set(sources) != {"scene", "macos-avcapture-fast", "coreaudio_input_capture"}
        or any(k.startswith(("DesktopAudioDevice", "AuxAudioDevice")) for k in scene)):
    sys.exit("Unexpected OBS scene or extra inputs. Inspect the live scene.")
video, audio = sources["macos-avcapture-fast"], sources["coreaudio_input_capture"]
visible = {item["source_uuid"] for item in sources["scene"]["settings"]["items"] if item["visible"]}
if (video["settings"]["device_name"] != "UGREEN 15390"
        or "UGREEN" not in audio["settings"]["device_id"].upper()
        or audio.get("muted") or not audio["mixers"] & output.getint("FFAudioMixes", 0) & 1
        or visible != {video["uuid"], audio["uuid"]}):
    sys.exit("Check the UGREEN video and HDMI audio sources on the Mac.")
print("Saved OBS settings match the SSD profile and HDMI scene.")
running = subprocess.run(["pgrep", "-x", "OBS"], stdout=subprocess.DEVNULL).returncode == 0
print("OBS process:", "running" if running else "closed")
print("Receiver waiting:", socket.is_socket())
print("Live signal and recording state still need verification.")
"""
sys.exit(subprocess.run(settings["SSH"] + ["/usr/bin/python3 -"], input=check,
                        text=True, timeout=20).returncode)
