#!/usr/bin/env python3
"""Profile card generator: writes every animated SVG card into profile/cards/.

Env: GITHUB_TOKEN (GraphQL data), STATIC=1 (render the final frame, no animation).
Cards only use inline <style> (CSS keyframes) and SMIL, so they run inside GitHub's image sandbox.
"""
import base64, bisect, datetime as dt, io, json, math, os, random, re, sys
import urllib.request, urllib.error
from pathlib import Path
from fontTools import subset
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
OUT = HERE / "cards"
STATIC = os.environ.get("STATIC") == "1"
ANIM = not STATIC
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")

# ----------------------------------------------------------------------------- your details
CONFIG = dict(
    username="mohae0789",
    name="Mohamed Ahmed",
    roles=["Software Engineering Student", "ASP.NET Core Developer",
           "Full Stack Web Developer", "Android Developer"],
    location="Maadi, Cairo, Egypt",
    college="FCAI, Helwan University · Class of 2028",
    learning="ASP.NET Core & Data Analysis",
    status="building Sprouty",
    email="",  # e.g. "you@example.com"
    links=dict(linkedin="https://www.linkedin.com/in/mohamed300",
               leetcode="", codechef="", geeksforgeeks="", hackerrank=""),
    # solved / rating counts; leave None to show a dash until you fill them in
    platforms=dict(
        leetcode=dict(handle="", count=None, goal=500, unit="solved"),
        codechef=dict(handle="", count=None, goal=300, unit="solved"),
        geeksforgeeks=dict(handle="", count=None, goal=300, unit="solved"),
        hackerrank=dict(handle="", count=None, goal=200, unit="solved"),
    ),
    projects=[
        dict(repo="Sprouty", desc="Plant-care companion that reads sensor data and describes how your plants are doing.",
             lang="C#", lang_color="#8FD694", tech=["dotnet"], color="sage"),
        dict(repo="Match-Ticket-Booking", desc="Android app for browsing football matches and booking tickets, built during DEPI.",
             lang="Java", lang_color="#FFD45C", tech=["android", "openjdk", "firebase"], color="butter"),
        dict(repo="Share-Recipe", desc="MEAN-stack recipe sharing app: publish, browse and save recipes from the community.",
             lang="TypeScript", lang_color="#FF9EB1", tech=["mongodb", "express", "angular", "nodedotjs"], color="blush"),
        dict(repo="Pets", desc="Laravel web app for listing pets and managing adoptions with a clean admin panel.",
             lang="PHP", lang_color="#FF8A3D", tech=["php", "laravel", "mysql"], color="tang"),
    ],
    orbit=["python", "php", "openjdk", "android", "dotnet", "mongodb", "laravel", "angular"],
    rings=[
        ("languages", "tang", ["python", "php", "openjdk", "javascript", "typescript", "html5", "css", "c", "cplusplus", "kotlin", "sqlite", "gnubash"]),
        ("frameworks", "sage", ["laravel", "angular", "nodedotjs", "express", "mongodb", "dotnet", "android", "bootstrap", "tailwindcss", "firebase", "mysql", "postgresql"]),
        ("tools", "butter", ["git", "github", "figma", "postman", "docker", "linux", "jupyter", "pandas", "numpy", "androidstudio", "npm", "cisco"]),
    ],
)

# ----------------------------------------------------------------------------- palette
BG, BORDER, TEXT, MUTED = "#0F1012", "#26292E", "#F3EEE6", "#A29C94"
TANG, BUTTER, SAGE, BLUSH = "#FF8A3D", "#FFD45C", "#8FD694", "#FF9EB1"
DARK = "#17140F"
HEAT = ["#1C1E22", "#2E4429", "#4C7A38", "#8FD694", "#FFD45C", "#FF8A3D"]
ACC = dict(tang=TANG, butter=BUTTER, sage=SAGE, blush=BLUSH)
W, HW = 1280, 630

# ----------------------------------------------------------------------------- helpers
def kf(name, steps):
    return "@keyframes %s{%s}" % (name, "".join("%s{%s}" % (p, css) for p, css in steps))

def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")

def n(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")

def hex2rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

def rgb2hex(c):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(v)))) for v in c)

def mix(a, b, t):
    a, b = hex2rgb(a), hex2rgb(b)
    return rgb2hex([a[i] + (b[i] - a[i]) * t for i in range(3)])

def lum(h):
    r, g, b = [v / 255 for v in hex2rgb(h)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b

def fmt(v):
    v = int(v)
    return f"{v/1000:.1f}k".replace(".0k", "k") if v >= 10000 else f"{v:,}"

def short_date(d):
    return d.strftime("%b %-d") if os.name != "nt" else d.strftime("%b %d")

ICONS = json.loads((HERE / "icons.json").read_text())
ICONS["linkedin"] = dict(hex="0A66C2", d="M4 8.5h3.2V20H4zM5.6 4a1.9 1.9 0 1 1 0 3.8 1.9 1.9 0 0 1 0-3.8zM9.6 8.5h3v1.6h.05c.4-.8 1.45-1.8 3.05-1.8 3.2 0 3.8 2.1 3.8 4.9V20h-3.2v-5.9c0-1.4 0-3.2-1.95-3.2s-2.25 1.5-2.25 3.1V20H9.6z")

def brand(slug):
    c = "#" + (ICONS[slug].get("hex") or "FFFFFF")
    return mix(c, "#000000", 0.45) if lum(c) > 0.7 else c

def icon(slug, x, y, size, fill=None, extra=""):
    s = size / 24
    f = fill or brand(slug)
    return f'<path d="{ICONS[slug]["d"]}" transform="translate({n(x - size/2)} {n(y - size/2)}) scale({n(s)})" fill="{f}" {extra}/>'

# ----------------------------------------------------------------------------- fonts
FONTS = {"b5": ("BG", 500, "bricolage-grotesque-latin-500-normal.woff"),
         "b7": ("BG", 700, "bricolage-grotesque-latin-700-normal.woff"),
         "b8": ("BG", 800, "bricolage-grotesque-latin-800-normal.woff"),
         "m4": ("FM", 400, "fragment-mono-latin-400-normal.woff")}
_fc = {}

def _font(k):
    if k not in _fc:
        tt = TTFont(str(HERE / "fonts" / FONTS[k][2]))
        _fc[k] = (tt, tt.getBestCmap(), tt["hmtx"], tt["head"].unitsPerEm)
    return _fc[k]

def tw(s, size, f="b5", ls=0):
    """Exact text width from the font's hmtx advances (kerning is disabled in CSS)."""
    tt, cmap, hmtx, upm = _font(f)
    w = 0
    for ch in s:
        g = cmap.get(ord(ch))
        w += (hmtx[g][0] if g else upm * 0.5) / upm * size + ls
    return w

def wrap(s, size, f, maxw, ls=0):
    lines, cur = [], ""
    for word in s.split():
        t = (cur + " " + word).strip()
        if tw(t, size, f, ls) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines

def face(k, chars):
    fam, wt, _ = FONTS[k]
    tt = TTFont(str(HERE / "fonts" / FONTS[k][2]))
    opt = subset.Options()
    opt.flavor = "woff"
    opt.layout_features = []
    opt.name_IDs = []
    opt.notdef_outline = False
    opt.hinting = False
    opt.glyph_names = False
    sub = subset.Subsetter(opt)
    sub.populate(unicodes=sorted({ord(c) for c in chars} | {32}))
    sub.subset(tt)
    buf = io.BytesIO()
    tt.flavor = "woff"
    tt.save(buf)
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f"@font-face{{font-family:'{fam}';font-weight:{wt};src:url(data:font/woff;base64,{b64}) format('woff')}}"

# ----------------------------------------------------------------------------- card builder
class Card:
    def __init__(self, name, w, h, data=None):
        self.name, self.w, self.h = name, w, h
        self.used = {k: set() for k in FONTS}
        self.defs, self.body, self.css, self.kf = [], [], [], []
        self.sample = bool(data and data.get("sample"))
        self.has_smil = False

    def t(self, x, y, s, size, f="b5", fill=TEXT, anchor="start", cls="", ls=0, extra=""):
        self.used[f].update(s)
        lsa = f' letter-spacing="{n(ls)}"' if ls else ""
        c = f"{f} {cls}".strip()
        return (f'<text x="{n(x)}" y="{n(y)}" class="{c}" font-size="{n(size)}" fill="{fill}" '
                f'text-anchor="{anchor}"{lsa} {extra}>{esc(s)}</text>')

    def add(self, *xs):
        self.body.extend(xs)

    def anim(self, css):
        """CSS that only applies when motion is allowed (keyframes, animation rules)."""
        if ANIM:
            self.kf.append(css)

    def smil(self, fn):
        """fn(animated: bool) -> svg. Both versions are emitted so reduced-motion can swap them."""
        if not ANIM:
            return fn(False)
        self.has_smil = True
        return f'<g class="sm">{fn(True)}</g><g class="ss">{fn(False)}</g>'

    def tag_sample(self):
        if self.sample:
            s = "sample data"
            w = tw(s, 10, "m4") + 16
            self.add(f'<rect x="{n(self.w-w-14)}" y="12" width="{n(w)}" height="20" rx="10" fill="none" stroke="{BORDER}"/>'
                     + self.t(self.w - w / 2 - 14, 26, s, 10, "m4", MUTED, "middle"))

    def svg(self):
        self.tag_sample()
        faces = "".join(face(k, ch) for k, ch in self.used.items() if ch)
        base = ("text{white-space:pre;font-kerning:none;font-feature-settings:'kern' 0;text-rendering:geometricPrecision}"
                ".b5{font-family:'BG',sans-serif;font-weight:500}.b7{font-family:'BG',sans-serif;font-weight:700}"
                ".b8{font-family:'BG',sans-serif;font-weight:800}.m4{font-family:'FM',monospace;font-weight:400}"
                ".fb{transform-box:fill-box}.ss{display:none}")
        if ANIM and self.has_smil:
            base += "@media (prefers-reduced-motion:reduce){.sm{display:none}.ss{display:inline}}"
        css = faces + base + "".join(self.css)
        if self.kf:
            css += "@media (prefers-reduced-motion:no-preference){" + "".join(self.kf) + "}"
        w, h = self.w, self.h
        return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(self.name)}">'
                f'<style>{css}</style><defs><clipPath id="card"><rect width="{w}" height="{h}" rx="18"/></clipPath>{"".join(self.defs)}</defs>'
                f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="18" fill="{BG}" stroke="{BORDER}"/>'
                f'<g clip-path="url(#card)">{"".join(self.body)}</g></svg>')

# ----------------------------------------------------------------------------- data
def http(url, data=None, headers=None, timeout=25):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def gql(query):
    body = json.dumps({"query": query}).encode()
    raw = http("https://api.github.com/graphql", body,
               {"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json", "User-Agent": "profile-cards"})
    j = json.loads(raw)
    if j.get("errors") and not j.get("data"):
        raise RuntimeError(j["errors"])
    return j["data"]

def parse_date(s):
    return dt.date.fromisoformat(s[:10])

