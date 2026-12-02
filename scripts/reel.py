#!/usr/bin/env python3
"""Short text reels made from already-approved carousels.

Each reel is ONE idea from a posted carousel: the carousel's hook, one tip,
and the line to try, appearing one at a time in big type (about 10 seconds,
readable with the sound off). One reel per posting slot (two a day).

  python3 scripts/reel.py --build            make today's reel (only inside a posting slot)
  python3 scripts/reel.py --publish          post it and record it in state.json
  python3 scripts/reel.py --build --force    build even outside a slot (tests)
  python3 scripts/reel.py --test             have Instagram process it, but do not publish
  python3 scripts/reel.py --sample KEY       build reels/samples/KEY.mp4 only (KEY = <carousel-id>#<tip number>)

Frames are HTML pages rendered by headless Chrome (so the brand fonts load), then
joined with ffmpeg. Needs Chrome, ffmpeg and Pillow.
"""
import argparse, html, json, os, re, shutil, subprocess, sys, tempfile, time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import publish as P        # api(), PublishError, state helpers, due_slot()
import build_slides as B   # brand colors, fonts, logo

REELS = ROOT / "reels"
NEXT = REELS / "next.txt"
ARCHIVE = ROOT / "archive"
ET = ZoneInfo("America/New_York")
W, H = 1080, 1920
STEPS = [2.2, 1.8, 4.2, 3.0]   # seconds each state stays (hook, +tip, +line, +close)
FADE = 0.45
SPOKEN = ("TRY SAYING", "TRY ASKING", "TRY TEXTING", "TRY WRITING")

SRC = (ROOT / "scripts" / "build_slides.py").read_text(encoding="utf-8")
FONT_LINK = re.search(r'<link rel="stylesheet" href="(https://fonts\.googleapis[^"]+)"', SRC).group(1)
FONT_STYLE = (re.search(r"<style>\* \{\{ (font-variation-settings:[^}]+) \}\}</style>", SRC) or [None, ""])[1]
BLOOM = hasattr(B, "bloom")   # @roundabloom's look


# ---------------------------------------------------------------- choosing

def carousel(cid):
    f = ARCHIVE / cid / "carousel.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def candidates():
    """Every (carousel, tip) in posting order, spoken lines first within a carousel."""
    out = []
    for folder in sorted(p for p in P.POSTED.iterdir() if p.is_dir()):
        c = carousel(folder.name)
        if not c:
            continue
        tips = list(enumerate(c["points"], 1))
        tips.sort(key=lambda t: 0 if t[1].get("panel_label") in SPOKEN else 1)
        out += [f"{folder.name}#{n}" for n, _ in tips if _.get("panel")]
    return out


def next_key(state):
    done = set(state.get("reeled", []))
    hand = REELS / "hand.json"   # tips already used for hand-posted reels
    if hand.exists():
        done |= set(json.loads(hand.read_text(encoding="utf-8")))
    # One tip per carousel per round, so consecutive days use different carousels.
    keys = candidates()
    used_by = {}
    for k in done:
        cid = k.split("#")[0]
        used_by[cid] = used_by.get(cid, 0) + 1
    for rnd in range(0, 6):
        for k in keys:
            cid = k.split("#")[0]
            if k not in done and used_by.get(cid, 0) == rnd:
                return k
    return None


# ---------------------------------------------------------------- drawing

def hook_of(c):
    text = c["cover"]["headline"].replace("*", "")
    return text.split(":")[0].strip() if ":" in text else text


