#!/usr/bin/env python3
"""
PROFILE ANIMATION STUDIO (DRONE SHOW + TRENDING ASCII ENGINE)
Turn any photo or logo into a cinematic 3D night-sky drone light show
and/or trending ASCII / Braille / Matrix / CRT Glitch animation.

Timeline:
    launch -> vortex -> sphere -> 3D heart -> 3D star -> DNA helix
    -> 3D shaded torus -> [3D wordmark text] -> YOUR PORTRAIT (or multi-photo morph)

Visual Styles (--style / key V):
    drones   : glowing 3D night-sky drones, aurora, shooting stars, moon, water reflection, bloom
    ascii    : Truecolor density-glyph shader ( .:-=+*#%@) with phosphor bloom
    braille  : High-res 2x4 Unicode Braille dot matrix (8x sub-pixel detail)
    matrix   : Falling Matrix code rain that locks onto your portrait silhouette
    crt      : Cyberpunk CRT ASCII with scanlines, RGB chromatic aberration & glitch slices

Usage:
    python ANI.PY                                      # live window (auto-detects newest photo)
    python ANI.PY --photo samples/cyber_portrait.png   # pick a specific photo
    python ANI.PY --slideshow                          # morph smoothly across multiple photos
    python ANI.PY --style matrix --color cyber         # start in Matrix Rain / Cyber style
    python ANI.PY --terminal                           # live 24-bit Truecolor terminal mode!
    python ANI.PY --text "HELLO" --handle "@dev" --card
    python ANI.PY --export show.mp4 --size 1080p       # MP4 video export with progress + ETA
    python ANI.PY --export banner.gif --size github    # animated GIF export (shared palette)
    python ANI.PY --write-config                       # save current flags to drone_show.ini

Live Controls:
    1-9 jump phase | V visual style | TAB color palette | [ ] or Up/Down speed | 0 reset 1x
    + / - drones   | M music beat   | W water reflect   | P profile card       | E equalizer
    I mouse wave   | C reset camera | H toggle HUD      | Left-drag 3D orbit   | Wheel zoom
    SPACE pause    | R restart      | F fullscreen      | S screenshot         | ESC quit

Note on determinism:
    --seed makes the entire show reproducible across runs (all formations, fireworks, meteors,
    aurora, moon, and ASCII/Matrix effects). In live mode with beat-reactive audio enabled,
    variable frame dt can shift beat timing slightly; export mode is fully deterministic.
"""
import argparse
import collections
import configparser
import glob
import math
import os
import shutil
import subprocess
import sys
import time
import wave

# --- Friendly dependency guards (no ugly tracebacks) --------------------------
try:
    import numpy as np
except ImportError:
    sys.exit("numpy is missing.  Run:  pip install numpy")

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
except ImportError:
    sys.exit("Pillow is missing.  Run:  pip install Pillow")

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "drone_show.ini")
IMG_EXT = (".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif")
AUDIO_EXT = (".mp3", ".wav", ".ogg", ".m4a", ".flac")

# ----------------------------------------------------------------------------
# Constants, Phases, Presets & Palettes
# ----------------------------------------------------------------------------
PHASES = [
    "launch",
    "vortex",
    "sphere",
    "heart",
    "star",
    "helix",
    "torus",
    "text",
    "portrait",
]

PHASE_LABELS = {
    "launch": "Launch",
    "vortex": "Vortex Swarm",
    "sphere": "Glowing Sphere",
    "heart": "3D Heart",
    "star": "3D Star",
    "helix": "DNA Double Helix",
    "torus": "3D Shaded Torus",
    "text": "3D Wordmark",
    "portrait": "Profile Portrait",
}

DEFAULT_PHASE_DUR = {
    "launch": 3.0,
    "vortex": 2.8,
    "sphere": 4.0,
    "heart": 4.2,
    "star": 3.8,
    "helix": 4.2,
    "torus": 4.0,
    "text": 3.8,
    "portrait": 9999.0,
}

QUICK_PHASE_DUR = {
    "launch": 1.6,
    "vortex": 1.4,
    "sphere": 2.0,
    "heart": 2.0,
    "star": 1.8,
    "helix": 2.0,
    "torus": 2.0,
    "text": 2.0,
    "portrait": 9999.0,
}

COLOR_MODES = ["warm", "photo", "white", "neon", "ice", "gold", "cyber", "matrix"]
VISUAL_STYLES = ["drones", "ascii", "braille", "matrix", "crt"]

SIZE_PRESETS = {
    "720p": (1280, 720),
    "1080p": (1920, 1080),
    "square": (1080, 1080),
    "vertical": (1080, 1920),
    "reel": (1080, 1920),
    "github": (800, 450),
}

WINDOW_ASPECT = 16 / 9
CAM_D = 2.35
FIREWORK_START = 5.5
WARM = np.array([1.0, 0.80, 0.70], np.float32)

BAYER = np.array(
    [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]],
    dtype=np.float32,
) / 16.0

PALETTE = (
    np.array(
        [
            [255, 90, 160],
            [255, 210, 80],
            [90, 255, 160],
            [80, 200, 255],
            [190, 110, 255],
            [255, 140, 60],
            [255, 255, 255],
        ],
        dtype=np.float32,
    )
    / 255.0
)

CONFIG_DEFAULTS = {
    "color": "warm",
    "style": "drones",
    "drones": 7000,
    "window_aspect": 16.0 / 9.0,
    "beat_sensitivity": 1.0,
    "music_on": True,
    "dark_cut": "auto",
    "reflection": True,
    "equalizer": False,
    "card": False,
}


