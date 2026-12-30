"""Contact sheets of the finished videos on the shelf, pushed to the branch `shelf` (one commit, replaced).

Run by the `shelf sheets` workflow (manual). The finished videos live in run artifacts, which only a job on
GitHub can download; the editor looks at the sheets to give the shelf a second look and writes the result with
`tools/editor.py shelf ID --score N --why "..." [--drop]`.

With the environment variable ONLY set to a clip id (workflow input `only`) just that video gets a sheet, and a
dense one (30 frames, about one a second for a 25 s video): for checking a moment that fell between two frames
of the review sheet. The branch `shelf` then holds that one sheet until the next full run.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COLS, ROWS, WIDTH = 5, 2, 288


def duration(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip() or 0)


DENSE = (6, 5, 300)      # columns, rows, frame width of the sheet made for one video (ONLY)


def make_sheet(video, dst, cols=COLS, rows=ROWS, width=WIDTH):
    """cols x rows frames spread evenly over the video, left to right then top to bottom."""
    n = cols * rows
    dur = max(duration(video), 1.0)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vf",
                    f"fps={n / dur:.5f},scale={width}:-2,tile={cols}x{rows}", "-frames:v", "1", "-q:v", "5", str(dst)],
                   check=True)
    return dur


def main():
    sys.path.insert(0, str(ROOT / "tools"))
    from push_branches import push          # needs GH_TOKEN and GITHUB_REPOSITORY, as in the clips workflow
    repo = os.environ["GITHUB_REPOSITORY"]
    shelf = json.loads((ROOT / "state" / "posted.json").read_text()).get("shelf") or {}
    only = (os.environ.get("ONLY") or "").strip()
    cols, rows, width = DENSE if only else (COLS, ROWS, WIDTH)
    if only and only not in shelf:
        raise SystemExit(f"{only} is not on the shelf")
    by_run = {}
    for cid, ent in shelf.items():
        if only and cid != only:
            continue
        if ent.get("run") and ent.get("video"):
            by_run.setdefault(str(ent["run"]), []).append((cid, ent))
    out = ROOT / "out" / "shelf_sheets"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    index, failed = [], 0
    for run, items in sorted(by_run.items()):
        with tempfile.TemporaryDirectory() as td:
            r = subprocess.run(["gh", "run", "download", run, "-R", repo, "-n", f"shelf-{run}", "-D", td],
                               capture_output=True, text=True)
            if r.returncode:
                print(f"WARN artifact shelf-{run} did not download: {r.stderr.strip()[:160]}")
            for cid, ent in items:
                found = sorted(Path(td).rglob(ent["video"]))
                name = re.sub(r"[^A-Za-z0-9_.-]", "_", cid) + ".jpg"
                row = {"id": cid, "login": ent.get("login"), "kind": ent.get("kind"), "score": ent.get("score"),
                       "at": ent.get("at"), "seconds": ent.get("seconds"), "volume": ent.get("volume"),
                       "hook": ent.get("hook"), "caption": ent.get("caption"), "title": ent.get("title"),
                       "sent": sorted(ent.get("sent") or {}), "sheet": None}
                if found:
                    try:
                        row["measured_seconds"] = round(make_sheet(found[0], out / name, cols, rows, width), 1)
                        row["sheet"] = name
                    except Exception as e:  # noqa
                        print(f"WARN no sheet for {cid}: {repr(e)[:160]}")
                if not row["sheet"]:
                    failed += 1
                index.append(row)
    index.sort(key=lambda x: (-(x["score"] or 0), x["at"] or ""))
    (out / "index.json").write_text(json.dumps(
        {"frames": f"{cols} columns x {rows} rows, left to right then top to bottom, spread evenly over the video",
         "shelf": index}, ensure_ascii=False, indent=1))
    print(f"sheets: {len(index) - failed} of {len(index)}")
    push(out, "shelf")


if __name__ == "__main__":
    main()