def page(c, tip, state, only=False):
    """Text layer for one state (1..4) on a transparent background.
    With only=True, just that state's new element is visible."""
    e = html.escape
    accent, ink, muted = B.DEEP, B.INK, B.MUTED
    bg = B.BLUSH if BLOOM else B.CREAM
    label_color = getattr(B, "SAGE_DARK", B.DEEP)
    vis = (lambda n: "1" if n == state else "0") if only else (lambda n: "1" if state >= n else "0")
    if BLOOM:
        decor = B.bloom(560, 0.12, "right: -200px; top: 120px") + B.bloom(440, 0.12, "left: -170px; bottom: 260px")
        panel_radius = "60px 60px 60px 16px"
    else:
        decor = B.circle(B.ROSE, 0.22, 560, "right: -220px; top: 140px") + B.circle(B.AMBER, 0.34, 460, "left: -180px; bottom: 300px")
        panel_radius = "32px"
    close = c.get("close", {}).get("save") or "More at the link in bio."
    return f"""<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="{FONT_LINK}">
<style>
* {{ box-sizing: border-box; {FONT_STYLE} }}
html, body {{ margin: 0; width: {W}px; height: {H}px; background: transparent; overflow: hidden; }}
body {{ position: relative; font-family: {B.SANS}; color: {ink}; }}
.wrap {{ position: absolute; left: 96px; right: 140px; top: 250px; bottom: 470px; display: flex; flex-direction: column; justify-content: center; }}
.tag {{ font-size: 32px; font-weight: 700; letter-spacing: 5px; color: {label_color}; }}
.hook {{ margin: 26px 0 0; font-family: {B.SERIF}; font-weight: 700; font-size: 112px; line-height: 1.04; letter-spacing: -1px; text-wrap: balance; }}
.tip {{ margin-top: 64px; font-family: {B.SERIF}; font-weight: 700; font-size: 74px; line-height: 1.1; color: {accent}; text-wrap: balance; }}
.panel {{ margin-top: 44px; background: #FFFFFF; border-radius: {panel_radius}; padding: 44px 52px; }}
.plabel {{ font-size: 28px; font-weight: 700; letter-spacing: 4px; color: {label_color}; }}
.pline {{ margin-top: 18px; font-family: {B.SERIF}; font-weight: 700; font-size: 64px; line-height: 1.24; }}
.close {{ margin-top: 64px; display: flex; align-items: center; gap: 22px; }}
.close b {{ font-size: 40px; }} .close span {{ display: block; font-size: 30px; color: {muted}; margin-top: 4px; }}
</style></head><body>
<div class="wrap">
  <div style="opacity: {vis(1)}"><div class="tag">{e(c["label"])}</div>
  <h1 class="hook">{e(hook_of(c))}</h1></div>
  <div class="tip" style="opacity: {vis(2)}">{e(tip["heading"])}</div>
  <div class="panel" style="opacity: {vis(3)}"><div class="plabel">{e(tip.get("panel_label", "TRY THIS"))}</div>
  <div class="pline">{e(tip["panel"])}</div></div>
  <div class="close" style="opacity: {vis(4)}">{B.flower(True)}<div><b>{e(close)}</b><span>{e(B.HANDLE)}</span></div></div>
</div>
</body></html>"""


def shapes():
    """Background shapes: (html, size, x, y, kind). Drawn alone, then moved by ffmpeg."""
    if BLOOM:
        return [(B.bloom(560, 0.20, "left: 0; top: 0"), 560, 1080 - 360, 120, "spin"),
                (B.bloom(440, 0.20, "left: 0; top: 0"), 440, -170, 1920 - 260 - 440, "spin-back")]
    return [(B.circle(B.ROSE, 0.22, 560, "left: 0; top: 0"), 560, 1080 - 340, 140, "drift"),
            (B.circle(B.AMBER, 0.34, 460, "left: 0; top: 0"), 460, -180, 1920 - 300 - 460, "drift-back")]