# ----------------------------------------------------------------------------
# Small Helpers & Config
# ----------------------------------------------------------------------------
def sstep(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


def fmt_time(sec):
    sec = max(0, int(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def parse_size(val):
    if val is None:
        return None
    low = val.strip().lower()
    if low in SIZE_PRESETS:
        return SIZE_PRESETS[low]
    try:
        parts = low.split("x")
        if len(parts) != 2:
            raise ValueError
        w, h = int(parts[0]), int(parts[1])
        if w < 64 or h < 64:
            raise ValueError
        return (w // 2 * 2, h // 2 * 2)
    except Exception:
        names = ", ".join(SIZE_PRESETS.keys())
        raise argparse.ArgumentTypeError(
            f"--size must be WxH (e.g. 1280x720) or a preset: {names}"
        )


def load_config(path=CONFIG_PATH):
    cfg = dict(CONFIG_DEFAULTS)
    if not os.path.isfile(path):
        try:
            save_config(cfg, path)
        except Exception:
            pass
        return cfg
    cp = configparser.ConfigParser()
    try:
        cp.read(path, encoding="utf-8")
    except Exception as e:
        print(f"[!] ignoring bad {os.path.basename(path)}: {e}")
        return cfg
    if "show" not in cp:
        return cfg
    sec = cp["show"]
    try:
        if "color" in sec and sec["color"].strip().lower() in COLOR_MODES:
            cfg["color"] = sec["color"].strip().lower()
        if "style" in sec and sec["style"].strip().lower() in VISUAL_STYLES:
            cfg["style"] = sec["style"].strip().lower()
        if "drones" in sec:
            cfg["drones"] = int(np.clip(int(sec["drones"]), 2000, 25000))
        if "window_aspect" in sec:
            raw_a = sec["window_aspect"].strip()
            if "/" in raw_a:
                a, b = raw_a.split("/", 1)
                cfg["window_aspect"] = float(a) / float(b)
            else:
                cfg["window_aspect"] = float(raw_a)
            cfg["window_aspect"] = float(np.clip(cfg["window_aspect"], 0.4, 3.0))
        if "beat_sensitivity" in sec:
            cfg["beat_sensitivity"] = float(np.clip(float(sec["beat_sensitivity"]), 0.1, 3.0))
        if "music_on" in sec:
            cfg["music_on"] = sec.getboolean("music_on")
        if "dark_cut" in sec:
            raw_dc = sec["dark_cut"].strip().lower()
            cfg["dark_cut"] = "auto" if raw_dc in ("auto", "none", "") else float(np.clip(float(raw_dc), 0, 60))
        if "reflection" in sec:
            cfg["reflection"] = sec.getboolean("reflection")
        if "equalizer" in sec:
            cfg["equalizer"] = sec.getboolean("equalizer")
        if "card" in sec:
            cfg["card"] = sec.getboolean("card")
    except Exception as e:
        print(f"[!] ignoring bad value in {os.path.basename(path)}: {e}")
    return cfg


def save_config(cfg, path=CONFIG_PATH):
    lines = [
        "# Profile Animation Studio (ANI.PY) default configuration",
        "# CLI flags always override values set here. Use --write-config to update.",
        "[show]",
        f"color = {cfg['color']}",
        f"style = {cfg['style']}",
        f"drones = {int(cfg['drones'])}",
        f"window_aspect = {cfg['window_aspect']:.4f}",
        f"beat_sensitivity = {cfg['beat_sensitivity']:.2f}",
        f"music_on = {'true' if cfg['music_on'] else 'false'}",
        f"dark_cut = {cfg['dark_cut']}",
        f"reflection = {'true' if cfg['reflection'] else 'false'}",
        f"equalizer = {'true' if cfg['equalizer'] else 'false'}",
        f"card = {'true' if cfg['card'] else 'false'}",
        "",
    ]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def find_font_path(mono=False):
    if mono:
        candidates = [
            r"C:\Windows\Fonts\consolab.ttf",
            r"C:\Windows\Fonts\consola.ttf",
            r"C:\Windows\Fonts\lucon.ttf",
            r"C:\Windows\Fonts\courbd.ttf",
            "/System/Library/Fonts/Menlo.ttc",
            "/System/Library/Fonts/Courier.dfont",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
            "DejaVuSansMono-Bold.ttf",
            "consolab.ttf",
        ]
    else:
        candidates = [
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\calibrib.ttf",
            "DejaVuSans-Bold.ttf",
            "arialbd.ttf",
            "Arial Bold.ttf",
            "Helvetica.ttc",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
    for f in candidates:
        if os.path.isfile(f):
            return f
        try:
            ImageFont.truetype(f, 24)
            return f
        except Exception:
            pass
    return None


def load_pil_font(size, mono=False):
    fp = find_font_path(mono=mono)
    if fp:
        try:
            return ImageFont.truetype(fp, size)
        except Exception:
            pass
    return ImageFont.load_default()


def make_demo_image():
    """Generate a high-contrast procedural portrait silhouette if no photo exists."""
    samples_dir = os.path.join(HERE, "samples")
    os.makedirs(samples_dir, exist_ok=True)
    out_path = os.path.join(samples_dir, "demo.png")
    W, H = 900, 1200
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx - W * 0.5) / (W * 0.5)
    ny = (yy - H * 0.45) / (H * 0.5)

    # Dark night backdrop
    bg = np.zeros((H, W, 3), np.float32)
    bg[:, :, 2] = 0.04 * (1.0 - np.clip(yy / H, 0, 1))

    # Stylized head + shoulders + glowing visor silhouette
    head = ((nx / 0.44) ** 2 + ((ny + 0.14) / 0.44) ** 2) <= 1.0
    shoulders = ((nx / 0.86) ** 2 + ((ny - 0.68) / 0.48) ** 2) <= 1.0
    neck = (np.abs(nx) < 0.16) & (ny > 0.18) & (ny < 0.45)
    sil = head | shoulders | neck

    # Soft studio lighting gradient across silhouette
    shade = np.clip(0.35 + 0.65 * np.exp(-((nx + 0.12) ** 2 + (ny + 0.18) ** 2) * 2.2), 0, 1)
    visor = head & (ny > -0.26) & (ny < -0.04) & (np.abs(nx) < 0.34)
    halo = np.exp(-np.abs(np.hypot(nx / 0.46, (ny + 0.14) / 0.46) - 1.0) * 18.0)

    img = bg.copy()
    img[sil, 0] = 0.72 * shade[sil] + 0.25 * halo[sil]
    img[sil, 1] = 0.84 * shade[sil] + 0.30 * halo[sil]
    img[sil, 2] = 0.98 * shade[sil] + 0.35 * halo[sil]
    img[visor] = np.array([1.0, 0.86, 0.55], np.float32)

    rng = np.random.default_rng(42)
    img = np.clip(img + rng.normal(0, 0.015, img.shape), 0, 1)
    pil_im = Image.fromarray((img * 255).astype(np.uint8))
    pil_im = pil_im.filter(ImageFilter.GaussianBlur(1.5))
    pil_im.save(out_path)
    print(f"[!] No readable photo found — generated procedural demo portrait: {out_path}")
    return out_path


def find_photo_candidates(explicit=None, extras=None, slideshow=False):
    """Return an ordered list of candidate image paths (mtime descending in folder)."""
    cands = []
    seen = set()

    def add(p):
        ap = os.path.abspath(p)
        if ap not in seen and os.path.isfile(ap):
            seen.add(ap)
            cands.append(ap)

    if explicit:
        if os.path.isfile(explicit):
            add(explicit)
        else:
            print(f"[!] Explicit photo not found: {explicit} (searching folder for fallback...)")

    if extras:
        for p in extras:
            if os.path.isfile(p):
                add(p)
            else:
                print(f"[!] Extra photo not found: {p}")

    # Local folder images (excluding our own screenshot_NN.png exports, keeping 'Screenshot ...')
    local_imgs = []
    for f in os.listdir(HERE):
        p = os.path.join(HERE, f)
        low = f.lower()
        if (
            os.path.isfile(p)
            and low.endswith(IMG_EXT)
            and not low.startswith(("drone_show", "screenshot_"))
        ):
            local_imgs.append(p)
    local_imgs.sort(key=os.path.getmtime, reverse=True)
    for p in local_imgs:
        add(p)

    # samples/ directory
    sample_imgs = sorted(glob.glob(os.path.join(HERE, "samples", "*")))
    for p in sample_imgs:
        if os.path.isfile(p) and p.lower().endswith(IMG_EXT):
            add(p)

    return cands


def load_valid_photos(candidates, multi=False):
    """Try decoding candidates via full PIL load(); return list of (path, RGB Image)."""
    loaded = []
    for idx, p in enumerate(candidates):
        try:
            im = Image.open(p)
            im.load()  # full decode catches truncated/corrupt files
            rgb = ImageOps.exif_transpose(im).convert("RGB")
            if idx > 0 and not loaded:
                print(f"[!] using '{os.path.basename(p)}' (earlier candidate unreadable)")
            loaded.append((p, rgb))
            if not multi:
                break
        except Exception as e:
            print(f"[!] could not read photo '{os.path.basename(p)}' ({e})")

    if not loaded:
        demo_p = make_demo_image()
        im = Image.open(demo_p)
        im.load()
        loaded.append((demo_p, ImageOps.exif_transpose(im).convert("RGB")))
    return loaded


def find_audio(explicit=None):
    if explicit:
        return explicit if os.path.isfile(explicit) else None
    for f in sorted(os.listdir(HERE)):
        if f.lower().endswith(AUDIO_EXT):
            return os.path.join(HERE, f)
    return None


def find_ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


# ----------------------------------------------------------------------------
# Index Alignment, Palettes & Portrait Pipeline
# ----------------------------------------------------------------------------
def assign_indices(pts, nb=None):
    """Coherent Y-banded + X-lexsort drone index order so morphs don't tangle."""
    N = len(pts)
    if nb is None:
        nb = max(20, int(math.sqrt(max(N, 1)) * 0.8))
    span_y = float(np.ptp(pts[:, 1])) + 1e-6
    band = np.floor((pts[:, 1].max() - pts[:, 1]) / span_y * (nb - 1e-3)).astype(np.int32)
    return np.lexsort((pts[:, 0], band))


def assign_sphere_indices(sph, nb=None):
    N = len(sph)
    if nb is None:
        nb = max(20, int(math.sqrt(max(N, 1)) * 0.8))
    sband = np.floor((1.0 - sph[:, 1]) * 0.5 * (nb - 1e-3)).astype(np.int32)
    az = np.arctan2(sph[:, 0], sph[:, 2])
    return np.lexsort((az, sband))


def hsv_to_rgb(h, s, v):
    h = np.asarray(h, dtype=np.float32)
    h6 = (h % 1.0) * 6.0
    i = h6.astype(np.int32) % 6
    f = h6 - np.floor(h6)
    p = v * (1.0 - s)
    q = v * (1.0 - s * f)
    t_ = v * (1.0 - s * (1.0 - f))
    out = np.zeros((len(h), 3), dtype=np.float32)
    for k, (r, g, b) in enumerate(
        [(v, t_, p), (q, v, p), (p, v, t_), (p, q, v), (t_, p, v), (v, p, q)]
    ):
        sel = i == k
        if np.any(sel):
            out[sel, 0] = np.broadcast_to(r, h.shape)[sel]
            out[sel, 1] = np.broadcast_to(g, h.shape)[sel]
            out[sel, 2] = np.broadcast_to(b, h.shape)[sel]
    return out


def palette_points(rgb_photo, tv, ynorm, mode):
    """Pure vectorized color palette mapper -> (N, 3) float32 in [0, 1]."""
    N = len(tv)
    tv = np.clip(tv, 0.0, 1.0).astype(np.float32)
    yn = np.clip(ynorm, 0.0, 1.0).astype(np.float32)
    if mode == "photo":
        c = rgb_photo / np.maximum(rgb_photo.max(axis=1, keepdims=True), 0.35)
        c = 0.72 * c + 0.28 * WARM
    elif mode == "white":
        c = np.ones((N, 3), np.float32) * np.array([1.0, 0.97, 0.92], np.float32)
    elif mode == "neon":
        c = hsv_to_rgb(yn * 0.78 + 0.52, 0.78, 1.0)
    elif mode == "ice":
        base = np.array([0.55, 0.84, 1.0], np.float32)
        hi = np.array([0.96, 0.99, 1.0], np.float32)
        c = base[None, :] * (1.0 - 0.55 * tv[:, None]) + hi[None, :] * (0.55 * tv[:, None])
    elif mode == "gold":
        lo = np.array([0.95, 0.62, 0.16], np.float32)
        hi = np.array([1.0, 0.93, 0.58], np.float32)
        c = lo[None, :] * (1.0 - tv[:, None]) + hi[None, :] * tv[:, None]
    elif mode == "cyber":
        cyan = np.array([0.12, 0.95, 1.0], np.float32)
        mag = np.array([1.0, 0.20, 0.78], np.float32)
        mix = np.clip(yn * 1.15 - 0.08 + 0.15 * (1.0 - tv), 0.0, 1.0)[:, None]
        c = cyan[None, :] * (1.0 - mix) + mag[None, :] * mix
    elif mode == "matrix":
        lo = np.array([0.08, 0.72, 0.24], np.float32)
        hi = np.array([0.75, 1.0, 0.80], np.float32)
        c = lo[None, :] * (1.0 - tv[:, None] ** 1.4) + hi[None, :] * (tv[:, None] ** 1.4)
    else:  # warm
        c = np.ones((N, 3), np.float32) * WARM
    return np.clip(c, 0.0, 1.0).astype(np.float32)


def background_mask(im):
    """Return 'L' foreground mask (255=subject) by flood-filling from borders."""
    small = im.copy()
    small.thumbnail((320, 320))
    small = small.filter(ImageFilter.GaussianBlur(1.5))
    w, h = small.size
    marker = (1, 254, 3)
    seeds = []
    for k in range(0, 9):
        f = k / 8.0
        seeds += [
            (int(f * (w - 1)), 0),
            (int(f * (w - 1)), h - 1),
            (0, int(f * (h - 1))),
            (w - 1, int(f * (h - 1))),
        ]
    for sd in seeds:
        if small.getpixel(sd) != marker:
            ImageDraw.floodfill(small, sd, marker, thresh=48)
    arr = np.asarray(small)
    bg = np.all(arr == np.array(marker), axis=-1)
    m = Image.fromarray((~bg * 255).astype(np.uint8))
    m = m.filter(ImageFilter.MedianFilter(5))
    m = m.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.MinFilter(7))
    m = m.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    return m


def hex_lattice(w, h, s):
    s = max(float(s), 0.5)
    dy = s * 0.8660254
    nj, ni = int(h / dy) + 1, int(w / s) + 2
    jj, ii = np.meshgrid(np.arange(nj), np.arange(ni), indexing="ij")
    X = ii * s + (jj % 2) * s * 0.5
    Y = jj * dy
    ok = (X < w - 1) & (Y < h - 1)
    return X[ok], Y[ok], ii[ok], jj[ok]


def resample_exact(target_n, rng, *arrays):
    """Resample aligned arrays (first is pts (M,3)) to exact target_n."""
    M = len(arrays[0])
    if M == target_n:
        return arrays
    if M == 0:
        raise ValueError("Empty point cloud cannot be resampled")
    if M > target_n:
        idx = rng.choice(M, size=target_n, replace=False)
        idx.sort()
        return tuple(a[idx] for a in arrays)
    # M < target_n: duplicate randomly with subtle 0.3% jitter on pts
    extra = target_n - M
    dup = rng.integers(0, M, size=extra)
    out = []
    for k, a in enumerate(arrays):
        add = a[dup].copy()
        if k == 0 and add.ndim == 2 and add.shape[1] == 3:
            span = max(float(np.ptp(a[:, 0])), float(np.ptp(a[:, 1])), 0.1)
            add += rng.normal(0.0, span * 0.0025, size=add.shape).astype(np.float32)
        out.append(np.concatenate([a, add], axis=0))
    return tuple(out)


def build_portrait(im_in, target_n, args, rng):
    """Convert PIL RGB image -> (pts, rgb_photo, tv, edge_flag, spacing, dark_cut_used)."""
    im = im_in.copy()
    im.thumbnail((900, 900), Image.LANCZOS)

    # --- Subject isolation ---------------------------------------------------
    mask_img = None
    if args.bg != "keep":
        try:
            if args.bg == "ai":
                from rembg import remove

                cut = remove(im)
                mask_img = cut.split()[-1]
            else:
                mask_img = background_mask(im).resize(im.size, Image.BILINEAR)
        except Exception as e:
            print(f"[!] background removal skipped ({e})")
        if mask_img is not None:
            frac = (np.asarray(mask_img) > 127).mean()
            if frac < 0.05 or frac > 0.97:
                mask_img = None

    if mask_img is not None:
        bbox = mask_img.point(lambda v: 255 if v > 127 else 0).getbbox()
        if bbox:
            pad = int(0.04 * max(im.size))
            bbox = (
                max(0, bbox[0] - pad),
                max(0, bbox[1] - pad),
                min(im.size[0], bbox[2] + pad),
                min(im.size[1], bbox[3] + pad),
            )
            im, mask_img = im.crop(bbox), mask_img.crop(bbox)

    w, h = im.size
    rgb = np.asarray(im, dtype=np.float32) / 255.0
    lum = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)

    if mask_img is not None:
        mask_bin_im = mask_img.point(lambda v: 255 if v > 127 else 0)
        mask = np.asarray(mask_bin_im) > 127
        # Rim/edge glow band (C2): dilated 9px minus dilated 3px (approx silhouette ring)
        d9 = np.asarray(mask_bin_im.filter(ImageFilter.MaxFilter(9))) > 127
        e5 = np.asarray(mask_bin_im.filter(ImageFilter.MinFilter(5))) > 127
        edge_band = mask & (~e5 | (d9 & ~mask))
    else:
        yy, xx = np.mgrid[0:h, 0:w]
        r2 = ((xx - w * 0.5) / (w * 0.5)) ** 2 + ((yy - h * 0.5) / (h * 0.5)) ** 2
        mask = r2 <= 1.0
        edge_band = (r2 >= 0.84) & (r2 <= 1.0)

    # --- Adaptive Tone Mapping (C1 + crisp logo awareness) -------------------
    lum_m = lum[mask]
    lo, hi = np.percentile(lum_m, (2, 98))
    dyn = float(hi - lo)
    is_flat_logo = (mask_img is not None) and (dyn < 0.22) and (float(np.median(lum_m)) > 0.50)

    if is_flat_logo:
        lo_eff = min(lo, float(np.percentile(lum, 10)))
        tone = np.clip((lum - lo_eff) / max(hi - lo_eff, 1e-3), 0.0, 1.0)
        if args.invert:
            tone = 1.0 - tone
        dark_cut_auto = 3
    else:
        tone = np.clip((lum - lo) / max(hi - lo, 1e-3), 0.0, 1.0)
        if args.invert:
            tone = 1.0 - tone
        t8 = Image.fromarray((tone * 255).astype(np.uint8))
        blur = np.asarray(
            t8.filter(ImageFilter.GaussianBlur(max(w, h) / 45.0)), dtype=np.float32
        ) / 255.0
        tone = np.clip(tone + 1.1 * (tone - blur), 0.0, 1.0)
        std_lum = float(np.std(lum_m))
        dark_cut_auto = int(np.clip(18.0 + 22.0 * (1.0 - std_lum / 0.22), 5.0, 55.0))

    dark_cut_used = float(dark_cut_auto) if args.dark_cut is None else float(args.dark_cut)
    thr = float(np.percentile(tone[mask], np.clip(dark_cut_used, 0.0, 65.0)))

    # Edge-aware 3D feature relief (gradients of smoothed luminance)
    smooth_im = Image.fromarray((np.clip(lum, 0, 1) * 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(max(w, h) / 65.0)
    )
    sm_lum = np.asarray(smooth_im, dtype=np.float32) / 255.0
    gx = np.zeros_like(sm_lum)
    gy = np.zeros_like(sm_lum)
    gx[:, 1:-1] = sm_lum[:, 2:] - sm_lum[:, :-2]
    gy[1:-1, :] = sm_lum[2:, :] - sm_lum[:-2, :]
    grad_mag = np.clip(np.hypot(gx, gy) * 3.5, 0.0, 1.0)

    def keep_for(s):
        X, Y, ii, jj = hex_lattice(w, h, s)
        xi, yi = X.astype(np.int32), Y.astype(np.int32)
        tv = tone[yi, xi]
        if is_flat_logo and args.dark_cut is None:
            ok = mask[yi, xi] & (tv > 0.15)
        else:
            ok = mask[yi, xi] & (tv + (BAYER[jj % 4, ii % 4] - 0.5) * 0.35 > thr)
        return (
            X[ok],
            Y[ok],
            tv[ok],
            rgb[yi[ok], xi[ok]],
            edge_band[yi[ok], xi[ok]],
            sm_lum[yi[ok], xi[ok]],
            grad_mag[yi[ok], xi[ok]],
        )

    lo_s, hi_s = 0.8, float(max(w, h))
    for _ in range(28):
        mid = (lo_s + hi_s) * 0.5
        if len(keep_for(mid)[0]) > target_n:
            lo_s = mid
        else:
            hi_s = mid
    s_img = hi_s
    X, Y, tv, col, eflag, sl_v, gm_v = keep_for(s_img)
    if len(X) < 50:
        # Fallback if dark_cut was extreme
        X, Y, ii, jj = hex_lattice(w, h, max(2.0, math.sqrt(w * h / max(target_n, 200))))
        xi, yi = X.astype(np.int32), Y.astype(np.int32)
        ok = mask[yi, xi]
        X, Y, tv, col, eflag, sl_v, gm_v = (
            X[ok],
            Y[ok],
            tone[yi[ok], xi[ok]],
            rgb[yi[ok], xi[ok]],
            edge_band[yi[ok], xi[ok]],
            sm_lum[yi[ok], xi[ok]],
            grad_mag[yi[ok], xi[ok]],
        )

    PH = 1.12
    sc = min(PH / max(h, 1), 0.88 / max(w, 1))
    x = (X - w * 0.5) * sc
    y = -(Y - h * 0.5) * sc
    x -= (x.max() + x.min()) * 0.5
    y -= (y.max() + y.min()) * 0.5
    y += 0.05

    # Sculptural 3D relief: oval head curvature + luminance depth + facial feature edge relief
    rx = x / max(float(np.abs(x).max()), 1e-3)
    ry = y / max(float(np.abs(y).max()), 1e-3)
    oval_bulge = np.sqrt(np.clip(1.0 - 0.55 * rx ** 2 - 0.35 * ry ** 2, 0.0, 1.0))
    z = -(0.125 * oval_bulge + 0.055 * sl_v + 0.030 * gm_v)

    pts = np.stack([x, y, z], axis=1).astype(np.float32)
    col = col.astype(np.float32)
    tv = tv.astype(np.float32)
    eflag = eflag.astype(np.float32)

    pts, col, tv, eflag = resample_exact(target_n, rng, pts, col, tv, eflag)
    return pts, col, tv, eflag, float(s_img * sc), dark_cut_used


def text_points(text, spacing, y_center, max_w=0.86, height=0.082):
    """Small caption points rendered under the portrait."""
    font = load_pil_font(200, mono=False)
    img = Image.new("L", (3400, 380), 0)
    ImageDraw.Draw(img).text((24, 24), text, fill=255, font=font)
    bb = img.getbbox()
    if not bb:
        return np.zeros((0, 3), np.float32)
    img = img.crop(bb)
    w, h = img.size
    sc = min(height / max(h, 1), max_w / max(w, 1))
    X, Y, _, _ = hex_lattice(w, h, max(spacing / max(sc, 1e-4), 1.0))
    a = np.asarray(img)
    ok = a[Y.astype(np.int32), X.astype(np.int32)] > 127
    X, Y = X[ok], Y[ok]
    x = (X - w * 0.5) * sc
    y = -(Y - h * 0.5) * sc + y_center
    return np.stack([x, y, np.full_like(x, -0.02)], axis=1).astype(np.float32)


# ----------------------------------------------------------------------------
# 3D Formation Generators (Volumetric Heart, Faceted Star, DNA Helix, Torus, Text)
# ----------------------------------------------------------------------------
def gen_sphere(N):
    i = np.arange(N, dtype=np.float32) + 0.5
    phi = np.arccos(1.0 - 2.0 * i / N)
    th = math.pi * (1.0 + 5.0 ** 0.5) * i
    sph = np.stack([np.sin(phi) * np.cos(th), np.cos(phi), np.sin(phi) * np.sin(th)], axis=1)
    return sph[assign_sphere_indices(sph)].astype(np.float32)


def _points_in_polygon(px, py, vx, vy):
    """Vectorized ray-casting point-in-polygon test."""
    inside = np.zeros(len(px), dtype=bool)
    n = len(vx)
    j = n - 1
    for i in range(n):
        xi, yi = vx[i], vy[i]
        xj, yj = vx[j], vy[j]
        cond = ((yi > py) != (yj > py)) & (
            px < (xj - xi) * (py - yi) / ((yj - yi) + 1e-12) + xi
        )
        inside ^= cond
        j = i
    return inside


def gen_heart(N, rng):
    """Filled volumetric 3D pillow heart (~70% interior + ~30% glowing rim)."""
    assert N >= 200
    # Precompute 180-vertex heart outline scaled to ~0.78 height
    th_c = np.linspace(0.0, 2.0 * np.pi, 180, endpoint=False, dtype=np.float32)
    hx = 16.0 * np.sin(th_c) ** 3
    hy = (
        13.0 * np.cos(th_c)
        - 5.0 * np.cos(2.0 * th_c)
        - 2.0 * np.cos(3.0 * th_c)
        - np.cos(4.0 * th_c)
    )
    sc = 0.78 / float(np.ptp(hy))
    hx = hx * sc
    hy = (hy - (hy.max() + hy.min()) * 0.5) * sc

    n_rim = int(N * 0.30)
    n_in = N - n_rim

    # Arc-length rim sampling with slight organic thickness
    dx = np.diff(np.append(hx, hx[0]))
    dy = np.diff(np.append(hy, hy[0]))
    ds = np.hypot(dx, dy)
    cum = np.concatenate([[0.0], np.cumsum(ds)])
    u_s = np.linspace(0.0, cum[-1], n_rim, endpoint=False)
    rx = np.interp(u_s, cum, np.append(hx, hx[0]))
    ry = np.interp(u_s, cum, np.append(hy, hy[0]))
    rx += rng.normal(0.0, 0.008, n_rim)
    ry += rng.normal(0.0, 0.008, n_rim)

    # Rejection-sample interior points uniformly inside the heart polygon
    xmin, xmax = float(hx.min()), float(hx.max())
    ymin, ymax = float(hy.min()), float(hy.max())
    ix_list, iy_list = [], []
    got = 0
    while got < n_in:
        batch = max((n_in - got) * 2, 2048)
        cx = rng.uniform(xmin, xmax, batch).astype(np.float32)
        cy = rng.uniform(ymin, ymax, batch).astype(np.float32)
        ok = _points_in_polygon(cx, cy, hx, hy)
        ix_list.append(cx[ok])
        iy_list.append(cy[ok])
        got += int(ok.sum())
    ix = np.concatenate(ix_list)[:n_in]
    iy = np.concatenate(iy_list)[:n_in]

    x = np.concatenate([ix, rx]).astype(np.float32)
    y = np.concatenate([iy, ry]).astype(np.float32)

    # True 3D cushion Z-bulge based on distance to nearest boundary sample
    min_d2 = np.full(N, 1e9, dtype=np.float32)
    step = 2000
    for start in range(0, N, step):
        end = min(N, start + step)
        ddx = x[start:end, None] - hx[None, :]
        ddy = y[start:end, None] - hy[None, :]
        min_d2[start:end] = (ddx * ddx + ddy * ddy).min(axis=1)
    dist = np.sqrt(min_d2)
    dn = np.clip(dist / max(float(dist.max()), 1e-4), 0.0, 1.0)
    # Seamless closed 3D pillow cushion: z smoothly tapers to 0 at the rim
    side = np.where(rng.random(N) < 0.56, -1.0, 1.0).astype(np.float32)
    z = side * (0.115 * np.sqrt(dn))

    pts = np.stack([x, y, z], axis=1).astype(np.float32)
    return pts[assign_indices(pts)]


def gen_star(N, rng):
    """Filled 3D faceted 5-pointed crystal star (~70% interior + ~30% glowing edges)."""
    assert N >= 200
    R_out, R_in = 0.47, 0.20
    angles = np.linspace(0.0, 2.0 * np.pi, 10, endpoint=False) + math.pi * 0.5
    radii = np.where(np.arange(10) % 2 == 0, R_out, R_in)
    vx = (radii * np.cos(angles)).astype(np.float32)
    vy = (radii * np.sin(angles)).astype(np.float32)

    n_edge = int(N * 0.30)
    n_in = N - n_edge

    # Uniform barycentric sampling across the 10 star triangles (center -> v[i] -> v[i+1])
    tri_idx = rng.integers(0, 10, size=n_in)
    r1 = np.sqrt(rng.random(n_in).astype(np.float32))
    r2 = rng.random(n_in).astype(np.float32)
    w1 = r1 * (1.0 - r2)
    w2 = r1 * r2
    v1x, v1y = vx[tri_idx], vy[tri_idx]
    v2x, v2y = vx[(tri_idx + 1) % 10], vy[(tri_idx + 1) % 10]
    ix = w1 * v1x + w2 * v2x
    iy = w1 * v1y + w2 * v2y
    # Distance fraction from center to edge = r1 -> crystal facet ridge peaks at center!
    iz_mag = 0.155 * (1.0 - r1)
    side = np.where(rng.random(n_in) < 0.55, -1.0, 1.0).astype(np.float32)
    iz = side * iz_mag

    # Perimeter edges
    e_idx = rng.integers(0, 10, size=n_edge)
    et = rng.random(n_edge).astype(np.float32)
    ex = vx[e_idx] * (1.0 - et) + vx[(e_idx + 1) % 10] * et + rng.normal(0.0, 0.005, n_edge)
    ey = vy[e_idx] * (1.0 - et) + vy[(e_idx + 1) % 10] * et + rng.normal(0.0, 0.005, n_edge)
    ez = rng.normal(0.0, 0.012, n_edge).astype(np.float32)

    pts = np.stack(
        [np.concatenate([ix, ex]), np.concatenate([iy, ey]), np.concatenate([iz, ez])],
        axis=1,
    ).astype(np.float32)
    return pts[assign_indices(pts)]


def gen_helix(N, rng):
    """3D DNA Double Helix with twin thick strands and scaled base-pair rungs."""
    assert N >= 200
    n_rungs = 28
    pts_per_rung = max(6, N // 320)
    total_rung = n_rungs * pts_per_rung
    n_strands = max(100, N - total_rung)
    n_s0 = n_strands // 2
    n_s1 = n_strands - n_s0

    R = 0.27
    H = 1.08

    # Strand 0 & Strand 1 with subtle tubular volume
    th0 = np.linspace(0.0, 6.0 * np.pi, n_s0, dtype=np.float32)
    th1 = np.linspace(0.0, 6.0 * np.pi, n_s1, dtype=np.float32)
    s0 = np.stack(
        [R * np.cos(th0), -H * 0.5 + H * (th0 / (6.0 * np.pi)), R * np.sin(th0)], axis=1
    )
    s1 = np.stack(
        [
            R * np.cos(th1 + np.pi),
            -H * 0.5 + H * (th1 / (6.0 * np.pi)),
            R * np.sin(th1 + np.pi),
        ],
        axis=1,
    )
    s0 += rng.normal(0.0, 0.016, s0.shape).astype(np.float32)
    s1 += rng.normal(0.0, 0.016, s1.shape).astype(np.float32)

    # Base-pair rungs connecting the two strands
    r_th = np.linspace(0.25, 6.0 * np.pi - 0.25, n_rungs, dtype=np.float32)
    fracs = np.linspace(0.08, 0.92, pts_per_rung, dtype=np.float32)
    r_th_g, f_g = np.meshgrid(r_th, fracs, indexing="ij")
    r_th_f = r_th_g.ravel()
    f_f = f_g.ravel()
    p0x, p0z = R * np.cos(r_th_f), R * np.sin(r_th_f)
    p1x, p1z = -p0x, -p0z
    ry = -H * 0.5 + H * (r_th_f / (6.0 * np.pi))
    rx = p0x + (p1x - p0x) * f_f
    rz = p0z + (p1z - p0z) * f_f
    rungs = np.stack([rx, ry, rz], axis=1).astype(np.float32)
    rungs += rng.normal(0.0, 0.008, rungs.shape).astype(np.float32)

    pts = np.concatenate([s0, s1, rungs], axis=0)[:N]
    return pts[assign_indices(pts)].astype(np.float32)


def gen_torus(N, rng):
    """Viral 3D Shaded Donut / Torus with exact surface normals for Lambertian shading."""
    assert N >= 200
    R, r = 0.30, 0.135
    # Area-weighted uniform sampling on the torus surface
    u_list, v_list = [], []
    got = 0
    while got < N:
        batch = max((N - got) * 2, 2048)
        u = rng.uniform(0.0, 2.0 * np.pi, batch).astype(np.float32)
        v = rng.uniform(0.0, 2.0 * np.pi, batch).astype(np.float32)
        acc = rng.random(batch) < (R + r * np.cos(v)) / (R + r)
        u_list.append(u[acc])
        v_list.append(v[acc])
        got += int(acc.sum())
    u = np.concatenate(u_list)[:N]
    v = np.concatenate(v_list)[:N]

    cu, su = np.cos(u), np.sin(u)
    cv, sv = np.cos(v), np.sin(v)
    pts = np.stack([(R + r * cv) * cu, r * sv, (R + r * cv) * su], axis=1).astype(np.float32)
    normals = np.stack([cv * cu, sv, cv * su], axis=1).astype(np.float32)

    order = assign_indices(pts)
    return pts[order], normals[order]


def text_formation(N, text, rng):
    """Full-sized standalone 3D drone wordmark formation resampled to exact N."""
    font = load_pil_font(260, mono=False)
    img = Image.new("L", (4200, 520), 0)
    ImageDraw.Draw(img).text((30, 30), text, fill=255, font=font)
    bb = img.getbbox()
    if not bb:
        return gen_sphere(N) * 0.35
    img = img.crop(bb)
    w, h = img.size
    a = np.asarray(img)

    def keep_for(s):
        X, Y, _, _ = hex_lattice(w, h, s)
        ok = a[Y.astype(np.int32), X.astype(np.int32)] > 127
        return X[ok], Y[ok]

    lo_s, hi_s = 0.5, max(50.0, float(max(w, h)) * 0.25)
    for _ in range(28):
        mid = (lo_s + hi_s) * 0.5
        if len(keep_for(mid)[0]) > N:
            lo_s = mid
        else:
            hi_s = mid
    X, Y = keep_for(hi_s)
    if len(X) < 10:
        return gen_sphere(N) * 0.35

    sc = min(0.32 / max(h, 1), 0.86 / max(w, 1))
    x = (X - w * 0.5) * sc
    y = -(Y - h * 0.5) * sc + 0.05
    z = -0.06 * np.cos(np.clip(x * 2.2, -1.5, 1.5)) + rng.normal(0.0, 0.008, len(x))
    pts = np.stack([x, y, z], axis=1).astype(np.float32)
    (pts,) = resample_exact(N, rng, pts)
    return pts[assign_indices(pts)]


# ----------------------------------------------------------------------------
# Audio Energy & Multi-Band Spectrum Analyzer (Music-Reactive Mode)
# ----------------------------------------------------------------------------
class AudioEnergy:
    """Precomputes 50 ms-hop RMS energy + 16-band FFT spectrum indexed by show time t."""

    def __init__(self, audio_path):
        self.env = None
        self.spec = None
        self.hop = 0.05
        self.duration = 0.0
        self.max_env = 1.0
        self.init_p90 = 0.65
        if audio_path:
            self._analyze(audio_path)

    def _decode_pcm(self, path):
        sr = 8000
        # Fast path: uncompressed PCM WAV via stdlib wave
        if path.lower().endswith(".wav"):
            try:
                with wave.open(path, "rb") as wf:
                    if wf.getsampwidth() == 2 and wf.getcomptype() == "NONE":
                        ch = wf.getnchannels()
                        rate = wf.getframerate()
                        raw = wf.readframes(wf.getnframes())
                        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                        if ch > 1:
                            samples = samples.reshape(-1, ch).mean(axis=1)
                        # Simple decimation to ~8 kHz
                        step = max(1, int(round(rate / sr)))
                        return samples[::step], rate / step
            except Exception:
                pass

        # General path: ffmpeg decode to mono 8 kHz s16le
        ff = find_ffmpeg()
        if not ff:
            print("[!] ffmpeg not found — beat-reactive audio analysis disabled")
            return None, sr
        cmd = [
            ff,
            "-v",
            "error",
            "-i",
            path,
            "-ac",
            "1",
            "-ar",
            str(sr),
            "-f",
            "s16le",
            "-",
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, check=True, timeout=30)
            samples = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
            return samples, float(sr)
        except Exception as e:
            print(f"[!] audio analysis skipped ({e})")
            return None, sr

    def _analyze(self, path):
        samples, sr = self._decode_pcm(path)
        if samples is None or len(samples) < 400:
            return
        hop_n = max(64, int(round(sr * self.hop)))
        n_frames = len(samples) // hop_n
        if n_frames < 2:
            return
        frames = samples[: n_frames * hop_n].reshape(n_frames, hop_n)
        rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12).astype(np.float32)
        self.max_env = max(float(rms.max()), 1e-4)
        self.env = rms / self.max_env
        self.duration = n_frames * self.hop

        # 16-band log-spaced FFT spectrum for the ASCII Equalizer skyline
        win = np.hanning(hop_n).astype(np.float32)
        mag = np.abs(np.fft.rfft(frames * win[None, :], axis=1))
        n_bins = mag.shape[1]
        edges = np.unique(
            np.clip(np.geomspace(1, max(n_bins - 1, 2), 17).astype(np.int32), 0, n_bins - 1)
        )
        bands = np.zeros((n_frames, 16), dtype=np.float32)
        for b in range(16):
            lo = edges[min(b, len(edges) - 1)]
            hi = edges[min(b + 1, len(edges) - 1)]
            if hi <= lo:
                hi = min(lo + 1, n_bins)
            bands[:, b] = mag[:, lo:hi].mean(axis=1)
        b_scale = np.percentile(bands, 97, axis=0) + 1e-4
        self.spec = np.clip(bands / b_scale[None, :], 0.0, 1.0).astype(np.float32)

        # Initial 90th percentile from first 3 seconds (60 samples)
        first_3s = self.env[: min(60, len(self.env))]
        self.init_p90 = float(np.percentile(first_3s, 90)) if len(first_3s) else 0.65

    @property
    def available(self):
        return self.env is not None

    def env_at(self, t):
        if self.env is None or t < 0.0 or t > self.duration:
            return 0.0
        pos = t / self.hop
        i0 = int(pos)
        if i0 >= len(self.env) - 1:
            return float(self.env[-1])
        f = pos - i0
        return float(self.env[i0] * (1.0 - f) + self.env[i0 + 1] * f)

    def spectrum_at(self, t):
        if self.spec is not None and 0.0 <= t <= self.duration:
            idx = min(int(t / self.hop), len(self.spec) - 1)
            return self.spec[idx]
        # Ambient procedural spectrum when no audio is playing
        k = np.arange(16, dtype=np.float32)
        wave1 = 0.45 + 0.35 * np.sin(t * 2.8 + k * 0.55)
        wave2 = 0.20 * np.cos(t * 5.1 - k * 0.9)
        env = np.exp(-((k - 7.5) / 6.8) ** 2)
        return np.clip((wave1 + wave2) * (0.45 + 0.55 * env), 0.06, 0.95).astype(np.float32)


# ----------------------------------------------------------------------------
# Pixel Stamping, Fireworks (5 Types) & Shooting Stars
# ----------------------------------------------------------------------------
OFFS_CACHE = {}


def offsets(r):
    if r not in OFFS_CACHE:
        OFFS_CACHE[r] = [
            (dx, dy)
            for dx in range(-r, r + 1)
            for dy in range(-r, r + 1)
            if 0 < dx * dx + dy * dy <= r * r + 1
        ]
    return OFFS_CACHE[r]


def stamp(buf, ix, iy, col, r, overwrite=False):
    if len(ix) == 0:
        return
    W, H = buf.shape[:2]
    ok = (ix > r) & (ix < W - r - 1) & (iy > r) & (iy < H - r - 1)
    if not np.any(ok):
        return
    ix, iy, col = ix[ok], iy[ok], col[ok]
    if r > 0:
        dim = col >> 1
        if overwrite:
            for dx, dy in offsets(r):
                buf[ix + dx, iy + dy] = dim
        else:
            for dx, dy in offsets(r):
                buf[ix + dx, iy + dy] = np.maximum(buf[ix + dx, iy + dy], dim)
    if overwrite:
        buf[ix, iy] = col
    else:
        buf[ix, iy] = np.maximum(buf[ix, iy], col)


class Fireworks:
    def __init__(self, W, H, rng, U=None):
        self.W, self.H, self.rng = W, H, rng
        self.U = U or W
        self.reset()

    def reset(self):
        self.p = np.zeros((0, 2), np.float32)
        self.v = np.zeros((0, 2), np.float32)
        self.life = np.zeros(0, np.float32)
        self.maxlife = np.zeros(0, np.float32)
        self.g = np.zeros(0, np.float32)
        self.col = np.zeros((0, 3), np.float32)
        self.palm_flag = np.zeros(0, bool)
        self.cc_flag = np.zeros(0, bool)
        self.cc_spawned = np.zeros(0, bool)
        self.next_t = FIREWORK_START

    def resync(self, t_new):
        """Prevent firework backlog burst when jumping forward in timeline."""
        if t_new > self.next_t:
            self.next_t = t_new + float(self.rng.uniform(0.3, 0.9))

    def _append(self, p, v, life, g, col, palm, cc, cc_sp):
        self.p = np.concatenate([self.p, p.astype(np.float32)])
        self.v = np.concatenate([self.v, v.astype(np.float32)])
        self.life = np.concatenate([self.life, life.astype(np.float32)])
        self.maxlife = np.concatenate([self.maxlife, life.astype(np.float32)])
        self.g = np.concatenate([self.g, g.astype(np.float32)])
        self.col = np.concatenate([self.col, col.astype(np.float32)])
        self.palm_flag = np.concatenate([self.palm_flag, palm.astype(bool)])
        self.cc_flag = np.concatenate([self.cc_flag, cc.astype(bool)])
        self.cc_spawned = np.concatenate([self.cc_spawned, cc_sp.astype(bool)])

    def burst(self, cx, cy, kind=None):
        r, W = self.rng, self.U
        if kind is None:
            kind = str(r.choice(["peony", "ring", "willow", "palm", "crossette"]))
        col = PALETTE[r.integers(0, len(PALETTE) - 1)]
        s0 = W * r.uniform(0.17, 0.26)

        if kind == "ring":
            n = 110
            a = np.linspace(0.0, 2.0 * np.pi, n, endpoint=False)
            tilt = r.uniform(0.35, 1.0)
            v = np.stack([np.cos(a) * s0, np.sin(a) * s0 * tilt], axis=1)
            life, g = np.full(n, 1.5), np.full(n, W * 0.05)
            c = np.tile(col, (n, 1))
            palm, cc = np.zeros(n, bool), np.zeros(n, bool)
        elif kind == "willow":
            n = 170
            a = r.uniform(0.0, 2.0 * np.pi, n)
            sp = s0 * r.uniform(0.3, 1.0, n)
            v = np.stack([np.cos(a) * sp, np.sin(a) * sp], axis=1)
            life, g = r.uniform(2.2, 3.4, n), np.full(n, W * 0.16)
            c = np.tile(np.array([1.0, 0.78, 0.35], np.float32), (n, 1))
            palm, cc = np.zeros(n, bool), np.zeros(n, bool)
        elif kind == "palm":
            n = 65
            a = r.uniform(-np.pi * 0.92, -np.pi * 0.08, n)
            sp = s0 * 0.72 * r.uniform(0.65, 1.12, n)
            v = np.stack([np.cos(a) * sp, np.sin(a) * sp - s0 * 0.18], axis=1)
            life, g = r.uniform(1.8, 2.6, n), np.full(n, W * 0.28)
            c = np.tile(np.array([1.0, 0.72, 0.25], np.float32), (n, 1))
            palm, cc = np.ones(n, bool), np.zeros(n, bool)
        elif kind == "crossette":
            n = 40
            base_angles = np.linspace(0.0, 2.0 * np.pi, 5, endpoint=False) + r.uniform(0, 1.2)
            a = np.repeat(base_angles, 8) + r.normal(0.0, 0.06, n)
            sp = s0 * 0.85 * r.uniform(0.88, 1.05, n)
            v = np.stack([np.cos(a) * sp, np.sin(a) * sp], axis=1)
            life, g = r.uniform(1.25, 1.55, n), np.full(n, W * 0.06)
            c = np.tile(col, (n, 1))
            palm, cc = np.zeros(n, bool), np.ones(n, bool)
        else:  # peony
            n = 220
            a = r.uniform(0.0, 2.0 * np.pi, n)
            sp = s0 * r.uniform(0.82, 1.0, n)
            v = np.stack([np.cos(a) * sp, np.sin(a) * sp], axis=1)
            life, g = r.uniform(1.4, 2.1, n), np.full(n, W * 0.07)
            c = np.tile(col, (n, 1))
            c = np.where((r.random(n) < 0.25)[:, None], np.array([1.0, 1.0, 1.0]), c)
            palm, cc = np.zeros(n, bool), np.zeros(n, bool)

        p = np.tile([cx, cy], (n, 1))
        self._append(p, v, life, g, c, palm, cc, np.zeros(n, bool))

    def trigger_random(self):
        r, W, H = self.rng, self.W, self.H
        zone = r.random()
        if zone < 0.38:
            fx = r.uniform(0.08, 0.30)
        elif zone < 0.76:
            fx = r.uniform(0.70, 0.92)
        else:
            fx = r.uniform(0.30, 0.70)
        fy = r.uniform(0.07, 0.20) if 0.30 < fx < 0.70 else r.uniform(0.08, 0.38)
        self.burst(fx * W, fy * H)

    def update(self, t, dt, formed_t=25.0):
        spawned = 0
        while t >= self.next_t and spawned < 2:
            self.trigger_random()
            self.next_t += float(
                self.rng.uniform(0.75, 1.65) if t < formed_t else self.rng.uniform(1.0, 2.0)
            )
            spawned += 1
        if t >= self.next_t:
            self.next_t = t + float(self.rng.uniform(0.5, 1.2))

        if len(self.life) == 0 or dt <= 0.0:
            return

        self.v *= math.exp(-1.7 * dt)
        self.v[:, 1] += self.g * dt
        self.p += self.v * dt
        self.life -= dt

        # Crossette secondary split
        split_mask = self.cc_flag & (~self.cc_spawned) & (self.life < self.maxlife * 0.5) & (self.life > 0)
        if np.any(split_mask) and len(self.life) < 1500:
            idxs = np.nonzero(split_mask)[0]
            self.cc_spawned[idxs] = True
            # Limit children so we stay under particle cap
            max_parents = max(1, (1500 - len(self.life)) // 4)
            idxs = idxs[:max_parents]
            m = len(idxs) * 4
            s0 = self.U * 0.20
            cp = np.repeat(self.p[idxs], 4, axis=0)
            cv = np.repeat(self.v[idxs], 4, axis=0) + self.rng.normal(0.0, s0 * 0.24, (m, 2))
            cl = np.full(m, 0.65, np.float32)
            cg = np.full(m, self.U * 0.08, np.float32)
            ccol = np.repeat(self.col[idxs], 4, axis=0)
            ccol = np.clip(ccol * 0.75 + 0.25, 0.0, 1.0)
            self._append(
                cp,
                cv,
                cl,
                cg,
                ccol,
                np.zeros(m, bool),
                np.zeros(m, bool),
                np.ones(m, bool),
            )

        alive = self.life > 0
        if not alive.all():
            for k in (
                "p",
                "v",
                "life",
                "maxlife",
                "g",
                "col",
                "palm_flag",
                "cc_flag",
                "cc_spawned",
            ):
                setattr(self, k, getattr(self, k)[alive])

    def draw(self, buf, rad):
        if len(self.life) == 0:
            return
        ratio = np.clip(self.life / np.maximum(self.maxlife, 1e-4), 0.0, 1.0)
        f = ratio ** 0.6
        f *= 0.75 + 0.25 * self.rng.random(len(f))
        col = np.clip(self.col * f[:, None] * 255.0, 0, 255).astype(np.uint8)
        ix, iy = self.p[:, 0].astype(np.int32), self.p[:, 1].astype(np.int32)
        stamp(buf, ix, iy, col, rad)

        # Thick glowing palm trails
        if np.any(self.palm_flag):
            pm = self.palm_flag
            trail_p = self.p[pm] - self.v[pm] * (0.032 * ratio[pm, None])
            tcol = np.clip(self.col[pm] * (f[pm, None] * 0.42) * 255.0, 0, 255).astype(np.uint8)
            stamp(
                buf,
                trail_p[:, 0].astype(np.int32),
                trail_p[:, 1].astype(np.int32),
                tcol,
                min(rad * 2, 4),
            )


class Meteors:
    """Vectorized shooting stars with seeded schedule + random streaks."""

    def __init__(self, W, H, rng):
        self.W, self.H, self.rng = W, H, rng
        self.trail_t = np.linspace(0.0, 0.14, 8, dtype=np.float32)
        self.trail_fade = np.linspace(1.0, 0.14, 8, dtype=np.float32)
        self.reset()

    def reset(self):
        self.p = np.zeros((0, 2), np.float32)
        self.v = np.zeros((0, 2), np.float32)
        self.life = np.zeros(0, np.float32)
        self.maxlife = np.zeros(0, np.float32)
        self.next_t = 1.6  # guaranteed early shooting star

    def resync(self, t_new):
        if t_new > self.next_t:
            self.next_t = t_new + float(self.rng.uniform(0.5, 1.8))

    def spawn(self):
        r, W, H = self.rng, self.W, self.H
        left_to_right = r.random() < 0.72
        sx = r.uniform(0.06, 0.62) * W if left_to_right else r.uniform(0.38, 0.94) * W
        sy = r.uniform(0.04, 0.28) * H
        vx = r.uniform(0.32, 0.58) * W * (1.0 if left_to_right else -1.0)
        vy = r.uniform(0.12, 0.34) * H
        life = float(r.uniform(0.95, 1.35))
        self.p = np.concatenate([self.p, np.array([[sx, sy]], np.float32)])
        self.v = np.concatenate([self.v, np.array([[vx, vy]], np.float32)])
        self.life = np.concatenate([self.life, np.array([life], np.float32)])
        self.maxlife = np.concatenate([self.maxlife, np.array([life], np.float32)])

    def update(self, t, dt):
        if t >= self.next_t:
            self.spawn()
            self.next_t = t + float(self.rng.uniform(3.2, 5.2))
        elif dt > 0.0 and self.rng.random() < dt / 4.5:
            self.spawn()

        if len(self.life) == 0 or dt <= 0.0:
            return
        self.p += self.v * dt
        self.life -= dt
        alive = self.life > 0
        if not alive.all():
            self.p = self.p[alive]
            self.v = self.v[alive]
            self.life = self.life[alive]
            self.maxlife = self.maxlife[alive]

    def draw(self, buf, rad):
        if len(self.life) == 0:
            return
        # Vectorized (M, 8, 2) trail points
        pts = self.p[:, None, :] - self.v[:, None, :] * self.trail_t[None, :, None]
        alpha = np.clip(self.life / self.maxlife, 0.0, 1.0)[:, None] * self.trail_fade[None, :]
        base = np.array([215.0, 238.0, 255.0], np.float32)
        cols = np.clip(alpha[:, :, None] * base[None, None, :], 0, 255).astype(np.uint8)
        ix = pts[:, :, 0].ravel().astype(np.int32)
        iy = pts[:, :, 1].ravel().astype(np.int32)
        stamp(buf, ix, iy, cols.reshape(-1, 3), max(1, rad - 1))


# ----------------------------------------------------------------------------
# Trending ASCII / Braille / Matrix / CRT Vectorized Shader Engine
# ----------------------------------------------------------------------------
class ASCIIRenderer:
    """Blazing-fast pre-baked NumPy glyph atlas engine for ASCII, Braille, Matrix & CRT."""

    RAMP = " .:-=+*#%@"
    MATRIX_CHARS = "0123456789ABCDEF$#@*+=<>[]{}|/\\:;!?XYZMNW"

    def __init__(self, W, H, rng):
        self.W, self.H, self.rng = W, H, rng
        # Adaptive cell size scaled cleanly to resolution
        self.cw = max(6, int(round(W / 128)))
        self.ch = max(10, int(round(self.cw * 1.65)))
        self.cols = max(8, W // self.cw)
        self.rows = max(6, H // self.ch)
        self.ox = (W - self.cols * self.cw) // 2
        self.oy = (H - self.rows * self.ch) // 2

        # Braille uses crisp 2x4 sub-pixel cells (8x resolution boost!)
        self.bw = max(6, int(round(W / 140)))
        self.bh = max(10, int(round(self.bw * 1.8)))
        self.bcols = max(8, W // self.bw)
        self.brows = max(6, H // self.bh)
        self.box = (W - self.bcols * self.bw) // 2
        self.boy = (H - self.brows * self.bh) // 2

        self.ascii_atlas = (self._build_char_atlas(self.RAMP, self.cw, self.ch) * 255.0).astype(np.uint16)
        self.matrix_atlas = (self._build_char_atlas(self.MATRIX_CHARS, self.cw, self.ch) * 255.0).astype(np.uint16)
        self.braille_atlas = (self._build_braille_atlas(self.bw, self.bh) * 255.0).astype(np.uint16)

        # Reusable output buffers (avoid per-frame multi-MB allocations)
        self._out = np.zeros((W, H, 3), dtype=np.uint8)
        self._crt_out = np.zeros((W, H, 3), dtype=np.uint8)

        # Matrix rain columns state
        self.reset_matrix()

    def reset_matrix(self):
        r = self.rng
        self.m_head = r.uniform(-self.rows, self.rows, self.cols).astype(np.float32)
        self.m_speed = r.uniform(10.0, 26.0, self.cols).astype(np.float32)
        self.m_len = r.uniform(7.0, 20.0, self.cols).astype(np.float32)
        self.m_chars = r.integers(0, len(self.MATRIX_CHARS), (self.cols, self.rows))
        self.m_flip_acc = 0.0

    @staticmethod
    def _build_char_atlas(chars, cw, ch):
        """Render bold 2x-supersampled monospace glyphs into (K, cw, ch) float32 in (X, Y) layout."""
        # Draw at 2x scale before downsampling to (cw, ch) so glyphs fill the full cell crisply!
        font_sz = max(14, int(ch * 1.92))
        font = load_pil_font(font_sz, mono=True)
        atlas = np.zeros((len(chars), cw, ch), dtype=np.float32)
        for idx, ch_str in enumerate(chars):
            if ch_str == " ":
                continue
            im = Image.new("L", (cw * 2, ch * 2), 0)
            dr = ImageDraw.Draw(im)
            bb = dr.textbbox((0, 0), ch_str, font=font)
            tw, th = max(1, bb[2] - bb[0]), max(1, bb[3] - bb[1])
            dr.text(
                ((cw * 2 - tw) // 2 - bb[0], (ch * 2 - th) // 2 - bb[1]),
                ch_str,
                fill=255,
                font=font,
            )
            im = im.resize((cw, ch), Image.LANCZOS)
            arr = np.asarray(im, dtype=np.float32).T / 255.0  # (cw, ch)
            mx = float(arr.max())
            if mx > 0.05:
                arr = np.clip((arr / mx) ** 0.78, 0.0, 1.0)
            atlas[idx] = arr
        return atlas

    @staticmethod
    def _build_braille_atlas(bw, bh):
        """Procedural 256-entry Unicode Braille 2x4 dot bitmap atlas (256, bw, bh)."""
        # Standard Braille dot bit mapping:
        # col0: bits 0,1,2,6 (rows 0..3) | col1: bits 3,4,5,7 (rows 0..3)
        bit_pos = [
            (0, 0, 0),
            (1, 0, 1),
            (2, 0, 2),
            (3, 1, 0),
            (4, 1, 1),
            (5, 1, 2),
            (6, 0, 3),
            (7, 1, 3),
        ]
        atlas = np.zeros((256, bw, bh), dtype=np.float32)
        dot_masks = np.zeros((8, bw, bh), dtype=np.float32)
        xx, yy = np.mgrid[0:bw, 0:bh].astype(np.float32)
        rx = max(0.85, bw * 0.21)
        ry = max(0.85, bh * 0.105)
        for bit, cx_i, cy_i in bit_pos:
            cx = (0.28 + 0.44 * cx_i) * (bw - 1)
            cy = (0.14 + 0.24 * cy_i) * (bh - 1)
            d2 = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
            dot_masks[bit] = np.clip(1.35 - d2, 0.0, 1.0)
        for mask in range(1, 256):
            acc = np.zeros((bw, bh), dtype=np.float32)
            for bit in range(8):
                if mask & (1 << bit):
                    acc = np.maximum(acc, dot_masks[bit])
            atlas[mask] = acc
        return atlas

    def _cell_sample(self, comp, cols, rows, cw, ch, ox, oy):
        """Ultra-fast pure-uint8 strided block-max downsample -> (cols, rows, 3) float32."""
        sub = comp[ox : ox + cols * cw, oy : oy + rows * ch]
        blocks = sub.reshape(cols, cw, rows, ch, 3)
        # Stride by 2 inside each cell: 4x fewer reads, zero float64 promotion!
        return blocks[:, ::2, :, ::2, :].max(axis=(1, 3)).astype(np.float32)

    def _blit_cells(self, glyph_idx, cell_rgb, atlas, cols, rows, cw, ch, ox, oy):
        """Fast sparse/integer glyph expansion -> reusable (W, H, 3) uint8 buffer."""
        out = self._out
        out.fill(0)
        nz_x, nz_y = np.nonzero(glyph_idx)
        if len(nz_x) == 0:
            return out
        # Compute only non-empty cells in uint16 (skips 70-85% dark sky cells!)
        masks = atlas[glyph_idx[nz_x, nz_y]]  # (K, cw, ch) uint16
        rgb_u16 = np.clip(cell_rgb[nz_x, nz_y], 0, 255).astype(np.uint16)  # (K, 3)
        patches = ((masks[:, :, :, None] * rgb_u16[:, None, None, :]) >> 8).astype(np.uint8)
        view = out[ox : ox + cols * cw, oy : oy + rows * ch].reshape(cols, cw, rows, ch, 3)
        view[nz_x, :, nz_y, :, :] = patches
        return out

    def render_ascii(self, comp):
        cell_rgb = self._cell_sample(comp, self.cols, self.rows, self.cw, self.ch, self.ox, self.oy)
        lum = (
            cell_rgb[:, :, 0] * 0.299 + cell_rgb[:, :, 1] * 0.587 + cell_rgb[:, :, 2] * 0.114
        ) / 255.0
        n = len(self.RAMP) - 1
        idx = np.clip(np.round((lum ** 0.62) * n).astype(np.int32), 0, n)
        idx = np.where(lum < 0.035, 0, np.maximum(idx, 1))
        boosted = np.clip(cell_rgb * 1.38, 0, 255)
        return self._blit_cells(
            idx, boosted, self.ascii_atlas, self.cols, self.rows, self.cw, self.ch, self.ox, self.oy
        )

    def render_braille(self, comp):
        """Map 2x4 sub-pixel brightness directly to 8-bit Unicode Braille dot patterns."""
        W_sub = self.bcols * self.bw
        H_sub = self.brows * self.bh
        sub = comp[self.box : self.box + W_sub, self.boy : self.boy + H_sub]
        # Sample 2x4 sub-grid centers directly (blazing fast pure-uint8 lookup)
        sx = np.linspace(0, self.bw - 1, 2).astype(np.int32)
        sy = np.linspace(0, self.bh - 1, 4).astype(np.int32)
        blocks = sub.reshape(self.bcols, self.bw, self.brows, self.bh, 3)
        sub_pts = blocks[:, sx, :, :, :][:, :, :, sy, :].max(axis=4)  # (bcols, 2, brows, 4)
        # Also sample 1px neighbor to catch thin 1px drones reliably
        sx2 = np.clip(sx + max(1, self.bw // 4), 0, self.bw - 1)
        sy2 = np.clip(sy + max(1, self.bh // 8), 0, self.bh - 1)
        sub_pts = np.maximum(sub_pts, blocks[:, sx2, :, :, :][:, :, :, sy2, :].max(axis=4))

        thr = 26
        mask = (
            ((sub_pts[:, 0, :, 0] > thr).astype(np.int32) << 0)
            | ((sub_pts[:, 0, :, 1] > thr).astype(np.int32) << 1)
            | ((sub_pts[:, 0, :, 2] > thr).astype(np.int32) << 2)
            | ((sub_pts[:, 1, :, 0] > thr).astype(np.int32) << 3)
            | ((sub_pts[:, 1, :, 1] > thr).astype(np.int32) << 4)
            | ((sub_pts[:, 1, :, 2] > thr).astype(np.int32) << 5)
            | ((sub_pts[:, 0, :, 3] > thr).astype(np.int32) << 6)
            | ((sub_pts[:, 1, :, 3] > thr).astype(np.int32) << 7)
        )

        cell_rgb = self._cell_sample(
            comp, self.bcols, self.brows, self.bw, self.bh, self.box, self.boy
        )
        vivid = np.clip(cell_rgb * 1.25, 0, 255)
        return self._blit_cells(
            mask,
            vivid,
            self.braille_atlas,
            self.bcols,
            self.brows,
            self.bw,
            self.bh,
            self.box,
            self.boy,
        )

    def render_matrix(self, comp, dt, t):
        """Matrix falling code rain that locks directly onto the portrait / formation."""
        if dt > 0.0:
            self.m_head += self.m_speed * dt
            wrap = self.m_head - self.m_len > self.rows + 2
            if np.any(wrap):
                cnt = int(wrap.sum())
                self.m_head[wrap] = self.rng.uniform(-self.rows * 0.6, -2.0, cnt)
                self.m_speed[wrap] = self.rng.uniform(10.0, 26.0, cnt)
                self.m_len[wrap] = self.rng.uniform(7.0, 20.0, cnt)
            self.m_flip_acc += dt
            if self.m_flip_acc >= 0.06:
                self.m_flip_acc = 0.0
                flips = self.rng.random((self.cols, self.rows)) < 0.07
                if np.any(flips):
                    self.m_chars[flips] = self.rng.integers(
                        1, len(self.MATRIX_CHARS), int(flips.sum())
                    )

        row_idx = np.arange(self.rows, dtype=np.float32)[None, :]
        dist = self.m_head[:, None] - row_idx
        in_tail = (dist >= 0.0) & (dist <= self.m_len[:, None])
        rain_bri = np.where(in_tail, np.clip(1.0 - dist / self.m_len[:, None], 0.0, 1.0) ** 1.4, 0.0)
        is_head = (dist >= 0.0) & (dist < 1.25)

        cell_rgb = self._cell_sample(comp, self.cols, self.rows, self.cw, self.ch, self.ox, self.oy)
        lum = (
            cell_rgb[:, :, 0] * 0.299 + cell_rgb[:, :, 1] * 0.587 + cell_rgb[:, :, 2] * 0.114
        ) / 255.0

        rain_rgb = np.zeros((self.cols, self.rows, 3), dtype=np.float32)
        rain_rgb[:, :, 0] = np.where(is_head, 220.0, 15.0 * rain_bri)
        rain_rgb[:, :, 1] = np.where(is_head, 255.0, 195.0 * rain_bri)
        rain_rgb[:, :, 2] = np.where(is_head, 225.0, 65.0 * rain_bri)

        lock = np.clip((lum - 0.03) * 1.85, 0.0, 1.0)[:, :, None]
        port_rgb = np.clip(
            cell_rgb * 0.65
            + np.array([45.0, 255.0, 130.0], np.float32)[None, None, :]
            * (lum[:, :, None] ** 0.62)
            * 0.90,
            0.0,
            255.0,
        )
        hot = np.clip((lum - 0.62) * 2.8, 0.0, 1.0)[:, :, None]
        port_rgb = np.clip(port_rgb + hot * 160.0, 0.0, 255.0)

        final_rgb = np.maximum(rain_rgb * 0.58, port_rgb * lock)
        active = (rain_bri > 0.05) | (lum > 0.035)
        char_idx = np.where(active, np.maximum(self.m_chars, 1), 0)
        return self._blit_cells(
            char_idx,
            final_rgb,
            self.matrix_atlas,
            self.cols,
            self.rows,
            self.cw,
            self.ch,
            self.ox,
            self.oy,
        )

    def render_crt(self, comp, t, beat_pulse=0.0):
        """Zero-float Cyberpunk CRT ASCII: RGB chromatic aberration, scanlines & glitch slices."""
        base = self.render_ascii(comp)
        shift = max(2, int(round(self.W / 320 + beat_pulse * 4.0)))
        out = self._crt_out
        out.fill(0)
        # Zero-copy slice RGB chromatic split
        out[:-shift, :, 0] = base[shift:, :, 0]
        out[:, :, 1] = base[:, :, 1]
        out[shift:, :, 2] = base[:-shift, :, 2]

        # Periodic glitch slice horizontal displacement
        glitch_wave = math.sin(t * 7.3) * math.sin(t * 19.7)
        if glitch_wave > 0.72 or beat_pulse > 0.60:
            n_slices = 4 if beat_pulse > 0.60 else 2
            for _ in range(n_slices):
                y0 = int(self.rng.integers(0, max(1, self.H - 40)))
                sh = int(self.rng.integers(6, max(10, self.H // 28)))
                dx = int(self.rng.integers(-self.W // 35, self.W // 35))
                if dx != 0:
                    out[:, y0 : y0 + sh, :] = np.roll(out[:, y0 : y0 + sh, :], dx, axis=0)

        # Subtle in-place uint8 CRT scanlines (every 3rd row dimmed to ~68% so glyphs stay vivid)
        scan_row = out[:, ::3, :]
        scan_row[:] = (scan_row >> 1) + (scan_row >> 2)
        return out


# ----------------------------------------------------------------------------
# The Main Show Engine
# ----------------------------------------------------------------------------
class Show:
    def __init__(self, pg, W, H, photo_entries, args, audio_energy=None):
        self.pg, self.W, self.H, self.args = pg, W, H, args
        self.U = min(W, H * 9.0 / 16.0)
        self.photo_entries = photo_entries  # list of (path, PIL.Image)
        self.photo_idx = 0
        self.audio_energy = audio_energy

        self.color_mode = args.color
        self.style = args.style
        self.reflection_on = not args.no_reflection
        self.equalizer_on = args.equalizer or (args.style != "drones")
        self.card_on = args.card or bool(args.handle)
        self.interact_on = True

        # Music-reactive beat state
        self.beat_on = bool(audio_energy and audio_energy.available)
        self.beat_sensitivity = float(np.clip(args.beat_sensitivity, 0.1, 3.0))
        init_val = audio_energy.init_p90 if (audio_energy and audio_energy.available) else 0.65
        self.beat_hist = collections.deque([init_val] * 60, maxlen=180)
        self.last_beat_t = -10.0
        self.last_pulse = 0.0

        # Interactive 3D camera orbit & mouse physics
        self.user_yaw = 0.0
        self.user_pitch = 0.0
        self.user_zoom = 1.0
        self.mouse_pos = None  # (mx, my) in window coords
        self.mouse_active = False

        # Live timeline jump / morph override / pending drone count
        self.morph_override = None  # (P_start, target_phase_idx, t_start)
        self.pending_count = None
        self.hud_notice = ""
        self.hud_notice_until = 0.0

        # Timeline phase table
        self._build_timeline()

        # RNG streams (deterministic per seed)
        self.rng = np.random.default_rng(args.seed)
        self.fw = Fireworks(W, H, np.random.default_rng(args.seed + 1), self.U)
        self.meteors = Meteors(W, H, np.random.default_rng(args.seed + 2))
        self.ascii = ASCIIRenderer(W, H, np.random.default_rng(args.seed + 3))

        # Reusable rendering buffers & surfaces (zero per-frame multi-MB allocations)
        self.rad = max(1, int(round(self.U / 720.0 * 1.15)))
        self.dots = np.zeros((W, H, 3), np.uint8)
        self.fwb = np.zeros((W, H, 3), np.uint8)
        self.comp = np.zeros((W, H, 3), np.uint8)
        self.trail_d = np.zeros((W, H, 3), np.uint8)
        self.trail_f = np.zeros((W, H, 3), np.uint8)
        self._tmp = np.empty((W, H, 3), np.uint8)
        self.ambient_audio = AudioEnergy(None)

        if pg:
            self.layer_surf = pg.Surface((W, H))
            self.out_surf = pg.Surface((W, H))
            self.card_surf = pg.Surface((W, H), pg.SRCALPHA)
            self.eq_h = max(24, int(H * 0.14) + 16)
            self.eq_surf = pg.Surface((W, self.eq_h), pg.SRCALPHA)
            fp_sans = find_font_path(mono=False)
            fp_mono = find_font_path(mono=True)
            s_main = max(16, int(self.U * 0.038))
            s_sub = max(12, int(self.U * 0.022))
            self.card_fonts = {
                False: (
                    pg.font.Font(fp_sans, s_main) if fp_sans else pg.font.SysFont(None, s_main + 2),
                    pg.font.Font(fp_sans, s_sub) if fp_sans else pg.font.SysFont(None, s_sub + 2),
                ),
                True: (
                    pg.font.Font(fp_mono, s_main) if fp_mono else pg.font.SysFont(None, s_main + 2),
                    pg.font.Font(fp_mono, s_sub) if fp_mono else pg.font.SysFont(None, s_sub + 2),
                ),
            }
        else:
            self.layer_surf = None
            self.out_surf = None
            self.card_surf = None
            self.eq_surf = None
            self.card_fonts = None

        self.dark_cut_used = 16.0
        self._build_formations(args.drones)
        self._make_background()

    def _build_timeline(self):
        base = QUICK_PHASE_DUR if getattr(self.args, "quick", False) else DEFAULT_PHASE_DUR
        self.phase_dur = dict(base)
        if not self.args.text:
            self.phase_dur["text"] = 0.0
        self.active_phases = [p for p in PHASES if p == "portrait" or self.phase_dur[p] > 0.0]
        self.t0 = {}
        acc = 0.0
        for p in PHASES:
            self.t0[p] = acc
            if p != "portrait":
                acc += self.phase_dur[p]
        self.portrait_morph_dur = 2.4 if getattr(self.args, "quick", False) else 3.2
        self.portrait_formed_t = self.t0["portrait"] + self.portrait_morph_dur

    def _build_formations(self, target_n):
        """Build all portraits + 3D formations + per-morph delays/arcs for exact N drones."""
        rng = np.random.default_rng(self.args.seed)
        self.target_n = int(np.clip(target_n, 2000, 25000))

        # Build every photo in photo_entries (supports multi-photo morphing!)
        self.portraits = []
        base_spacing = 0.01
        for idx, (_p, pil_im) in enumerate(self.photo_entries):
            pts, rgb_p, tv, eflag, spacing, dc_used = build_portrait(
                pil_im, self.target_n, self.args, rng
            )
            if idx == 0:
                self.dark_cut_used = dc_used
                base_spacing = spacing
            # Optional small drone caption under portrait (when --caption given, or --text)
            cap_text = self.args.text if self.args.text else None
            if cap_text and idx == 0:
                tp = text_points(cap_text, spacing, y_center=float(pts[:, 1].min()) - 0.075)
                if len(tp) > 0:
                    # Allocate caption cleanly while preserving exact N if single photo, or append
                    pass  # Standalone text formation handles --text; keep exact N across all photos!
            order = assign_indices(pts)
            pts = pts[order]
            rgb_p = rgb_p[order]
            tv = tv[order]
            eflag = eflag[order]
            ynorm = (pts[:, 1].max() - pts[:, 1]) / (float(np.ptp(pts[:, 1])) + 1e-6)
            bri = np.clip(0.45 + 0.55 * tv + 0.25 * eflag, 0.0, 1.35).astype(np.float32)
            self.portraits.append(
                {
                    "pts": pts,
                    "rgb": rgb_p,
                    "tv": tv,
                    "ynorm": ynorm.astype(np.float32),
                    "bri": bri,
                    "col": palette_points(rgb_p, tv, ynorm, self.color_mode),
                }
            )

        N = self.target_n
        self.N = N
        self.face = self.portraits[0]["pts"]
        self.face_col = self.portraits[0]["col"]
        self.face_bri = self.portraits[0]["bri"]

        # 3D Formations
        self.sph = gen_sphere(N)
        self.heart = gen_heart(N, rng)
        self.star = gen_star(N, rng)
        self.helix = gen_helix(N, rng)
        self.torus, self.torus_nrm = gen_torus(N, rng)
        self.wordmark = (
            text_formation(N, self.args.text, rng) if self.args.text else self.torus.copy()
        )

        # Ground & Vortex
        self.ground = np.stack(
            [
                rng.uniform(-0.55, 0.55, N),
                np.full(N, -0.78) + rng.uniform(0.0, 0.02, N),
                rng.uniform(-0.25, 0.45, N),
            ],
            axis=1,
        ).astype(np.float32)
        d = rng.normal(size=(N, 3))
        d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-8
        v0 = d * (rng.random((N, 1)) ** (1.0 / 3.0)) * np.array([0.52, 0.48, 0.36])
        self.v_r = np.hypot(v0[:, 0], v0[:, 2]).astype(np.float32)
        self.v_th = np.arctan2(v0[:, 2], v0[:, 0]).astype(np.float32)
        self.v_y = v0[:, 1].astype(np.float32)
        self.phase = rng.uniform(0.0, 2.0 * np.pi, N).astype(np.float32)

        # Per-morph delay & arc arrays derived from target Y-ordering
        targets_map = {
            "launch": self.ground,
            "sphere": self.sph,
            "heart": self.heart,
            "star": self.star,
            "helix": self.helix,
            "torus": self.torus,
            "text": self.wordmark,
            "portrait": self.face,
        }
        arc_scale = {
            "launch": 0.05,
            "sphere": 0.16,
            "heart": 0.16,
            "star": 0.16,
            "helix": 0.17,
            "torus": 0.17,
            "text": 0.15,
            "portrait": 0.22,
        }
        self.delays = {}
        self.arcs = {}
        for name, arr in targets_map.items():
            if name == "launch":
                self.delays[name] = rng.random(N).astype(np.float32)
            else:
                yn = (arr[:, 1].max() - arr[:, 1]) / (float(np.ptp(arr[:, 1])) + 1e-6)
                self.delays[name] = (0.72 * yn + 0.28 * rng.random(N)).astype(np.float32)
            self.arcs[name] = (rng.normal(size=(N, 3)) * arc_scale[name]).astype(np.float32)

        # Swarm & formation accent colors
        hue = rng.random(N)
        self.swarm_col = hsv_to_rgb(hue, 0.42, 1.0)
        self.swarm_col[rng.random(N) < 0.38] = np.array([0.80, 0.90, 1.0], np.float32)
        self.heart_col = np.tile(np.array([1.0, 0.28, 0.56], np.float32), (N, 1))
        self.heart_col += rng.normal(0.0, 0.06, (N, 3)).astype(np.float32)
        self.heart_col = np.clip(self.heart_col, 0.0, 1.0)
        self.star_col = np.tile(np.array([1.0, 0.88, 0.42], np.float32), (N, 1))
        self.helix_col = hsv_to_rgb(
            (self.helix[:, 1] - self.helix[:, 1].min()) / (float(np.ptp(self.helix[:, 1])) + 1e-6) * 0.45 + 0.48,
            0.72,
            1.0,
        )
        self.torus_col = hsv_to_rgb(
            (np.arctan2(self.torus[:, 2], self.torus[:, 0]) / (2.0 * np.pi)) % 1.0,
            0.55,
            1.0,
        )
        self.text_col = np.tile(np.array([0.75, 0.88, 1.0], np.float32), (N, 1))

    def set_color_mode(self, mode):
        if mode not in COLOR_MODES:
            return
        self.color_mode = mode
        for p in self.portraits:
            p["col"] = palette_points(p["rgb"], p["tv"], p["ynorm"], mode)
        self.face_col = self.portraits[0]["col"]

    def set_drone_count(self, n):
        clamped = int(np.clip(n, 2000, 15000))
        if clamped != self.N:
            self.pending_count = clamped

    def apply_pending_count(self):
        if self.pending_count is not None:
            target = self.pending_count
            self.pending_count = None
            try:
                self._build_formations(target)
                self.morph_override = None
                self.trail_d[:] = 0
            except Exception as e:
                print(f"[!] drone count rebuild failed ({e}); keeping {self.N}")

    def phase_at(self, t):
        """Return (phase_name, phase_index_in_PHASES, local_t, dur)."""
        for idx, p in enumerate(PHASES):
            dur = self.phase_dur[p]
            if p == "portrait":
                return p, idx, max(0.0, t - self.t0[p]), dur
            if dur > 0.0 and t < self.t0[p] + dur:
                return p, idx, max(0.0, t - self.t0[p]), dur
        return "portrait", len(PHASES) - 1, max(0.0, t - self.t0["portrait"]), 9999.0

    def jump_to(self, phase_index, t_now):
        """Smoothly morph from current positions into target phase (keys 1-9)."""
        if phase_index < 0 or phase_index >= len(PHASES):
            return t_now
        phase_name = PHASES[phase_index]
        if phase_name == "text" and self.phase_dur["text"] <= 0.0:
            self.hud_notice = "Key 8 (Wordmark) off — run with --text \"YOUR TEXT\""
            self.hud_notice_until = time.monotonic() + 3.0
            return t_now

        if self.pending_count is not None:
            self.apply_pending_count()

        if phase_name == "launch":
            self.morph_override = None
            self.fw.reset()
            self.meteors.reset()
            self.trail_d[:] = 0
            self.trail_f[:] = 0
            return 0.0

        P_now, _ = self.positions_and_shade(t_now)
        self.morph_override = (P_now.copy(), phase_index, t_now)
        return t_now

    # ---- Background, Moon, Aurora LUT, Skyline & Haze -----------------------
    def _make_background(self):
        pg, W, H, rng = self.pg, self.W, self.H, self.rng
        y = np.linspace(0.0, 1.0, H, dtype=np.float32)[None, :, None]
        top = np.array([3.0, 5.0, 15.0])
        mid = np.array([9.0, 10.0, 28.0])
        low = np.array([34.0, 15.0, 58.0])
        g = np.where(
            y < 0.58,
            top + (mid - top) * (y / 0.58),
            mid + (low - mid) * np.clip((y - 0.58) / 0.42, 0.0, 1.0) ** 1.5,
        )
        bg = np.broadcast_to(g, (W, H, 3)).astype(np.float32).copy()
        xx = np.linspace(-1.0, 1.0, W, dtype=np.float32)[:, None, None]
        yy = np.linspace(-1.0, 1.0, H, dtype=np.float32)[None, :, None]
        bg *= 1.0 - 0.34 * np.clip(xx ** 2 + yy ** 2 - 0.4, 0.0, 1.0)

        # Glowing Moon (crescent or full, seeded) baked into background
        mx = float(rng.uniform(0.68, 0.88)) * W
        my = float(rng.uniform(0.09, 0.19)) * H
        mr = max(10.0, self.U * 0.044)
        gx, gy = np.mgrid[0:W, 0:H].astype(np.float32)
        dist_m = np.hypot(gx - mx, gy - my)
        # Atmospheric halo
        halo = np.exp(-((dist_m / (mr * 3.4)) ** 2)) * 42.0 + np.exp(-((dist_m / (mr * 1.6)) ** 2)) * 55.0
        bg[:, :, 0] += halo * 0.85
        bg[:, :, 1] += halo * 0.90
        bg[:, :, 2] += halo * 1.05
        # Moon disc (with optional crescent cutout)
        disc = np.clip((mr - dist_m) * 0.9 + 0.5, 0.0, 1.0)
        if rng.random() < 0.65:
            cut_d = np.hypot(gx - (mx - mr * 0.44), gy - (my - mr * 0.16))
            disc *= np.clip((cut_d - mr * 0.88) * 0.9 + 0.5, 0.0, 1.0)
        bg[:, :, 0] = np.clip(bg[:, :, 0] + disc * 238.0, 0, 255)
        bg[:, :, 1] = np.clip(bg[:, :, 1] + disc * 240.0, 0, 255)
        bg[:, :, 2] = np.clip(bg[:, :, 2] + disc * 252.0, 0, 255)

        self.bg_arr = np.clip(bg, 0, 255).astype(np.uint8)
        self.bg = pg.surfarray.make_surface(self.bg_arr) if pg else None

        # Precompute Aurora LUT in pygame (aw, ah, 3) layout (axis 0 = X, axis 1 = Y!)
        aw, ah = max(12, W // 16), max(12, H // 16)
        self.aurora_w, self.aurora_h = aw, ah
        ay = np.linspace(0.0, 1.0, ah, dtype=np.float32)[None, :]
        # Smooth aurora curtain concentrated in top 46% of the sky
        curtain = np.exp(-(((ay - 0.22) / 0.14) ** 2))
        c_teal = np.array([15.0, 225.0, 175.0], np.float32)
        c_green = np.array([45.0, 245.0, 120.0], np.float32)
        c_mag = np.array([185.0, 55.0, 235.0], np.float32)
        band_col = np.where(
            ay[:, :, None] < 0.22,
            c_mag + (c_teal - c_mag) * np.clip(ay[:, :, None] / 0.22, 0.0, 1.0),
            c_teal + (c_green - c_teal) * np.clip((ay[:, :, None] - 0.22) / 0.25, 0.0, 1.0),
        )
        self.aurora_lut = np.broadcast_to(band_col * curtain[:, :, None], (aw, ah, 3)).astype(
            np.float32
        ).copy()

        # City Skyline + Ground Haze (water horizon at 86% height when reflection enabled)
        self.water_y = int(H * 0.86)
        self.skyline_ref = self._build_skyline(self.water_y, rng) if pg else None
        self.skyline_flat = self._build_skyline(int(H * 0.965), rng) if pg else None
        self.haze_h = max(12, int(H * 0.13))
        if pg:
            haze = pg.Surface((W, self.haze_h), pg.SRCALPHA)
            for hy_i in range(self.haze_h):
                f = hy_i / max(self.haze_h - 1, 1)
                a = int(52 * (f ** 1.6))
                pg.draw.line(haze, (55, 42, 95, a), (0, hy_i), (W, hy_i))
            self.haze = haze
        else:
            self.haze = None

        # Stars
        n_stars = max(40, int(W * H / 5200))
        self.stars = np.stack(
            [rng.uniform(2, W - 2, n_stars), rng.uniform(2, H * 0.74, n_stars)], axis=1
        ).astype(np.int32)
        self.star_b = rng.uniform(25.0, 128.0, n_stars).astype(np.float32)
        self.stars_t = rng.uniform(0.0, 6.28, n_stars).astype(np.float32)

    def _build_skyline(self, base, rng):
        pg, W, H = self.pg, self.W, self.H
        sky = pg.Surface((W, H), pg.SRCALPHA)
        x = 0
        while x < W:
            bw = int(rng.uniform(0.032, 0.085) * W)
            bh = int(rng.uniform(0.015, 0.062) * H)
            pg.draw.rect(sky, (3, 4, 10, 255), (x, base - bh, bw, bh + 3))
            step_y = max(5, int(H * 0.008))
            step_x = max(5, int(W * 0.011))
            ws = max(1, W // 380)
            for wy in range(base - bh + 5, base - 3, step_y):
                for wx in range(x + 4, x + bw - 4, step_x):
                    if rng.random() < 0.14:
                        wc = (255, 205, 130, 195) if rng.random() < 0.78 else (120, 220, 255, 175)
                        pg.draw.rect(sky, wc, (wx, wy, ws, ws))
            x += bw + int(rng.uniform(0.0, 0.009) * W)
        # Thin dark quay line right at water edge
        pg.draw.rect(sky, (3, 4, 10, 255), (0, base, W, max(3, int(H * 0.008))))
        return sky

    # ---- Formation Motion Evaluators ----------------------------------------
    def _rot_y_tilt(self, p, angle, tilt=0.22):
        ca, sa = math.cos(angle), math.sin(angle)
        ct, st = math.cos(tilt), math.sin(tilt)
        x = p[:, 0] * ca + p[:, 2] * sa
        z = -p[:, 0] * sa + p[:, 2] * ca
        y = p[:, 1]
        y2, z2 = y * ct - z * st, y * st + z * ct
        return np.stack([x, y2, z2], axis=1)

    def _eval_formation(self, phase, t):
        """Return (positions (N,3), shade (N,) or None) for a single phase at time t."""
        if phase == "launch":
            return self.ground, None
        if phase == "vortex":
            om = 0.58 / (0.22 + self.v_r)
            th = self.v_th + om * t
            c = np.array([0.11 * math.sin(0.5 * t), 0.05 * math.sin(0.37 * t) + 0.04, 0.0], np.float32)
            P = np.stack(
                [self.v_r * np.cos(th), self.v_y + 0.04 * np.sin(1.7 * t + self.phase), self.v_r * np.sin(th)],
                axis=1,
            ) + c
            return P.astype(np.float32), None
        if phase == "sphere":
            R = 0.365 * (1.0 + 0.015 * math.sin(2.2 * t))
            P = self._rot_y_tilt(self.sph, 0.78 * t, 0.32) * R + np.array([0.0, 0.05, 0.0], np.float32)
            return P.astype(np.float32), None
        if phase == "heart":
            beat = 1.0 + 0.048 * (math.sin(3.4 * t) ** 4)
            # Graceful 3D presentation sway (keeps the iconic heart silhouette facing viewer!)
            P = self._rot_y_tilt(self.heart, 0.45 * math.sin(0.85 * t), 0.10) * beat + np.array(
                [0.0, 0.05, 0.0], np.float32
            )
            return P.astype(np.float32), None
        if phase == "star":
            P = self._rot_y_tilt(self.star, 0.85 * t, 0.18 * math.sin(0.7 * t)) + np.array([0.0, 0.05, 0.0], np.float32)
            return P.astype(np.float32), None
        if phase == "helix":
            P = self._rot_y_tilt(self.helix, 1.05 * t, 0.20) + np.array([0.0, 0.04, 0.0], np.float32)
            return P.astype(np.float32), None
        if phase == "torus":
            # Classic tumbling 3D shaded donut (dual-axis rotation + Lambertian lighting)
            a, b = 0.95 * t, 0.55 * t
            ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)

            def rot(v):
                # Rotate around X then Z
                y1 = v[:, 1] * ca - v[:, 2] * sa
                z1 = v[:, 1] * sa + v[:, 2] * ca
                x2 = v[:, 0] * cb - y1 * sb
                y2 = v[:, 0] * sb + y1 * cb
                return np.stack([x2, y2, z1], axis=1)

            P = rot(self.torus) + np.array([0.0, 0.05, 0.0], np.float32)
            nrm = rot(self.torus_nrm)
            light = np.array([0.45, 0.58, -0.68], np.float32)
            shade = np.clip(0.28 + 0.95 * np.maximum(0.0, nrm @ light), 0.25, 1.25).astype(np.float32)
            return P.astype(np.float32), shade
        if phase == "text":
            P = self._rot_y_tilt(self.wordmark, 0.16 * math.sin(1.1 * t), 0.05)
            return P.astype(np.float32), None
        # portrait (with optional multi-photo slideshow morphing!)
        if len(self.portraits) > 1 and t > self.portrait_formed_t + 5.5:
            cycle_t = t - (self.portrait_formed_t + 5.5)
            seg = 7.0
            i0 = int(cycle_t // seg) % len(self.portraits)
            i1 = (i0 + 1) % len(self.portraits)
            loc = cycle_t % seg
            if loc < 2.2:
                u = loc / 2.2
                P, e = self.blend(
                    self.portraits[i0]["pts"],
                    self.portraits[i1]["pts"],
                    u,
                    self.delays["portrait"],
                    self.arcs["portrait"],
                    0.62,
                )
                self.face_col = (
                    self.portraits[i0]["col"]
                    + (self.portraits[i1]["col"] - self.portraits[i0]["col"]) * e[:, None]
                )
                self.face_bri = (
                    self.portraits[i0]["bri"]
                    + (self.portraits[i1]["bri"] - self.portraits[i0]["bri"]) * e
                )
                return P, None
            self.face_col = self.portraits[i1]["col"]
            self.face_bri = self.portraits[i1]["bri"]
            P_base = self.portraits[i1]["pts"]
        else:
            self.face_col = self.portraits[0]["col"]
            self.face_bri = self.portraits[0]["bri"]
            P_base = self.portraits[0]["pts"]
        wobble = 0.0015 * np.stack(
            [np.sin(2.0 * t + self.phase), np.cos(2.3 * t + self.phase * 2.0), np.zeros(self.N)],
            axis=1,
        )
        return (P_base + wobble).astype(np.float32), None

    @staticmethod
    def blend(A, B, u, delay, arc, span=0.60):
        e = sstep((u - delay * span) / max(1.0 - span, 1e-4))
        return (A + (B - A) * e[:, None] + arc * np.sin(np.pi * e)[:, None]).astype(np.float32), e

    def _prev_active_phase(self, phase):
        idx = self.active_phases.index(phase)
        return self.active_phases[max(0, idx - 1)]

    def positions_and_shade(self, t):
        """Return (P (N,3), torus_shade or None) and resolve live morph overrides."""
        # Handle active live jump morph (0.9 s smooth morph)
        if self.morph_override is not None:
            P_start, tgt_idx, t_start = self.morph_override
            tgt_name = PHASES[tgt_idx]
            u = (t - t_start) / 0.90
            tgt_t = self.t0[tgt_name] + (
                self.portrait_morph_dur if tgt_name == "portrait" else 0.50 * self.phase_dur[tgt_name]
            )
            P_tgt, shade = self._eval_formation(tgt_name, tgt_t)
            if u < 1.0:
                P, _ = self.blend(
                    P_start,
                    P_tgt,
                    u,
                    self.delays.get(tgt_name, self.delays["portrait"]),
                    self.arcs.get(tgt_name, self.arcs["portrait"]),
                    0.55,
                )
                return P, shade
            # Jump complete — caller advances clock cleanly on next tick
            return P_tgt, shade

        phase, _idx, local_t, dur = self.phase_at(t)
        if phase == "launch":
            P_v, _ = self._eval_formation("vortex", t)
            P, _ = self.blend(self.ground, P_v, local_t / max(dur, 1e-4), self.delays["launch"], self.arcs["launch"], 0.70)
            return P, None
        if phase == "vortex":
            return self._eval_formation("vortex", t)
        if phase == "portrait":
            prev_p = self._prev_active_phase("portrait")
            if local_t < self.portrait_morph_dur:
                P_prev, _ = self._eval_formation(prev_p, t)
                P_cur, _ = self._eval_formation("portrait", t)
                P, _ = self.blend(
                    P_prev,
                    P_cur,
                    local_t / self.portrait_morph_dur,
                    self.delays["portrait"],
                    self.arcs["portrait"],
                    0.64,
                )
                return P, None
            return self._eval_formation("portrait", t)

        # Intermediate formations: 50% morph-in, 50% showcase hold
        morph_w = 0.50 * dur
        P_cur, shade = self._eval_formation(phase, t)
        if local_t < morph_w:
            prev_p = self._prev_active_phase(phase)
            P_prev, _ = self._eval_formation(prev_p, t)
            P, _ = self.blend(
                P_prev,
                P_cur,
                local_t / max(morph_w, 1e-4),
                self.delays[phase],
                self.arcs[phase],
                0.58,
            )
            return P, shade
        return P_cur, shade

    def finish_jump_if_done(self, t):
        """When a live jump finishes its 0.9 s morph, snap show clock into the phase hold."""
        if self.morph_override is None:
            return t
        _, tgt_idx, t_start = self.morph_override
        if (t - t_start) >= 0.90:
            tgt_name = PHASES[tgt_idx]
            self.morph_override = None
            t_new = self.t0[tgt_name] + (
                self.portrait_morph_dur
                if tgt_name == "portrait"
                else 0.50 * self.phase_dur[tgt_name]
            )
            self.fw.resync(t_new)
            self.meteors.resync(t_new)
            return t_new
        return t

    # ---- Color Blending Across Phases ---------------------------------------
    def _drone_colors(self, t):
        """Smoothly blend formation colors across timeline transitions."""
        phase_col_map = {
            "launch": self.swarm_col,
            "vortex": self.swarm_col,
            "sphere": np.broadcast_to(WARM, (self.N, 3)),
            "heart": self.heart_col,
            "star": self.star_col,
            "helix": self.helix_col,
            "torus": self.torus_col,
            "text": self.text_col,
            "portrait": self.face_col,
        }
        if self.morph_override is not None:
            _, tgt_idx, t_start = self.morph_override
            tgt_name = PHASES[tgt_idx]
            w = float(sstep((t - t_start) / 0.85))
            c_tgt = phase_col_map[tgt_name]
            c = self.swarm_col + (c_tgt - self.swarm_col) * w
            tw = w if tgt_name == "portrait" else 0.0
            return c, tw

        phase, _, local_t, dur = self.phase_at(t)
        if phase in ("launch", "vortex"):
            return self.swarm_col, 0.0
        prev_p = self._prev_active_phase(phase)
        c_prev = phase_col_map[prev_p]
        c_cur = phase_col_map[phase]
        blend_w = self.portrait_morph_dur if phase == "portrait" else 0.55 * dur
        u = float(sstep(local_t / max(blend_w, 1e-4)))
        c = c_prev + (c_cur - c_prev) * u
        tw = u if phase == "portrait" else 0.0
        return c, tw

    # ---- Water Reflection & Equalizer & Profile Card Overlays ---------------
    def _apply_water_reflection(self, out_surf, comp_surf, t):
        """Half-res rippled mirror of the full sky/portrait/fireworks onto waterfront below skyline."""
        pg, W, H = self.pg, self.W, self.H
        wy = self.water_y
        water_h = H - wy
        if water_h < 8:
            return
        # Reflect the full active upper sky (78% of sky height) compressed naturally into harbor strip
        src_h = max(16, int(wy * 0.78))
        src_rect = pg.Rect(0, wy - src_h, W, src_h)
        sub = comp_surf.subsurface(src_rect)
        rw, rh = max(16, W // 2), max(6, water_h // 2)
        flipped = pg.transform.flip(pg.transform.smoothscale(sub, (rw, rh)), False, True)
        arr = pg.surfarray.array3d(flipped).astype(np.uint16)  # (rw, rh, 3)

        ys = np.arange(rh, dtype=np.float32)
        depth = ys / max(rh - 1, 1)
        shifts = np.round(np.sin(ys * 0.72 + t * 4.4) * (1.0 + depth * 3.6)).astype(np.int32)
        xx = np.arange(rw, dtype=np.int32)[:, None]
        rippled = arr[(xx + shifts[None, :]) % rw, np.arange(rh)[None, :]]

        # Bright near-shore shimmer fading smoothly into deep night harbor
        fade = (0.85 * (1.0 - depth * 0.65))[None, :, None]
        scale_rgb = (fade * np.array([165.0, 195.0, 252.0], np.float32)[None, None, :]).astype(np.uint16)
        res = np.minimum((rippled * scale_rgb) >> 8, 255).astype(np.uint8)
        # Subtle deep-indigo harbor gradient + thin luminous horizon glint at row 0
        res[:, :, 2] = np.maximum(res[:, :, 2], (24 * (1.0 - depth * 0.55)).astype(np.uint8)[None, :])
        res[:, 0, :] = np.minimum(res[:, 0, :].astype(np.uint16) + 28, 255).astype(np.uint8)
        ref_small = pg.surfarray.make_surface(res)
        out_surf.blit(pg.transform.smoothscale(ref_small, (W, water_h)), (0, wy))

    def _draw_equalizer(self, surf, t):
        """Animated 16-band glowing ASCII/LED Audio Equalizer along the horizon."""
        pg, W, H = self.pg, self.W, self.H
        spec = (
            self.audio_energy.spectrum_at(t)
            if self.audio_energy is not None
            else self.ambient_audio.spectrum_at(t)
        )
        n_bars = len(spec)
        bar_area_w = int(W * 0.72)
        x0 = (W - bar_area_w) // 2
        gap = max(4, bar_area_w // (n_bars * 5))
        bw = max(4, (bar_area_w - gap * (n_bars - 1)) // n_bars)
        max_h = self.eq_h - 10
        base_y = (self.water_y - 4) if (self.reflection_on and self.style == "drones") else (H - 12)

        eq_s = self.eq_surf
        eq_s.fill((0, 0, 0, 0))
        seg_h = max(3, max_h // 12)
        n_max_seg = max(1, max_h // (seg_h + 2))
        for i, val in enumerate(spec):
            bh = int(val * max_h)
            bx = x0 + i * (bw + gap)
            n_seg = max(1, bh // (seg_h + 2))
            for s in range(n_seg):
                sy = self.eq_h - 4 - (s + 1) * (seg_h + 2)
                frac = s / n_max_seg
                if self.style == "matrix" or self.color_mode == "matrix":
                    col = (int(40 + 180 * frac), 255, int(90 + 120 * frac), 180)
                elif self.style == "crt" or self.color_mode == "cyber":
                    col = (int(30 + 225 * frac), int(230 - 140 * frac), 255, 185)
                else:
                    col = (int(80 + 175 * frac), int(210 - 40 * frac), int(255 - 120 * frac), 170)
                pg.draw.rect(eq_s, col, (bx, sy, bw, seg_h))
        surf.blit(eq_s, (0, base_y - self.eq_h + 4))

    def _draw_profile_card(self, surf, t):
        """Sleek holographic avatar ring + glowing @handle & tagline overlay."""
        if t < self.portrait_formed_t - 0.5:
            return
        alpha_f = float(sstep((t - (self.portrait_formed_t - 0.5)) / 1.4))
        if alpha_f <= 0.01:
            return
        pg, W, H, U = self.pg, self.W, self.H, self.U
        ov = self.card_surf
        ov.fill((0, 0, 0, 0))
        cx = int(W * 0.5)
        cy = int(H * (0.415 if self.reflection_on and self.style == "drones" else 0.44))
        rad = min(int(U * 0.46), int(H * 0.345))

        if self.style == "matrix" or self.color_mode == "matrix":
            ac1, ac2 = (60, 255, 130), (190, 255, 210)
        elif self.color_mode == "cyber" or self.style == "crt":
            ac1, ac2 = (40, 235, 255), (255, 65, 195)
        elif self.color_mode == "gold":
            ac1, ac2 = (255, 205, 85), (255, 240, 175)
        else:
            ac1, ac2 = (100, 215, 255), (255, 195, 145)

        pg.draw.circle(ov, (*ac1, int(75 * alpha_f)), (cx, cy), rad + 6, 2)
        pg.draw.circle(ov, (*ac1, int(175 * alpha_f)), (cx, cy), rad, 2)

        rect = pg.Rect(cx - rad - 12, cy - rad - 12, (rad + 12) * 2, (rad + 12) * 2)
        rot = t * 0.75
        for k in range(3):
            a0 = rot + k * (2.0 * math.pi / 3.0)
            pg.draw.arc(ov, (*ac2, int(215 * alpha_f)), rect, a0, a0 + 0.65, 3)

        pad = int(min(W, H) * 0.04)
        arm = int(min(W, H) * 0.045)
        ca = (*ac1, int(145 * alpha_f))
        for rx, ry, dx, dy in (
            (pad, pad, 1, 1),
            (W - pad, pad, -1, 1),
            (pad, H - pad, 1, -1),
            (W - pad, H - pad, -1, -1),
        ):
            pg.draw.line(ov, ca, (rx, ry), (rx + dx * arm, ry), 2)
            pg.draw.line(ov, ca, (rx, ry), (rx, ry + dy * arm), 2)

        handle = self.args.handle or self.args.text or "@PROFILE"
        tagline = self.args.tagline or f"{self.style.upper()}  •  {self.color_mode.upper()}"
        f_main, f_sub = self.card_fonts[self.style != "drones"]
        t1 = f_main.render(handle, True, (*ac2, int(245 * alpha_f)))
        t2 = f_sub.render(tagline, True, (*ac1, int(200 * alpha_f)))

        pill_w = max(t1.get_width(), t2.get_width()) + 44
        pill_h = t1.get_height() + t2.get_height() + 20
        py = min(H - pill_h - 16, cy + rad + 20)
        pill_rect = pg.Rect(cx - pill_w // 2, py, pill_w, pill_h)
        pg.draw.rect(ov, (6, 10, 22, int(165 * alpha_f)), pill_rect, border_radius=14)
        pg.draw.rect(ov, (*ac1, int(175 * alpha_f)), pill_rect, width=1, border_radius=14)
        ov.blit(t1, (cx - t1.get_width() // 2, py + 8))
        ov.blit(t2, (cx - t2.get_width() // 2, py + 10 + t1.get_height()))
        surf.blit(ov, (0, 0))

    # ---- Core Frame Array Computation (shared by Pygame & Terminal modes!) ---
    def render_particles_array(self, t, scaled_dt):
        """Compute composited particle/drone/firework/star array (W, H, 3) uint8 + beat_pulse."""
        W, H, U = self.W, self.H, self.U
        P, torus_shade = self.positions_and_shade(t)

        # Beat-reactive audio pulse & beat firework triggers
        beat_pulse = 0.0
        if self.beat_on and self.audio_energy and self.audio_energy.available:
            lvl = self.audio_energy.env_at(t)
            self.beat_hist.append(lvl)
            thr90 = float(np.percentile(np.asarray(self.beat_hist, dtype=np.float32), 90))
            beat_pulse = float(np.clip((lvl - 0.50) * self.beat_sensitivity, 0.0, 1.0))
            if (lvl * self.beat_sensitivity > max(thr90, 0.25)) and (t - self.last_beat_t > 1.2):
                self.fw.trigger_random()
                self.last_beat_t = t
        self.last_pulse = beat_pulse

        # Camera sway + interactive user 3D orbit & zoom
        sway = float(sstep((t - self.t0["portrait"] - 1.2) / 3.8))
        yaw = (
            0.16 * math.sin(0.55 * (t - self.t0["portrait"])) * sway
            + 0.05 * math.sin(0.4 * t)
            + self.user_yaw
        )
        pitch = 0.04 * math.sin(0.43 * t) * sway + self.user_pitch
        cy_, sy_ = math.cos(yaw), math.sin(yaw)
        cp_, sp_ = math.cos(pitch), math.sin(pitch)
        x = P[:, 0] * cy_ + P[:, 2] * sy_
        z = -P[:, 0] * sy_ + P[:, 2] * cy_
        y = P[:, 1] * cp_ - z * sp_
        z = P[:, 1] * sp_ + z * cp_
        cam_d = CAM_D / max(self.user_zoom, 0.5)
        k = cam_d / np.maximum(cam_d + z, 0.25)
        center_y = 0.435 if (self.reflection_on and self.style == "drones") else 0.47
        sx = W * 0.5 + x * k * U
        sy = H * center_y - y * k * U

        # Interactive mouse magnetic swirl / repulsion wave!
        mouse_boost = None
        if self.interact_on and self.mouse_active and self.mouse_pos is not None:
            mx, my = self.mouse_pos
            dx = sx - mx
            dy = sy - my
            dist = np.hypot(dx, dy) + 1e-3
            rad_m = U * 0.16
            near = dist < rad_m
            if np.any(near):
                f = (1.0 - dist[near] / rad_m) ** 2
                push = rad_m * 0.38 * f
                # Radial push + swirling vortex tangent
                nx, ny = dx[near] / dist[near], dy[near] / dist[near]
                sx[near] += (nx * 0.72 - ny * 0.68) * push
                sy[near] += (ny * 0.72 + nx * 0.68) * push
                mouse_boost = np.zeros(self.N, dtype=np.float32)
                mouse_boost[near] = f

        # Drone color + brightness
        c, tw = self._drone_colors(t)
        bri = 1.0 + (self.face_bri - 1.0) * tw
        if torus_shade is not None:
            bri = bri * torus_shade
        bri = bri * (0.86 + 0.14 * np.sin(t * 6.0 + self.phase * 3.0))
        bri = bri * (1.0 - 0.38 * np.clip((z + 0.4) / 0.8, 0.0, 1.0))
        if beat_pulse > 0.0:
            bri = bri * (1.0 + 0.38 * beat_pulse)
        if mouse_boost is not None:
            bri = bri * (1.0 + 0.65 * mouse_boost)

        launch_fade = float(np.clip(t / 0.55, 0.0, 1.0))
        if t > self.portrait_formed_t:
            wy = 0.75 - ((t - self.portrait_formed_t) % 5.5) * 0.42
            bri = bri * (1.0 + 0.32 * np.exp(-(((P[:, 1] - wy) / 0.09) ** 2)))
        col = np.clip(c * bri[:, None] * 255.0 * launch_fade, 0, 255).astype(np.uint8)

        # Far-to-near depth sorting & stamping (in-place pre-allocated buffers)
        ix, iy = sx.astype(np.int32), sy.astype(np.int32)
        r = self.rad
        ok = (ix > r) & (ix < W - r - 1) & (iy > r) & (iy < H - r - 1)
        order = np.argsort(-z[ok])
        self.dots.fill(0)
        stamp(self.dots, ix[ok][order], iy[ok][order], col[ok][order], r, overwrite=True)

        # Fireworks + Shooting stars + Twinkling stars
        self.fw.update(t, scaled_dt, formed_t=self.portrait_formed_t)
        self.meteors.update(t, scaled_dt)
        self.fwb.fill(0)
        self.fw.draw(self.fwb, r)
        self.meteors.draw(self.fwb, r)
        tw_s = (0.55 + 0.45 * np.sin(t * 2.0 + self.stars_t)) * self.star_b
        sc = np.stack([tw_s, tw_s, tw_s * 1.12], axis=1).clip(0, 255).astype(np.uint8)
        self.fwb[self.stars[:, 0], self.stars[:, 1]] = np.maximum(
            self.fwb[self.stars[:, 0], self.stars[:, 1]], sc
        )

        # Fast SIMD in-place bitshift trail decay (0.75x drones, 0.875x fireworks) + max composite
        np.right_shift(self.trail_d, 1, out=self._tmp)
        np.right_shift(self.trail_d, 2, out=self.trail_d)
        np.add(self.trail_d, self._tmp, out=self.trail_d)
        np.maximum(self.trail_d, self.dots, out=self.trail_d)

        np.right_shift(self.trail_f, 3, out=self._tmp)
        np.subtract(self.trail_f, self._tmp, out=self.trail_f)
        np.maximum(self.trail_f, self.fwb, out=self.trail_f)

        np.maximum(self.trail_d, self.trail_f, out=self.comp)
        return self.comp, beat_pulse

    def render(self, t, scaled_dt):
        """Render a complete composited pygame.Surface for frame at (t, scaled_dt)."""
        pg, W, H = self.pg, self.W, self.H
        comp, beat_pulse = self.render_particles_array(t, scaled_dt)

        # --- Trending ASCII Visual Styles ------------------------------------
        if self.style != "drones":
            if self.style == "ascii":
                styled = self.ascii.render_ascii(comp)
            elif self.style == "braille":
                styled = self.ascii.render_braille(comp)
            elif self.style == "matrix":
                styled = self.ascii.render_matrix(comp, scaled_dt, t)
            else:  # crt
                styled = self.ascii.render_crt(comp, t, beat_pulse)

            layer = self.layer_surf
            pg.surfarray.blit_array(layer, styled)
            out = self.out_surf
            if self.style == "matrix":
                out.fill((1, 7, 3))
            elif self.style == "crt":
                out.fill((5, 3, 12))
            else:
                out.fill((3, 5, 11))
            out.blit(layer, (0, 0), special_flags=pg.BLEND_RGB_ADD)
            # Fast single-pass soft phosphor bloom (multiply gain on tiny surface BEFORE upscale!)
            sm = pg.transform.smoothscale(layer, (max(2, W // 8), max(2, H // 8)))
            sm.fill((125, 125, 125), special_flags=pg.BLEND_RGB_MULT)
            out.blit(pg.transform.smoothscale(sm, (W, H)), (0, 0), special_flags=pg.BLEND_RGB_ADD)

            if self.equalizer_on:
                self._draw_equalizer(out, t)
            if self.card_on:
                self._draw_profile_card(out, t)
            return out

        # --- Classic + Upgraded Night-Sky Drone Show Style -------------------
        layer = self.layer_surf
        pg.surfarray.blit_array(layer, comp)
        out = self.out_surf
        out.blit(self.bg, (0, 0))

        # Aurora Borealis (pre-portrait phases, fades cleanly during portrait morph)
        aurora_alpha = float(1.0 - sstep((t - self.t0["portrait"] - 0.6) / 1.5))
        if aurora_alpha > 0.01:
            aw, ah = self.aurora_w, self.aurora_h
            xs = np.arange(aw, dtype=np.float32)
            row_shift = np.round(
                (np.sin(xs * 0.35 + t * 0.75) * 3.2 + np.sin(xs * 0.16 - t * 0.45) * 2.5)
            ).astype(np.int32)
            cols_i = np.arange(aw)[:, None]
            rows_i = (np.arange(ah)[None, :] + row_shift[:, None]) % ah
            band = self.aurora_lut[cols_i, rows_i]
            shimmer = (0.72 + 0.28 * np.sin(xs * 0.28 + t * 1.1))[:, None, None]
            band = np.clip(band * shimmer * (0.28 * aurora_alpha), 0, 255).astype(np.uint8)
            aur_s = pg.transform.smoothscale(pg.surfarray.make_surface(band), (W, H))
            out.blit(aur_s, (0, 0), special_flags=pg.BLEND_RGB_ADD)

        # Drones + Fireworks + Dual-pass Bloom (gain applied BEFORE upscale -> 36x fewer mults!)
        out.blit(layer, (0, 0), special_flags=pg.BLEND_RGB_ADD)
        for div, gain in ((6, 120), (14, 145)):
            sm = pg.transform.smoothscale(layer, (max(2, W // div), max(2, H // div)))
            sm.fill((gain, gain, gain), special_flags=pg.BLEND_RGB_MULT)
            out.blit(pg.transform.smoothscale(sm, (W, H)), (0, 0), special_flags=pg.BLEND_RGB_ADD)

        # Water Reflection + City Skyline + Ground Haze
        if self.reflection_on:
            self._apply_water_reflection(out, out, t)
            out.blit(self.skyline_ref, (0, 0))
            out.blit(self.haze, (0, self.water_y - self.haze_h))
        else:
            out.blit(self.skyline_flat, (0, 0))
            out.blit(self.haze, (0, int(H * 0.965) - self.haze_h))

        if self.equalizer_on:
            self._draw_equalizer(out, t)
        if self.card_on:
            self._draw_profile_card(out, t)
        return out


# ----------------------------------------------------------------------------
# Live HUD Overlay
# ----------------------------------------------------------------------------
class HUD:
    def __init__(self, pg):
        self.pg = pg
        fp = find_font_path(mono=True)
        self.font = pg.font.Font(fp, 14) if fp else pg.font.SysFont(None, 16)
        self.enabled = True
        self.last_input_t = time.monotonic()
        self.last_render_t = 0.0
        self.cached_surf = None
        self.dts = collections.deque(maxlen=30)

    def bump(self):
        self.last_input_t = time.monotonic()

    def draw(self, screen, show, t, speed, dt_real, rebuilding=False):
        if dt_real > 0.0:
            self.dts.append(dt_real)
        if not self.enabled and not rebuilding:
            return
        now = time.monotonic()
        idle = now - self.last_input_t
        if not rebuilding and idle > 6.5 and now > show.hud_notice_until:
            return
        alpha = 255
        if not rebuilding and idle > 5.0 and now > show.hud_notice_until:
            alpha = int(np.clip((6.5 - idle) / 1.5, 0.0, 1.0) * 255)
        if alpha <= 2:
            return

        if rebuilding or self.cached_surf is None or (now - self.last_render_t) >= 0.22:
            self.last_render_t = now
            fps = 1.0 / (sum(self.dts) / len(self.dts)) if self.dts else 60.0
            phase, pidx, _, _ = show.phase_at(t)
            dc_txt = (
                f"auto({show.dark_cut_used:.0f})"
                if show.args.dark_cut is None
                else f"{show.dark_cut_used:.0f}"
            )
            txt_tag = "8 text" if show.phase_dur["text"] > 0 else "8 text(off)"
            lines = [
                f"Phase: {PHASE_LABELS[phase]} ({pidx + 1}/{len(PHASES)})   Style: {show.style.upper()}   Color: {show.color_mode.upper()}",
                f"Drones: {show.N}"
                + (f" -> {show.pending_count} (pending)" if show.pending_count else "")
                + f"   FPS: {fps:.0f}   Speed: {speed:.2f}x   Beat: {'ON' if show.beat_on else 'OFF'}   DarkCut: {dc_txt}",
                f"Keys: [V] style  [TAB] color  [ [ / ] ] speed  [0] 1x  [+/-] drones  [M] beat  [W] water  [P] card  [E] eq",
                f"Jump: [1-7, {txt_tag}, 9 portrait]  [Drag] 3D orbit  [I] mouse wave  [C] center  [H] hud  [SPC/R/F/S/ESC]",
            ]
            if rebuilding:
                lines.insert(0, ">>> REBUILDING FORMATIONS FOR NEW DRONE COUNT... <<<")
            elif now < show.hud_notice_until and show.hud_notice:
                lines.append(f"Notice: {show.hud_notice}")

            rendered = [self.font.render(ln, True, (225, 240, 255)) for ln in lines]
            mw = max(s.get_width() for s in rendered) + 22
            mh = sum(s.get_height() + 4 for s in rendered) + 16
            panel = self.pg.Surface((mw, mh), self.pg.SRCALPHA)
            self.pg.draw.rect(panel, (5, 9, 22, 185), panel.get_rect(), border_radius=8)
            self.pg.draw.rect(panel, (75, 165, 235, 140), panel.get_rect(), width=1, border_radius=8)
            y = 8
            for s in rendered:
                panel.blit(s, (11, y))
                y += s.get_height() + 4
            self.cached_surf = panel

        surf = self.cached_surf.copy()
        surf.set_alpha(alpha)
        screen.blit(surf, (12, 12))


# ----------------------------------------------------------------------------
# Live 24-Bit Truecolor Terminal Mode (--terminal) & ASCII Snapshot Export
# ----------------------------------------------------------------------------
def frame_to_ansi_braille(comp, term_cols, term_rows):
    """Convert (W, H, 3) uint8 buffer directly into 24-bit ANSI Truecolor Unicode Braille text."""
    W, H = comp.shape[:2]
    gw, gh = term_cols * 2, term_rows * 4
    xs = np.linspace(0, W - 1, gw).astype(np.int32)
    ys = np.linspace(0, H - 1, gh).astype(np.int32)
    grid = comp[xs[:, None], ys[None, :]]  # (gw, gh, 3)
    lum = (
        grid[:, :, 0].astype(np.float32) * 0.299
        + grid[:, :, 1].astype(np.float32) * 0.587
        + grid[:, :, 2].astype(np.float32) * 0.114
    )
    blocks_l = lum.reshape(term_cols, 2, term_rows, 4)
    blocks_c = grid.reshape(term_cols, 2, term_rows, 4, 3).max(axis=(1, 3))

    bit_map = [
        (0, 0, 0),
        (1, 0, 1),
        (2, 0, 2),
        (3, 1, 0),
        (4, 1, 1),
        (5, 1, 2),
        (6, 0, 3),
        (7, 1, 3),
    ]
    mask = np.zeros((term_cols, term_rows), dtype=np.int32)
    for bit, ix, iy in bit_map:
        mask |= np.where(blocks_l[:, ix, :, iy] > 24.0, 1 << bit, 0)

    lines = []
    for y in range(term_rows):
        parts = []
        for x in range(term_cols):
            m = int(mask[x, y])
            if m == 0:
                parts.append(" ")
            else:
                r, g, b = int(blocks_c[x, y, 0]), int(blocks_c[x, y, 1]), int(blocks_c[x, y, 2])
                parts.append(f"\x1b[38;2;{r};{g};{b}m{chr(0x2800 + m)}")
        lines.append("".join(parts) + "\x1b[0m")
    return "\n".join(lines)


def frame_to_ansi_ascii(comp, term_cols, term_rows, plain=False):
    """Convert (W, H, 3) buffer to ANSI Truecolor or plain-text ASCII ramp."""
    W, H = comp.shape[:2]
    xs = np.linspace(0, W - 1, term_cols).astype(np.int32)
    ys = np.linspace(0, H - 1, term_rows).astype(np.int32)
    grid = comp[xs[:, None], ys[None, :]]  # (cols, rows, 3)
    lum = (
        grid[:, :, 0].astype(np.float32) * 0.299
        + grid[:, :, 1].astype(np.float32) * 0.587
        + grid[:, :, 2].astype(np.float32) * 0.114
    ) / 255.0
    ramp = ASCIIRenderer.RAMP
    n = len(ramp) - 1
    idx = np.clip(np.round((lum ** 0.78) * n).astype(np.int32), 0, n)
    lines = []
    for y in range(term_rows):
        if plain:
            lines.append("".join(ramp[int(idx[x, y])] for x in range(term_cols)))
        else:
            parts = []
            for x in range(term_cols):
                ch = ramp[int(idx[x, y])]
                if ch == " ":
                    parts.append(" ")
                else:
                    r, g, b = int(grid[x, y, 0]), int(grid[x, y, 1]), int(grid[x, y, 2])
                    parts.append(f"\x1b[38;2;{r};{g};{b}m{ch}")
            lines.append("".join(parts) + "\x1b[0m")
    return "\n".join(lines)


def run_terminal(show, args):
    """Live 24-bit Truecolor Braille/ASCII animation directly inside the terminal!"""
    # Enable ANSI virtual terminal sequences on Windows
    if os.name == "nt":
        os.system("")
    sz = shutil.get_terminal_size((100, 32))
    tcols = max(40, min(sz.columns - 1, 140))
    trows = max(18, min(sz.lines - 2, 48))

    t = show.t0.get(args.start_phase, 0.0) if args.start_phase else 0.0
    if args.start_phase == "portrait":
        t = show.portrait_formed_t + 0.5
    fps = min(args.fps, 24)
    dt = 1.0 / fps
    use_braille = args.style != "ascii"

    if args.export_ascii:
        # Render a crisp snapshot at portrait_formed_t + 1.0 and write to file
        snap_t = show.portrait_formed_t + 1.0
        for _ in range(3):
            comp, _ = show.render_particles_array(snap_t, 1.0 / 30.0)
            snap_t += 1.0 / 30.0
        txt = (
            frame_to_ansi_braille(comp, 96, 36)
            if args.export_ascii.lower().endswith(".ans")
            else frame_to_ansi_ascii(comp, 100, 44, plain=True)
        )
        with open(args.export_ascii, "w", encoding="utf-8") as fh:
            fh.write(txt + "\n")
        print(f"Saved ASCII snapshot -> {args.export_ascii}")
        return

    sys.stdout.write("\x1b[2J\x1b[?25l")
    sys.stdout.flush()
    t_end = t + args.duration if args.duration else 9999.0
    try:
        while t < t_end:
            t0_w = time.monotonic()
            comp, _ = show.render_particles_array(t, dt)
            frame_txt = (
                frame_to_ansi_braille(comp, tcols, trows)
                if use_braille
                else frame_to_ansi_ascii(comp, tcols, trows, plain=False)
            )
            phase, _, _, _ = show.phase_at(t)
            footer = f"\x1b[0m  PROFILE ANIMATION TERMINAL  |  Phase: {PHASE_LABELS[phase]}  |  t={t:4.1f}s  |  Ctrl+C quit"
            sys.stdout.write("\x1b[H" + frame_txt + "\n" + footer[:tcols])
            sys.stdout.flush()
            t += dt
            el = time.monotonic() - t0_w
            if el < dt:
                time.sleep(dt - el)
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write("\x1b[0m\x1b[?25h\n")
        sys.stdout.flush()


# ----------------------------------------------------------------------------
# Export Modes (MP4, Animated GIF, Frame Dump) & Live Window
# ----------------------------------------------------------------------------
def _surf_to_rgb_bytes(pg, surf):
    fn = getattr(pg.image, "tobytes", None) or pg.image.tostring
    return fn(surf, "RGB")


def run_export_mp4(show, args, audio):
    ff = find_ffmpeg()
    if not ff:
        sys.exit("Video export needs ffmpeg.  Run:  pip install imageio-ffmpeg  (or install ffmpeg)")
    W, H, fps = show.W, show.H, args.fps
    cmd = [
        ff,
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W}x{H}",
        "-r",
        str(fps),
        "-i",
        "-",
    ]
    if audio:
        cmd += ["-i", audio, "-map", "0:v", "-map", "1:a", "-af", "apad", "-c:a", "aac", "-b:a", "192k"]
    cmd += [
        "-t",
        str(args.duration),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        args.export,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    t_offset = _start_phase_offset(show, args.start_phase)
    show.fw.resync(t_offset)
    show.meteors.resync(t_offset)
    n = max(1, int(args.duration * fps))
    t_wall = time.monotonic()
    for f in range(n):
        surf = show.render(t_offset + f / fps, 1.0 / fps)
        proc.stdin.write(_surf_to_rgb_bytes(show.pg, surf))
        if f % 10 == 0 or f == n - 1:
            el = time.monotonic() - t_wall
            eta = el * (n - f - 1) / max(f + 1, 1)
            print(
                f"\r  frame {f + 1}/{n} ({(f + 1) * 100 // n:3d}%)  Elapsed {fmt_time(el)}  ETA {fmt_time(eta)}   ",
                end="",
                flush=True,
            )
    proc.stdin.close()
    proc.wait()
    print(f"\r  done -> {args.export}  (Elapsed {fmt_time(time.monotonic() - t_wall)})             ")


def run_export_gif(show, args):
    gif_fps = max(5, min(30, args.gif_fps))
    gif_dur = max(1.0, min(15.0, args.gif_duration))
    n = max(1, int(gif_dur * gif_fps))
    t_offset = _start_phase_offset(show, args.start_phase)
    show.fw.resync(t_offset)
    show.meteors.resync(t_offset)

    # Pre-warm trails briefly so frame 0 isn't empty when starting mid-show
    if t_offset > 0.0:
        for k in range(3):
            show.render(t_offset - (3 - k) / gif_fps, 1.0 / gif_fps)

    gif_frames = []
    ref_palette_img = None
    t_wall = time.monotonic()
    for f in range(n):
        surf = show.render(t_offset + f / gif_fps, 1.0 / gif_fps)
        arr = show.pg.surfarray.array3d(surf).transpose(1, 0, 2)  # HxWx3
        pil_f = Image.fromarray(arr, mode="RGB")
        if ref_palette_img is None:
            # Build a rich shared palette from a bright mid-formation sample or first frame
            q = pil_f.quantize(colors=256, method=Image.Quantize.MEDIANCUT)
            ref_palette_img = q
        else:
            q = pil_f.quantize(palette=ref_palette_img, dither=Image.Dither.FLOYDSTEINBERG)
        gif_frames.append(q)
        if f % 5 == 0 or f == n - 1:
            el = time.monotonic() - t_wall
            eta = el * (n - f - 1) / max(f + 1, 1)
            print(
                f"\r  GIF frame {f + 1}/{n} ({(f + 1) * 100 // n:3d}%)  Elapsed {fmt_time(el)}  ETA {fmt_time(eta)}   ",
                end="",
                flush=True,
            )

    gif_frames[0].save(
        args.export,
        save_all=True,
        append_images=gif_frames[1:],
        loop=0,
        duration=int(round(1000.0 / gif_fps)),
        optimize=False,
    )
    sz_mb = os.path.getsize(args.export) / (1024.0 * 1024.0)
    print(f"\r  done -> {args.export} ({sz_mb:.2f} MB, Elapsed {fmt_time(time.monotonic() - t_wall)})       ")


def run_export_frames(show, args):
    os.makedirs(args.export_frames_dir, exist_ok=True)
    fps = args.fps
    t_offset = _start_phase_offset(show, args.start_phase)
    show.fw.resync(t_offset)
    show.meteors.resync(t_offset)
    n = max(1, int(args.duration * fps))
    for f in range(n):
        surf = show.render(t_offset + f / fps, 1.0 / fps)
        out_p = os.path.join(args.export_frames_dir, f"frame_{f:04d}.png")
        show.pg.image.save(surf, out_p)
    print(f"Saved {n} frames -> {args.export_frames_dir}")


def _start_phase_offset(show, phase_name):
    if not phase_name or phase_name not in PHASES:
        return 0.0
    if phase_name == "launch":
        return 0.0
    if phase_name == "portrait":
        return show.portrait_formed_t + 0.8
    if phase_name == "text" and show.phase_dur["text"] <= 0.0:
        return show.t0["portrait"]
    return show.t0[phase_name] + 0.58 * show.phase_dur[phase_name]


def run_live(pg, show, args, audio):
    W, H = show.W, show.H
    screen = pg.display.set_mode((W, H), pg.SCALED | pg.RESIZABLE)
    pg.display.set_caption(
        "Profile Animation Studio  -  V style | TAB color | 1-9 jump | H HUD | Drag 3D | ESC quit"
    )
    clock = pg.time.Clock()
    hud = HUD(pg)

    music = False
    if audio:
        try:
            pg.mixer.init()
            pg.mixer.music.load(audio)
            pg.mixer.music.play(-1)
            music = True
        except Exception as e:
            print(f"[!] could not play audio: {e}")

    t = _start_phase_offset(show, args.start_phase)
    show.fw.resync(t)
    show.meteors.resync(t)
    speed = 1.0
    paused = False
    shot = 0
    dragging = False
    last_drag = (0, 0)
    prev_phase = show.phase_at(t)[0]

    num_keys = {
        pg.K_1: 0,
        pg.K_2: 1,
        pg.K_3: 2,
        pg.K_4: 3,
        pg.K_5: 4,
        pg.K_6: 5,
        pg.K_7: 6,
        pg.K_8: 7,
        pg.K_9: 8,
    }

    while True:
        dt_real = min(clock.tick(60) / 1000.0, 0.05)
        for e in pg.event.get():
            if e.type == pg.QUIT or (e.type == pg.KEYDOWN and e.key == pg.K_ESCAPE):
                return
            if e.type == pg.MOUSEBUTTONDOWN:
                if e.button == 1:
                    dragging = True
                    last_drag = e.pos
                elif e.button == 4:  # wheel up
                    show.user_zoom = float(np.clip(show.user_zoom * 1.08, 0.65, 1.9))
                elif e.button == 5:  # wheel down
                    show.user_zoom = float(np.clip(show.user_zoom / 1.08, 0.65, 1.9))
            elif e.type == pg.MOUSEBUTTONUP:
                if e.button == 1:
                    dragging = False
            elif e.type == pg.MOUSEMOTION:
                show.mouse_pos = e.pos
                show.mouse_active = True
                if dragging:
                    dx = e.pos[0] - last_drag[0]
                    dy = e.pos[1] - last_drag[1]
                    last_drag = e.pos
                    show.user_yaw += dx * 0.0065
                    show.user_pitch = float(np.clip(show.user_pitch + dy * 0.0055, -0.85, 0.85))
            elif e.type == pg.MOUSEWHEEL:
                show.user_zoom = float(np.clip(show.user_zoom * (1.08 ** e.y), 0.65, 1.9))
            elif e.type == pg.KEYDOWN:
                hud.bump()
                k = e.key
                if k == pg.K_SPACE:
                    paused = not paused
                    if music:
                        (pg.mixer.music.pause if paused else pg.mixer.music.unpause)()
                elif k == pg.K_r:
                    t = 0.0
                    show.morph_override = None
                    show.pending_count = None
                    show.user_yaw = 0.0
                    show.user_pitch = 0.0
                    show.user_zoom = 1.0
                    show.fw.reset()
                    show.meteors.reset()
                    show.ascii.reset_matrix()
                    show.trail_d[:] = 0
                    show.trail_f[:] = 0
                    if music:
                        pg.mixer.music.play(-1)
                elif k == pg.K_f:
                    pg.display.toggle_fullscreen()
                elif k == pg.K_s:
                    name = os.path.join(HERE, f"screenshot_{shot:02d}.png")
                    pg.image.save(screen, name)
                    shot += 1
                    print("saved", name)
                elif k == pg.K_h:
                    hud.enabled = not hud.enabled
                elif k == pg.K_v:
                    idx = (VISUAL_STYLES.index(show.style) + 1) % len(VISUAL_STYLES)
                    show.style = VISUAL_STYLES[idx]
                    show.equalizer_on = show.args.equalizer or (show.style != "drones")
                elif k == pg.K_TAB:
                    idx = (COLOR_MODES.index(show.color_mode) + 1) % len(COLOR_MODES)
                    show.set_color_mode(COLOR_MODES[idx])
                elif k in (pg.K_LEFTBRACKET, pg.K_DOWN):
                    speed = float(np.clip(round((speed - 0.25) * 4) / 4, 0.25, 2.0))
                elif k in (pg.K_RIGHTBRACKET, pg.K_UP):
                    speed = float(np.clip(round((speed + 0.25) * 4) / 4, 0.25, 2.0))
                elif k == pg.K_0:
                    speed = 1.0
                elif k in (pg.K_EQUALS, pg.K_PLUS, pg.K_KP_PLUS):
                    base_n = show.pending_count if show.pending_count else show.N
                    show.set_drone_count(base_n + 1000)
                elif k in (pg.K_MINUS, pg.K_KP_MINUS):
                    base_n = show.pending_count if show.pending_count else show.N
                    show.set_drone_count(base_n - 1000)
                elif k == pg.K_m:
                    if show.audio_energy and show.audio_energy.available:
                        show.beat_on = not show.beat_on
                    else:
                        show.hud_notice = "No audio track detected for beat-reactive mode"
                        show.hud_notice_until = time.monotonic() + 2.5
                elif k == pg.K_w:
                    show.reflection_on = not show.reflection_on
                elif k == pg.K_p:
                    show.card_on = not show.card_on
                elif k == pg.K_e:
                    show.equalizer_on = not show.equalizer_on
                elif k == pg.K_i:
                    show.interact_on = not show.interact_on
                elif k == pg.K_c:
                    show.user_yaw = 0.0
                    show.user_pitch = 0.0
                    show.user_zoom = 1.0
                elif k in num_keys:
                    if show.pending_count is not None:
                        hud.draw(screen, show, t, speed, dt_real, rebuilding=True)
                        pg.display.flip()
                    t = show.jump_to(num_keys[k], t)

        scaled_dt = 0.0 if paused else dt_real * speed
        if not paused:
            t += scaled_dt
            t = show.finish_jump_if_done(t)
            cur_phase = show.phase_at(t)[0]
            if cur_phase != prev_phase and show.pending_count is not None:
                hud.draw(screen, show, t, speed, dt_real, rebuilding=True)
                pg.display.flip()
                show.apply_pending_count()
            prev_phase = cur_phase

            if args.loop and t > args.loop_after:
                t = 0.0
                show.morph_override = None
                show.fw.reset()
                show.meteors.reset()
                show.trail_d[:] = 0
                show.trail_f[:] = 0

        surf = show.render(t, scaled_dt)
        screen.blit(surf, (0, 0))
        hud.draw(screen, show, t, speed, dt_real)
        pg.display.flip()


# ----------------------------------------------------------------------------
# CLI Entry Point
# ----------------------------------------------------------------------------
def build_arg_parser(cfg):
    ap = argparse.ArgumentParser(
        description="Profile Animation Studio — 3D Drone Light Show + Trending ASCII Engine"
    )
    ap.add_argument("--photo", help="primary photo path (default: newest image in folder)")
    ap.add_argument("--photos", nargs="+", help="multiple photos for seamless morphing slideshow")
    ap.add_argument("--slideshow", action="store_true", help="morph across all photos in folder & samples/")
    ap.add_argument("--drones", type=int, default=cfg["drones"], help="drone count (2000-25000)")
    ap.add_argument(
        "--style",
        choices=VISUAL_STYLES,
        default=cfg["style"],
        help="visual render style: drones | ascii | braille | matrix | crt",
    )
    ap.add_argument(
        "--color",
        choices=COLOR_MODES,
        default=cfg["color"],
        help="portrait color palette",
    )
    ap.add_argument("--export", metavar="OUT.mp4|OUT.gif", help="export to MP4 video or animated GIF")
    ap.add_argument("--duration", type=float, default=36.0, help="seconds to render for MP4/terminal (default 36)")
    ap.add_argument("--fps", type=int, default=30, help="frames per second for MP4/terminal")
    ap.add_argument("--gif-fps", type=int, default=15, help="frames per second for GIF export (default 15)")
    ap.add_argument("--gif-duration", type=float, default=10.0, help="seconds for GIF export (max 15, overrides --duration)")
    ap.add_argument("--size", type=parse_size, default=None, help="WxH or preset: 720p, 1080p, square, vertical, reel, github")
    ap.add_argument("--text", help='3D drone wordmark formation before portrait, e.g. --text "VASANTHI"')
    ap.add_argument("--handle", help='social handle for holographic Profile Card overlay, e.g. --handle "@yourname"')
    ap.add_argument("--tagline", help='subtitle under handle on Profile Card overlay')
    ap.add_argument("--card", action="store_true", default=cfg["card"], help="show holographic avatar ring & Profile Card")
    ap.add_argument("--bg", choices=["auto", "ai", "keep"], default="auto", help="background removal mode")
    ap.add_argument(
        "--dark-cut",
        type=float,
        default=None if cfg["dark_cut"] == "auto" else float(cfg["dark_cut"]),
        help="%% of darkest pixels left empty (0-60). Default: auto-tuned per photo",
    )
    ap.add_argument("--invert", action="store_true", help="invert luminance (bright background / dark subject)")
    ap.add_argument("--music", help="audio file to play & sync beats")
    ap.add_argument("--no-music", action="store_true", default=(not cfg["music_on"]), help="disable music & beat mode")
    ap.add_argument("--beat-sensitivity", type=float, default=cfg["beat_sensitivity"], help="beat pulse sensitivity (0.1-3.0)")
    ap.add_argument("--no-reflection", action="store_true", default=(not cfg["reflection"]), help="disable skyline water reflection")
    ap.add_argument("--equalizer", action="store_true", default=cfg["equalizer"], help="show glowing audio equalizer bars")
    ap.add_argument("--quick", action="store_true", help="faster formation pacing (great for short Reels/GIFs)")
    ap.add_argument("--terminal", action="store_true", help="run live 24-bit Truecolor Braille/ASCII mode in terminal!")
    ap.add_argument("--export-ascii", metavar="OUT.txt|OUT.ans", help="save portrait as plain-text ASCII (.txt) or ANSI Braille (.ans)")
    ap.add_argument("--loop", action="store_true", help="restart automatically (live mode)")
    ap.add_argument("--loop-after", type=float, default=48.0)
    ap.add_argument("--seed", type=int, default=7, help="deterministic RNG seed")
    ap.add_argument("--write-config", action="store_true", help="save current CLI settings to drone_show.ini and exit")
    ap.add_argument("--start-phase", choices=PHASES, default=None, help="jump straight to a phase (useful for GIFs/previews)")
    ap.add_argument("--export-frames-dir", default=None, help=argparse.SUPPRESS)
    return ap


def main():
    cfg = load_config()
    ap = build_arg_parser(cfg)
    args = ap.parse_args()

    if args.beat_sensitivity < 0.1 or args.beat_sensitivity > 3.0:
        clamped = float(np.clip(args.beat_sensitivity, 0.1, 3.0))
        print(f"[!] beat-sensitivity clamped to {clamped:.2f}")
        args.beat_sensitivity = clamped

    if args.write_config:
        new_cfg = {
            "color": args.color,
            "style": args.style,
            "drones": int(np.clip(args.drones, 2000, 25000)),
            "window_aspect": cfg["window_aspect"],
            "beat_sensitivity": args.beat_sensitivity,
            "music_on": not args.no_music,
            "dark_cut": "auto" if args.dark_cut is None else args.dark_cut,
            "reflection": not args.no_reflection,
            "equalizer": args.equalizer,
            "card": args.card,
        }
        save_config(new_cfg)
        print(f"Saved default settings -> {CONFIG_PATH}")
        return

    # Photo discovery + corrupt-photo fallback
    multi = bool(args.photos or args.slideshow)
    candidates = find_photo_candidates(args.photo, args.photos, slideshow=args.slideshow)
    if args.photos and not args.photo:
        # Honor explicit --photos order first
        photo_entries = load_valid_photos(candidates, multi=True)
        # Keep only the requested --photos if they decoded
        req_abs = {os.path.abspath(p) for p in args.photos}
        req_loaded = [e for e in photo_entries if e[0] in req_abs]
        if req_loaded:
            photo_entries = req_loaded
    else:
        photo_entries = load_valid_photos(candidates, multi=multi)
    if len(photo_entries) > 6:
        photo_entries = photo_entries[:6]

    audio = None if args.no_music else find_audio(args.music)
    audio_energy = AudioEnergy(audio) if audio else None

    # Terminal / ASCII text snapshot mode (works with zero GUI window!)
    if args.terminal or args.export_ascii:
        W, H = args.size if args.size else (480, 320)
        W, H = W // 2 * 2, H // 2 * 2
        show = Show(None, W, H, photo_entries, args, audio_energy=audio_energy)
        run_terminal(show, args)
        return

    headless = bool(args.export or args.export_frames_dir)
    if headless:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        os.environ["SDL_AUDIODRIVER"] = "dummy"
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    try:
        import pygame as pg
    except ImportError:
        sys.exit("pygame is missing.  Run:  pip install pygame")
    pg.init()

    is_gif = bool(args.export and args.export.lower().endswith(".gif"))
    aspect = cfg["window_aspect"]
    if args.size:
        W, H = args.size
    elif args.export:
        W, H = (1080, 1920) if not is_gif else (480, 270)
    else:
        try:
            dh = pg.display.get_desktop_sizes()[0][1]
        except Exception:
            dh = 1000
        H = min(1280, int(dh * 0.86))
        if aspect > 1.0:
            H = min(H, 720)
        W = int(H * aspect)

    # Cap GIF width at 480px to keep file size reasonable
    if is_gif and W > 480:
        H = int(round(480.0 * H / W))
        W = 480
    W, H = max(64, W // 2 * 2), max(64, H // 2 * 2)

    if headless:
        pg.display.set_mode((1, 1))

    print("Photos:", ", ".join(os.path.basename(p) for p, _ in photo_entries))
    if audio:
        print("Music:", os.path.basename(audio), "(beat-reactive ON)" if (audio_energy and audio_energy.available) else "")
    show = Show(pg, W, H, photo_entries, args, audio_energy=audio_energy)
    print(f"Drones: {show.N} | Style: {show.style} | Color: {show.color_mode} | Canvas: {W}x{H}")

    if args.export_frames_dir:
        run_export_frames(show, args)
    elif is_gif:
        run_export_gif(show, args)
    elif args.export:
        run_export_mp4(show, args, audio)
    else:
        run_live(pg, show, args, audio)
    pg.quit()


if __name__ == "__main__":
    main()
