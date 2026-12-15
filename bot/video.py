"""Turn a 9:16 post image (1080x1920) into a short vertical Reel: a still image, no motion.

Layout: blurred, darkened copy of the post fills the 9:16 frame; the sharp post sits in the middle
stays perfectly still. The audio track is silent - Instagram adds the licensed music on top
(audio_configuration), so we never handle copyrighted audio files ourselves.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageFilter

RW, RH = 1080, 1920
FPS = 30


def make_reel(image: Path, out: Path, seconds: float = 5.0) -> Path:
    """`image` should already be 9:16 (1080x1920); anything else is cover-fitted to that size."""
    card = Image.open(image).convert("RGB")
    if card.size != (RW, RH):
        k = max(RW / card.width, RH / card.height)
        c = card.resize((round(card.width * k), round(card.height * k)), Image.LANCZOS)
        card = c.crop(((c.width - RW) // 2, (c.height - RH) // 2, (c.width - RW) // 2 + RW, (c.height - RH) // 2 + RH))
    frames = int(seconds * FPS)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{RW}x{RH}", "-r", str(FPS), "-i", "-",
           "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
           "-shortest", "-c:v", "libx264", "-preset", "medium", "-tune", "stillimage", "-crf", "17", "-pix_fmt", "yuv420p",
           "-profile:v", "high", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    data = card.tobytes()
    for _ in range(frames):                                       # same still frame for the whole Reel
        proc.stdin.write(data)
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed to make the Reel video")
    return out


if __name__ == "__main__":
    import sys
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("output/samples/single/01_post.jpg")
    print(make_reel(src, Path("output/reel_test.mp4")))
