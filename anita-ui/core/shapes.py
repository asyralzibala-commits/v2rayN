"""
Material 3 Expressive shape geometry & supersampled Pillow renderers for Anita VPN v3.0.1.
Geometry helpers are pure stdlib (math) so they can be unit-tested without Pillow.
"""
import math

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None
    ImageDraw = None


def scalloped_polygon_points(
    cx: float,
    cy: float,
    radius: float,
    lobes: int = 10,
    amplitude: float = 0.11,
    angle_deg: float = 0.0,
    steps: int = 360,
):
    """Returns (x, y) points for a smooth scalloped starburst (Material 3 Expressive cookie)."""
    pts = []
    phase = math.radians(angle_deg)
    for i in range(steps):
        theta = (2.0 * math.pi * i) / steps
        r = radius * (1.0 + amplitude * math.cos(lobes * (theta - phase)))
        pts.append((cx + r * math.cos(theta), cy + r * math.sin(theta)))
    return pts


def squircle_points(
    width: float,
    height: float,
    n: float = 3.6,
    steps: int = 240,
    cx: float = None,
    cy: float = None,
):
    """Returns (x, y) points for a smooth superellipse (squircle)."""
    if cx is None:
        cx = width / 2.0
    if cy is None:
        cy = height / 2.0
    rx = width / 2.0
    ry = height / 2.0
    pts = []
    exp = 2.0 / n
    for i in range(steps):
        theta = (2.0 * math.pi * i) / steps
        ct = math.cos(theta)
        st = math.sin(theta)
        x = cx + math.copysign(abs(ct) ** exp, ct) * rx
        y = cy + math.copysign(abs(st) ** exp, st) * ry
        pts.append((x, y))
    return pts


def pinched_pill_points(
    width: float,
    height: float,
    pinch: float = 0.10,
    steps: int = 240,
    cx: float = None,
    cy: float = None,
):
    """Returns (x, y) points for a rounded pinched pill / hourglass silhouette with generous waist."""
    if cx is None:
        cx = width / 2.0
    if cy is None:
        cy = height / 2.0
    rx = width / 2.0
    ry = height / 2.0
    pts = []
    exp = 2.0 / 3.2
    for i in range(steps):
        theta = (2.0 * math.pi * i) / steps
        ct = math.cos(theta)
        st = math.sin(theta)
        # Smooth pinch along top and bottom center (cos(theta) near 0 -> st near +/-1)
        waist = 1.0 - pinch * (st ** 4)
        x = cx + math.copysign(abs(ct) ** exp, ct) * rx
        y = cy + math.copysign(abs(st) ** exp, st) * ry * waist
        pts.append((x, y))
    return pts


def _hex_to_rgba(color: str, alpha: int = 255):
    c = color.lstrip("#")
    if len(c) == 6:
        return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alpha)
    if len(c) == 8:
        return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), int(c[6:8], 16))
    return (255, 208, 0, alpha)


def _require_pil():
    if Image is None or ImageDraw is None:
        raise RuntimeError("Pillow is required to render expressive shapes.")


def render_circle_logo(
    size: int = 132,
    bg_color: str = "#FFD000",
    logo_path: str = None,
    ring_color: str = None,
    scale: int = 3,
    output_scale: int = 1,
):
    """Renders a crisp circular medallion with an optional outer ring and centered bunny logo."""
    _require_pil()
    out_scale = max(1, int(output_scale))
    draw_scale = max(scale, out_scale)
    s = size * draw_scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = 4 * draw_scale
    if ring_color:
        ring_w = 3 * draw_scale
        draw.ellipse((pad, pad, s - pad, s - pad), outline=_hex_to_rgba(ring_color), width=ring_w)
        inner_pad = pad + 5 * draw_scale
    else:
        inner_pad = pad

    draw.ellipse((inner_pad, inner_pad, s - inner_pad, s - inner_pad), fill=_hex_to_rgba(bg_color))

    if logo_path:
        try:
            with Image.open(logo_path) as raw_logo:
                logo = raw_logo.convert("RGBA")
            avail = int((s - 2 * inner_pad) * 0.80)
            logo.thumbnail((avail, avail), Image.Resampling.LANCZOS)
            lx = (s - logo.width) // 2
            ly = (s - logo.height) // 2
            img.alpha_composite(logo, dest=(lx, ly))
        except Exception:
            pass

    target = (size * out_scale, size * out_scale)
    return img if img.size == target else img.resize(target, Image.Resampling.LANCZOS)


