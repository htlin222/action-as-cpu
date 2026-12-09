"""Synthesize narration and render each assigned lesson on an Actions runner."""
import argparse
import asyncio
from io import BytesIO
from math import ceil
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import wave

import edge_tts
from imageio_ffmpeg import get_ffmpeg_exe

from course import lessons
from graphics import FPS, HEIGHT, WIDTH, frame

VOICE = "zh-TW-HsiaoChenNeural"
RATE = 24000
FFMPEG = get_ffmpeg_exe()


def ffmpeg(*args, **kwargs):
    return subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *args],
                          check=True, **kwargs).stdout


async def narrate(text):
    for attempt in range(4):
        audio = BytesIO()
        bounds = []
        try:
            stream = edge_tts.Communicate(text, VOICE, rate="-6%", boundary="SentenceBoundary",
                                          connect_timeout=12, receive_timeout=20)
            async for chunk in stream.stream():
                if chunk["type"] == "audio":
                    audio.write(chunk["data"])
                elif chunk["type"] == "SentenceBoundary":
                    bounds.append((chunk["offset"] / 10_000_000, chunk["duration"] / 10_000_000))
            if audio.tell() < 1000:
                raise ValueError("Edge TTS returned an incomplete audio stream")
            return audio.getvalue(), bounds
        except Exception as exc:
            if attempt == 3:
                raise
            print(f"Edge TTS retry {attempt + 1}: {exc}", flush=True)
            await asyncio.sleep(2 ** attempt)


def subtitle_cues(narration, bounds, duration):
    parts = re.findall(r"[^。！？]+[。！？]*", narration)
    if len(parts) == len(bounds) and all(0 <= offset < duration for offset, _ in bounds):
        ends = [min(duration, offset + length + .12) for offset, length in bounds]
        starts = [offset for offset, _ in bounds]
    else:
        weights = [len(part) for part in parts]
        starts = [duration * sum(weights[:i]) / sum(weights) for i in range(len(parts))]
        ends = starts[1:] + [duration]
    return [(start, min(end, starts[i + 1]) if i + 1 < len(starts) else end, part)
            for i, (start, end, part) in enumerate(zip(starts, ends, parts, strict=True))]


async def soundtrack(lesson, target):
    scenes = []
    video_frames = 0
    with wave.open(str(target), "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        for i, (_, _, text) in enumerate(lesson.scenes):
            audio, bounds = await narrate(text)
            pcm = ffmpeg("-i", "pipe:0", "-ar", str(RATE), "-ac", "1", "-f", "s16le", "pipe:1",
                         input=audio, stdout=subprocess.PIPE)
            duration = len(pcm) / (2 * RATE)
            lead = .22
            tail = .85 if i == len(lesson.scenes) - 1 else .25
            count = ceil((lead + duration + tail) * FPS)
            scene_samples = count * (RATE // FPS)
            lead_samples = round(lead * RATE)
            wav.writeframes(bytes(2 * lead_samples) + pcm
                            + bytes(2 * (scene_samples - lead_samples) - len(pcm)))
            cues = [(start + lead, end + lead, part) for start, end, part in
                    subtitle_cues(text, bounds, duration)]
            scenes.append((count, cues))
            video_frames += count
    return scenes, video_frames


def timestamp(seconds):
    ms = round(seconds * 1000)
    minutes, ms = divmod(ms, 60_000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{ms // 1000:02},{ms % 1000:03}"


def write_subtitles(path, timing):
    blocks = []
    offset = 0
    for count, cues in timing:
        for start, end, text in cues:
            blocks.append(f"{len(blocks) + 1}\n{timestamp(offset + start)} --> "
                          f"{timestamp(offset + end)}\n{text}\n")
        offset += count / FPS
    path.write_text("\n".join(blocks), encoding="utf-8")


def render_video(lesson, timing, count, narration, target):
    command = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
        "-pixel_format", "rgb24", "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", str(FPS // 2),
        "-i", "pipe:0", "-i", str(narration), "-vf", f"fps={FPS}", "-c:v", "libx264", "-threads", "3",
        "-profile:v", "high", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-af", "alimiter=limit=0.85", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
        "-metadata", f"title={lesson.title}", "-metadata:s:a:0", "language=zho", str(target),
    ]
    current = 0
    next_frame = 0
    with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
        try:
            for index, (length, cues) in enumerate(timing):
                while next_frame < current + length:
                    t = (next_frame - current) / FPS
                    caption = next((part for start, end, part in cues if start <= t < end), "")
                    if index == len(timing) - 1 and t >= cues[-1][1]:
                        caption = cues[-1][2]
                    image = frame(lesson, index, t, caption, next_frame / count)
                    process.stdin.write(image.tobytes())
                    next_frame += 2
                current += length
        finally:
            process.stdin.close()
        if process.wait():
            raise RuntimeError(f"FFmpeg failed on {lesson.code}")


async def render(lesson, output):
    with TemporaryDirectory() as temp:
        narration = Path(temp) / "narration.wav"
        timing, count = await soundtrack(lesson, narration)
        render_video(lesson, timing, count, narration, output / f"lesson-{lesson.code}.mp4")
        write_subtitles(output / f"lesson-{lesson.code}.srt", timing)
    print(f"{lesson.code} {lesson.title}: {count / FPS:.1f}s", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("shard", type=int)
    parser.add_argument("shards", type=int)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    selected = lessons()[args.shard::args.shards]
    if not selected:
        raise ValueError(f"Nothing assigned to shard {args.shard}")
    for lesson in selected:
        print(f"Synthesizing {lesson.code} {lesson.title}", flush=True)
        asyncio.run(render(lesson, args.output))


if __name__ == "__main__":
    main()
