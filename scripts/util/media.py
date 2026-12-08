import re
import subprocess

import imageio_ffmpeg
import yt_dlp

from scripts.util.config import MEDIA, RESOLUTIONS, ROOT

# YouTube asks for sign-in from some networks; cookies.txt is exported from a browser
COOKIES = ROOT / "cookies.txt"


def yt_dlp_options():
    return {"cookiefile": str(COOKIES)} if COOKIES.is_file() else {}


def video_id(url):
    match = re.search(r"(v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})", url)
    if match:
        return match.group(2)

    with yt_dlp.YoutubeDL({"quiet": True, **yt_dlp_options()}) as ydl:
        return ydl.extract_info(url, download=False)["id"]


def prepare_media(url, id, resolution, fps, seconds):
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    folder = MEDIA / id
    folder.mkdir(parents=True, exist_ok=True)

    video = folder / f"{resolution}.mkv"
    yuv = folder / f"{resolution}_{fps}fps_{seconds}s.yuv"
    wav = folder / f"{seconds}s.wav"

    if not video.is_file():
        options = {
            "format": f"bv*[height<={resolution[:-1]}]+ba",
            "merge_output_format": "mkv",
            "ffmpeg_location": ffmpeg,
            "outtmpl": str(video),
            **yt_dlp_options(),
        }

        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([url])

    width, height = RESOLUTIONS[resolution], resolution[:-1]

    outputs = {
        yuv: ["-vf", f"scale={width}:{height},fps={fps}", "-pix_fmt", "yuv420p"]
        + ["-f", "rawvideo"],
        wav: ["-vn", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", "-f", "wav"],
    }

    for output, args in outputs.items():
        if not output.is_file():
            # Convert into a .part file so an interrupted run never leaves a broken cache
            part = output.with_name(output.name + ".part")
            subprocess.run(
                [ffmpeg, "-y", "-loglevel", "error", "-i", str(video)]
                + ["-t", str(seconds), *args, str(part)],
                check=True,
            )

            part.replace(output)

    return yuv, wav