def real_data(login):
    q = ('{user(login:"%s"){name avatarUrl createdAt followers{totalCount} '
         'repositories(first:100,ownerAffiliations:OWNER,isFork:false){totalCount nodes{stargazerCount '
         'languages(first:8,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}} '
         'repositoriesContributedTo(first:1,contributionTypes:[COMMIT,PULL_REQUEST,ISSUE,PULL_REQUEST_REVIEW]){totalCount} '
         'pullRequests{totalCount} issues{totalCount} contributionsCollection{contributionYears}}}') % login
    u = gql(q)["user"]
    years = sorted(u["contributionsCollection"]["contributionYears"])[-6:]
    now = dt.datetime.utcnow()
    parts = []
    for y in years:
        frm = f"{y}-01-01T00:00:00Z"
        to = f"{y}-12-31T23:59:59Z" if y < now.year else now.strftime("%Y-%m-%dT%H:%M:%SZ")
        parts.append('y%d:contributionsCollection(from:"%s",to:"%s"){totalCommitContributions contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}' % (y, frm, to))
    c = gql('{user(login:"%s"){%s}}' % (login, " ".join(parts)))["user"]
    days, commits = {}, 0
    for y in years:
        cc = c[f"y{y}"]
        commits += cc["totalCommitContributions"]
        for wk in cc["contributionCalendar"]["weeks"]:
            for d in wk["contributionDays"]:
                days[parse_date(d["date"])] = d["contributionCount"]
    langs = {}
    for r in u["repositories"]["nodes"]:
        for e in r["languages"]["edges"]:
            l = langs.setdefault(e["node"]["name"], [e["node"]["color"] or "#8B8B8B", 0])
            l[1] += e["size"]
    try:
        av = http(f"https://avatars.githubusercontent.com/{login}?s=460")
    except Exception:
        av = None
    return dict(sample=False, name=u["name"] or login, login=login, avatar=av,
                followers=u["followers"]["totalCount"], repos=u["repositories"]["totalCount"],
                stars=sum(r["stargazerCount"] for r in u["repositories"]["nodes"]),
                contributed=u["repositoriesContributedTo"]["totalCount"], commits=commits,
                prs=u["pullRequests"]["totalCount"], issues=u["issues"]["totalCount"],
                created=parse_date(u["createdAt"]), days=days,
                langs=sorted(([k, v[0], v[1]] for k, v in langs.items()), key=lambda x: -x[2]))

def sample_data(login):
    rnd = random.Random(7)
    today = dt.date.today()
    days, d = {}, today - dt.timedelta(days=3 * 365)
    burst = 0
    while d <= today:
        if burst > 0:
            burst -= 1
            v = rnd.choice([1, 2, 3, 4, 6, 9, 14, 18])
        else:
            v = rnd.choice([0, 0, 0, 1, 1, 2, 3])
            if rnd.random() < 0.07:
                burst = rnd.randint(5, 14)
        if d.weekday() in (4,) and rnd.random() < 0.6:
            v = 0
        days[d] = v
        d += dt.timedelta(days=1)
    return dict(sample=True, name=CONFIG["name"], login=login, avatar=None, followers=28, repos=24, stars=17,
                contributed=9, commits=sum(days.values()) // 2 + 120, prs=34, issues=9,
                created=today - dt.timedelta(days=3 * 365), days=days,
                langs=[["C#", "#178600", 380000], ["JavaScript", "#F1E05A", 260000], ["PHP", "#4F5D95", 210000],
                       ["Java", "#B07219", 150000], ["TypeScript", "#3178C6", 90000], ["HTML", "#E34C26", 70000]])

def placeholder_avatar():
    im = Image.new("RGB", (400, 400))
    px = im.load()
    for y in range(400):
        for x in range(400):
            t = (x + y) / 800
            px[x, y] = tuple(int(a + (b - a) * t) for a, b in zip(hex2rgb("#FFB36B"), hex2rgb("#8FD694")))
    d = ImageDraw.Draw(im)
    d.ellipse((140, 90, 260, 210), fill=hex2rgb("#17140F"))
    d.ellipse((70, 250, 330, 520), fill=hex2rgb("#17140F"))
    return im

def scrape_achievements(login):
    try:
        html = http(f"https://github.com/{login}?tab=achievements", headers={"User-Agent": "Mozilla/5.0"}).decode("utf8", "ignore")
        out = []
        for m in re.finditer(r'alt="Achievement: ([^"]+)"', html):
            name = m.group(1).strip()
            tail = html[m.end(): m.end() + 900]
            nxt = re.search(r'alt="Achievement:', tail)
            if nxt:
                tail = tail[: nxt.start()]
            t = re.search(r'achievement-tier-label[^>]*>\s*x(\d+)', tail)
            if name not in [o[0] for o in out]:
                out.append((name, int(t.group(1)) if t else 1))
        return out, False
    except Exception as e:
        print("achievements scrape failed:", e, file=sys.stderr)
        return [], True

SAMPLE_ACH = [("Pull Shark", 2), ("Quickdraw", 1), ("YOLO", 1), ("Starstruck", 1), ("Galaxy Brain", 1), ("Open Sourcerer", 1)]

def levels_fn(counts):
    nz = sorted(c for c in counts if c > 0)
    thr = [nz[min(len(nz) - 1, int(len(nz) * p))] for p in (0.2, 0.45, 0.7, 0.9)] if nz else [1, 2, 3, 4]
    return lambda c: 0 if c <= 0 else 1 + sum(c > t for t in thr)

def load():
    login = CONFIG["username"]
    try:
        if not TOKEN:
            raise RuntimeError("GITHUB_TOKEN not set")
        D = real_data(login)
    except Exception as e:
        print("using SAMPLE data:", e, file=sys.stderr)
        D = sample_data(login)
    ach, failed = scrape_achievements(login)
    D["ach"], D["ach_sample"] = (ach, False) if ach else (SAMPLE_ACH, True)
    if D["ach_sample"]:
        D["ach_sample_note"] = True
    im = Image.open(io.BytesIO(D["avatar"])).convert("RGB") if D.get("avatar") else placeholder_avatar()
    s = min(im.size)
    im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2))
    D["avatar_img"] = im
    # aligned 53 x 7 grid (Sunday first) ending with the current week
    today = max(D["days"]) if D["days"] else dt.date.today()
    today = min(today, dt.date.today())
    end_sun = today - dt.timedelta(days=(today.weekday() + 1) % 7)
    start = end_sun - dt.timedelta(weeks=52)
    grid = []
    for c in range(53):
        col = []
        for r in range(7):
            d = start + dt.timedelta(days=c * 7 + r)
            col.append((d, D["days"].get(d, 0) if d <= today else None))
        grid.append(col)
    D["grid"], D["today"] = grid, today
    flat = [v for col in grid for _, v in col if v is not None]
    D["year_total"] = sum(flat)
    D["lvl"] = levels_fn(flat)
    # streaks over all known days
    ds = sorted(D["days"])
    longest = cur = best_end = None
    run, run_start, best, best_s, best_e = 0, None, 0, None, None
    prev = None
    for d in ds:
        if d > today:
            break
        if D["days"][d] > 0:
            if prev is not None and (d - prev).days == 1 and run > 0:
                run += 1
            else:
                run, run_start = 1, d
            if run > best:
                best, best_s, best_e = run, run_start, d
            prev = d
        else:
            run, prev = 0, d
    # current streak: back from today (a zero today does not break it)
    d = today if D["days"].get(today, 0) > 0 else today - dt.timedelta(days=1)
    cs, ce = 0, d
    while D["days"].get(d, 0) > 0:
        cs += 1
        d -= dt.timedelta(days=1)
    D["cur"] = (cs, d + dt.timedelta(days=1) if cs else None, ce if cs else None)
    D["best"] = (best, best_s, best_e)
    D["total_all"] = sum(D["days"].values())
    D["first_day"] = ds[0] if ds else today
    return D

# ============================================================================= CARD 1: header
def pin_icons(c, x, y, kind, color):
    paths = {"pin": ['M8 15s5.5-4.6 5.5-8.6a5.5 5.5 0 0 0-11 0C2.5 10.4 8 15 8 15z', 'M8 8.3a1.9 1.9 0 1 0 0-3.8 1.9 1.9 0 0 0 0 3.8z'],
             "cap": ['M1 6l7-3.4L15 6l-7 3.4z', 'M4 7.8v3.1c0 1 1.8 2 4 2s4-1 4-2V7.8'],
             "book": ['M1.5 3h5a1.5 1.5 0 0 1 1.5 1.5V13a2 2 0 0 0-2-1.5h-4.5z', 'M14.5 3h-5A1.5 1.5 0 0 0 8 4.5V13a2 2 0 0 1 2-1.5h4.5z']}[kind]
    return f'<g transform="translate({x} {y})" fill="none" stroke="{color}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round">' + "".join(f'<path class="dr" pathLength="60" d="{p}"/>' for p in paths) + "</g>"