def shape_page(html_shape, size):
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>html, body {{ margin: 0; width: {size}px; '
            f'height: {size}px; background: transparent; overflow: hidden; }} body {{ position: relative; }}</style>'
            f'</head><body>{html_shape}</body></html>')


def chrome():
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        if shutil.which(name):
            return shutil.which(name)
    raise P.PublishError("Chrome was not found")


def shoot(browser, html_path, png_path, w=W, h=H):
    from PIL import Image
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "shot.png"
        subprocess.run([browser, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=1", f"--window-size={w},{h + 250}",
                        "--default-background-color=00000000",
                        "--virtual-time-budget=10000", f"--user-data-dir={tmp}/p",
                        f"--screenshot={raw}", html_path.as_uri()],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
        with Image.open(raw) as im:
            im.convert("RGBA").crop((0, 0, w, h)).save(png_path)


def build(key, out):
    cid, n = key.split("#")
    c = carousel(cid)
    tip = c["points"][int(n) - 1]
    browser = chrome()
    bg = B.BLUSH if BLOOM else B.CREAM
    total = sum(STEPS)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        layers = []
        for st in range(1, 5):
            h, p = tmp / f"t{st}.html", tmp / f"t{st}.png"
            h.write_text(page(c, tip, st, only=True), encoding="utf-8")
            shoot(browser, h, p)
            layers.append(p)
        deco = []
        for i, (shape, size, x, y, kind) in enumerate(shapes()):
            h, p = tmp / f"s{i}.html", tmp / f"s{i}.png"
            h.write_text(shape_page(shape, size), encoding="utf-8")
            shoot(browser, h, p, size, size)
            deco.append((p, size, x, y, kind))

        # Every frame is drawn here, with sub-pixel motion, so slow movement stays smooth.
        import math
        from PIL import Image
        fps = 30
        frames = int(round(total * fps))
        bg_rgb = tuple(int(bg[i:i + 2], 16) for i in (1, 3, 5))
        shape_imgs = [(Image.open(p).convert("RGBA"), size, x, y, kind) for p, size, x, y, kind in deco]
        text_imgs = [Image.open(p).convert("RGBA") for p in layers]
        text_alpha = [im.getchannel("A") for im in text_imgs]
        starts = [0.0]
        for d in STEPS[:-1]:
            starts.append(starts[-1] + d)
        out.parent.mkdir(parents=True, exist_ok=True)
        ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error",
                               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
                               "-f", "lavfi", "-t", f"{total}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                               "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-profile:v", "high",
                               "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                               "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out)],
                              stdin=subprocess.PIPE)
        for fr in range(frames):
            t = fr / fps
            canvas = Image.new("RGBA", (W, H), bg_rgb + (255,))
            for im, size, x, y, kind in shape_imgs:
                sign = -1 if kind.endswith("back") else 1
                angle = sign * t * 2 * math.pi / 24 if kind.startswith("spin") else 0.0
                scale = (1 + 0.05 * math.sin(2 * math.pi * t / 7)) if kind.startswith("spin") else 1 + 0.12 * math.sin(2 * math.pi * t / 6)
                cx_out = x + size / 2 + sign * 90 * math.sin(2 * math.pi * t / 9)
                cy_out = y + size / 2 + sign * 120 * math.sin(2 * math.pi * t / 8 + 1)
                box = int(size * 1.6) + 4                    # area the moved shape can cover
                ox, oy = int(math.floor(cx_out - box / 2)), int(math.floor(cy_out - box / 2))
                lx, ly = cx_out - ox, cy_out - oy           # shape centre inside that area (fractional)
                ca, sa = math.cos(angle), math.sin(angle)
                a, b = ca / scale, sa / scale
                d, e = -sa / scale, ca / scale
                c0 = size / 2 - a * lx - b * ly
                f0 = size / 2 - d * lx - e * ly
                moved = im.transform((box, box), Image.AFFINE, (a, b, c0, d, e, f0), resample=Image.BICUBIC)
                canvas.alpha_composite(moved, (ox, oy)) if ox >= 0 and oy >= 0 else canvas.paste(
                    moved, (ox, oy), moved)
            for im, alpha, t0 in zip(text_imgs, text_alpha, starts):
                k = 1.0 if t0 == 0 else max(0.0, min(1.0, (t - t0) / FADE))
                if k <= 0:
                    continue
                if k < 1:
                    im = im.copy()
                    im.putalpha(alpha.point(lambda v, k=k: int(v * k)))
                canvas.alpha_composite(im)
            ff.stdin.write(canvas.convert("RGB").tobytes())
        ff.stdin.close()
        if ff.wait() != 0:
            raise P.PublishError("ffmpeg could not make the reel")
    return total


def mp4_for(key):
    return REELS / (key.replace("#", "-tip") + ".mp4")


def caption_for(key):
    cid, n = key.split("#")
    c = carousel(cid)
    tip = c["points"][int(n) - 1]
    first = f"{hook_of(c)}: {tip['heading'].rstrip('.')}."
    cap = (P.POSTED / cid / "caption.txt")
    rest = cap.read_text(encoding="utf-8").strip() if cap.exists() else ""
    return first + "\n\n" + rest


