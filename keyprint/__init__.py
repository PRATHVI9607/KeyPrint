"""KeyPrint reference implementation.

On import, make sure `ffmpeg` and `ffprobe` can be found even when they are installed but not on
PATH for this process (common on Windows right after `winget install`, or when the terminal was
opened before the install). Search order: PATH, $KEYPRINT_FFMPEG, a bundled ./ffmpeg/bin folder,
then the usual Windows / macOS install locations. The folder found is prepended to PATH.
"""
import glob
import os
import shutil

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)


def _candidates():
    env = os.environ
    la, pf, pd, up = env.get("LOCALAPPDATA", ""), env.get("ProgramFiles", r"C:\Program Files"), \
        env.get("ProgramData", r"C:\ProgramData"), env.get("USERPROFILE", os.path.expanduser("~"))
    dirs = [env.get("KEYPRINT_FFMPEG", ""), os.path.join(_ROOT, "ffmpeg", "bin"), os.path.join(_ROOT, "ffmpeg"),
            os.path.join(la, "Microsoft", "WinGet", "Links"), r"C:\ffmpeg\bin", os.path.join(pf, "ffmpeg", "bin"),
            os.path.join(pd, "chocolatey", "bin"), os.path.join(up, "scoop", "shims"),
            "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"]
    for pat in (os.path.join(la, "Microsoft", "WinGet", "Packages", "*FFmpeg*", "**", "bin"),
                r"C:\ffmpeg*\**\bin", os.path.join(up, "Downloads", "ffmpeg*", "**", "bin"),
                os.path.join(_ROOT, "..", "ffmpeg*", "**", "bin")):
        if os.path.isabs(pat):
            dirs += sorted(glob.glob(pat, recursive=True))
    return [d for d in dirs if d]


def ffmpeg_dir():
    """Return the folder holding ffmpeg and ffprobe, or None."""
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return os.path.dirname(shutil.which("ffmpeg"))
    exe = ".exe" if os.name == "nt" else ""
    for d in _candidates():
        if os.path.isfile(os.path.join(d, "ffmpeg" + exe)) and os.path.isfile(os.path.join(d, "ffprobe" + exe)):
            return d
    return None


FFMPEG_DIR = ffmpeg_dir()
if FFMPEG_DIR and not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
    os.environ["PATH"] = FFMPEG_DIR + os.pathsep + os.environ.get("PATH", "")
