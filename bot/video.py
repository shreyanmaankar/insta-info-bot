"""Turn a 1080x1350 post image into a short vertical Reel (1080x1920): a still image, no motion.

Layout: blurred, darkened copy of the post fills the 9:16 frame; the sharp post sits in the middle
stays perfectly still. The audio track is silent - Instagram adds the licensed music on top
(audio_configuration), so we never handle copyrighted audio files ourselves.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageFilter

RW, RH = 1920, 1080
FPS = 30


def make_reel(image: Path, out: Path, seconds: float = 5.0) -> Path:
    card = Image.open(image).convert("RGB")
    wide_h = round(card.height * RW / card.width)                 # cover-fit the card into 16:9
    top = (wide_h - RH) // 2
    bg = card.resize((RW, wide_h)).crop((0, top, RW, top + RH))
    bg = bg.filter(ImageFilter.GaussianBlur(40))
    bg = Image.blend(bg, Image.new("RGB", bg.size, (0, 0, 0)), 0.55)

    frames = int(seconds * FPS)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{RW}x{RH}", "-r", str(FPS), "-i", "-",
           "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
           "-shortest", "-c:v", "libx264", "-preset", "medium", "-tune", "stillimage", "-crf", "17", "-pix_fmt", "yuv420p",
           "-profile:v", "high", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    w = round(card.width * RH / card.height)                      # post fills the full frame height
    frame = bg.copy()
    frame.paste(card.resize((w, RH), Image.LANCZOS), ((RW - w) // 2, 0))
    data = frame.tobytes()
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
