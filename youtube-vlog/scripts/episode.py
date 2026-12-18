#!/usr/bin/env python3
"""Resolve a local creator profile and prepare one China-life episode."""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path


def ensure(ok, reason):
    if not ok:
        raise ValueError(reason)


def resolve(config, episode):
    ensure(re.fullmatch(r"EP[0-9]{2,5}_[0-9]{4}-[0-9]{2}-[0-9]{2}_[A-Za-z0-9_-]+", episode),
           "Expected EP01_YYYY-MM-DD_City_Topic")
    from datetime import date
    date.fromisoformat(episode.split("_")[1])
    data = json.loads(config.read_text(encoding="utf-8-sig"))
    creator = data["creator"]
    ensure(all(isinstance(creator[k], str) and creator[k].strip() for k in ("name","identity")),
           "Set creator.name and creator.identity")
    ensure(type(creator["age"]) is int and 0 < creator["age"] <= 125, "Set creator.age in years")
    roots = []
    for k in ("disk_root", "project_root"):
        value = data[k]
        ensure(isinstance(value,str) and value.strip(), f"Set {k}")
        base = Path(value).expanduser()
        ensure(base.is_absolute(), f"{k} must be absolute")
        if k == "disk_root":
            ensure(base.is_dir(), "Mount your media drive first. disk_root must already exist.")
            if sys.platform == "darwin" and base.parts[:2] == ("/", "Volumes"):
                ensure(len(base.parts)>2 and Path(*base.parts[:3]).is_mount(), "External disk is not mounted")
        roots.append(base.resolve())
    disk, local = roots
    ensure(not local.is_relative_to(Path(__file__).resolve().parents[1]), "Keep projects outside the skill")
    ensure(not any(local.is_relative_to(disk / group) or disk.is_relative_to(local / "episodes")
                   for group in ("YT_Active","YT_Finals","YT_Broll_Bank")), "Overlapping roots")
    active = disk / "YT_Active" / episode
    paths = {key: active / key for key in ("raw","audio","tmp","output")}
    paths["broll"] = disk / "YT_Broll_Bank"
    paths["finals"] = disk / "YT_Finals"
    paths["edit"] = local / "episodes" / episode
    paths["thumbnails"] = paths["edit"] / "thumbnails"
    for path in paths.values():
        ensure(path.resolve()==path and (not path.exists() or path.is_dir()), f"Check path: {path}")
    return paths, round(shutil.disk_usage(disk).free/2**30, 2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config",type=Path)
    parser.add_argument("episode")
    parser.add_argument("--create", action="store_true", help="Create missing directories and brief only")
    args = parser.parse_args()
    paths, free = resolve(args.config, args.episode)
    if args.create:
        for path in paths.values():
            path.mkdir(exist_ok=True, parents=True)
        brief = paths["edit"] / "episode.md"
        if not brief.exists() and not brief.is_symlink():
            template = Path(__file__).resolve().parents[1] / "assets" / "episode.template.md"
            with brief.open("x",encoding="utf-8") as out:
                out.write(template.read_text(encoding="utf-8").replace("{{episode}}", args.episode))
    print(json.dumps({"free_GiB":free,"paths":{k:str(v) for k,v in paths.items()}},
                     ensure_ascii=False, indent=2))


if __name__=="__main__":
    try:
        main()
    except (ValueError, OSError, TypeError, KeyError) as error:
        sys.exit(f"Configuration error: {error}")
