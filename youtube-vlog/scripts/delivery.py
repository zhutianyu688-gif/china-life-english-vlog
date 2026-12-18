#!/usr/bin/env python3
"""Check the exported English vlog, subtitles and optional release copy."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import re
import subprocess
import sys


def validate(streams, srt, title=None, cover=None):
    errors, notes = [], []
    video = next(s for s in streams if s.get("codec_type")=="video" and not
                 s.get("disposition",{}).get("attached_pic"))
    audio = next(s for s in streams if s.get("codec_type")=="audio")
    duration = float(video["duration"])
    fps = float(Fraction(video["avg_frame_rate"]))
    if not 600 <= duration:
        errors.append("Video must be at least 10 minutes")
    elif not 660 <= duration <= 840:
        notes.append("Outside the 11–14 minute target")
    if (video["width"],video["height"],video["codec_name"],video["pix_fmt"]) != (1920,1080,"h264","yuv420p"):
        errors.append("Expected 1920x1080 H.264 yuv420p")
    if min(abs(fps-f) for f in (30000/1001,30)) > .005:
        errors.append("Expected 29.97 or 30 fps")
    if audio["codec_name"]!="aac":
        errors.append("Expected AAC")
    if abs(float(audio["duration"])-duration)>.10:
        errors.append("Audio and video lengths differ by more than 100 ms")
    for stream, low, high in ((video,8000000,10000000),(audio,240000,272000)):
        if not low<=int(stream.get("bit_rate",0))<=high:
            notes.append(f"Review {stream['codec_type']} bitrate: {stream.get('bit_rate','unknown')}")
    previous = 0
    cues = re.split(r"\n\s*\n",srt.strip().replace("\r\n","\n"))
    def stamp(t):
        h,m,s,ms=map(int,re.split("[:,]",t))
        if m>59 or s>59:
            raise ValueError(f"Invalid timecode {t}")
        return 3600*h+60*m+s+ms/1000
    for i,block in enumerate(cues,1):
        lines = block.splitlines()
        if len(lines)<3 or not lines[0].strip().isdigit() or not re.fullmatch(
                r"\d{2}:\d{2}:\d{2},\d{3} --> \d{2}:\d{2}:\d{2},\d{3}",lines[1]):
            errors.append(f"Invalid SRT block {i}")
            continue
        start,end=map(stamp, lines[1].split(" --> "))
        if not previous<=start<end<=duration+.001:
            errors.append(f"Check cue {i}: overlap, order or duration")
        previous=end
        if len(lines)>4 or (len(lines)==4 and len(lines[3].split())==1):
            notes.append(f"Review line balance at cue {i}")
    if title is not None and (not 55<=len(title.strip())<=70 or not re.search(r"\b(?:China|Chinese)\b", title)):
        errors.append("Use 55–70 characters including China or Chinese")
    if cover is not None and not 2<=len(cover.split())<=5:
        errors.append("Use 2–5 words on the thumbnail")
    return {"duration_sec":duration,"fps":fps,"cues":len(cues),"errors":errors,"review":notes}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("movie",type=Path)
    parser.add_argument("subtitles",type=Path)
    parser.add_argument("--title")
    parser.add_argument("--cover")
    args=parser.parse_args()
    data=subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",
                                  str(args.movie.resolve(strict=True))])
    result=validate(json.loads(data)["streams"],args.subtitles.read_text(encoding="utf-8-sig"),
                    args.title,args.cover)
    print(json.dumps(result,indent=2))
    return int(bool(result["errors"]))


if __name__=="__main__":
    try:
        sys.exit(main())
    except (KeyError, StopIteration, ValueError, ZeroDivisionError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"Check streams, files and timestamps: {error}")
