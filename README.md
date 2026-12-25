# Profile Animation Studio (`ANI.PY`)

**Live Showcase:** [tejapriyan-profile-animation.vercel.app](https://tejapriyan-profile-animation.vercel.app/)

[![CI](https://github.com/TejaPriyan/profile-animation-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/TejaPriyan/profile-animation-studio/actions/workflows/ci.yml)

Turn any portrait or logo into a **3D Night-Sky Drone Light Show** and **Trending ASCII / Braille / Matrix / CRT Glitch Animation** — with live interactive 3D controls, music-reactive beats, water reflections, multi-photo morphing, 24-bit Truecolor terminal mode, and MP4/GIF exports.

---

## Quick Start

```powershell
# 1. Default live Drone Show (auto-detects your newest image in this folder)
python ANI.PY

# 2. Try any of the generated example images in samples/
python ANI.PY --photo samples/cyber_portrait.jpg --color photo --card --handle "@CYBER_DEV"
python ANI.PY --photo samples/astronaut_profile.jpg --style matrix --color matrix --equalizer --card --handle "@ASTRO_SYS"
python ANI.PY --photo samples/cyber_wolf.jpg --style braille --color cyber --equalizer
python ANI.PY --photo samples/cyber_portrait.jpg --style crt --color cyber --equalizer

# 3. Seamless Multi-Photo Morph Slideshow (cycles across all photos & samples/)
python ANI.PY --slideshow --quick

# 4. Add a 3D Drone Wordmark formation before your portrait
python ANI.PY --text "PROFILE" --handle "@TP_OFFICIAL" --card

# 5. Run live 24-bit Truecolor Braille/ASCII directly inside Windows Terminal!
python ANI.PY --terminal --photo samples/cyber_wolf.jpg --start-phase portrait

# 6. Export MP4 video, Animated GIF (for GitHub/Discord/Reels), or ASCII art
python ANI.PY --export show.mp4 --size 1080p
python ANI.PY --export banner.gif --size github --style braille --color cyber --start-phase portrait --gif-duration 6
python ANI.PY --export-ascii portrait.txt --photo samples/cyber_portrait.jpg

# 7. Save your favorite flags as defaults in drone_show.ini
python ANI.PY --style drones --color gold --drones 8000 --write-config
```

---

## Included Features

### 9 Interactive 3D Formations (`1`–`9`)
1. `Launch` — ground takeoff swarm
2. `Vortex` — swirling 3D galactic vortex
3. `Sphere` — rotating Fibonacci sphere
4. `3D Heart` — filled volumetric pillow heart with heartbeat pulse
5. `3D Star` — faceted 5-pointed crystal star
6. `DNA Helix` — twin rotating strands with base-pair rungs
7. `3D Shaded Torus` — classic tumbling Lambertian-shaded 3D donut
8. `3D Wordmark` — full-size curved 3D drone text (enabled with `--text`)
9. `Profile Portrait` — edge-aware 3D depth-relief portrait with rim-light glow (+ automatic multi-photo morphing with `--slideshow` or `--photos`)

### 5 Trending Visual Styles (`--style` / live key `V`)
| Style | Description |
|---|---|
| `drones` | Night-sky 3D drone light show with aurora borealis, shooting stars, moon, skyline haze, 5 firework types (`peony`, `ring`, `willow`, `palm`, splitting `crossette`), dual-pass bloom, and rippled harbor water reflection |
| `ascii` | Vectorized Truecolor density-glyph shader (` .:-=+*#%@`) with phosphor bloom |
| `braille` | High-res 2×4 Unicode Braille dot matrix (`8×` sub-pixel detail) |
| `matrix` | Falling Matrix code rain that locks directly onto your portrait silhouette |
| `crt` | Cyberpunk CRT ASCII with scanlines, RGB chromatic aberration, and beat/timed glitch slices |

### 8 Color Palettes (`--color` / live key `TAB`)
`warm` · `photo` · `white` · `neon` · `ice` · `gold` · `cyber` · `matrix`

### Live Controls
* **Mouse:** Left-drag to **orbit in 3D** · Mouse wheel to **zoom** · Move cursor over the swarm for an interactive **magnetic swirl/repulsion wave**
* **Visuals:** `V` cycle visual style · `TAB` cycle color palette · `W` toggle water reflection · `P` toggle holographic Profile Card · `E` toggle 16-band Audio Equalizer · `I` toggle mouse wave · `C` center/reset 3D camera
* **Playback:** `1`–`9` smooth morph jump to formation · `[` / `]` or `Up` / `Down` speed (`0.25x`–`2.0x`) · `0` reset `1.0x` · `+` / `-` adjust drone count (`2000`–`15000`) · `M` toggle music-reactive beat mode · `H` toggle HUD · `SPACE` pause · `R` restart · `F` fullscreen · `S` screenshot · `ESC` quit

---

## Generated Samples & Examples
* **`samples/`** — High-contrast starter profile images (`cyber_portrait.jpg`, `astronaut_profile.jpg`, `cyber_wolf.jpg`).
* **`examples/`** — Pre-rendered 720p showcase screenshots, animated GIFs (`demo_wolf_braille.gif`, `demo_astronaut_matrix.gif`, `demo_portrait_crt.gif`), HD MP4 (`demo_tp_drones.mp4`), and ASCII/ANSI Braille snapshots.
