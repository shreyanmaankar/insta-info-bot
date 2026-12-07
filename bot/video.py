"""Turn a 1080x1350 post image into a short vertical Reel (1080x1920) with a slow zoom.

Layout: blurred, darkened copy of the post fills the 9:16 frame; the sharp post sits in the middle
and zooms in gently. The audio track is silent - Instagram adds the licensed music on top
(audio_configuration), so we never handle copyrighted audio files ourselves.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageFilter

RW, RH = 1080, 1920
FPS = 30


def make_reel(image: Path, out: Path, seconds: float = 5.0, zoom: float = 0.05) -> Path:
    card = Image.open(image).convert("RGB")
    tall_w = round(card.width * RH / card.height)                 # cover-fit the card into 9:16
    left = (tall_w - RW) // 2
    bg = card.resize((tall_w, RH)).crop((left, 0, left + RW, RH))
    bg = bg.filter(ImageFilter.GaussianBlur(40))
    bg = Image.blend(bg, Image.new("RGB", bg.size, (0, 0, 0)), 0.55)

    frames = int(seconds * FPS)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{RW}x{RH}", "-r", str(FPS), "-i", "-",
           "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
           "-shortest", "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
           "-profile:v", "high", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(frames):
        t = i / max(1, frames - 1)
        scale = 1.0 + zoom * t * t * (3 - 2 * t)                  # smooth start and stop
        w, h = round(RW * scale), round(card.height * RW / card.width * scale)
        frame = bg.copy()
        frame.paste(card.resize((w, h), Image.BILINEAR), ((RW - w) // 2, (RH - h) // 2))
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed to make the Reel video")
    return out


if __name__ == "__main__":
    import sys
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("output/samples/single/01_post.jpg")
    print(make_reel(src, Path("output/reel_test.mp4")))