# ---------------------------------------------------------------- posting

def video_url(path):
    repo = os.environ["GITHUB_REPOSITORY"]
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    return f"https://raw.githubusercontent.com/{repo}/{sha}/{path.relative_to(ROOT).as_posix()}"


def make_container(key, token, user_id):
    made = P.api("POST", f"{user_id}/media", token, {
        "media_type": "REELS", "video_url": video_url(mp4_for(key)),
        "caption": caption_for(key), "share_to_feed": "false",
    })
    cid = made["id"]
    for _ in range(36):
        st = P.api("GET", cid, token, {"fields": "status_code,status"})
        if st.get("status_code") == "FINISHED":
            return cid
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            raise P.PublishError(f"Instagram could not process the reel ({st.get('status')})")
        time.sleep(10)
    raise P.PublishError("Instagram took too long to process the reel")


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--build", action="store_true")
    g.add_argument("--publish", action="store_true")
    g.add_argument("--test", action="store_true")
    g.add_argument("--sample")
    g.add_argument("--hand", help="space-separated keys: build reels/hand/*.mp4 for hand-posting")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    REELS.mkdir(exist_ok=True)
    state = P.read_state()
    now = datetime.now(timezone.utc)
    today = now.astimezone(ET).date().isoformat()

    if a.hand:
        hand = REELS / "hand.json"
        used = json.loads(hand.read_text(encoding="utf-8")) if hand.exists() else []
        for key in a.hand.split():
            out = REELS / "hand" / (key.replace("#", "-tip") + ".mp4")
            print(f"built {out.relative_to(ROOT)} ({build(key, out):.1f}s)")
            if key not in used:
                used.append(key)
        hand.write_text(json.dumps(used, indent=2) + "\n", encoding="utf-8")
        return
    if a.sample:
        out = REELS / "samples" / (a.sample.replace("#", "-tip") + ".mp4")
        print(f"built {out.relative_to(ROOT)} ({build(a.sample, out):.1f}s)")
        return 0

    if a.build:
        if not a.force:
            if (ROOT / "REELS_PAUSED").exists():
                print("Reels are paused (REELS_PAUSED file). No reel built.")
                return 0
            if P.due_slot(now) is None:
                print("No posting slot is open right now. No reel built.")
                return 0
            if state.get("last_reel_slot") == P.due_slot(now):
                print(f"A reel was already posted in this slot ({P.due_slot(now)}, US Eastern).")
                return 0
        key = next_key(state)
        if key is None:
            print("Every tip already has a reel. Nothing to build.")
            return 0
        out = mp4_for(key)
        if not out.exists():
            print(f"Built {out.relative_to(ROOT)} ({build(key, out):.1f}s)")
        NEXT.write_text(key + "\n")
        return 0

    key = NEXT.read_text().strip() if NEXT.exists() else ""
    if not key:
        print("No reel is waiting. Nothing posted.")
        return 0
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    user_id = os.environ.get("IG_USER_ID", "").strip()
    if not token or not user_id.isdigit():
        raise P.PublishError("IG_ACCESS_TOKEN or IG_USER_ID is missing")
    cid = make_container(key, token, user_id)
    if a.test:
        print(f"Test OK: Instagram processed the reel for {key} (container {cid}). Not published.")
        NEXT.unlink(missing_ok=True)
        return 0
    pub = P.api("POST", f"{user_id}/media_publish", token, {"creation_id": cid})
    link = None
    try:
        link = P.api("GET", pub["id"], token, {"fields": "permalink"}).get("permalink")
    except P.PublishError:
        pass
    state.setdefault("reeled", []).append(key)
    state["last_reel_date"] = today
    slot = P.due_slot(now)
    if slot is not None:
        state["last_reel_slot"] = slot
    P.write_state(state)
    (REELS / (key.replace("#", "-tip") + ".json")).write_text(json.dumps({
        "media_id": pub["id"], "permalink": link,
        "posted_at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ")}, indent=2) + "\n")
    NEXT.unlink(missing_ok=True)
    print(f"Posted reel {key}" + (f": {link}" if link else ""))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except P.PublishError as err:
        print(f"ERROR: {err}", file=sys.stderr)
        sys.exit(1)
