#!/usr/bin/env python3
"""Render a local pre-VO reference with shot labels. Requires Pillow, FFmpeg and ffprobe."""
import argparse
import os
import re
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from vlog import compile_edl, media_path, probe, require, spoken


def slate(s, font, size, target):
    w, h = size
    image = Image.new("RGBA", size)
    draw = ImageDraw.Draw(image)
    scale = min(w, h) / 1080
    label_font = ImageFont.truetype(font, max(12, round(26*scale)))
    label = f"{s['id']} | {s['audio_mode']} | {s['file']}"
    draw.text((w*.025, h*.035), label, font=label_font, fill="white",
              stroke_width=2, stroke_fill="black")
    text = "" if s["audio_mode"] == "AMBIENT" else spoken(s)
    if text:
        for px in range(max(14, round(46*scale)), 9, -1):
            f = ImageFont.truetype(font, px)
            lines, line = [], ""
            for token in re.findall(r"[\u3400-\u9fff]|[^\s\u3400-\u9fff]+|\s+", text):
                if f.getlength(line+token) > w*.88:
                    lines.append(line.rstrip())
                    line = ""
                line += token if line else token.lstrip()
            lines.append(line.strip())
            if len(lines)*px*1.4 < h*.43 and all(f.getlength(x) <= w*.9 for x in lines):
                break
        else:
            raise ValueError(f"{s['id']}: split long prompt for preview")
        top = h*.93 - len(lines)*px*1.4
        draw.rounded_rectangle((w*.04, top-.2*px, w*.96, h*.94), radius=10, fill=(0,0,0,170))
        for i, line in enumerate(lines):
            draw.text((w/2, top+(i+.5)*px*1.4), line, font=f, anchor="mm", fill="white")
    image.save(target)


def ff(args, cwd):
    subprocess.run(["ffmpeg","-nostdin","-hide_banner","-v","error","-xerror","-n",*args],
                   cwd=cwd, check=True)


def render(args, d, root, work, dest):
    rate = str(d.get("target_fps", 29.97))
    rate = {"29.97":"30000/1001","23.976":"24000/1001","59.94":"60000/1001"}.get(rate,rate)
    fps = float(Fraction(rate))
    require(1 <= fps <= 120, "Invalid frame rate")
    rate = str(Fraction(rate))
    w,h = map(int, d.get("target_resolution","1920x1080").split("x"))
    require(all(240 <= x <= 8192 and x%2==0 for x in (w,h)), "Check resolution")
    entries = []
    at = 0
    for i, s in enumerate(d["shots"]):
        end = round(s["timeline_end"]*fps)
        frames = end-at
        samples = round(end/fps*48000)-round(at/fps*48000)
        at = end
        cuts = s.get("visual_subcuts") or [s]
        total = sum(c.get("weight",1) for c in cuts)
        pos, acc = 0, 0
        inputs, filters = [], []
        for j,c in enumerate(cuts):
            acc += c.get("weight",1)
            n = round(acc/total*frames)-pos
            pos += n
            limit = c["max_out"] if "max_out" in c else c["out"]
            dur = min(limit-c["in"], n/fps)
            require(n > 0 and dur >= (n-1.01)/fps, f"{s['id']}: adjust subcut bounds")
            inputs += ["-ss", str(c["in"]), "-t", f"{dur:.9f}", "-i", str(media_path(root,c["file"]))]
            filters.append(f"[{j}:v:0]setpts=PTS-STARTPTS,fps={rate},scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,tpad=stop_mode=clone:stop=2,trim=end_frame={n},setpts=PTS-STARTPTS[v{j}]")
        k = len(cuts)
        filters.append("".join(f"[v{j}]" for j in range(k))+f"concat=n={k}:v=1:a=0[base]")
        overlay = work/f"{i}.png"
        slate(s, args.font, (w,h), overlay)
        inputs += ["-i", str(overlay)]
        filters.append(f"[base][{k}:v]overlay=eof_action=repeat,format=yuv420p[out]")
        audio = media_path(root,s["file"])
        if probe(audio)["audio"]:
            inputs += ["-ss",str(s["in"]),"-t",str(s["duration"]),"-i",str(audio)]
            gain = 0 if s["audio_mode"] == "A-ROLL" else s["ambient_db"]
            filters.append(f"[{k+1}:a:0]aresample=48000,asetpts=PTS-STARTPTS,volume={gain}dB,apad,atrim=end_sample={samples}[a]")
        else:
            filters.append(f"anullsrc=r=48000:cl=stereo,atrim=end_sample={samples}[a]")
        filename = f"part{i:05d}.mov"
        ff([*inputs,"-filter_complex",";".join(filters),"-map","[out]","-map","[a]",
            "-r",rate,"-c:v",args.encoder,"-b:v","8M","-pix_fmt","yuv420p","-c:a","pcm_s16le","-ac","2",filename], work)
        entries.append(f"file '{filename}'\nduration {frames/fps:.9f}\n")
    (work/"list.txt").write_text("".join(entries), encoding="ascii")
    ff(["-f","concat","-safe","1","-i","list.txt","-c:v","copy","-c:a","aac",
        "-b:a","256k","-movflags","+faststart","review.mp4"],work)
    result = work/"review.mp4"
    info = probe(result)
    require(info["audio"] and abs(info["seconds"]-at/fps)<2/fps, "Check preview duration")
    import shutil
    with result.open("rb") as src, dest.open("xb") as out:
        shutil.copyfileobj(src,out)
    print(dest, info)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan", type=Path)
    p.add_argument("--source", type=Path)
    p.add_argument("--out", required=True,type=Path)
    p.add_argument("--tmp", required=True,type=Path)
    p.add_argument("--font", required=True, help="Path to a TTF/TTC supporting the script language")
    p.add_argument("--encoder", default="libx264",choices=["libx264","h264_videotoolbox","h264_nvenc","h264_qsv"])
    args = p.parse_args()
    d, root, warnings = compile_edl(args.plan, args.source, True)
    require(not warnings, f"Resolve EDL warnings first: {warnings}")
    dest, tmp = args.out.absolute(), args.tmp.resolve()
    require(not dest.is_symlink() and not dest.exists() and dest.suffix.lower()==".mp4", "Choose a new .mp4")
    require(not any(x.resolve().is_relative_to(root) for x in (dest,tmp)), "Keep output/tmp outside raw")
    tmp.mkdir(exist_ok=True, parents=True)
    dest.parent.mkdir(exist_ok=True, parents=True)
    os.environ.update(TMPDIR=str(tmp), TEMP=str(tmp), TMP=str(tmp))
    with tempfile.TemporaryDirectory(dir=tmp, prefix="vlog-") as folder:
        render(args,d,root,Path(folder),dest)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as e:
        sys.exit(f"Preview error: {e}")
