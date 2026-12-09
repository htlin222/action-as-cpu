"""Validate every encoded lesson and package chapter downloads."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile

from course import lessons


def probe(path):
    data = subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
                                    "-show_format", "-of", "json", str(path)], text=True)
    media = json.loads(data)
    video = next(x for x in media["streams"] if x["codec_type"] == "video")
    audio = next(x for x in media["streams"] if x["codec_type"] == "audio")
    duration = float(media["format"]["duration"])
    if (video["codec_name"], video["width"], video["height"], video["r_frame_rate"],
        audio["codec_name"]) != ("h264", 1280, 720, "24/1", "aac"):
        raise ValueError(f"Incompatible stream: {path}")
    if not 10 <= duration <= 150 or abs(float(audio["duration"]) - float(video["duration"])) > .15:
        raise ValueError(f"Unexpected duration: {path}")
    return duration


def package(source, destination):
    destination.mkdir(parents=True, exist_ok=True)
    catalog = ["# 賽局理論影片目錄", "", "繁體字幕・臺灣國語旁白・16:9", ""]
    release = (
        f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/releases/download/{os.environ['TAG']}"
    )
    total = 0.0
    items = lessons()
    for chapter in dict.fromkeys(item.code[:2] for item in items):
        chapter_items = [item for item in items if item.code.startswith(chapter + "-")]
        archive = f"chapter-{chapter}.zip"
        catalog.extend([f"## 第 {int(chapter)} 章　{chapter_items[0].chapter}", "",
                        f"[本章 MP4 與 SRT 下載]({release}/{archive})", "",
                        "| 影片 | 概念 | 時長 |", "|---|---|---:|"])
        with ZipFile(destination / archive, "w", ZIP_DEFLATED, compresslevel=1) as zip_file:
            for item in chapter_items:
                stem = f"lesson-{item.code}"
                video, subtitle = source / f"{stem}.mp4", source / f"{stem}.srt"
                duration = probe(video)
                if len(re.findall(r" --> ", subtitle.read_text(encoding="utf-8"))) < 3:
                    raise ValueError(f"Incomplete subtitles: {subtitle}")
                total += duration
                zip_file.write(video, video.name)
                zip_file.write(subtitle, subtitle.name)
                shutil.copyfile(video, destination / video.name)
                catalog.append(f"| [{item.code} {item.title}]({release}/{video.name}) | "
                               f"{item.concept} | {round(duration)} 秒 |")
            if zip_file.testzip() is not None:
                raise ValueError(f"Damaged archive: {archive}")
        catalog.append("")
    minutes, seconds = divmod(round(total), 60)
    catalog[3:3] = ["", f"共 {len(items)} 部影片，合計 {minutes} 分 {seconds} 秒。"]
    catalog.extend([
        "## 參考資料", "",
        "- [Brian Clegg《Game Theory》與書籍介紹](https://www.iconbooks.com/ib-title/game-theory-2/)",
        "- [賽局理論簡明讀本繁體中文版目錄](https://www.books.com.tw/products/0011044345)",
        "- [MIT OpenCourseWare 賽局理論課程](https://ocw.mit.edu/courses/14-12-economic-applications-of-game-theory-fall-2025/pages/calendar/)",
        "- [諾貝爾經濟學獎拍賣理論背景資料](https://www.nobelprize.org/uploads/2020/09/advanced-economicsciencesprize2020.pdf)",
        "- [mograph-library 動態設計參考](https://github.com/htlin222/mograph-library)",
        "- [Edge TTS](https://github.com/rany2/edge-tts)", "",
        "各節為依目錄編排的原創解說，例題中的數值為教學假設，除非另有註明。",
    ])
    (destination / "catalog.md").write_text("\n".join(catalog) + "\n", encoding="utf-8")
    if Path("pilot.txt").exists():
        for item in items:
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", "3",
                            "-i", str(source / f"lesson-{item.code}.mp4"), "-frames:v", "1",
                            "-update", "1", str(destination / f"preview-{item.code}.jpg")],
                           check=True)
    print(f"Verified {len(items)} videos, {total:.1f}s total", flush=True)


if __name__ == "__main__":
    package(Path(sys.argv[1]), Path(sys.argv[2]))