def render_squircle(
    width: int = 280,
    height: int = 70,
    fill: str = "#161411",
    border_color: str = "#FFD000",
    border_width: int = 2,
    n: float = 3.8,
    scale: int = 3,
    output_scale: int = 1,
):
    """Renders a supersampled squircle pill with crisp optional border."""
    _require_pil()
    out_scale = max(1, int(output_scale))
    draw_scale = max(scale, out_scale)
    w = width * draw_scale
    h = height * draw_scale
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    bw = max(1, border_width) * draw_scale if border_color else 0
    pad = (bw // 2) + 2 * draw_scale
    if border_color:
        outer_pts = squircle_points(w - 2 * pad, h - 2 * pad, n=n, cx=w / 2.0, cy=h / 2.0)
        draw.polygon(outer_pts, fill=_hex_to_rgba(border_color))
        inner_pad = pad + bw
        inner_pts = squircle_points(w - 2 * inner_pad, h - 2 * inner_pad, n=n, cx=w / 2.0, cy=h / 2.0)
        draw.polygon(inner_pts, fill=_hex_to_rgba(fill))
    else:
        pts = squircle_points(w - 2 * pad, h - 2 * pad, n=n, cx=w / 2.0, cy=h / 2.0)
        draw.polygon(pts, fill=_hex_to_rgba(fill))

    target = (width * out_scale, height * out_scale)
    return img if img.size == target else img.resize(target, Image.Resampling.LANCZOS)


def render_starburst(
    size: int = 188,
    fill: str = "#FFD000",
    lobes: int = 10,
    amplitude: float = 0.105,
    angle_deg: float = 0.0,
    ring_color: str = None,
    ring_width: int = 3,
    scale: int = 3,
    output_scale: int = 1,
):
    """Renders a supersampled scalloped starburst hero button with optional outer ring."""
    _require_pil()
    out_scale = max(1, int(output_scale))
    draw_scale = max(scale, out_scale)
    s = size * draw_scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    cx = s / 2.0
    cy = s / 2.0
    max_r = (s / 2.0) - 4 * draw_scale
    base_r = max_r / (1.0 + amplitude)

    if ring_color:
        outer_pts = scalloped_polygon_points(cx, cy, base_r, lobes=lobes, amplitude=amplitude, angle_deg=angle_deg)
        draw.polygon(outer_pts, fill=_hex_to_rgba(ring_color))
        inner_r = base_r - max(2, ring_width) * draw_scale
        inner_pts = scalloped_polygon_points(cx, cy, inner_r, lobes=lobes, amplitude=amplitude, angle_deg=angle_deg)
        draw.polygon(inner_pts, fill=_hex_to_rgba(fill))
    else:
        pts = scalloped_polygon_points(cx, cy, base_r, lobes=lobes, amplitude=amplitude, angle_deg=angle_deg)
        draw.polygon(pts, fill=_hex_to_rgba(fill))

    target = (size * out_scale, size * out_scale)
    return img if img.size == target else img.resize(target, Image.Resampling.LANCZOS)


def render_pinched_pill(
    width: int = 196,
    height: int = 64,
    fill: str = "#161411",
    border_color: str = "#FFD000",
    border_width: int = 2,
    pinch: float = 0.10,
    scale: int = 3,
    output_scale: int = 1,
):
    """Renders a supersampled pinched-waist hourglass pill button."""
    _require_pil()
    out_scale = max(1, int(output_scale))
    draw_scale = max(scale, out_scale)
    w = width * draw_scale
    h = height * draw_scale
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    bw = max(1, border_width) * draw_scale if border_color else 0
    pad = (bw // 2) + 2 * draw_scale
    if border_color:
        outer_pts = pinched_pill_points(w - 2 * pad, h - 2 * pad, pinch=pinch, cx=w / 2.0, cy=h / 2.0)
        draw.polygon(outer_pts, fill=_hex_to_rgba(border_color))
        inner_pad = pad + bw
        inner_pts = pinched_pill_points(w - 2 * inner_pad, h - 2 * inner_pad, pinch=pinch, cx=w / 2.0, cy=h / 2.0)
        draw.polygon(inner_pts, fill=_hex_to_rgba(fill))
    else:
        pts = pinched_pill_points(w - 2 * pad, h - 2 * pad, pinch=pinch, cx=w / 2.0, cy=h / 2.0)
        draw.polygon(pts, fill=_hex_to_rgba(fill))

    target = (width * out_scale, height * out_scale)
    return img if img.size == target else img.resize(target, Image.Resampling.LANCZOS)
