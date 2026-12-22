"""Offline manual input validation. No user-controlled paths reach FFmpeg."""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

MAX_BYTES = 64 * 1024**2
TRACKING = r"(?:igsh|igshid|utm_source|utm_medium|utm_campaign|utm_content|utm_term)=[A-Za-z0-9_.=~-]+"
PERMALINK = re.compile(
    r"https://(?:www\.)?instagram\.com/(reel|p)/([A-Za-z0-9_-]{1,64})/?"
    rf"(?:\?{TRACKING}(?:&{TRACKING})*)?"
)


class LabError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def canonical(url: str) -> str:
    match = PERMALINK.fullmatch(url) if isinstance(url, str) and len(url) <= 2048 else None
    if not match:
        raise LabError("invalid_url")
    return f"https://www.instagram.com/{match[1]}/{match[2]}/"


def container(filename: str, data: bytes) -> str:
    if not isinstance(data, bytes) or not data:
        raise LabError("empty_upload")
    if len(data) > MAX_BYTES:
        raise LabError("too_large")
    if not isinstance(filename, str) or not re.fullmatch(r"[\w][\w .()-]{0,199}", filename):
        raise LabError("invalid_filename")
    ext = Path(filename).suffix.lower()
    if ext == ".avi":
        if data.startswith(b"RIFF") and data[8:12] == b"AVI ":
            return "avi"
    elif ext in (".mp4", ".mov"):
        brands = {b"qt  "} if ext == ".mov" else {
            b"isom", b"mp41", b"mp42", b"avc1", b"M4V ", b"iso2", b"iso4", b"iso5", b"iso6",
        }
        if data[4:8] == b"ftyp" and data[8:12] in brands:
            return "mov"
    else:
        raise LabError("unsupported_type")
    raise LabError("invalid_video")


def get_ffmpeg_exe() -> str:
    """Return an available ffmpeg executable (imageio_ffmpeg or system PATH)."""
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        exe = shutil.which("ffmpeg")
        if exe:
            return exe
        raise FileNotFoundError("No ffmpeg executable available")


def decode(fmt: str, data: bytes, root: Path) -> None:
    # stdin is a seekable, unlinked file, so moov-at-end clips work without
    # granting the decoder access to the file or network protocols.
    cmd = [
        get_ffmpeg_exe(), "-nostdin", "-v", "error", "-xerror",
        "-abort_on", "empty_output", "-max_alloc", "134217728",
        "-protocol_whitelist", "fd", "-f", fmt, "-threads", "1", "-max_pixels", "16777216",
    ]
    if fmt == "mov":
        cmd.extend(["-enable_drefs", "0", "-use_absolute_path", "0"])
    cmd.extend(["-i", "fd:", "-map", "0:V:0", "-frames:v", "1", "-f", "null", "-"])
    with tempfile.TemporaryFile(dir=root) as stream:
        stream.write(data)
        stream.seek(0)
        result = subprocess.run(cmd, stdin=stream, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=10)
    if result.returncode < 0:
        raise OSError("decoder interrupted")
    if result.returncode:
        raise LabError("invalid_video")
