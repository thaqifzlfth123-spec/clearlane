"""CCTV-style synthetic snapshot frames.

Projects the simulated scene through a pinhole camera (pose from site.json), draws
lanes, crossings and vehicles as simple 3-D boxes, then adds sensor grain,
vignette and burned-in camera text, plus the evidence overlay: lane polygon,
bounding box on the vehicle and its trajectory arrow.

These are synthetic stills (the brief allows synthetic data). They are labelled
SYNTHETIC on the frame so nobody mistakes them for real footage.
"""
import base64
import io
import math
import random
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 640, 360


def _font(size, bold=False):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf" if bold else
              "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
              "C:/Windows/Fonts/consola.ttf", "/System/Library/Fonts/Menlo.ttc", "/Library/Fonts/Menlo.ttc"):
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


class Camera:
    def __init__(self, cfg):
        p = cfg["pose"]
        self.C = np.array([p["x"], p["y"], p["h"]], float)
        look = np.array([p["look_at"][0], p["look_at"][1], 0.0])
        f = look - self.C
        self.f = f / np.linalg.norm(f)
        up = np.array([0, 0, 1.0])
        r = np.cross(self.f, up)          # world is x-east, y-south, z-up (left-handed on the ground)
        r = -r / np.linalg.norm(r)
        self.r = r
        self.u = np.cross(self.r, self.f) * -1
        if self.u[2] < 0:
            self.u = -self.u
        self.fpx = (W / 2) / math.tan(math.radians(cfg.get("fov_deg", 60)) / 2)

    def to_cam(self, P):
        d = np.asarray(P, float) - self.C
        return np.array([d @ self.r, d @ self.u, d @ self.f])

    def proj_cam(self, c):
        return (W / 2 + self.fpx * c[0] / c[2], H / 2 - self.fpx * c[1] / c[2])

    def project(self, P):
        c = self.to_cam(P)
        if c[2] < 0.3:
            return None
        return self.proj_cam(c)

    def poly(self, pts3):
        """Project a 3-D polygon, clipped against the near plane."""
        cs = [self.to_cam(p) for p in pts3]
        near = 0.5
        out = []
        n = len(cs)
        for i in range(n):
            a, b = cs[i], cs[(i + 1) % n]
            ain, bin_ = a[2] >= near, b[2] >= near
            if ain:
                out.append(a)
            if ain != bin_:
                t = (near - a[2]) / (b[2] - a[2])
                out.append(a + t * (b - a))
        return [self.proj_cam(c) for c in out]


def _ground(pts, z=0.0):
    return [(p[0], p[1], z) for p in pts]


def _dense(poly, step=4.0):
    out = []
    n = len(poly)
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        k = max(1, int(math.hypot(x1 - x0, y1 - y0) / step))
        for j in range(k):
            out.append((x0 + (x1 - x0) * j / k, y0 + (y1 - y0) * j / k))
    return out


CAR_COLOURS = [(170, 172, 176), (210, 210, 212), (40, 44, 52), (120, 24, 28), (36, 60, 110), (90, 94, 98), (230, 230, 226)]


def _box(v):
    L, Wd = v["L"], v["W"]
    hgt = 2.6 if v["kind"] == "ambulance" else (2.1 if v["kind"] == "van" else 1.5)
    c, s = math.cos(v["h"]), math.sin(v["h"])
    pts = []
    for dx, dy in ((L / 2, Wd / 2), (L / 2, -Wd / 2), (-L / 2, -Wd / 2), (-L / 2, Wd / 2)):
        pts.append((v["x"] + dx * c - dy * s, v["y"] + dx * s + dy * c))
    return pts, hgt


