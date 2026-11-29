#!/usr/bin/env python3
"""Turn an already-posted carousel into a vertical reel and post it.

One reel per US Eastern day, made from the oldest posted carousel that has no
reel yet. The content was approved when the carousel was approved.

  python3 scripts/reel.py --build      make reels/<id>.mp4 for the next carousel (if due today)
  python3 scripts/reel.py --publish    post the reel built above, record it in state.json
  python3 scripts/reel.py --test       create (but do not publish) an Instagram container
  python3 scripts/reel.py --sample ID  build reels/ID.mp4 only, for review
"""
import argparse, json, os, subprocess, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import publish as P  # reuse api(), PublishError, state helpers

REELS = ROOT / "reels"
NEXT = REELS / "next.txt"
ET = ZoneInfo("America/New_York")
FIRST, MIDDLE, LAST, FADE = 3.0, 4.0, 3.5, 0.5   # seconds per slide, crossfade


def posted_folders():
    return sorted(p for p in P.POSTED.iterdir() if p.is_dir() and (p / "01.jpg").exists())


def next_folder(state):
    done = set(state.get("reeled", []))
    for f in posted_folders():
        if f.name not in done:
            return f
    return None


def build(folder, out):
    slides = sorted(folder.glob("[0-9][0-9].jpg"))
    n = len(slides)
    durs = [FIRST] + [MIDDLE] * (n - 2) + [LAST]
    inputs, filters = [], []
    from PIL import Image
    for i, (s, d) in enumerate(zip(slides, durs)):
        inputs += ["-loop", "1", "-t", f"{d + FADE}", "-i", str(s)]
        with Image.open(s) as im:
            im = im.convert("RGB").resize((1080, 1350))
            pad = "#%02X%02X%02X" % im.getpixel((4, 4))
        # Hide "Swipe ->" and the small arrow (bottom right): a reel moves on by itself.
        hide = "" if i == n - 1 else "delogo=x=770:y=1190:w=290:h=100,"
        filters.append(
            f"[{i}:v]scale=1080:1350,{hide}pad=1080:1920:0:285:color={pad},"
            f"setsar=1,fps=30,format=yuv420p[v{i}]"
        )
    chain, offset, prev = [], 0.0, "v0"
    for i in range(1, n):
        offset += durs[i - 1]
        chain.append(f"[{prev}][v{i}]xfade=transition=fade:duration={FADE}:offset={offset:.2f}[x{i}]")
        prev = f"x{i}"
    total = sum(durs) + FADE
    cmd = (["ffmpeg", "-y", "-loglevel", "error"] + inputs +
           ["-f", "lavfi", "-t", f"{total}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-filter_complex", ";".join(filters + chain),
            "-map", f"[{prev}]", "-map", f"{n}:a",
            "-c:v", "libx264", "-profile:v", "high", "-preset", "medium", "-crf", "21",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-shortest",
            "-movflags", "+faststart", str(out)])
    subprocess.run(cmd, check=True)
    return total


def caption_for(folder):
    cap = folder / "caption.txt"
    return cap.read_text(encoding="utf-8").strip() if cap.exists() else ""


def video_url(path):
    repo = os.environ["GITHUB_REPOSITORY"]
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                         text=True, check=True).stdout.strip()
    return f"https://raw.githubusercontent.com/{repo}/{sha}/{path.relative_to(ROOT).as_posix()}"


def make_container(folder, mp4, token, user_id):
    made = P.api("POST", f"{user_id}/media", token, {
        "media_type": "REELS",
        "video_url": video_url(mp4),
        "caption": caption_for(folder),
        "share_to_feed": "false",
    })
    cid = made["id"]
    for _ in range(36):  # up to 6 minutes
        st = P.api("GET", cid, token, {"fields": "status_code,status"})
        code = st.get("status_code")
        if code == "FINISHED":
            return cid
        if code in ("ERROR", "EXPIRED"):
            raise P.PublishError(f"Instagram could not process the reel ({st.get('status')})")
        import time; time.sleep(10)
    raise P.PublishError("Instagram took too long to process the reel")


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--build", action="store_true")
    g.add_argument("--publish", action="store_true")
    g.add_argument("--test", action="store_true")
    g.add_argument("--sample")
    ap.add_argument("--force", action="store_true", help="build even outside a slot (for tests)")
    a = ap.parse_args()
    REELS.mkdir(exist_ok=True)
    state = P.read_state()
    today = datetime.now(timezone.utc).astimezone(ET).date().isoformat()

    if a.sample:
        out = REELS / f"{a.sample}.mp4"
        print(f"built {out} ({build(P.POSTED / a.sample, out):.1f}s)")
        return 0

    if a.build or a.test:
        if a.build and not a.force and (ROOT / "REELS_PAUSED").exists():
            print("Reels are paused (REELS_PAUSED file). No reel built.")
            NEXT.unlink(missing_ok=True)
            return 0
        if a.build and not a.force and P.due_slot(datetime.now(timezone.utc)) is None:
            print("No posting slot is open right now. No reel built.")
            NEXT.unlink(missing_ok=True)
            return 0
        if a.build and not a.force and state.get("last_reel_date") == today:
            print(f"A reel was already posted today ({today}, US Eastern). Nothing to build.")
            NEXT.unlink(missing_ok=True)
            return 0
        folder = next_folder(state)
        if folder is None:
            print("Every posted carousel already has a reel. Nothing to build.")
            NEXT.unlink(missing_ok=True)
            return 0
        out = REELS / f"{folder.name}.mp4"
        if not out.exists():
            secs = build(folder, out)
            print(f"Built reels/{out.name} ({secs:.1f}s) from posted/{folder.name}")
        NEXT.write_text(folder.name + "\n")
        if a.build:
            return 0

    name = NEXT.read_text().strip() if NEXT.exists() else ""
    if not name:
        print("No reel is waiting. Nothing posted.")
        return 0
    folder, mp4 = P.POSTED / name, REELS / f"{name}.mp4"
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    user_id = os.environ.get("IG_USER_ID", "").strip()
    if not token or not user_id.isdigit():
        raise P.PublishError("IG_ACCESS_TOKEN or IG_USER_ID is missing")
    cid = make_container(folder, mp4, token, user_id)
    if a.test:
        print(f"Test OK: Instagram processed the reel (container {cid}). Not published.")
        NEXT.unlink(missing_ok=True)
        return 0
    pub = P.api("POST", f"{user_id}/media_publish", token, {"creation_id": cid})
    link = None
    try:
        link = P.api("GET", pub["id"], token, {"fields": "permalink"}).get("permalink")
    except P.PublishError:
        pass
    state.setdefault("reeled", []).append(name)
    state["last_reel_date"] = today
    P.write_state(state)
    (REELS / f"{name}.json").write_text(json.dumps({
        "media_id": pub["id"], "permalink": link,
        "posted_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}, indent=2) + "\n")
    NEXT.unlink(missing_ok=True)
    print(f"Posted reel for {name}" + (f": {link}" if link else ""))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except P.PublishError as err:
        print(f"ERROR: {err}", file=sys.stderr)
        sys.exit(1)