def card_header(D):
    c = Card("01-header", W, 480, D)
    cx, cy, R = 250, 240, 100
    # --- defs
    c.defs.append(f'<clipPath id="av"><circle cx="{cx}" cy="{cy}" r="{R}"/></clipPath>')
    c.defs.append(f'<linearGradient id="ringg" gradientUnits="userSpaceOnUse" x1="{cx-112}" y1="{cy}" x2="{cx+112}" y2="{cy}">'
                  f'<stop offset="0" stop-color="{TANG}"/><stop offset=".35" stop-color="{BUTTER}"/><stop offset=".7" stop-color="{SAGE}"/><stop offset="1" stop-color="{TANG}"/></linearGradient>')
    c.defs.append('<linearGradient id="sweep" x1="0" x2="1" y1="0" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".5"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    c.defs.append(f'<radialGradient id="glow" cx="{cx}" cy="{cy}" r="260" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="{TANG}" stop-opacity=".16"/><stop offset="1" stop-color="{TANG}" stop-opacity="0"/></radialGradient>')
    c.defs.append('<radialGradient id="chipg" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".55" stop-color="#E9E1D3"/><stop offset="1" stop-color="#B7AD9E"/></radialGradient>')
    c.add(f'<circle cx="{cx}" cy="{cy}" r="260" fill="url(#glow)"/>')
    # --- halo: 52 weekly bars
    weekly = [sum(v or 0 for _, v in col) for col in D["grid"][1:]]
    lv = levels_fn(weekly)
    mx = max(weekly) or 1
    bars = []
    for i, wv in enumerate(weekly):
        a = i * 360 / 52
        h = 7 + 30 * (wv / mx)
        d = f' style="animation-delay:{n(i*0.07)}s"' if ANIM else ""
        bars.append(f'<g transform="rotate({n(a)} {cx} {cy})"><rect class="hb fb" x="{cx-2.5}" y="{n(cy-128-h)}" width="5" height="{n(h)}" rx="2.5" fill="{HEAT[lv(wv)]}"{d}/></g>')
    c.add("".join(bars))
    c.css.append(".hb{transform-origin:50% 100%}")
    c.anim("@keyframes hb{0%,100%{transform:scaleY(1)}50%{transform:scaleY(.78)}}.hb{animation:hb 4.2s ease-in-out infinite}")
    # --- orbit
    c.add(f'<circle cx="{cx}" cy="{cy}" r="192" fill="none" stroke="{BORDER}" stroke-width="1.5" stroke-dasharray="3 8"/>')
    def orbit(animated):
        out = []
        k = len(CONFIG["orbit"])
        for i, s in enumerate(CONFIG["orbit"]):
            a = i * 360 / k
            chip = (f'<circle r="18" fill="url(#chipg)" stroke="#8C8272" stroke-width=".6"/>' + icon(s, 0, 0, 19))
            if animated:
                out.append(f'<g><animateTransform attributeName="transform" type="rotate" from="{n(a)} {cx} {cy}" to="{n(a+360)} {cx} {cy}" dur="48s" repeatCount="indefinite"/>'
                           f'<g transform="translate({cx+192} {cy})"><g><animateTransform attributeName="transform" type="rotate" from="{n(-a)} 0 0" to="{n(-a-360)} 0 0" dur="48s" repeatCount="indefinite"/>{chip}</g></g></g>')
            else:
                x, y = cx + 192 * math.cos(math.radians(a)), cy + 192 * math.sin(math.radians(a))
                out.append(f'<g transform="translate({n(x)} {n(y)})">{chip}</g>')
        return "".join(out)
    c.add(c.smil(orbit))
    # --- ring
    c.add(f'<g class="spin"><circle cx="{cx}" cy="{cy}" r="112" fill="none" stroke="url(#ringg)" stroke-width="5"/></g>')
    c.css.append(f".spin{{transform-origin:{cx}px {cy}px}}")
    c.anim("@keyframes spin{to{transform:rotate(360deg)}}.spin{animation:spin 9s linear infinite}")
    # --- avatar: photo + mosaic tiles
    im = D["avatar_img"].resize((300, 300), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82)
    c.add(f'<g clip-path="url(#av)"><circle cx="{cx}" cy="{cy}" r="{R}" fill="#17191D"/>'
          f'<image class="ph" href="data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode()}" x="{cx-R}" y="{cy-R}" width="{2*R}" height="{2*R}" preserveAspectRatio="xMidYMid slice"/>'
          f'<rect class="sw" x="{cx-R-50}" y="{cy-R}" width="46" height="{2*R}" fill="url(#sweep)" opacity="0"/></g>')
    if ANIM:
        ng, s = 24, 8.4
        small = D["avatar_img"].resize((ng, ng), Image.BOX)
        ox, oy = cx - ng * s / 2, cy - ng * s / 2
        rnd = random.Random(3)
        tiles = []
        for j in range(ng):
            for i in range(ng):
                tx, ty = ox + (i + .5) * s, oy + (j + .5) * s
                if math.hypot(tx - cx, ty - cy) <= R:
                    ang, dist = rnd.uniform(0, 2 * math.pi), rnd.uniform(120, 300)
                    tiles.append(f'<rect class="tl fb" x="{n(ox+i*s)}" y="{n(oy+j*s)}" width="{n(s-.5)}" height="{n(s-.5)}" rx="1.4" fill="{rgb2hex(small.getpixel((i, j)))}" '
                                 f'style="--dx:{n(dist*math.cos(ang))}px;--dy:{n(dist*math.sin(ang))}px;--r:{int(rnd.uniform(-540, 540))}deg;animation-delay:{n(rnd.uniform(0, 1.1))}s"/>')
        c.add("".join(tiles))
        c.css.append(".tl{opacity:0;transform-origin:center}")
        c.anim("@keyframes tile{0%{transform:translate(var(--dx),var(--dy)) rotate(var(--r));opacity:0}15%,22%{transform:none;opacity:1}28%,76%{transform:none;opacity:0}80%,84%{transform:none;opacity:1}"
               "96%,100%{transform:translate(var(--dx),var(--dy)) rotate(var(--r));opacity:0}}.tl{animation:tile 14s ease-in-out infinite both}"
               "@keyframes ph{0%,16%{opacity:0}26%,76%{opacity:1}80%,100%{opacity:0}}.ph{animation:ph 14s ease-in-out infinite both}"
               "@keyframes sw{0%,32%{transform:translateX(0);opacity:0}34%{opacity:1}52%{transform:translateX(250px);opacity:1}54%,100%{transform:translateX(250px);opacity:0}}.sw{animation:sw 14s linear infinite both}")
    # --- status bubble
    st = CONFIG["status"]
    bw = tw(st, 13, "b7") + 46
    c.add(f'<g class="fl"><rect x="{n(cx-bw/2)}" y="{cy+160}" width="{n(bw)}" height="30" rx="15" fill="#17191D" stroke="{BORDER}"/>'
          f'<circle cx="{n(cx-bw/2+17)}" cy="{cy+175}" r="4.5" fill="{SAGE}">{'<animate attributeName="opacity" values="1;.35;1" dur="2s" repeatCount="indefinite"/>' if ANIM else ''}</circle>'
          + c.t(cx - bw / 2 + 30, cy + 180, st, 13, "b7", TEXT) + "</g>")
    c.anim("@keyframes fl{0%,100%{transform:translateY(0)}50%{transform:translateY(-4px)}}.fl{animation:fl 3.6s ease-in-out infinite}")
    # --- right column
    x0 = 540
    y = 96
    parts = [("~/github", SAGE), (" $ ", TANG), ("whoami", MUTED)]
    xx = x0
    for s, col in parts:
        c.add(c.t(xx, y, s, 16, "m4", col))
        xx += tw(s, 16, "m4")
    nm = CONFIG["name"]
    size = min(70, (W - x0 - 40) / tw(nm, 1, "b8"))
    c.add(c.t(x0 - 3, 176, nm, size, "b8", TEXT, ls=-1))
    # typewriter roles
    ry, rs = 236, 25
    slot = 4.4
    loop = slot * len(CONFIG["roles"])
    for i, role in enumerate(CONFIG["roles"]):
        L, wd = len(role), tw(role, rs, "m4")
        full = '' if ANIM else ''
        if ANIM:
            c.anim(f"@keyframes ty{i}{{0%{{clip-path:inset(0 100% 0 0);animation-timing-function:steps({L},end)}}13%{{clip-path:inset(0 0 0 0)}}22%{{clip-path:inset(0 0 0 0);animation-timing-function:steps({L},end)}}25%,100%{{clip-path:inset(0 100% 0 0)}}}}"
                   f"@keyframes cu{i}{{0%{{transform:translateX(0);opacity:1;animation-timing-function:steps({L},end)}}13%{{transform:translateX({n(wd)}px)}}22%{{transform:translateX({n(wd)}px);animation-timing-function:steps({L},end)}}25%{{transform:translateX(0);opacity:1}}25.1%,100%{{opacity:0;transform:translateX(0)}}}}"
                   f".ty{i}{{animation:ty{i} {n(loop)}s linear infinite both;animation-delay:{n(i*slot)}s}}.cu{i}{{animation:cu{i} {n(loop)}s linear infinite both;animation-delay:{n(i*slot)}s}}")
            c.add(c.t(x0, ry, role, rs, "m4", BUTTER, cls=f"ty{i} fb"))
            c.add(f'<g class="cu{i}"><rect x="{n(x0)}" y="{ry-20}" width="13" height="26" fill="{TANG}"><animate attributeName="opacity" values="1;1;0;0" keyTimes="0;.5;.5;1" dur="1s" repeatCount="indefinite"/></rect></g>')
        if ANIM:
            c.css.append((f".ty{i}{{clip-path:inset(0 100% 0 0)}}.cu{i}{{opacity:0}}") if i else f".cu0{{transform:translateX({n(wd)}px)}}")
        if not ANIM and i == 0:
            c.add(c.t(x0, ry, role, rs, "m4", BUTTER))
            c.add(f'<rect x="{n(x0+wd)}" y="{ry-20}" width="13" height="26" fill="{TANG}"/>')
    if ANIM:
        c.css.append(".ty0,.ty1,.ty2,.ty3{}")
    info = [("pin", TANG, CONFIG["location"]), ("cap", BUTTER, CONFIG["college"]), ("book", SAGE, "Learning " + CONFIG["learning"])]
    for k, (ic, col, s) in enumerate(info):
        yy = 292 + k * 36
        c.add(pin_icons(c, x0, yy - 15, ic, col) + c.t(x0 + 28, yy, s, 18, "b5", TEXT if k else TEXT))
    c.css.append(".dr{stroke-dasharray:60;stroke-dashoffset:0}")
    c.anim("@keyframes dr{from{stroke-dashoffset:60}to{stroke-dashoffset:0}}.dr{animation:dr 1.4s ease-out .3s both}")
    stats = [("followers", fmt(D["followers"]), TANG), ("stars", fmt(D["stars"]), BUTTER), ("repos", fmt(D["repos"]), SAGE),
             ("contributions · past year", fmt(D["year_total"]), BLUSH)]
    sx = x0
    for lab, val, col in stats:
        wv = max(tw(val, 38, "b8"), tw(lab, 12, "m4")) + 44
        c.add(c.t(sx, 414, val, 38, "b8", col) + c.t(sx, 438, lab, 12, "m4", MUTED))
        sx += wv
    return c


def av_uri(D, px):
    im = D["avatar_img"].resize((px, px), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()

def rrect(x, y, w, h, tl, tr, br, bl):
    return (f"M{n(x+tl)} {n(y)}H{n(x+w-tr)}Q{n(x+w)} {n(y)} {n(x+w)} {n(y+tr)}V{n(y+h-br)}Q{n(x+w)} {n(y+h)} {n(x+w-br)} {n(y+h)}"
            f"H{n(x+bl)}Q{n(x)} {n(y+h)} {n(x)} {n(y+h-bl)}V{n(y+tl)}Q{n(x)} {n(y)} {n(x+tl)} {n(y)}Z")

# ============================================================================= CARD 2: about as a chat
def card_about(D):
    name = CONFIG["name"]
    convo = [
        ("q", "hey! who are you?"),
        ("a", f"I'm {name}, a software engineering student at Helwan University (FCAI), graduating in 2028. I live in Maadi, Cairo."),
        ("q", "what are you building right now?"),
        ("a", "Sprouty, a plant-care app that reads sensor data and tells you how your plants are doing. It's my project for the ASP.NET Core track at DEPI."),
        ("q", "what's your stack, and do you compete?"),
        ("a", "Python, PHP and Laravel, Java and Android, the MEAN stack, and now C# on ASP.NET Core. I practise competitive programming and I've taken part in ICPC."),
        ("q", "open to work? how do I reach you?"),
        ("a", "Always happy to talk about internships and collaboration. The buttons at the bottom of this page are the fastest way."),
    ]
    fs, lh, padx, pady, maxw, gap = 19, 27, 20, 15, 600, 18
    top = 108
    items, y = [], top
    for kind, txt in convo:
        lines = wrap(txt, fs, "b5", maxw)
        bw = max(tw(l, fs, "b5") for l in lines) + 2 * padx
        bh = len(lines) * lh + 2 * pady - 4
        items.append((kind, lines, bw, bh, y))
        y += bh + gap
    H = int(y + 14)
    c = Card("02-about", W, H)
    c.add(f'<clipPath id="mini"><circle cx="54" cy="46" r="24"/></clipPath>' if False else "")
    c.defs.append('<clipPath id="mini"><circle cx="54" cy="46" r="24"/></clipPath>')
    c.add(f'<rect width="{W}" height="86" fill="#14161A"/><line x1="0" x2="{W}" y1="86" y2="86" stroke="{BORDER}"/>'
          f'<image href="{av_uri(D, 96)}" x="30" y="22" width="48" height="48" clip-path="url(#mini)"/>'
          f'<circle cx="54" cy="46" r="24" fill="none" stroke="{TANG}" stroke-width="2"/>'
          f'<circle cx="73" cy="65" r="7" fill="{SAGE}" stroke="#14161A" stroke-width="3"/>'
          + c.t(96, 42, name, 21, "b7") + c.t(96, 64, "online · usually replies in a commit", 13, "m4", SAGE))
    c.add(f'<g opacity=".9">' + "".join(f'<circle cx="{W-52+i*16}" cy="46" r="4" fill="{col}"/>' for i, col in enumerate([TANG, BUTTER, SAGE])) + "</g>")
    loop = 22.0
    P = lambda s: n(s / loop * 100)
    for i, (kind, lines, bw, bh, y) in enumerate(items):
        x = 36 if kind == "q" else W - 36 - bw
        s = 1.4 + i * 2.2
        fill, col = ("#23262B", TEXT) if kind == "q" else (TANG, DARK)
        path = rrect(x, y, bw, bh, 18, 18, 4 if kind == "a" else 18, 4 if kind == "q" else 18)
        txt = "".join(c.t(x + padx, y + pady + 19 + k * lh - 2, l, fs, "b5", col) for k, l in enumerate(lines))
        org = "0% 100%" if kind == "q" else "100% 100%"
        c.add(f'<g class="bb bu{i} fb" style="transform-origin:{org}"><path d="{path}" fill="{fill}"/>{txt}</g>')
        # typing indicator sits where the bubble will land
        tx = 36 if kind == "q" else W - 36 - 74
        c.add(f'<g class="ti t{i}"><path d="{rrect(tx, y, 74, 38, 18, 18, 4 if kind == "a" else 18, 4 if kind == "q" else 18)}" fill="{"#23262B" if kind == "q" else "#3A2515"}"/>'
              + "".join(f'<circle class="dt" cx="{tx+22+k*15}" cy="{y+19}" r="3.6" fill="{TANG if kind == "a" else MUTED}" style="animation-delay:{k*.16}s"/>' for k in range(3)) + "</g>")
        c.anim(f"@keyframes bu{i}{{0%,{P(s)}%{{opacity:0;transform:translateY(12px) scale(.94)}}{P(s+.55)}%{{opacity:1;transform:none}}{P(19.6)}%{{opacity:1;transform:none}}{P(20.6)}%,100%{{opacity:0;transform:translateY(-6px)}}}}"
               f".bu{i}{{animation:bu{i} {loop}s ease-out infinite}}"
               f"@keyframes t{i}{{0%,{P(s-1.25)}%{{opacity:0}}{P(s-1.05)}%,{P(s-.05)}%{{opacity:1}}{P(s)}%,100%{{opacity:0}}}}.t{i}{{animation:t{i} {loop}s linear infinite}}")
    c.css.append(".ti{opacity:0}.dt{transform-box:fill-box;transform-origin:center}")
    c.anim("@keyframes dt{0%,60%,100%{transform:translateY(0);opacity:.45}30%{transform:translateY(-5px);opacity:1}}.dt{animation:dt .95s ease-in-out infinite}")
    return c

# ============================================================================= CARD 3: tech stack on 3D rings
def card_stack(D):
    H = 590
    c = Card("03-stack", W, H)
    cx = 640
    c.add(c.t(40, 60, "Tech Stack", 30, "b8") + c.t(40, 86, "36 tools I use, spinning on three rings", 13, "m4", MUTED))
    c.defs.append('<radialGradient id="ballg" cx=".36" cy=".3" r=".85"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".5" stop-color="#EDE6DA"/><stop offset="1" stop-color="#B7AD9E"/></radialGradient>'
                  '<radialGradient id="rimg" cx=".5" cy=".5" r=".5"><stop offset=".7" stop-color="#3B2F1E" stop-opacity="0"/><stop offset="1" stop-color="#3B2F1E" stop-opacity=".5"/></radialGradient>'
                  '<radialGradient id="spec" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>'
                  '<radialGradient id="shadow" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#000" stop-opacity=".55"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>')
    rings = [dict(cy=210, rx=500, ry=58, rot=-4, dir=1, T=44), dict(cy=340, rx=540, ry=62, rot=4, dir=-1, T=38), dict(cy=470, rx=500, ry=58, rot=-4, dir=1, T=32)]
    BR = 25
    track = []
    for k, (title, col, slugs) in enumerate(CONFIG["rings"]):
        rg = rings[k]
        rg["slugs"], rg["col"], rg["title"] = slugs, ACC[col], title
        track.append(f'<ellipse cx="{cx}" cy="{rg["cy"]}" rx="{rg["rx"]}" ry="{rg["ry"]}" fill="none" stroke="{ACC[col]}" stroke-opacity=".55" stroke-width="1.3" stroke-dasharray="1 6" stroke-linecap="round" transform="rotate({rg["rot"]} {cx} {rg["cy"]})"/>')
        c.defs.append(f'<clipPath id="bk{k}"><rect x="{cx-800}" y="{rg["cy"]-500}" width="1600" height="500" transform="rotate({rg["rot"]} {cx} {rg["cy"]})"/></clipPath>'
                      f'<clipPath id="fr{k}"><rect x="{cx-800}" y="{rg["cy"]}" width="1600" height="500" transform="rotate({rg["rot"]} {cx} {rg["cy"]})"/></clipPath>')
        for i, s in enumerate(slugs):
            c.defs.append(f'<g id="t{k}_{i}"><ellipse cx="3" cy="{BR+4}" rx="{BR*.85}" ry="{BR*.22}" fill="url(#shadow)"/>'
                          f'<circle r="{BR}" fill="url(#ballg)"/><circle r="{BR}" fill="url(#rimg)"/>' + icon(s, 0, 1, 27) +
                          f'<ellipse cx="-8.5" cy="-11" rx="8" ry="4.6" transform="rotate(-32 -8.5 -11)" fill="url(#spec)"/></g>')
    c.add("".join(track))
    for k, rg in enumerate(rings):
        a = math.radians(rg["rot"])
        rg["pos"] = lambda th, rg=rg, a=a: (cx + rg["rx"] * math.cos(th) * math.cos(a) - rg["ry"] * math.sin(th) * math.sin(a),
                                            rg["cy"] + rg["rx"] * math.cos(th) * math.sin(a) + rg["ry"] * math.sin(th) * math.cos(a))
        x, y = rg["pos"](-math.pi / 2)
        c.add(c.t(x + 0, y - 40, rg["title"], 13, "m4", rg["col"], "middle", extra='stroke="#0F1012" stroke-width="5" paint-order="stroke" stroke-linejoin="round"'))
    FR = 24
    def layer(kind, animated):
        out = []
        for k, rg in enumerate(rings):
            ns = len(rg["slugs"])
            items = []
            for i in range(ns):
                th0 = 2 * math.pi * i / ns
                if animated:
                    xy, sc, op = [], [], []
                    for f in range(FR + 1):
                        th = th0 + rg["dir"] * 2 * math.pi * f / FR
                        x, y = rg["pos"](th)
                        d = math.sin(th)
                        xy.append(f"{n(x)},{n(y)}")
                        sc.append(n(1 + .3 * d))
                        op.append(n(.5 + .5 * (d + 1) / 2))
                    items.append(f'<g><animateTransform attributeName="transform" type="translate" values="{";".join(xy)}" dur="{rg["T"]}s" repeatCount="indefinite"/>'
                                 f'<g><animateTransform attributeName="transform" type="scale" values="{";".join(sc)}" dur="{rg["T"]}s" repeatCount="indefinite"/>'
                                 f'<g><animate attributeName="opacity" values="{";".join(op)}" dur="{rg["T"]}s" repeatCount="indefinite"/><use href="#t{k}_{i}"/></g></g></g>')
                else:
                    x, y = rg["pos"](th0)
                    d = math.sin(th0)
                    items.append(f'<g transform="translate({n(x)} {n(y)}) scale({n(1+.3*d)})" opacity="{n(.5+.5*(d+1)/2)}"><use href="#t{k}_{i}"/></g>')
            out.append(f'<g clip-path="url(#{"bk" if kind == "b" else "fr"}{k})">{"".join(items)}</g>')
        return "".join(out)
    c.add(c.smil(lambda an: layer("b", an)))
    c.add(c.smil(lambda an: layer("f", an)))
    return c

# ============================================================================= CARD 4: stats + languages
def rank_of(D):
    caps = dict(commits=2000, prs=300, issues=200, stars=500, followers=500)
    wts = dict(commits=2, prs=3, issues=1, stars=4, followers=1)
    sc = sum(wts[k] * min(1, math.log10(1 + D[k]) / math.log10(1 + caps[k])) for k in wts) / sum(wts.values()) * 100
    return next(t for th, t in [(92, "S"), (80, "A+"), (68, "A"), (55, "A-"), (42, "B+"), (0, "B")] if sc >= th), sc

def card_stats(D):
    c = Card("04a-stats", HW, 392, D)
    c.add(c.t(28, 52, "GitHub Stats", 26, "b8") + c.t(28, 76, f"@{D['login']} · on GitHub since {D['created'].year}", 12, "m4", MUTED))
    items = sorted([("Commits", D["commits"], TANG), ("PRs", D["prs"], BUTTER), ("Issues", D["issues"], SAGE),
                    ("Stars", D["stars"], BLUSH), ("Followers", D["followers"], TANG), ("Repos", D["repos"], BUTTER)], key=lambda t: t[1])
    ox, oy, u = 172, 196, 50
    P = lambda gx, gy, h=0: (ox + (gx - gy) * .866 * u, oy + (gx + gy) * .5 * u - h)
    pts = lambda *ps: " ".join(f"{n(x)},{n(y)}" for x, y in ps)
    fl = [P(-.35, -.35), P(4.05, -.35), P(4.05, 2.7), P(-.35, 2.7)]
    c.add(f'<polygon points="{pts(*fl)}" fill="#14161A" stroke="{BORDER}"/>')
    for k in range(1, 6):
        t = -.35 + k * (4.4 / 6)
        c.add(f'<line x1="{n(P(t,-.35)[0])}" y1="{n(P(t,-.35)[1])}" x2="{n(P(t,2.7)[0])}" y2="{n(P(t,2.7)[1])}" stroke="{BORDER}" stroke-opacity=".7"/>')
    for k in range(1, 3):
        t = -.35 + k * (3.05 / 3)
        c.add(f'<line x1="{n(P(-.35,t)[0])}" y1="{n(P(-.35,t)[1])}" x2="{n(P(4.05,t)[0])}" y2="{n(P(4.05,t)[1])}" stroke="{BORDER}" stroke-opacity=".7"/>')
    vmax = max(v for _, v, _ in items) or 1
    cells = sorted([(i % 3, i // 3, i) for i in range(6)], key=lambda t: (t[0] + t[1], t[0]))
    placed = []
    labels, H1 = [], 'stroke="#0F1012" stroke-width="4" paint-order="stroke" stroke-linejoin="round"'
    for col, row, i in cells:
        lab, v, accent = items[i]
        gx, gy, h = col * 1.35, row * 1.35, 14 + 92 * math.log1p(v) / math.log1p(vmax)
        top = pts(P(gx, gy, h), P(gx + 1, gy, h), P(gx + 1, gy + 1, h), P(gx, gy + 1, h))
        rgt = pts(P(gx + 1, gy, 0), P(gx + 1, gy + 1, 0), P(gx + 1, gy + 1, h), P(gx + 1, gy, h))
        lft = pts(P(gx, gy + 1, 0), P(gx + 1, gy + 1, 0), P(gx + 1, gy + 1, h), P(gx, gy + 1, h))
        fx, fy = P(gx + .5, gy + .5)
        cx_, ty = P(gx + .5, gy + .5, h)
        d = f"animation-delay:{n(i*.14)}s"
        c.add(f'<g class="bar" style="transform-origin:{n(fx)}px {n(fy)}px;{d}"><polygon points="{lft}" fill="{mix(accent, "#000000", .12)}"/><polygon points="{rgt}" fill="{mix(accent, "#000000", .42)}"/>'
              f'<polygon points="{top}" fill="{mix(accent, "#FFFFFF", .28)}"/></g>')
        while any(abs(cx_ - px_) < 56 and abs(ty - py_) < 32 for px_, py_ in placed):
            ty -= 32
        placed.append((cx_, ty))
        labels.append(f'<g class="vp" style="{d}">' + c.t(cx_, ty - 22, fmt(v), 17, "b8", TEXT, "middle", extra=H1) + c.t(cx_, ty - 8, lab, 10, "m4", "#CFC8BD", "middle", extra=H1) + "</g>")
    c.add("".join(labels))
    c.css.append(".vp{transform-box:fill-box;transform-origin:center bottom}")
    c.anim(kf("grow", [("0%", "transform:scaleY(0)"), ("14%", "transform:scaleY(1.07)"), ("18%,88%", "transform:scaleY(1)"), ("96%,100%", "transform:scaleY(0)")]) + ".bar{animation:grow 10s ease-out infinite}"
           + kf("pop", [("0%,14%", "transform:translateY(8px) scale(.6);opacity:0"), ("21%", "transform:translateY(-5px) scale(1.15);opacity:1"), ("25%,88%", "transform:none;opacity:1"), ("96%,100%", "transform:none;opacity:0")]) + ".vp{animation:pop 10s ease-out infinite}")
    # rank coin
    rk, score = rank_of(D)
    kx, ky, r = 502, 196, 64
    c.defs.append('<linearGradient id="gold" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFF3C4"/><stop offset=".45" stop-color="#F5C04A"/><stop offset="1" stop-color="#B57A14"/></linearGradient>'
                  '<linearGradient id="goldr" x1="1" y1="1" x2="0" y2="0"><stop offset="0" stop-color="#FFF3C4"/><stop offset=".5" stop-color="#E8AE33"/><stop offset="1" stop-color="#9A650E"/></linearGradient>')
    ring = f'<circle cx="{kx}" cy="{ky}" r="{r-13}" fill="none" stroke="#9A650E" stroke-width="1.6"/><circle cx="{kx}" cy="{ky}" r="{r-15}" fill="none" stroke="#FFF1B0" stroke-opacity=".7" stroke-width="1"/>'
    c.add(f'<ellipse cx="{kx}" cy="{ky+r+22}" rx="{r*.9}" ry="9" fill="#000" opacity=".45"/>')
    front = (f'<g class="cf"><circle cx="{kx}" cy="{ky+7}" r="{r}" fill="#8A5A12"/><circle cx="{kx}" cy="{ky}" r="{r}" fill="url(#gold)" stroke="#8A5A12" stroke-width="1.5"/>{ring}'
             + c.t(kx, ky + 19 + 1.6, rk, 52, "b8", "#FFF3C4", "middle") + c.t(kx, ky + 19, rk, 52, "b8", "#7A4E0C", "middle") + "</g>")
    star = " ".join(f"{n(kx+(27 if k%2==0 else 12)*math.cos(math.radians(-90+k*36)))},{n(ky+(27 if k%2==0 else 12)*math.sin(math.radians(-90+k*36)))}" for k in range(10))
    back = (f'<g class="cb"><circle cx="{kx}" cy="{ky+7}" r="{r}" fill="#8A5A12"/><circle cx="{kx}" cy="{ky}" r="{r}" fill="url(#goldr)" stroke="#8A5A12" stroke-width="1.5"/>{ring}'
            f'<polygon points="{star}" fill="#FFF1B0" stroke="#8A5A12" stroke-width="1.4" stroke-linejoin="round" transform="translate(0 -5)"/>' + c.t(kx, ky + 38, "RANK", 11, "m4", "#7A4E0C", "middle", ls=2) + "</g>")
    c.add(front + back)
    c.css.append(f".cf,.cb{{transform-origin:{kx}px {ky}px}}.cb{{transform:scaleX(0)}}")
    c.anim(kf("cflip", [("0%", "transform:scaleX(1)"), ("6%,18%", "transform:scaleX(0)"), ("24%,100%", "transform:scaleX(1)")]) + ".cf{animation:cflip 6s ease-in-out infinite}"
           + kf("bflip", [("0%,6%", "transform:scaleX(0)"), ("12%", "transform:scaleX(1)"), ("18%,100%", "transform:scaleX(0)")]) + ".cb{animation:bflip 6s ease-in-out infinite}")
    c.add(c.t(kx, ky + r + 52, "GitHub rank", 14, "b7", TEXT, "middle") + c.t(kx, ky + r + 70, f"score {score:.0f} / 100", 11, "m4", MUTED, "middle"))
    return c

def card_langs(D):
    c = Card("04b-languages", HW, 392, D)
    c.add(c.t(28, 52, "Most Used Languages", 26, "b8") + c.t(28, 76, "by bytes of code across public repos", 12, "m4", MUTED))
    langs = D["langs"][:6]
    if len(D["langs"]) > 6:
        langs = D["langs"][:5] + [["Other", "#8B8478", sum(l[2] for l in D["langs"][5:])]]
    tot = sum(l[2] for l in langs) or 1
    accents = [TANG, BUTTER, SAGE, BLUSH, mix(TANG, BUTTER, .5), mix(SAGE, BUTTER, .5)]
    cx, cy, RX, RY, rx, ry, DEP = 188, 218, 128, 64, 62, 31, 24
    ep = lambda a, b, th, dy=0: (cx + a * math.cos(th), cy + b * math.sin(th) + dy)
    pt = lambda p: f"{n(p[0])} {n(p[1])}"
    c.add(f'<ellipse cx="{cx}" cy="{cy+DEP+10}" rx="{RX+16}" ry="{RY*.5}" fill="#000" opacity=".35"/>')
    th, slices = -math.pi / 2, []
    for i, (nm, col, v) in enumerate(langs):
        a1 = th + 2 * math.pi * v / tot
        slices.append((i, th, a1, accents[i]))
        th = a1
    def seg(t0, t1, a, b, dy, big=False):
        return (f"M{pt(ep(a,b,t0))}A{a} {b} 0 0 1 {pt(ep(a,b,t1))}L{pt(ep(a,b,t1,dy))}A{a} {b} 0 0 0 {pt(ep(a,b,t0,dy))}Z")
    out = []
    for i, t0, t1, col in sorted(slices, key=lambda s: math.sin((s[1] + s[2]) / 2)):
        t1c = t1 - 1e-4
        big = 1 if (t1c - t0) > math.pi else 0
        top = (f"M{pt(ep(RX,RY,t0))}A{RX} {RY} 0 {big} 1 {pt(ep(RX,RY,t1c))}L{pt(ep(rx,ry,t1c))}A{rx} {ry} 0 {big} 0 {pt(ep(rx,ry,t0))}Z")
        walls = ""
        for lo, hi in ((-math.pi / 2, 0), (math.pi, 1.5 * math.pi)):  # inner wall: back half only
            a0, a1_ = max(t0, lo), min(t1c, hi)
            if a1_ - a0 > 1e-3:
                walls += f'<path d="{seg(a0, a1_, rx, ry, DEP)}" fill="{mix(col, "#000000", .55)}"/>'
        front = ""
        a0, a1_ = max(t0, 0), min(t1c, math.pi)
        if a1_ - a0 > 1e-3:
            front = f'<path d="{seg(a0, a1_, RX, RY, DEP)}" fill="{mix(col, "#000000", .38)}"/>'
        body = f'{walls}<path d="{top}" fill="{col}" stroke="{BG}" stroke-width="1.2" stroke-linejoin="round"/>{front}'
        if i == 0:
            body = f'<g class="lift">{body}</g>'
        out.append(f'<g class="sl" style="animation-delay:{n(i*.16)}s">{body}</g>')
    c.add("".join(out))
    c.anim(kf("sdrop", [("0%", "transform:translateY(-80px);opacity:0"), ("9%", "transform:translateY(5px);opacity:1"), ("12%,84%", "transform:translateY(0);opacity:1"), ("93%,100%", "transform:translateY(-40px);opacity:0")]) + ".sl{animation:sdrop 11s cubic-bezier(.3,.7,.3,1) infinite both}"
           + kf("lift", [("0%,30%", "transform:translateY(0)"), ("38%,62%", "transform:translateY(-13px)"), ("72%,100%", "transform:translateY(0)")]) + ".lift{animation:lift 11s ease-in-out infinite}")
    for i, (nm, col, v) in enumerate(langs):
        y = 124 + i * 40
        c.add(f'<circle cx="378" cy="{y-6}" r="7" fill="{accents[i]}"/>' + c.t(396, y, nm, 18, "b7") + c.t(HW - 28, y, f"{v/tot*100:.1f}%", 15, "m4", MUTED, "end"))
        c.add(f'<rect x="378" y="{y+10}" width="{HW-28-378}" height="4" rx="2" fill="{BORDER}"/><rect class="lb" x="378" y="{y+10}" width="{n((HW-28-378)*v/tot)}" height="4" rx="2" fill="{accents[i]}" style="animation-delay:{n(i*.16+.4)}s"/>')
    c.css.append(".lb{transform-box:fill-box;transform-origin:left}")
    c.anim(kf("lbar", [("0%,4%", "transform:scaleX(0)"), ("14%,84%", "transform:scaleX(1)"), ("93%,100%", "transform:scaleX(0)")]) + ".lb{animation:lbar 11s ease-out infinite both}")
    return c

# ============================================================================= CARD 5: streak
def card_streak(D):
    c = Card("05-streak", W, 262, D)
    cs, cs0, cs1 = D["cur"]
    bs, bs0, bs1 = D["best"]
    d1 = lambda d: d.strftime("%b %-d")
    d2 = lambda d: d.strftime("%b %-d, %Y")
    for x in (426, 853):
        c.add(f'<line x1="{x}" x2="{x}" y1="40" y2="226" stroke="{BORDER}"/>')
    def big(cx, val, unit, col, label, sub, y=132):
        w1, w2 = tw(val, 66, "b8"), tw(unit, 20, "b7")
        x = cx - (w1 + 10 + w2) / 2
        return (c.t(x, y, val, 66, "b8", col) + c.t(x + w1 + 10, y, unit, 20, "b7", MUTED) + c.t(cx, 206, label, 19, "b7", TEXT, "middle") + c.t(cx, 230, sub, 13, "m4", MUTED, "middle"))
    c.add(big(213, fmt(D["total_all"]), "total", TANG, "Total contributions", f"{d2(D['first_day'])} – Present"))
    c.add(big(1067, str(bs), "days", SAGE, "Longest streak", f"{d2(bs0)} – {d2(bs1)}" if bs else "no streak yet"))
    # centre: ring + flame
    cx, cy, r = 640, 112, 66
    C = 2 * math.pi * r
    p = min(1.0, cs / bs) if bs else 0
    c.defs.append(f'<linearGradient id="sr" gradientUnits="userSpaceOnUse" x1="{cx-r}" y1="{cy}" x2="{cx+r}" y2="{cy}"><stop offset="0" stop-color="{BUTTER}"/><stop offset="1" stop-color="{TANG}"/></linearGradient>')
    c.add(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{BORDER}" stroke-width="9"/>'
          f'<circle class="pr" cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="url(#sr)" stroke-width="9" stroke-linecap="round" transform="rotate(-90 {cx} {cy})" style="stroke-dasharray:{n(p*C)} {n(C)}"/>')
    c.anim(f"@keyframes pr{{0%{{stroke-dasharray:0 {n(C)}}}22%,86%{{stroke-dasharray:{n(p*C)} {n(C)}}}95%,100%{{stroke-dasharray:0 {n(C)}}}}}.pr{{animation:pr 9s ease-out infinite}}")
    c.add(c.t(cx, cy + 16, str(cs), 54, "b8", TEXT, "middle") + c.t(cx, cy + 46, "days", 12, "m4", MUTED, "middle"))
    c.add(f'<circle cx="{cx}" cy="{cy-r}" r="25" fill="{BG}"/><g transform="translate({cx} {cy-r+12})"><g class="fm">'
          f'<path d="M0 -30C9 -18 17 -9 17 3A17 17 0 0 1 -17 3C-17 -6 -11 -11 -7 -20C-4 -13 0 -13 0 -30Z" fill="{TANG}"/>'
          f'<path d="M0 -12C5 -6 9 -2 9 5A9 9 0 0 1 -9 5C-9 0 -5 -3 0 -12Z" fill="{BUTTER}"/></g></g>')
    c.css.append(".fm{transform-box:fill-box;transform-origin:50% 100%}")
    c.anim(kf("flame", [("0%,100%", "transform:scale(1,1) skewX(0)"), ("25%", "transform:scale(.94,1.09) skewX(-4deg)"), ("50%", "transform:scale(1.04,.96) skewX(3deg)"), ("75%", "transform:scale(.96,1.07) skewX(-2deg)")]) + ".fm{animation:flame 1.3s ease-in-out infinite}")
    c.add(c.t(cx, 206, "Current streak", 19, "b7", TEXT, "middle") + c.t(cx, 230, f"{d1(cs0)} – {d1(cs1)}" if cs else "no active streak", 13, "m4", MUTED, "middle"))
    return c

# ============================================================================= CARD 6: contribution tetris
def card_tetris(D):
    H = 410
    c = Card("06-tetris", W, H, D)
    gx0, gy0, p, cs = 84, 172, 21.8, 18
    grid = D["grid"]
    lv = D["lvl"]
    c.add(c.t(40, 46, "Contribution Tetris", 28, "b8") + c.t(40, 68, f"{fmt(D['year_total'])} contributions in the last year, one block per day", 13, "m4", MUTED))
    # gantry
    gb = gy0 + 7 * p + 4
    for x in (22, W - 30):
        c.add(f'<rect x="{x}" y="92" width="8" height="{n(gb-92)}" rx="2" fill="#2A2D33"/>' + "".join(f'<line x1="{x}" y1="{y}" x2="{x+8}" y2="{y+12}" stroke="#3A3E45"/>' for y in range(100, int(gb) - 12, 24)))
    c.add(f'<rect x="18" y="92" width="{W-36}" height="9" rx="3" fill="#33363D"/><rect x="18" y="99" width="{W-36}" height="2" fill="#17191D"/>')
    # cells
    base, step, loop = 2.4, 1.18, 16.0
    cell_svg, mask_svg = [], []
    today_pos, best = None, (-1, None)
    for ci, col in enumerate(grid):
        s = base + ci * step
        c.anim(kf(f"k{ci}", [(f"0%,{n(s)}%", "transform:translateY(var(--sy)) scale(1);opacity:0"), (f"{n(s+.5)}%", "opacity:1"), (f"{n(s+2)}%", "transform:translateY(0) scale(1)"),
                              (f"{n(s+2.8)}%", "transform:translateY(-7px) scale(1)"), (f"{n(s+3.6)}%", "transform:translateY(0) scale(1)"),
                              ("80%", "transform:translateY(0) scale(1);opacity:1"), ("84%", "transform:scale(1.55);opacity:1"), ("88%,100%", "transform:scale(0);opacity:0")]) + f".k{ci}{{animation-name:k{ci}}}")
        for ri, (d, v) in enumerate(col):
            if v is None:
                continue
            x, y = gx0 + ci * p, gy0 + ri * p
            if v > best[0]:
                best = (v, (ci, ri, d))
            today_pos = (ci, ri)
            sy = 150 - (y + cs / 2)
            cell_svg.append(f'<rect class="cl k{ci}" x="{n(x)}" y="{n(y)}" width="{cs}" height="{cs}" rx="4" fill="{HEAT[lv(v)]}" style="--sy:{n(sy)}px;animation-delay:{n(ri*.045)}s"/>')
            mask_svg.append(f'<rect x="{n(x)}" y="{n(y)}" width="{cs}" height="{cs}" rx="4"/>')
    c.css.append(".cl{transform-box:fill-box;transform-origin:center}")
    c.anim(f".cl{{animation-duration:{loop}s;animation-timing-function:cubic-bezier(.45,0,.9,.5);animation-iteration-count:infinite;animation-fill-mode:both}}")
    c.add("".join(cell_svg))
    # light sweep through the squares
    c.defs.append(f'<mask id="cm" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}"><g fill="#fff">{"".join(mask_svg)}</g></mask>'
                  '<linearGradient id="shg" x1="0" x2="1" y1="0" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    if ANIM:
        c.add(f'<g mask="url(#cm)"><rect class="shn" x="{gx0-140}" y="{gy0-4}" width="120" height="{n(7*p+8)}" fill="url(#shg)" opacity="0"/></g>')
        c.anim(kf("shn", [("0%,64%", "transform:translateX(0);opacity:0"), ("65%", "opacity:1"), ("77%", "transform:translateX(1300px);opacity:1"), ("78%,100%", "transform:translateX(1300px);opacity:0")]) + f".shn{{animation:shn {loop}s linear infinite}}")
    # today pulse
    if today_pos:
        tx, ty = gx0 + today_pos[0] * p, gy0 + today_pos[1] * p
        c.add(f'<rect class="tp" x="{n(tx-1)}" y="{n(ty-1)}" width="{cs+2}" height="{cs+2}" rx="5" fill="none" stroke="{TANG}" stroke-width="1.8" opacity="0"/>')
        c.css.append(".tp{transform-box:fill-box;transform-origin:center}")
        pulse = [("0%,66%", "opacity:0;transform:scale(1)")]
        for a in (66.2, 70.2, 74.2):
            pulse += [(f"{a}%", "opacity:.95;transform:scale(1)"), (f"{a+3.6}%", "opacity:0;transform:scale(2.4)")]
        c.anim(kf("tp", pulse + [("100%", "opacity:0")]) + f".tp{{animation:tp {loop}s ease-out infinite}}")
        if not ANIM:
            c.add(f'<rect x="{n(tx-2)}" y="{n(ty-2)}" width="{cs+4}" height="{cs+4}" rx="5" fill="none" stroke="{TANG}" stroke-width="1.8"/>')
    # busiest-day tooltip
    if best[1]:
        bc, br, bd = best[1]
        lab = f"{bd.strftime('%b %-d')} · {best[0]} contributions"
        tw_ = tw(lab, 12, "m4") + 24
        bx, by = gx0 + bc * p + cs / 2, gy0 + br * p
        tx0 = max(12, min(W - tw_ - 12, bx - tw_ / 2))
        ty0 = gy0 - 40
        c.add(f'<g class="tt"><line x1="{n(bx)}" x2="{n(bx)}" y1="{ty0+28}" y2="{n(by-2)}" stroke="{BUTTER}" stroke-width="1.5" stroke-dasharray="2 3"/>'
              f'<rect x="{n(tx0)}" y="{ty0}" width="{n(tw_)}" height="28" rx="8" fill="{BUTTER}"/>'
              + c.t(tx0 + tw_ / 2, ty0 + 18, lab, 12, "m4", DARK, "middle") + "</g>")
        by = ty0 + 28
        c.css.append(f".tt{{transform-origin:{n(bx)}px {n(by)}px}}")
        c.anim(kf("tt", [("0%,67%", "opacity:0;transform:translateY(6px) scale(.8)"), ("70%", "opacity:1;transform:none"), ("79%", "opacity:1;transform:none"), ("81%,100%", "opacity:0")]) + f".tt{{animation:tt {loop}s ease-out infinite}}")
    # crane (trolley rides above the column being dropped)
    x_first, x_last = gx0 + cs / 2, gx0 + 52 * p + cs / 2
    s0, s1 = base, base + 52 * step
    tro = (f'<g class="tr"><rect x="-20" y="82" width="40" height="19" rx="4" fill="{BUTTER}"/><rect x="-14" y="76" width="28" height="8" rx="2" fill="#C99A1C"/>'
           f'<circle cx="-11" cy="101" r="4" fill="#2A2D33"/><circle cx="11" cy="101" r="4" fill="#2A2D33"/><rect x="-1.2" y="101" width="2.4" height="30" fill="#8A8F98"/>'
           f'<path d="M-12 132H12V138H-12Z" fill="#8A8F98"/><path d="M-12 138L-12 146L-7 150M12 138L12 146L7 150" fill="none" stroke="#8A8F98" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>'
           f'<rect x="-8" y="144" width="16" height="12" rx="3" fill="{TANG}"/></g>')
    c.add(tro)
    c.css.append(f".tr{{transform:translateX({n(x_last)}px)}}")
    c.anim(kf("tr", [("0%", f"transform:translateX({n(x_first)}px)"), (f"{n(s0)}%", f"transform:translateX({n(x_first)}px)"), (f"{n(s1)}%", f"transform:translateX({n(x_last)}px)"),
                      (f"{n(s1+3.5)}%", f"transform:translateX({n(x_last)}px)"), ("76%,100%", f"transform:translateX({n(x_first)}px)")]) + f".tr{{animation:tr {loop}s linear infinite}}")
    # labels
    last_m = None
    for ci, col in enumerate(grid):
        m = col[0][0].month
        if m != last_m:
            if ci <= 50 and not (ci == 0 and grid[3][0][0].month != m):
                c.add(c.t(gx0 + ci * p, gy0 + 7 * p + 22, col[0][0].strftime("%b"), 11, "m4", MUTED))
            last_m = m
    for ri, nm in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        c.add(c.t(gx0 - 12, gy0 + ri * p + cs - 4, nm, 11, "m4", MUTED, "end"))
    lx = W - 40
    c.add(c.t(lx, H - 24, "More", 11, "m4", MUTED, "end"))
    lx -= tw("More", 11, "m4") + 10
    for k in range(5, -1, -1):
        c.add(f'<rect x="{n(lx-14)}" y="{H-36}" width="14" height="14" rx="3.5" fill="{HEAT[k]}"/>')
        lx -= 19
    c.add(c.t(lx - 4, H - 24, "Less", 11, "m4", MUTED, "end"))
    return c

# ============================================================================= CARD 7: 60-day activity ribbon
def card_activity(D):
    H = 420
    c = Card("07-activity", W, H, D)
    days = [(d, v) for col in D["grid"] for d, v in col if v is not None][-60:]
    vals = [v for _, v in days]
    vmax = max(vals) or 1
    pk = vals.index(vmax)
    x0, x1, fy, ex, ey, hm = 70, 1090, 350, 70, -42, 165
    X = lambda i: x0 + i * (x1 - x0) / 59
    sm = [(vals[max(0, i - 1)] + 2 * vals[i] + vals[min(59, i + 1)]) / 4 for i in range(60)]
    F = [(X(i), fy - (6 + (hm - 6) * sm[i] / vmax)) for i in range(60)]
    c.add(c.t(40, 52, "Contribution Activity", 28, "b8") + c.t(40, 76, f"last 60 days · {sum(vals)} contributions · busiest day {vmax}", 13, "m4", MUTED))
    c.defs.append(f'<linearGradient id="ff" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="{TANG}"/><stop offset="1" stop-color="#3A2110"/></linearGradient>')
    pts = lambda *ps: " ".join(f"{n(x)},{n(y)}" for x, y in ps)
    c.add(f'<polygon points="{pts((x0-20,fy),(x1+20,fy),(x1+20+ex,fy+ey),(x0-20+ex,fy+ey))}" fill="#14161A" stroke="{BORDER}"/>')
    for i in list(range(0, 60, 5)) + [59]:
        c.add(f'<line x1="{n(X(i))}" y1="{fy}" x2="{n(X(i)+ex)}" y2="{fy+ey}" stroke="{BORDER}"/>')
    for t in (.25, .5, .75):
        c.add(f'<line x1="{n(x0-20+ex*t)}" y1="{n(fy+ey*t)}" x2="{n(x1+20+ex*t)}" y2="{n(fy+ey*t)}" stroke="{BORDER}"/>')
    roofs = []
    for i in range(59):
        t = ((F[i][1] + F[i + 1][1]) / 2)
        hh = (fy - t) / hm
        col = mix(BUTTER, TANG, min(1, hh * 1.1))
        roofs.append(f'<polygon points="{pts(F[i], F[i+1], (F[i+1][0]+ex, F[i+1][1]+ey), (F[i][0]+ex, F[i][1]+ey))}" fill="{col}" stroke="{col}" stroke-width=".6"/>')
    front = pts(*([(x0, fy)] + F + [(x1, fy)]))
    end = pts(F[59], (F[59][0] + ex, F[59][1] + ey), (x1 + ex, fy + ey), (x1, fy))
    c.add(f'<g class="rb"><polygon points="{end}" fill="{mix(TANG, "#000000", .5)}"/>{"".join(roofs)}<polygon points="{front}" fill="url(#ff)"/>'
          f'<polyline points="{pts(*F)}" fill="none" stroke="{BUTTER}" stroke-width="1.6" stroke-opacity=".8"/></g>')
    c.css.append(f".rb{{transform-origin:0px {fy}px}}")
    c.anim(kf("rise", [("0%", "transform:scaleY(0)"), ("16%", "transform:scaleY(1.04)"), ("20%,86%", "transform:scaleY(1)"), ("95%,100%", "transform:scaleY(0)")]) + ".rb{animation:rise 12s cubic-bezier(.2,.8,.2,1) infinite}")
    ridge = [(p[0] + ex / 2, p[1] + ey / 2) for p in F]
    path = "M" + "L".join(f"{n(x)} {n(y)}" for x, y in ridge)
    def dot(an):
        if an:
            return (f'<circle r="6.5" fill="{TEXT}" stroke="{TANG}" stroke-width="2.5"><animateMotion dur="12s" repeatCount="indefinite" path="{path}" keyPoints="0;0;1;1" keyTimes="0;.22;.86;1" calcMode="linear"/>'
                    '<animate attributeName="opacity" values="0;0;1;1;0;0" keyTimes="0;.21;.23;.86;.9;1" dur="12s" repeatCount="indefinite"/></circle>')
        return f'<circle cx="{n(ridge[pk][0])}" cy="{n(ridge[pk][1])}" r="6.5" fill="{TEXT}" stroke="{TANG}" stroke-width="2.5"/>'
    c.add(c.smil(dot))
    lab = f"peak {vmax} · {days[pk][0].strftime('%b %-d')}"
    tw_ = tw(lab, 13, "m4") + 26
    px, py = ridge[pk]
    tx0 = max(14, min(W - tw_ - 14, px - tw_ / 2))
    c.add(f'<g class="pt"><line x1="{n(px)}" x2="{n(px)}" y1="{n(py-52)}" y2="{n(py-8)}" stroke="{BUTTER}" stroke-dasharray="2 3"/><rect x="{n(tx0)}" y="{n(py-82)}" width="{n(tw_)}" height="30" rx="9" fill="{BUTTER}"/>'
          + c.t(tx0 + tw_ / 2, py - 62, lab, 13, "m4", DARK, "middle") + "</g>")
    c.anim(kf("pt", [("0%,22%", "opacity:0;transform:translateY(8px)"), ("27%,86%", "opacity:1;transform:none"), ("92%,100%", "opacity:0")]) + ".pt{animation:pt 12s ease-out infinite}")
    for i in (0, 30, 59):
        c.add(c.t(X(i), fy + 28, days[i][0].strftime("%b %-d"), 12, "m4", MUTED, "middle"))
    return c

# ============================================================================= CARD 8: trophy cabinet
METALS = dict(gold=["#7A520F", "#C98E1E", "#FFE9A0", "#F2B93B", "#9C6A12", "#E9B53C", "#7A520F"],
              silver=["#59606A", "#AEB6C2", "#F4F7FA", "#C7CED8", "#6C7480", "#B5BDC9", "#59606A"],
              bronze=["#5E3414", "#B06A32", "#F0B07A", "#C47A3A", "#7A4520", "#BF7A3F", "#5E3414"])

def card_trophies(D):
    H = 566
    c = Card("08-trophies", W, H, D)
    c.add(c.t(40, 52, "Trophy Cabinet", 28, "b8") + c.t(40, 76, "ranked automatically from your GitHub numbers", 13, "m4", MUTED))
    css = ".gm{stroke:#0000004d;stroke-width:.8}"
    for m, cols in METALS.items():
        stops = "".join(f'<stop offset="{n(k/6)}" stop-color="{col}"/>' for k, col in enumerate(cols))
        c.defs.append(f'<linearGradient id="ms_{m}" x1="0" x2="1" y1="0" y2="0" spreadMethod="repeat">{stops}</linearGradient>')
        css += f".g-{m}{{fill:url(#ms_{m})}}.s-{m}{{stroke:url(#ms_{m})}}"
        if ANIM:
            c.defs.append(f'<linearGradient id="ma_{m}" x1="0" x2="1" y1="0" y2="0" spreadMethod="repeat">{stops}<animateTransform attributeName="gradientTransform" type="translate" from="0 0" to="1 0" dur="5s" repeatCount="indefinite"/></linearGradient>')
    if ANIM:
        css += "".join(f".g-{m}{{fill:url(#ma_{m})}}.s-{m}{{stroke:url(#ma_{m})}}" for m in METALS)
        css += "@media (prefers-reduced-motion:reduce){" + "".join(f".g-{m}{{fill:url(#ms_{m})}}.s-{m}{{stroke:url(#ms_{m})}}" for m in METALS) + "}"
    c.css.append(css)
    c.defs.append('<linearGradient id="spot" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#FFF3D6" stop-opacity=".2"/><stop offset="1" stop-color="#FFF3D6" stop-opacity="0"/></linearGradient>'
                  '<radialGradient id="pool" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#FFF3D6" stop-opacity=".32"/><stop offset="1" stop-color="#FFF3D6" stop-opacity="0"/></radialGradient>')
    years = max(0, int((D["today"] - D["created"]).days // 365))
    specs = [("Commits", D["commits"], (50, 300, 1000)), ("Stars", D["stars"], (1, 25, 100)), ("Pull requests", D["prs"], (5, 40, 150)),
             ("Repos", D["repos"], (5, 20, 50)), ("Followers", D["followers"], (5, 50, 250)), ("Issues", D["issues"], (2, 15, 60)), ("Years", years, (1, 3, 5))]
    ptop = 386
    for i, (nm, v, (b_, s_, g_)) in enumerate(specs):
        x = 640 + (i - 3) * 176
        m = "gold" if v >= g_ else "silver" if v >= s_ else "bronze"
        target = {"bronze": s_, "silver": g_, "gold": None}[m]
        roman = {"gold": "I", "silver": "II", "bronze": "III"}[m]
        g, s = f"gm g-{m}", f"s-{m}"
        c.add(f'<polygon points="{x-9},122 {x+9},122 {x+78},{ptop} {x-78},{ptop}" fill="url(#spot)"/>'
              f'<rect x="{x-14}" y="108" width="28" height="14" rx="3" fill="#2A2D33"/><path d="M{x-14} 122H{x+14}L{x+9} 128H{x-9}Z" fill="#4A4E56"/>')
        # pedestal
        c.add(f'<polygon points="{x-52},{ptop} {x},{ptop-15} {x+52},{ptop} {x},{ptop+15}" fill="#2E3238" stroke="{BORDER}"/>'
              f'<polygon points="{x-52},{ptop} {x},{ptop+15} {x},{ptop+62} {x-52},{ptop+47}" fill="#1F2226" stroke="{BORDER}"/>'
              f'<polygon points="{x},{ptop+15} {x+52},{ptop} {x+52},{ptop+47} {x},{ptop+62}" fill="#16181B" stroke="{BORDER}"/>'
              f'<ellipse cx="{x}" cy="{ptop}" rx="46" ry="12" fill="url(#pool)"/>')
        tro = (f'<rect class="{g}" x="-30" y="-12" width="60" height="12" rx="3"/><rect class="{g}" x="-20" y="-23" width="40" height="12" rx="3"/>'
               f'<path class="{g}" d="M-8 -23H8L5 -54H-5Z"/><ellipse class="{g}" cx="0" cy="-40" rx="12" ry="5.5"/>'
               f'<path class="{s}" d="M-35 -104C-64 -104 -60 -66 -29 -62" fill="none" stroke-width="7" stroke-linecap="round"/>'
               f'<path class="{s}" d="M35 -104C64 -104 60 -66 29 -62" fill="none" stroke-width="7" stroke-linecap="round"/>'
               f'<path class="{g}" d="M-36 -112H36C36 -76 24 -57 0 -53C-24 -57 -36 -76 -36 -112Z"/><ellipse class="{g}" cx="0" cy="-112" rx="36" ry="8"/>'
               f'<ellipse cx="0" cy="-112" rx="30" ry="5.4" fill="#000" fill-opacity=".38"/>'
               + c.t(0, -73 + 1.4, roman, 26, "b8", "#FFFFFF", "middle", extra='fill-opacity=".55"') + c.t(0, -73, roman, 26, "b8", "#2A1A06", "middle", extra='fill-opacity=".85"'))
        c.add(f'<ellipse class="sh" cx="{x}" cy="{ptop+2}" rx="30" ry="7" fill="#000" opacity=".45" style="animation-delay:{n(i*.35)}s"/>'
              f'<g transform="translate({x} {ptop-6})"><g class="fl2" style="animation-delay:{n(i*.35)}s">{tro}</g></g>')
        prog = 1 if target is None else min(1, v / target)
        bw = 120
        c.add(c.t(x, ptop + 92, nm, 18, "b7", TEXT, "middle") + c.t(x, ptop + 113, f"{fmt(v)} · {m}", 13, "m4", ACC["butter" if m == "gold" else "tang" if m == "bronze" else "sage"], "middle")
              + f'<rect x="{x-bw/2}" y="{ptop+126}" width="{bw}" height="6" rx="3" fill="{BORDER}"/><rect class="pb" x="{x-bw/2}" y="{ptop+126}" width="{n(bw*prog)}" height="6" rx="3" fill="{mix(METALS[m][3], "#FFFFFF", .1)}" style="animation-delay:{n(i*.2)}s"/>'
              + c.t(x, ptop + 151, "top tier reached" if target is None else f"next tier at {fmt(target)}", 10, "m4", MUTED, "middle"))
    c.css.append(".pb{transform-box:fill-box;transform-origin:left}")
    c.anim(kf("flt", [("0%,100%", "transform:translateY(0)"), ("50%", "transform:translateY(-8px)")]) + ".fl2{animation:flt 4s ease-in-out infinite}"
           + kf("shd", [("0%,100%", "transform:scaleX(1);opacity:.45"), ("50%", "transform:scaleX(.8);opacity:.3")]) + ".sh{transform-box:fill-box;transform-origin:center;animation:shd 4s ease-in-out infinite}"
           + kf("pbar", [("0%", "transform:scaleX(0)"), ("20%,100%", "transform:scaleX(1)")]) + ".pb{animation:pbar 8s ease-out infinite}")
    return c

# ============================================================================= CARD 9: achievements
def glyph(name, col):
    k = name.lower()
    st = f'fill="none" stroke="{col}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"'
    fl = f'fill="{col}"'
    if "shark" in k:
        return f'<path d="M-16 14C-10 -2 -2 -14 6 -22C6 -8 12 4 18 14Z" {fl}/><path d="M-20 20q5-4 10 0t10 0t10 0t10 0" {st}/>'
    if "quickdraw" in k:
        return f'<path d="M4 -22L-14 4H-3L-6 22L14 -6H3Z" {fl}/>'
    if "yolo" in k:
        return f'<rect x="-16" y="-16" width="32" height="32" rx="7" {st}/>' + "".join(f'<circle cx="{a}" cy="{b}" r="2.6" {fl}/>' for a, b in ((-8, -8), (8, -8), (0, 0), (-8, 8), (8, 8)))
    if "star" in k:
        return f'<polygon points="{" ".join(f"{n((22 if j%2==0 else 9)*math.cos(math.radians(-90+j*36)))},{n((22 if j%2==0 else 9)*math.sin(math.radians(-90+j*36)))}" for j in range(10))}" {fl}/>'
    if "galaxy" in k or "brain" in k:
        return f'<path d="M0 0m-2 0a2 2 0 1 1 4 0a6 6 0 1 1 -12 0a10 10 0 1 1 20 0a14 14 0 1 1 -28 0" {st}/>'
    if "pair" in k:
        return f'<circle cx="-8" cy="0" r="12" {st}/><circle cx="8" cy="0" r="12" {st}/>'
    if "arctic" in k or "vault" in k:
        return "".join(f'<line x1="0" y1="-20" x2="0" y2="20" {st} transform="rotate({a})"/>' for a in (0, 60, 120)) + f'<circle r="3" {fl}/>'
    if "heart" in k or "sponsor" in k:
        return f'<path d="M0 16C-26 0 -15 -20 0 -8C15 -20 26 0 0 16Z" {fl}/>'
    if "mars" in k or "planet" in k:
        return f'<circle r="11" {fl}/><ellipse rx="22" ry="7" transform="rotate(-24)" {st}/>'
    if "security" in k or "bounty" in k:
        return f'<path d="M0 -21L16 -14V2C16 12 8 18 0 22C-8 18 -16 12 -16 2V-14Z" {fl}/>'
    if "sourcerer" in k or "open" in k:
        return f'<circle cx="-12" cy="-12" r="5" {st}/><circle cx="-12" cy="14" r="5" {st}/><circle cx="14" cy="-2" r="5" {st}/><path d="M-12 -7V9M-12 4C-12 -2 6 2 9 -2" {st}/>'
    return f'<path d="M0 -21L5 -5L21 0L5 5L0 21L-5 5L-21 0L-5 -5Z" {fl}/>'

def card_ach(D):
    items = D["ach"][:12]
    per = min(len(items), 6)
    rows = math.ceil(len(items) / per)
    H = 96 + rows * 216
    c = Card("09-achievements", W, H)
    c.add(c.t(40, 52, "GitHub Achievements", 28, "b8") + c.t(40, 76, "sample achievements, edit after the first real run" if D["ach_sample"] else "earned on github.com", 13, "m4", MUTED))
    c.defs.append("".join(f'<linearGradient id="hx{k}" x1="0" x2="1" y1="0" y2="1"><stop offset="0" stop-color="{col}"/><stop offset="1" stop-color="{mix(col, "#000000", .5)}"/></linearGradient>' for k, col in enumerate([TANG, BUTTER, SAGE, BLUSH])))
    R = 58
    hexp = lambda r: "M" + "L".join(f"{n(r*math.cos(math.radians(-90+60*j)))} {n(r*math.sin(math.radians(-90+60*j)))}" for j in range(6)) + "Z"
    for i, (nm, tier) in enumerate(items):
        row, colm = divmod(i, per)
        cnt = min(per, len(items) - row * per)
        x = W / 2 + (colm - (cnt - 1) / 2) * 210
        y = 168 + row * 216
        k = i % 4
        col = [TANG, BUTTER, SAGE, BLUSH][k]
        chip = ""
        if tier > 1:
            chip = (f'<g transform="translate({n(R*.72)} {n(R*.72)})"><circle r="15" fill="{BUTTER}" stroke="{BG}" stroke-width="3"/>' + c.t(0, 5, f"x{tier}", 13, "m4", DARK, "middle") + "</g>")
        c.add(f'<g class="si" style="transform-origin:{n(x)}px {n(y)}px;animation-delay:{n(i*.12)}s"><g class="fp" style="transform-origin:{n(x)}px {n(y)}px;animation-delay:{n(i*1.7+4)}s">'
              f'<g transform="translate({n(x)} {n(y)})"><path d="{hexp(R)}" fill="url(#hx{k})" stroke="{col}" stroke-width="1" stroke-linejoin="round"/>'
              f'<path d="{hexp(R-8)}" fill="#14161A" stroke="{col}" stroke-opacity=".5" stroke-linejoin="round"/>'
              f'<g transform="scale(1.05)">{glyph(nm, col)}</g>{chip}</g></g></g>'
              + c.t(x, y + R + 34, nm, 18, "b7", TEXT, "middle"))
    c.anim(kf("sin", [("0%", "transform:rotate(-200deg) scale(0);opacity:0"), ("100%", "transform:none;opacity:1")]) + ".si{animation:sin 1s cubic-bezier(.2,.9,.3,1.2) both}"
           + kf("fp", [("0%,88%", "transform:scaleX(1)"), ("94%", "transform:scaleX(0)"), ("100%", "transform:scaleX(1)")]) + ".fp{animation:fp 12s ease-in-out infinite}")
    return c

# ============================================================================= CARD 10: competitive programming
def card_cp(D):
    c = Card("10-competitive", W, 330)
    c.add(c.t(40, 52, "Competitive Programming", 28, "b8") + c.t(40, 76, "problems solved on the platforms I practise on", 13, "m4", MUTED))
    c.defs.append('<linearGradient id="shq" x1="0" x2="1" y1="0" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".5"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    cw, ch, gap, y0 = 287, 214, 20, 96
    spec = [("leetcode", "LeetCode", TANG), ("codechef", "CodeChef", BLUSH), ("geeksforgeeks", "GeeksforGeeks", SAGE), ("hackerrank", "HackerRank", BUTTER)]
    for i, (key, label, col) in enumerate(spec):
        pf = CONFIG["platforms"][key]
        x = 36 + i * (cw + gap)
        cnt = pf["count"]
        prog = min(1, cnt / pf["goal"]) if cnt else 0
        c.defs.append(f'<clipPath id="cp{i}"><rect x="{x}" y="{y0}" width="{cw}" height="{ch}" rx="18"/></clipPath>')
        bw = cw - 48
        c.add(f'<g class="fl3" style="animation-delay:{n(i*.6)}s"><g clip-path="url(#cp{i})"><rect x="{x}" y="{y0}" width="{cw}" height="{ch}" fill="{col}"/>'
              + icon(key, x + cw - 62, y0 + 96, 190, DARK, 'fill-opacity=".13"')
              + f'<rect class="sn" x="{x-90}" y="{y0-10}" width="70" height="{ch+20}" fill="url(#shq)" transform="skewX(-18)" style="animation-delay:{n(i*.9)}s"/></g>'
              + c.t(x + 24, y0 + 46, label, 26, "b8", DARK)
              + c.t(x + 24, y0 + 68, "@" + pf["handle"] if pf["handle"] else "add your handle", 13, "m4", mix(DARK, col, .25))
              + c.t(x + 24, y0 + 128, fmt(cnt) if cnt is not None else "—", 58, "b8", DARK)
              + c.t(x + 24, y0 + 164, pf["unit"] if cnt is not None else "set count in render.py", 12, "m4", mix(DARK, col, .25))
              + f'<rect x="{x+24}" y="{y0+ch-36}" width="{bw}" height="9" rx="4.5" fill="{DARK}" fill-opacity=".18"/>'
              + f'<rect class="pg" x="{x+24}" y="{y0+ch-36}" width="{n(bw*prog)}" height="9" rx="4.5" fill="{DARK}"/>'
              + c.t(x + cw - 24, y0 + ch - 44, f"goal {pf['goal']}", 11, "m4", mix(DARK, col, .25), "end") + "</g>")
    c.css.append(".pg{transform-box:fill-box;transform-origin:left}.sn{transform-box:view-box}")
    c.anim(kf("fl3", [("0%,100%", "transform:translateY(0)"), ("50%", "transform:translateY(-4px)")]) + ".fl3{animation:fl3 5s ease-in-out infinite}"
           + kf("sn", [("0%", "transform:translateX(0) skewX(-18deg)"), ("34%,100%", "transform:translateX(520px) skewX(-18deg)")]) + ".sn{animation:sn 6s ease-in-out infinite}"
           + kf("pg", [("0%", "transform:scaleX(0)"), ("22%,100%", "transform:scaleX(1)")]) + ".pg{animation:pg 7s ease-out infinite}")
    return c

# ============================================================================= CARD 11: project cards
def card_projects(D):
    out = []
    for i, pr in enumerate(CONFIG["projects"][:4]):
        H = 214
        col = ACC[pr["color"]]
        c = Card(f"11-project-{i+1}", HW, H)
        c.defs.append('<linearGradient id="shp" x1="0" x2="1" y1="0" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".45"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
        c.defs.append('<radialGradient id="chipg" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".55" stop-color="#EFE8DC"/><stop offset="1" stop-color="#C4BBAB"/></radialGradient>')
        c.add(f'<rect width="{HW}" height="{H}" fill="{col}"/>')
        c.add(f'<g transform="translate(26 30)" fill="none" stroke="{DARK}" stroke-width="1.8" stroke-linejoin="round"><path d="M1 2.5A1.5 1.5 0 0 1 2.5 1H14v13H2.5A1.5 1.5 0 0 0 1 15.5z"/><path d="M1 15.5V2.5M14 11.5H3"/></g>')
        c.add(c.t(54, 46, pr["repo"], 26, "b8", DARK))
        pw = tw("Public", 12, "m4") + 22
        c.add(f'<rect x="{HW-26-pw}" y="28" width="{n(pw)}" height="24" rx="12" fill="none" stroke="{DARK}" stroke-opacity=".6"/>' + c.t(HW - 26 - pw / 2, 44, "Public", 12, "m4", DARK, "middle"))
        lines = wrap(pr["desc"], 16, "b5", HW - 52)
        if len(lines) > 2:
            lines = lines[:2]
            while tw(lines[1] + "…", 16, "b5") > HW - 52:
                lines[1] = lines[1].rsplit(" ", 1)[0]
            lines[1] += "…"
        for k, l in enumerate(lines):
            c.add(c.t(26, 94 + k * 24, l, 16, "b5", mix(DARK, col, .1)))
        lw = tw(pr["lang"], 13, "b7") + 40
        c.add(f'<rect x="26" y="{H-62}" width="{n(lw)}" height="32" rx="16" fill="{DARK}"/><circle cx="43" cy="{H-46}" r="5.5" fill="{pr["lang_color"]}"/>' + c.t(56, H - 41, pr["lang"], 13, "b7", TEXT))
        tx = HW - 26 - 17
        for s in reversed(pr["tech"]):
            c.add(f'<circle cx="{tx}" cy="{H-46}" r="17" fill="url(#chipg)" stroke="#00000030"/>' + icon(s, tx, H - 46, 19))
            tx -= 40
        c.add(f'<rect class="sp" x="-120" y="0" width="90" height="{H}" fill="url(#shp)" transform="skewX(-18)" style="animation-delay:{i*1.3}s"/>')
        c.anim(kf("sp", [("0%", "transform:translateX(0) skewX(-18deg)"), ("30%,100%", "transform:translateX(860px) skewX(-18deg)")]) + ".sp{animation:sp 7s ease-in-out infinite}")
        out.append(c)
    return out

# ============================================================================= CARD 12: links + footer
def card_links(D):
    L = CONFIG["links"]
    mail = ("mailto:" + CONFIG["email"]) if CONFIG["email"] else ""
    spec = [("gmail", "Email", TANG), ("linkedin", "LinkedIn", BUTTER), ("github", "GitHub", SAGE), ("leetcode", "LeetCode", BLUSH),
            ("codechef", "CodeChef", TANG), ("geeksforgeeks", "GeeksforGeeks", BUTTER), ("hackerrank", "HackerRank", SAGE)]
    out = []
    for i, (key, label, acc) in enumerate(spec):
        c = Card(f"12-link-{i+1}-{key}", 172, 64)
        ic = brand(key)
        if lum(ic) < 0.25:
            ic = TEXT
        c.add(icon(key, 30, 32, 22, ic))
        lw = tw(label, 14, "b7")
        c.add(c.t(52, 32, label, 14, "b7", TEXT))
        ul = lw
        c.defs.append(f'<linearGradient id="ug" gradientUnits="userSpaceOnUse" x1="52" x2="{n(52+ul)}" y1="0" y2="0"><stop offset="0" stop-color="{acc}"/><stop offset="1" stop-color="{mix(acc, "#FFFFFF", .4)}"/></linearGradient>')
        c.add(f'<line x1="52" x2="{n(52+ul)}" y1="44" y2="44" stroke="{BORDER}" stroke-width="2" stroke-linecap="round"/>'
              f'<line class="ug" pathLength="100" x1="52" x2="{n(52+ul)}" y1="44" y2="44" stroke="{acc}" stroke-opacity=".28" stroke-width="7" stroke-linecap="round"/>'
              f'<line class="ug" pathLength="100" x1="52" x2="{n(52+ul)}" y1="44" y2="44" stroke="url(#ug)" stroke-width="2.4" stroke-linecap="round"/>')
        c.css.append(".ug{stroke-dasharray:100 100;stroke-dashoffset:0}")
        c.anim(kf("ug", [("0%", "stroke-dashoffset:100"), ("45%,80%", "stroke-dashoffset:0"), ("100%", "stroke-dashoffset:-100")]) + f".ug{{animation:ug 3.6s ease-in-out infinite;animation-delay:{n(i*.25)}s}}")
        out.append(c)
    msg = "Thanks for stopping by — let's build something that scales."
    f = Card("12-footer", W, 92)
    fs = 22
    wd = tw(msg, fs, "m4")
    x0 = (W - wd) / 2
    L_ = len(msg)
    f.add(f.t(x0, 54, msg, fs, "m4", TEXT, cls="ft"))
    if ANIM:
        f.add(f'<g class="fc"><rect x="{n(x0)}" y="33" width="13" height="26" fill="{TANG}"><animate attributeName="opacity" values="1;1;0;0" keyTimes="0;.5;.5;1" dur="1s" repeatCount="indefinite"/></rect></g>')
        f.anim(kf("ft", [("0%", f"clip-path:inset(0 100% 0 0);animation-timing-function:steps({L_},end)"), ("46%,90%", "clip-path:inset(0 0 0 0)"), ("94%,100%", "clip-path:inset(0 100% 0 0)")]) + ".ft{animation:ft 9s linear infinite}"
               + kf("fc", [("0%", f"transform:translateX(0);animation-timing-function:steps({L_},end)"), ("46%,90%", f"transform:translateX({n(wd)}px)"), ("94%,100%", "transform:translateX(0)")]) + ".fc{animation:fc 9s linear infinite}")
    else:
        f.add(f'<rect x="{n(x0+wd)}" y="33" width="13" height="26" fill="{TANG}"/>')
    f.css.append(".ft{}")
    out.append(f)
    return out

# ============================================================================= main
CARDS = [card_header, card_about, card_stack, lambda D: [card_stats(D), card_langs(D)], card_streak, card_tetris, card_activity, card_trophies, card_ach, card_cp, card_projects, card_links]

def main():
    OUT.mkdir(exist_ok=True)
    D = load()
    only = set(sys.argv[1:])
    for fn in CARDS:
        for c in (lambda r: r if isinstance(r, list) else [r])(fn(D)):
            if only and not any(c.name.startswith(o) for o in only):
                continue
            svg = c.svg()
            (OUT / f"{c.name}.svg").write_text(svg, encoding="utf8")
            print(f"{c.name}.svg  {len(svg)/1024:.0f} KB")

if __name__ == "__main__":
    main()