def render(site, cam_id, frame, when=None, overlay=None, network_label="5G", seed=0):
    """Render one frame. overlay: {"vehicle": id, "label": str, "trail": [[x,y],...], "lane": True, "colour": (r,g,b)}"""
    cfg = site["cameras"][cam_id]
    cam = Camera(cfg)
    rnd = random.Random(seed)
    img = Image.new("RGB", (W, H), (34, 38, 36))
    d = ImageDraw.Draw(img)
    # sky / far background gradient above the horizon
    hz = cam.project((cam.C[0] + cam.f[0] * 400, cam.C[1] + cam.f[1] * 400, 0))
    hy = int(hz[1]) if hz else 40
    for yy in range(0, max(0, min(H, hy + 2))):
        k = yy / max(1, hy)
        d.line([(0, yy), (W, yy)], fill=(int(58 + 20 * k), int(62 + 20 * k), int(66 + 18 * k)))
    # verge
    d.polygon(cam.poly(_ground([(-200, -200), (400, -200), (400, 300), (-200, 300)])), fill=(44, 50, 44))

    def gpoly(poly, fill=None, outline=None, width=1, z=0.0):
        pp = cam.poly(_ground(_dense(poly), z))
        if len(pp) >= 3:
            d.polygon(pp, fill=fill, outline=outline, width=width) if outline else d.polygon(pp, fill=fill)

    for k in ("main_road", "access_road", "forecourt", "service_road", "service_lane"):
        gpoly(site["areas"][k]["poly"], fill=(58, 60, 62))
    gpoly(site["areas"]["building"]["poly"], fill=(80, 84, 88))
    gpoly(site["areas"]["ed_bay"]["poly"], fill=(64, 58, 58))
    el = site["lanes"]["emergency_lane"]["poly"]
    gpoly(el, fill=(78, 52, 52))
    # emergency lane chevrons
    xs = [p[0] for p in el]
    for yy in range(16, 54, 6):
        a = cam.project((min(xs) + 0.6, yy + 2, 0)); b = cam.project(((min(xs) + max(xs)) / 2, yy, 0)); c = cam.project((max(xs) - 0.6, yy + 2, 0))
        if a and b and c:
            d.line([a, b, c], fill=(196, 170, 70), width=2)
    gpoly(site["dropoff_bay"]["poly"], fill=(62, 62, 58))
    gpoly(site["dropoff_bay"]["poly"], outline=(190, 170, 60), width=2)

    def gline(a, b, fill=(205, 205, 200), width=2, dash=None):
        n = max(2, int(math.hypot(b[0] - a[0], b[1] - a[1]) / (dash or 2)))
        pts = [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]
        for i in range(n):
            if dash and i % 2:
                continue
            p, q = cam.project((*pts[i], 0)), cam.project((*pts[i + 1], 0))
            if p and q:
                d.line([p, q], fill=fill, width=width)

    # lane lines
    gline((-6, 63), (56, 63), dash=3); gline((88, 63), (150, 63), dash=3)
    gline((67.5, 12), (67.5, 56), fill=(220, 220, 215), width=3)
    gline((76, 12), (76, 56), fill=(200, 170, 60), width=2)
    for sl in site["signal"]["stop_lines"]:
        gline(sl["a"], sl["b"], fill=(230, 230, 230), width=3)
    # zebra crossings
    for cid, c in site["crossings"].items():
        xs = [p[0] for p in c["poly"]]; ys = [p[1] for p in c["poly"]]
        if c["axis"] == "x":
            for x in np.arange(min(xs), max(xs), 1.2):
                gpoly([(x, min(ys)), (x + 0.6, min(ys)), (x + 0.6, max(ys)), (x, max(ys))], fill=(200, 200, 196))
        else:
            for y in np.arange(min(ys), max(ys), 1.2):
                gpoly([(min(xs), y), (max(xs), y), (max(xs), y + 0.6), (min(xs), y + 0.6)], fill=(200, 200, 196))

    # objects, far to near
    objs = []
    for v in frame["vehicles"]:
        c = cam.to_cam((v["x"], v["y"], 0))
        if c[2] > 1.0:
            objs.append((c[2], "v", v))
    for p in frame["peds"]:
        c = cam.to_cam((p[0], p[1], 0))
        if c[2] > 1.0:
            objs.append((c[2], "p", p))
    objs.sort(key=lambda o: -o[0])
    bbox_of = {}
    for _, typ, o in objs:
        if typ == "p":
            a = cam.project((o[0], o[1], 0)); b = cam.project((o[0], o[1], 1.7))
            if a and b:
                wpx = max(2, (a[1] - b[1]) * 0.28)
                d.rectangle([a[0] - wpx / 2, b[1], a[0] + wpx / 2, a[1]], fill=(28, 30, 34))
                d.ellipse([a[0] - wpx / 2, b[1] - wpx * 0.8, a[0] + wpx / 2, b[1] + wpx * 0.2], fill=(160, 130, 110))
            continue
        foot, hgt = _box(o)
        base = [(x, y, 0) for x, y in foot]
        top = [(x, y, hgt) for x, y in foot]
        if o["kind"] == "ambulance":
            col = (236, 236, 230)
        else:
            col = CAR_COLOURS[int(o["id"][1:]) % len(CAR_COLOURS)]
        faces = []
        for i in range(4):
            j = (i + 1) % 4
            q = [base[i], base[j], top[j], top[i]]
            cen = np.mean([cam.to_cam(p) for p in q], axis=0)
            faces.append((cen[2], q, 0.62 + 0.18 * (i % 2)))
        faces.sort(key=lambda f: -f[0])
        for _, q, shade in faces[1:]:
            pp = cam.poly(q)
            if len(pp) >= 3:
                d.polygon(pp, fill=tuple(int(ch * shade) for ch in col))
        pt = cam.poly(top)
        if len(pt) >= 3:
            d.polygon(pt, fill=col)
            # windscreen hint
            cx, cy = o["x"] + math.cos(o["h"]) * o["L"] * 0.18, o["y"] + math.sin(o["h"]) * o["L"] * 0.18
            ws = cam.poly([(cx + math.cos(o["h"] + a) * 0.9, cy + math.sin(o["h"] + a) * 0.9, hgt + 0.01) for a in (1.2, -1.2, -2.4, 2.4)])
            if len(ws) >= 3:
                d.polygon(ws, fill=(30, 36, 44))
            if o["kind"] == "ambulance":
                stripe = cam.poly([(x, y, hgt * 0.5) for x, y in foot])
                if len(stripe) >= 3:
                    d.line(stripe + [stripe[0]], fill=(200, 40, 40), width=3)
        pts = [cam.project(p) for p in base + top]
        pts = [p for p in pts if p]
        if pts:
            bbox_of[o["id"]] = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))

    # --- sensor look: desaturate, grain, soften, vignette
    arr = np.asarray(img).astype(np.float32)
    grey = arr.mean(axis=2, keepdims=True)
    arr = arr * 0.55 + grey * 0.45
    arr *= np.array([0.96, 1.02, 0.98])
    rng = np.random.default_rng(seed)
    arr += rng.normal(0, 7.5, arr.shape[:2])[..., None]
    yy, xx = np.mgrid[0:H, 0:W]
    vig = 1 - 0.38 * (((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
    arr *= vig[..., None]
    arr[::3] *= 0.93
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6))
    d = ImageDraw.Draw(img, "RGBA")

    # --- evidence overlay
    if overlay:
        colour = overlay.get("colour", (255, 64, 64))
        if overlay.get("lane"):
            pp = cam.poly(_ground(_dense(el, 2.0), 0.05))
            if len(pp) >= 3:
                d.polygon(pp, fill=colour + (46,), outline=colour + (220,), width=2)
        trail = overlay.get("trail")
        if trail and len(trail) >= 2:
            tp = [cam.project((x, y, 0.1)) for x, y in trail]
            tp = [p for p in tp if p]
            if len(tp) >= 2:
                d.line(tp, fill=(255, 210, 60, 255), width=3)
                (x0, y0), (x1, y1) = tp[-2], tp[-1]
                ang = math.atan2(y1 - y0, x1 - x0)
                for s in (2.5, -2.5):
                    d.line([(x1, y1), (x1 - 12 * math.cos(ang + s / 4), y1 - 12 * math.sin(ang + s / 4))],
                           fill=(255, 210, 60, 255), width=3)
        vid = overlay.get("vehicle")
        if vid and vid in bbox_of:
            x0, y0, x1, y1 = bbox_of[vid]
            pad = 4
            d.rectangle([x0 - pad, y0 - pad, x1 + pad, y1 + pad], outline=colour + (255,), width=2)
            lab = overlay.get("label", vid)
            f = _font(12, True)
            tw = d.textlength(lab, font=f)
            lx = min(max(2, x0 - pad), W - tw - 10)
            ly = y0 - pad - 17 if y0 - pad - 17 > 24 else y1 + pad
            d.rectangle([lx, ly, lx + tw + 8, ly + 17], fill=colour + (230,))
            d.text((lx + 4, ly + 1), lab, font=f, fill=(255, 255, 255, 255))

    # --- burned-in text
    when = when or time.time()
    ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(when)) + f".{int((when % 1) * 10)}"
    f, fb = _font(13), _font(13, True)
    d.rectangle([0, 0, W, 22], fill=(0, 0, 0, 120))
    d.text((8, 4), f"{cam_id}  {site['cameras'][cam_id]['name'].upper()}", font=fb, fill=(235, 235, 235, 255))
    d.text((W - 8 - d.textlength(ts, font=f), 4), ts, font=f, fill=(235, 235, 235, 255))
    d.ellipse([8, H - 20, 18, H - 10], fill=(230, 40, 40, 255))
    d.text((24, H - 22), f"EDGE SNAPSHOT  via {network_label}", font=f, fill=(235, 235, 235, 230))
    lab = "SYNTHETIC"
    d.text((W - 8 - d.textlength(lab, font=f), H - 22), lab, font=f, fill=(255, 200, 80, 230))
    return img


def to_data_url(img, quality=72):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=True)
    b = buf.getvalue()
    return "data:image/jpeg;base64," + base64.b64encode(b).decode(), len(b)
