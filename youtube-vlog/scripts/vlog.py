#!/usr/bin/env python3
"""Local media inventory and portable Vlog EDL compiler. Python 3.9+."""
import argparse
import json
import math
import re
import subprocess
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path, PureWindowsPath


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(x):
    require(type(x) in (int, float) and math.isfinite(x), f"Invalid number: {x!r}")
    return x


def tc(seconds):
    minutes, ms = divmod(round(seconds * 1000), 60000)
    return f"{minutes:02d}:{ms / 1000:06.3f}".rstrip("0").rstrip(".")


def dump(data):
    return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


@lru_cache(None)
def probe(path):
    require(path.is_file(), f"Missing media: {path}")
    result = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                             "-of", "json", str(path)], capture_output=True, text=True)
    require(not result.returncode, f"{path}: {result.stderr}")
    meta = json.loads(result.stdout)
    streams = meta["streams"]
    v = next((s for s in streams if s["codec_type"] == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    require(v, f"No video: {path}")
    duration = v.get("duration") or meta["format"].get("duration")
    require(duration and float(duration) > 0, f"No duration: {path}")
    return dict(seconds=number(float(duration)), width=v["width"], height=v["height"],
                fps=v["avg_frame_rate"], audio=any(s["codec_type"] == "audio" for s in streams))


def inventory(root):
    root = root.resolve(strict=True)
    require(root.is_dir(), "Supply a raw footage directory")
    rows = []
    for path in sorted(root.rglob("*")):
        if path.suffix.lower() not in {".mov", ".mp4", ".mkv", ".m4v", ".avi", ".mts", ".mxf", ".webm"}:
            continue
        if any(x.startswith(".") for x in path.relative_to(root).parts) or not path.resolve().is_relative_to(root):
            continue
        rows.append(dict(file=path.relative_to(root).as_posix(), **probe(path)))
    require(rows, "No video files found")
    print(dump(rows), end="")


def media_path(root, file):
    require(isinstance(file, str) and file and not PureWindowsPath(file).drive
            and not file.startswith("/") and "\\" not in file and ".." not in Path(file).parts,
            f"Use relative media names with / separators: {file!r}")
    path = (root / file).resolve()
    require(path.is_relative_to(root) and path != root, f"Outside source directory: {file}")
    return path


def spoken(s):
    # Legacy projects sometimes put production notes inside dialogue.
    return re.sub(r"【[^】]*】|\[[^\]]*[\u3400-\u9fff][^\]]*\]", "", s.get("vo_or_dialogue", "")).strip()


def compile_edl(path, source=None, inspect_media=False):
    d = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(d, dict) and isinstance(d.get("shots"), list) and d["shots"], "Expected nonempty shots")
    base = Path(source or d.get("source_dir", "raw")).expanduser()
    root = (path.parent / base).resolve()
    rules = d.setdefault("rules", {})
    require(rules.get("no_vo_over_aroll", True) is True, "Keep A-ROLL separate from VO")
    rules.setdefault("no_vo_over_aroll", True)
    rules.setdefault("use_bgm", False)
    bans = []
    warnings = []
    exclusions = rules.get("safety_exclusions", [])
    require(isinstance(exclusions, list), "safety_exclusions must be an array")
    for item in exclusions:
        if isinstance(item, str):
            if "Free-text exclusions need manual verification" not in warnings:
                warnings.append("Free-text exclusions need manual verification")
            continue
        a = number(item.get("in", 0))
        b = math.inf if item.get("out") is None else number(item["out"])
        require(0 <= a < b, f"Bad exclusion: {item}")
        bans.append((media_path(root, item["file"]), a, b))

    def window(x, end_key, label):
        file = media_path(root, x["file"])
        a, b = number(x["in"]), number(x[end_key])
        require(0 <= a < b, f"{label}: invalid {a}..{b}")
        for forbidden, lo, hi in bans:
            require(file != forbidden or b <= lo or a >= hi,
                    f"{label}: overlaps excluded range on {x['file']} ({lo}..{hi})")
        if inspect_media:
            require(b <= probe(file)["seconds"] + .001, f"{label}: exceeds {x['file']} duration")
        x.pop("source_path", None)
        return round(b - a, 6)

    seen, counts, total, words, han = set(), Counter(), 0, 0, 0
    for s in d["shots"]:
        key, mode = s["id"], s["audio_mode"]
        require(isinstance(key, str) and key.strip() and key not in seen, f"Invalid or duplicate id: {key}")
        seen.add(key)
        require(mode in ("VO", "A-ROLL", "AMBIENT"), f"{key}: invalid audio_mode")
        length = window(s, "out", key)
        require(length > 0, f"{key}: empty shot")
        if mode == "VO":
            require(spoken(s), f"{key}: missing VO")
            text = spoken(s)
            words += len(re.findall(r"[a-zA-Z0-9]+(?:[.\-'’][a-zA-Z0-9]+)*", text))
            han += len(re.findall(r"[\u3400-\u9fff]", text))
        if mode == "A-ROLL" and inspect_media:
            require(probe(media_path(root, s["file"]))["audio"], f"{key}: no A-ROLL audio stream")
        s.setdefault("ambient_db", {"VO": -24, "A-ROLL": 0, "AMBIENT": -7}[mode])
        number(s["ambient_db"])
        cuts = s.get("visual_subcuts", [])
        require(isinstance(cuts, list), f"{key}: invalid visual_subcuts")
        if cuts:
            caps = [window(c, "max_out", f"{key}/{j+1}") for j, c in enumerate(cuts)]
            weights = [number(c["weight"]) for c in cuts]
            require(min(weights) > 0, f"{key}: non-positive subcut weight")
            require(sum(caps) + 1e-6 >= length, f"{key}: insufficient subcut footage")
            if any(length*w/sum(weights) > cap + .001 for w, cap in zip(weights, caps)):
                warnings.append(f"{key}: redistribute subcut weights within max_out")
        end = round(total + length, 6)
        for k, v in (("timeline_start", total), ("timeline_end", end), ("duration", length)):
            if k in s and abs(number(s[k])-v) > .001:
                warnings.append(f"{key}: stale {k} recalculated")
            s[k] = v
        s.update(tc_in=tc(s["in"]), tc_out=tc(s["out"]), tl_range=f"{tc(total)}–{tc(end)}")
        counts[mode] += length
        total = end
    if "total_duration_sec" in d and abs(number(d["total_duration_sec"]) - total) > .001:
        warnings.append("Stale total_duration_sec recalculated")
    d.update(total_duration_sec=total, total_duration_tc=tc(total),
             duration_by_audio_mode_sec={k: round(counts[k], 6) for k in ("VO","A-ROLL","AMBIENT")})
    # Only infer English WPM for English scripts. Other languages use a timed read.
    d.pop("vo_word_count", None)
    d.pop("vo_avg_wpm", None)
    if str(d.get("language","")).lower().startswith("en") and not han and counts["VO"]:
        d.update(vo_word_count=words, vo_avg_wpm=round(60*words/counts["VO"], 1))
    return d, root, warnings


def full_episode(d):
    """Enforce the long-form format without rejecting isolated preview excerpts."""
    from itertools import groupby
    require(d.get("language","en").lower().split("-")[0]=="en", "English narration required")
    require(d.get("target_resolution","1920x1080")=="1920x1080", "Expected 1920x1080")
    require(str(d.get("target_fps",29.97)) in {"29.97","30000/1001","30","30.0"}, "Expected 29.97/30 fps")
    require(d["rules"]["use_bgm"] is False, "Disable BGM")
    require(d["total_duration_sec"] >= 600, "Below 10 min: plan more footage")
    chapters = [k for k,_ in groupby(s.get("chapter") for s in d["shots"])]
    require(all(chapters) and len(chapters)==len(set(chapters))==8, "Expected 8 distinct contiguous chapters")
    for s in d["shots"]:
        if s["audio_mode"] == "VO":
            require(re.search("[A-Za-z]",spoken(s)) and not re.search(r"[\u3400-\u9fff]", spoken(s)),
                    f"{s['id']}: check English VO")
    return [] if 660 <= d["total_duration_sec"] <= 840 else ["Outside the 11–14 minute target"]


def documents(d):
    def cell(x):
        return str(x).replace("|", "\\|").replace("\n", "<br>")
    title = d.get("project", "Vlog")
    summary = " · ".join(f"{k} {tc(v)}" for k, v in d["duration_by_audio_mode_sec"].items())
    story = [f"# {title}", "", f"{d['total_duration_tc']} · {summary}", ""]
    if "vo_avg_wpm" in d:
        story += [f"VO ≈ {d['vo_word_count']} words · {d['vo_avg_wpm']} WPM", ""]
    story += ["## Exclusions", ""] + ["- " + json.dumps(x, ensure_ascii=False)
              for x in d["rules"].get("safety_exclusions", [])]
    voice = ["# VO", ""]
    last = None
    for s in d["shots"]:
        chapter = s.get("chapter") or "Timeline"
        if chapter != last:
            story += ["", f"## {chapter}", "", "| ID | Timeline | Source | In–Out | Audio | Visual | Script / Sync | Notes |",
                      "|---|---|---|---|---|---|---|---|"]
            last = chapter
        notes = [s.get("edit_note", "")]
        for k in ("chapter_card", "price_badge"):
            if s.get(k):
                notes.append(json.dumps(s[k], ensure_ascii=False))
        for c in s.get("visual_subcuts", []):
            notes.append(f"{c['file']} {tc(c['in'])}–≤{tc(c['max_out'])} ×{c['weight']} {c.get('visual','')}")
        row = [s["id"], s["tl_range"], s["file"], s["tc_in"]+"–"+s["tc_out"],
               f"{s['audio_mode']} ({s['ambient_db']} dB)", s.get("visual",""),
               s.get("vo_or_dialogue",""), " / ".join(filter(None, notes))]
        story.append("| "+" | ".join(map(cell,row))+" |")
        if s["audio_mode"] == "VO":
            voice.extend([f"## {s['id']} · {s['duration']:g}s", "", spoken(s), ""])
    return {"edl.json": dump(d), "storyboard.md": "\n".join(story)+"\n",
            "vo_teleprompter.md": "\n".join(voice) if len(voice)>2 else ""}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("scan").add_argument("directory", type=Path)
    for action in ("check","build"):
        p = sub.add_parser(action)
        p.add_argument("plan", type=Path)
        p.add_argument("--full",action="store_true",help="Require a complete eight-chapter China Life episode")
        p.add_argument("--source", type=Path, help="Override raw folder (absolute or relative to plan)")
        p.add_argument("--probe", action="store_true", help="Check actual media with ffprobe")
        if action == "build":
            p.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.action == "scan":
        return inventory(args.directory)
    d, root, warnings = compile_edl(args.plan, args.source, args.probe)
    if args.full:
        warnings.extend(full_episode(d))
    if args.action == "build":
        import os
        out = args.out.resolve()
        require(out != root and not out.is_relative_to(root), "Keep outputs outside raw")
        d["source_dir"] = Path(os.path.relpath(root, out)).as_posix() if root.drive == out.drive else root.as_posix()
        files = documents(d)
        out.mkdir(exist_ok=True, parents=True)
        require(not any((out / name).exists() or (out / name).is_symlink() for name in files),
                "Outputs exist. Choose a new revision directory.")
        for name, data in files.items():
            with (out / name).open("x", encoding="utf-8") as stream:
                stream.write(data)
    print(dump(dict(shots=len(d["shots"]), duration=d["total_duration_tc"],
                    seconds=d["duration_by_audio_mode_sec"], probed=args.probe, warnings=warnings)))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, AttributeError, ValueError, OSError, subprocess.SubprocessError) as e:
        sys.exit(f"EDL error: {e}")
