import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1] / "youtube-vlog"


class Workflow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.plan = self.root / "plan.json"
        self.data = json.loads((SKILL/"assets/plan.example.json").read_text(encoding="utf-8"))

    def call(self, script, *args, ok=True):
        self.plan.write_text(json.dumps(self.data), encoding="utf-8")
        r = subprocess.run([sys.executable, "-B", str(SKILL/"scripts"/script), *args],
                           text=True, capture_output=True, encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode==0,ok,r.stdout+r.stderr)
        return r.stdout if ok else r.stderr

    def test_voice_only_and_protected_files(self):
        out = self.root/"edit"
        args = ("vlog.py","build",self.plan,"--out",out)
        self.call(*args)
        voice = (out/"vo_teleprompter.md").read_text(encoding="utf-8")
        self.assertIn("first bus",voice)
        self.assertNotIn("S02",voice)
        self.assertNotIn("S03",voice)
        self.assertIn("Outputs exist",self.call(*args,ok=False))

    def test_excluded_subcut(self):
        self.data["rules"]["safety_exclusions"].append({"file":"station.mp4","in":1,"out":2})
        self.assertIn("excluded", self.call("vlog.py","check",self.plan,ok=False))

    def test_full_episode(self):
        args = ("vlog.py","check",self.plan,"--full")
        self.assertIn("Below 10",self.call(*args,ok=False))
        self.data["shots"] = [dict(id=str(n),chapter=str(n),file="clip.mp4",audio_mode="AMBIENT",
                                   **{"in":90*n, "out":90*(n+1)}) for n in range(8)]
        self.assertEqual(json.loads(self.call(*args))["duration"],"12:00")
        for k,v in [("language","fr"),("target_resolution","1080x1920"),("target_fps",24)]:
            previous = self.data[k]
            self.data[k] = v
            self.call(*args,ok=False)
            self.data[k] = previous
        self.data["rules"]["use_bgm"] = True
        self.call(*args,ok=False)

    def test_directory_setup(self):
        cfg = self.root/"config.local.json"
        disk = self.root/"drive"
        cfg.write_text(json.dumps(dict(creator=dict(name="Demo",age=35,identity="a teacher"),
                                       disk_root=str(disk),project_root=str(self.root/"local"))))
        args = ("episode.py",cfg,"EP01_2026-01-01_City_Bus")
        self.assertIn("Mount",self.call(*args,"--create",ok=False))
        self.assertFalse(disk.exists())
        disk.mkdir()
        paths = json.loads(self.call(*args))["paths"]
        self.assertFalse(Path(paths["raw"]).exists())
        self.call(*args,"--create")
        self.assertTrue(Path(paths["raw"]).is_dir())
        brief = Path(paths["edit"])/"episode.md"
        self.assertIn(args[-1],brief.read_text(encoding="utf-8"))
        brief.write_text("keep")
        self.call(*args,"--create")
        self.assertEqual(brief.read_text(),"keep")
        self.call("episode.py",cfg,"../escape","--create",ok=False)

    def test_delivery(self):
        sys.path.insert(0, str(SKILL/"scripts"))
        self.addCleanup(sys.path.pop,0)
        from delivery import validate
        streams=[dict(codec_type="video",codec_name="h264",duration="700",avg_frame_rate="30000/1001",
                      width=1920,height=1080,pix_fmt="yuv420p",bit_rate="9000000"),
                 dict(codec_type="audio",codec_name="aac",duration="700",bit_rate="256000")]
        cue="1\n00:00:00,100 --> 00:00:01,000\nGood morning."
        self.assertEqual(validate(streams,cue,"Why China's First Bus Is Already Full Before the Sun Rises","BEFORE DAWN")["errors"],[])
        self.assertTrue(validate(streams,cue+"\n\n"+cue)["errors"])
        self.assertTrue(validate(streams,cue,"No","WORD")["errors"])
        streams[0]["duration"]="599"
        self.assertTrue(validate(streams,cue)["errors"])
