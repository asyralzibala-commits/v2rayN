"""
Material 3 Expressive shape geometry & sculpted supersampled Pillow renderers
for Anita VPN (Obsidian & Gold edition).
Geometry helpers are pure stdlib (math) so they can be unit-tested without Pillow.
"""
from collections import deque
import math
import os

try:
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
except ImportError:
    Image = None
    ImageChops = None
    ImageDraw = None
    ImageFilter = None


_LOGO_CACHE = {}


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


def _clamp_u8(val: float) -> int:
    return max(0, min(255, int(round(val))))


def _hex_to_rgba(color: str, alpha: int = 255):
    c = color.lstrip("#")
    if len(c) == 6:
        return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alpha)
    if len(c) == 8:
        return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), int(c[6:8], 16))
    return (255, 208, 0, alpha)


def _mix_rgb(c1, c2, t: float):
    t = max(0.0, min(1.0, t))
    return (
        _clamp_u8(c1[0] + (c2[0] - c1[0]) * t),
        _clamp_u8(c1[1] + (c2[1] - c1[1]) * t),
        _clamp_u8(c1[2] + (c2[2] - c1[2]) * t),
    )


def _scale_rgb(rgb, factor: float):
    return (
        _clamp_u8(rgb[0] * factor),
        _clamp_u8(rgb[1] * factor),
        _clamp_u8(rgb[2] * factor),
    )


def _is_greenish(rgb) -> bool:
    r, g, b = rgb[0], rgb[1], rgb[2]
    return g > r + 20 and g > b + 15


def _is_goldish(rgb) -> bool:
    r, g, b = rgb[0], rgb[1], rgb[2]
    return r >= 200 and g >= 145 and b <= 110


def _build_3stop_lut(c0, c1, c2):
    """Returns a 768-element RGB lookup table interpolating c0 -> c1 -> c2."""
    lut_r = [0] * 256
    lut_g = [0] * 256
    lut_b = [0] * 256
    for i in range(256):
        if i <= 128:
            c = _mix_rgb(c0, c1, i / 128.0)
        else:
            c = _mix_rgb(c1, c2, (i - 128) / 127.0)
        lut_r[i], lut_g[i], lut_b[i] = c
    return lut_r + lut_g + lut_b


def _make_vertical_gradient(w: int, h: int, top_rgb, mid_rgb, bottom_rgb, alpha: int = 255):
    ramp = Image.linear_gradient("L").resize((w, h), Image.Resampling.BILINEAR)
    rgb = ramp.convert("RGB").point(_build_3stop_lut(top_rgb, mid_rgb, bottom_rgb))
    if alpha >= 255:
        return rgb.convert("RGBA")
    rgba = rgb.convert("RGBA")
    rgba.putalpha(alpha)
    return rgba


def _make_diagonal_gradient(w: int, h: int, tl_rgb, mid_rgb, br_rgb):
    side = 64
    buf = bytearray(side * side)
    denom = float(2 * (side - 1))
    idx = 0
    for y in range(side):
        for x in range(side):
            buf[idx] = _clamp_u8(((x + y) / denom) * 255.0)
            idx += 1
    ramp = Image.frombytes("L", (side, side), bytes(buf)).resize((w, h), Image.Resampling.BILINEAR)
    return ramp.convert("RGB").point(_build_3stop_lut(tl_rgb, mid_rgb, br_rgb)).convert("RGBA")


def _make_radial_gradient(size: int, center_rgb, edge_rgb, mid_rgb=None):
    ramp = Image.radial_gradient("L").resize((size, size), Image.Resampling.BILINEAR)
    if mid_rgb is None:
        mid_rgb = _mix_rgb(center_rgb, edge_rgb, 0.48)
    return ramp.convert("RGB").point(_build_3stop_lut(center_rgb, mid_rgb, edge_rgb)).convert("RGBA")


def _apply_edge_fade_mask(alpha_mask, fade_px: int):
    """Guarantees alpha smoothly reaches 0 strictly before canvas borders and corners."""
    w, h = alpha_mask.size
    fade = max(2, int(fade_px))
    env = Image.new("L", (w, h), 255)
    # Linear corner/border clamp on 1D strips for fast C-level multiplication
    rx = bytearray(w)
    for x in range(w):
        d = min(x, w - 1 - x)
        rx[x] = 255 if d >= fade else int((d / float(fade)) * 255)
    ry = bytearray(h)
    for y in range(h):
        d = min(y, h - 1 - y)
        ry[y] = 255 if d >= fade else int((d / float(fade)) * 255)
    row_img = Image.frombytes("L", (w, 1), bytes(rx)).resize((w, h), Image.Resampling.NEAREST)
    col_img = Image.frombytes("L", (1, h), bytes(ry)).resize((w, h), Image.Resampling.NEAREST)
    env = ImageChops.multiply(row_img, col_img)
    return ImageChops.multiply(alpha_mask, env)


def _scale_alpha(img, factor: float):
    r, g, b, a = img.split()
    a = a.point(lambda v: _clamp_u8(v * factor))
    return Image.merge("RGBA", (r, g, b, a))


def _require_pil():
    if Image is None or ImageDraw is None or ImageFilter is None or ImageChops is None:
        raise RuntimeError("Pillow is required to render expressive shapes.")


def _extract_clean_logo(logo_path: str):
    """
    Loads the logo image, strips the bottom wordmark text if separated by a dark gap
    between y=80%..89%, removes ONLY border-connected near-black background pixels
    via BFS flood fill (preserving #484B5D sunglasses/outline), and applies a 1px soft
    anti-aliased edge.
    """
    try:
        mtime_ns = os.stat(logo_path).st_mtime_ns
    except OSError:
        mtime_ns = None
    cache_key = (os.path.abspath(logo_path), mtime_ns)
    if cache_key in _LOGO_CACHE:
        return _LOGO_CACHE[cache_key].copy()

    with Image.open(logo_path) as raw_logo:
        logo = raw_logo.convert("RGBA")

    w, h = logo.size
    rgb_bytes = logo.tobytes()
    stride = 4

    # 1. Detect horizontal near-black gap separating bunny head from bottom text
    crop_bottom = h
    aspect = w / float(h) if h else 1.0
    if 0.80 <= aspect <= 1.25 and h >= 64:
        y_start = int(h * 0.80)
        y_end = int(h * 0.89)
        bright_thresh = max(6, int(w * 0.008))

        def _row_bright_count(row_y: int) -> int:
            offset = row_y * w * stride
            cnt = 0
            for _ in range(w):
                r = rgb_bytes[offset]
                g = rgb_bytes[offset + 1]
                b = rgb_bytes[offset + 2]
                a = rgb_bytes[offset + 3]
                if a >= 20 and max(r, g, b) >= 28:
                    cnt += 1
                offset += stride
            return cnt

        gap_rows = [y for y in range(y_start, min(h, y_end + 1)) if _row_bright_count(y) <= bright_thresh]
        if len(gap_rows) >= 3:
            # Verify there is actual text/content below the gap before cropping it off
            gap_max = gap_rows[-1]
            has_below = any(
                _row_bright_count(y) > bright_thresh * 2
                for y in range(gap_max + 1, min(h, h - 2), max(1, (h - gap_max) // 12))
            )
            if has_below:
                crop_bottom = gap_rows[0]

    if crop_bottom < h:
        logo = logo.crop((0, 0, w, crop_bottom))
        w, h = logo.size
        rgb_bytes = logo.tobytes()

    # 2. Tighten bounding box around the bunny graphic (with tiny padding)
    min_x, min_y, max_x, max_y = w, h, -1, -1
    for y in range(h):
        row_off = y * w * stride
        for x in range(w):
            off = row_off + x * stride
            a = rgb_bytes[off + 3]
            if a >= 20 and max(rgb_bytes[off], rgb_bytes[off + 1], rgb_bytes[off + 2]) >= 28:
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y

    if max_x >= min_x and max_y >= min_y:
        pad = max(2, int(max(max_x - min_x, max_y - min_y) * 0.02))
        box = (
            max(0, min_x - pad),
            max(0, min_y - pad),
            min(w, max_x + 1 + pad),
            min(h, max_y + 1 + pad),
        )
        logo = logo.crop(box)
        w, h = logo.size

    # 3. BFS flood fill from all 4 borders removing ONLY border-connected near-black pixels
    raw = bytearray(logo.tobytes())
    total = w * h
    bg_mask = bytearray(total)  # 1 = removed background
    q = deque()

    def _is_removable(idx: int) -> bool:
        off = idx * 4
        if raw[off + 3] < 16:
            return True
        r, g, b = raw[off], raw[off + 1], raw[off + 2]
        return r < 28 and g < 28 and b < 28

    for x in range(w):
        for idx in (x, (h - 1) * w + x):
            if not bg_mask[idx] and _is_removable(idx):
                bg_mask[idx] = 1
                q.append(idx)
    for y in range(1, h - 1):
        for idx in (y * w, y * w + (w - 1)):
            if not bg_mask[idx] and _is_removable(idx):
                bg_mask[idx] = 1
                q.append(idx)

    while q:
        idx = q.popleft()
        x = idx % w
        y = idx // w
        if x > 0:
            n = idx - 1
            if not bg_mask[n] and _is_removable(n):
                bg_mask[n] = 1
                q.append(n)
        if x + 1 < w:
            n = idx + 1
            if not bg_mask[n] and _is_removable(n):
                bg_mask[n] = 1
                q.append(n)
        if y > 0:
            n = idx - w
            if not bg_mask[n] and _is_removable(n):
                bg_mask[n] = 1
                q.append(n)
        if y + 1 < h:
            n = idx + w
            if not bg_mask[n] and _is_removable(n):
                bg_mask[n] = 1
                q.append(n)

    # 4. Build clean alpha channel with 1px soft anti-aliasing strictly along removed edges
    fg_bytes = bytearray(255 if not bg_mask[i] else 0 for i in range(total))
    fg_mask = Image.frombytes("L", (w, h), bytes(fg_bytes))
    soft_edge = fg_mask.filter(ImageFilter.GaussianBlur(radius=0.85))
    soft_bytes = soft_edge.tobytes()

    for i in range(total):
        off = i * 4
        if bg_mask[i]:
            raw[off + 3] = 0
        else:
            # Only soften pixels directly bordering a removed background pixel
            x = i % w
            y = i // w
            touches_bg = (
                (x > 0 and bg_mask[i - 1])
                or (x + 1 < w and bg_mask[i + 1])
                or (y > 0 and bg_mask[i - w])
                or (y + 1 < h and bg_mask[i + w])
            )
            if touches_bg:
                raw[off + 3] = min(raw[off + 3], soft_bytes[i])

    cleaned = Image.frombytes("RGBA", (w, h), bytes(raw))
    _LOGO_CACHE[cache_key] = cleaned
    return cleaned.copy()


def _make_top_sheen_mask(w: int, h: int, top_alpha: int = 165, fade_end: float = 0.52):
    """Creates a vertical alpha gradient strongest at top and fading cleanly to 0."""
    ramp = Image.linear_gradient("L").resize((w, h), Image.Resampling.BILINEAR)
    end_idx = max(1, int(255 * fade_end))
    lut = [
        _clamp_u8(top_alpha * ((1.0 - i / float(end_idx)) ** 1.6)) if i < end_idx else 0
        for i in range(256)
    ]
    return ramp.point(lut)


def render_circle_logo(
    size: int = 132,
    bg_color: str = "#FFD000",
    logo_path: str = None,
    ring_color: str = None,
    scale: int = 3,
    output_scale: int = 1,
    glow_color: str = None,
):
    """Renders a sculpted Obsidian & Gold circular medallion with ambient glow and clean bunny logo."""
    _require_pil()
    out_scale = max(1, int(output_scale))
    draw_scale = max(scale, out_scale)
    s = size * draw_scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    cx = s / 2.0
    cy = s / 2.0

    # Medallion proportions leaving ~10% outer padding for smooth ambient glow falloff
    r_outer = s * 0.402
    ring_w = max(3.5 * draw_scale, s * 0.036)
    sep_w = max(1.0 * draw_scale, s * 0.008)
    r_inner = r_outer - ring_w - sep_w

    # 1. Soft radial ambient glow behind the medallion
    accent_rgb = _hex_to_rgba(glow_color or ring_color or bg_color)[:3]
    glow_mask = Image.new("L", (s, s), 0)
    gm_draw = ImageDraw.Draw(glow_mask)
    gr_outer = r_outer * 0.96
    gm_draw.ellipse((cx - gr_outer, cy - gr_outer, cx + gr_outer, cy + gr_outer), fill=145)
    glow_blur = max(2.0, s * 0.033)
    glow_mask = glow_mask.filter(ImageFilter.GaussianBlur(radius=glow_blur))
    glow_mask = _apply_edge_fade_mask(glow_mask, max(3, int(s * 0.035)))
    glow_layer = Image.new("RGBA", (s, s), accent_rgb + (0,))
    glow_layer.putalpha(glow_mask)
    img = Image.alpha_composite(img, glow_layer)

    # 2. Subtle grounded contact shadow under the medallion
    shadow_mask = Image.new("L", (s, s), 0)
    sh_off = s * 0.012
    sh_r = r_outer * 0.99
    ImageDraw.Draw(shadow_mask).ellipse(
        (cx - sh_r, cy - sh_r + sh_off, cx + sh_r, cy + sh_r + sh_off), fill=140
    )
    shadow_mask = shadow_mask.filter(ImageFilter.GaussianBlur(radius=max(1.5, s * 0.018)))
    shadow_mask = _apply_edge_fade_mask(shadow_mask, max(2, int(s * 0.025)))
    shadow_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    shadow_layer.putalpha(shadow_mask)
    img = Image.alpha_composite(img, shadow_layer)

    # 3. Crisp multi-layered beveled metallic ring
    if ring_color:
        rc_rgb = _hex_to_rgba(ring_color)[:3]
        if _is_greenish(rc_rgb):
            ring_tl = (140, 248, 186)
            ring_mid = rc_rgb
            ring_br = (18, 110, 62)
        elif _is_goldish(rc_rgb):
            ring_tl = (255, 240, 138)  # #FFF08A
            ring_mid = (255, 208, 0)   # #FFD000
            ring_br = (184, 134, 11)   # #B8860B
        else:
            ring_tl = _mix_rgb(rc_rgb, (255, 255, 255), 0.45)
            ring_mid = rc_rgb
            ring_br = _scale_rgb(rc_rgb, 0.50)
    else:
        ring_tl = (255, 240, 138)  # #FFF08A
        ring_mid = (255, 208, 0)   # #FFD000
        ring_br = (184, 134, 11)   # #B8860B

    ring_grad = _make_diagonal_gradient(s, s, ring_tl, ring_mid, ring_br)
    ring_mask = Image.new("L", (s, s), 0)
    rm_draw = ImageDraw.Draw(ring_mask)
    rm_draw.ellipse((cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer), fill=255)
    r_sep_outer = r_inner + sep_w
    rm_draw.ellipse((cx - r_sep_outer, cy - r_sep_outer, cx + r_sep_outer, cy + r_sep_outer), fill=0)
    ring_grad.putalpha(ring_mask)
    img = Image.alpha_composite(img, ring_grad)

    # Outer top-left metallic specular lip along the bevel edge
    lip_mask = Image.new("L", (s, s), 0)
    lip_w = max(1, int(round(draw_scale * 0.9)))
    ImageDraw.Draw(lip_mask).ellipse(
        (cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer), outline=255, width=lip_w
    )
    lip_grad = _make_top_sheen_mask(s, s, top_alpha=150, fade_end=0.58)
    lip_layer = Image.new("RGBA", (s, s), (255, 252, 224, 0))
    lip_layer.putalpha(ImageChops.multiply(lip_mask, lip_grad))
    img = Image.alpha_composite(img, lip_layer)

    # 4. Delicate 1px dark inner separation ring
    sep_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sep_draw = ImageDraw.Draw(sep_layer)
    sep_draw.ellipse(
        (cx - r_sep_outer, cy - r_sep_outer, cx + r_sep_outer, cy + r_sep_outer),
        fill=(9, 7, 5, 255),
    )
    img = Image.alpha_composite(img, sep_layer)

    # 5. Rich Obsidian radial-gradient circular medallion core (#1D1914 -> #0D0B09)
    dial_size = max(8, int(round(r_inner * 2)))
    dial = _make_radial_gradient(dial_size, (32, 28, 22), (13, 11, 9), mid_rgb=(24, 20, 16))
    dial_mask = Image.new("L", (dial_size, dial_size), 0)
    ImageDraw.Draw(dial_mask).ellipse((0, 0, dial_size - 1, dial_size - 1), fill=255)
    dial_pos = (int(round(cx - dial_size / 2.0)), int(round(cy - dial_size / 2.0)))
    dial.putalpha(dial_mask)
    img.alpha_composite(dial, dest=dial_pos)

    # Subtle watchmaker top-inner rim sheen on the obsidian dial
    inner_sheen_mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(inner_sheen_mask).ellipse(
        (cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner),
        outline=255,
        width=max(1, int(round(draw_scale * 0.8))),
    )
    inner_sheen_grad = _make_top_sheen_mask(s, s, top_alpha=75, fade_end=0.45)
    inner_sheen_layer = Image.new("RGBA", (s, s), _mix_rgb(ring_tl, (255, 255, 255), 0.35) + (0,))
    inner_sheen_layer.putalpha(ImageChops.multiply(inner_sheen_mask, inner_sheen_grad))
    img = Image.alpha_composite(img, inner_sheen_layer)

    # 6. Cleanly extracted, background-free bunny head logo centered & circular-clipped
    if logo_path:
        try:
            logo = _extract_clean_logo(logo_path)
            inner_d = r_inner * 2.0
            avail = max(8, int(round(inner_d * 0.78)))
            lw, lh = logo.size
            if lw > 0 and lh > 0:
                fit_scale = avail / float(max(lw, lh))
                new_w = max(1, int(round(lw * fit_scale)))
                new_h = max(1, int(round(lh * fit_scale)))
                logo = logo.resize((new_w, new_h), Image.Resampling.LANCZOS)

                logo_canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))
                lx = int(round(cx - new_w / 2.0))
                ly = int(round(cy - new_h / 2.0))
                logo_canvas.alpha_composite(logo, dest=(lx, ly))

                # Clip strictly inside the inner medallion boundary
                clip_r = max(1.0, r_inner - draw_scale * 0.7)
                clip_mask = Image.new("L", (s, s), 0)
                ImageDraw.Draw(clip_mask).ellipse(
                    (cx - clip_r, cy - clip_r, cx + clip_r, cy + clip_r), fill=255
                )
                _, _, _, la = logo_canvas.split()
                logo_canvas.putalpha(ImageChops.multiply(la, clip_mask))
                img = Image.alpha_composite(img, logo_canvas)
        except Exception:
            pass

    target = (size * out_scale, size * out_scale)
    return img if img.size == target else img.resize(target, Image.Resampling.LANCZOS)


def _render_glass_shape(
    width: int,
    height: int,
    points_fn,
    fill: str,
    border_color: str,
    border_width: int,
    scale: int,
    output_scale: int,
    fill_bottom: str = None,
    highlight: bool = True,
):
    """Shared sculpted smoked-obsidian glass renderer for squircle & pinched pill shapes."""
    _require_pil()
    out_scale = max(1, int(output_scale))
    draw_scale = max(scale, out_scale)
    w = width * draw_scale
    h = height * draw_scale
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    bw = max(1, int(round(border_width * draw_scale))) if border_color else 0
    pad_x = max(2 * draw_scale, int(round(height * 0.05 * draw_scale)))
    pad_top = max(2 * draw_scale, int(round(height * 0.05 * draw_scale)))
    pad_bot = max(3 * draw_scale, int(round(height * 0.09 * draw_scale)))
    inner_w = max(8, w - 2 * pad_x)
    inner_h = max(8, h - pad_top - pad_bot)
    cx = w / 2.0
    cy = pad_top + inner_h / 2.0

    outer_pts = points_fn(inner_w, inner_h, cx, cy)

    # 1. Subtle dark drop shadow
    shadow_off = max(1, int(round(height * 0.032 * draw_scale)))
    shadow_pts = points_fn(inner_w * 0.99, inner_h * 0.99, cx, cy + shadow_off)
    shadow_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(shadow_mask).polygon(shadow_pts, fill=145)
    shadow_mask = shadow_mask.filter(ImageFilter.GaussianBlur(radius=max(1.2, height * 0.035 * draw_scale)))
    shadow_mask = _apply_edge_fade_mask(shadow_mask, max(2, int(draw_scale * 1.4)))
    shadow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shadow_layer.putalpha(shadow_mask)
    img = Image.alpha_composite(img, shadow_layer)

    # 2. Refined metallic/beveled border
    fill_top_rgb = _hex_to_rgba(fill)[:3]
    fill_bot_rgb = _hex_to_rgba(fill_bottom)[:3] if fill_bottom else _scale_rgb(fill_top_rgb, 0.72)
    fill_mid_rgb = _mix_rgb(fill_top_rgb, fill_bot_rgb, 0.50)

    if border_color:
        b_rgb = _hex_to_rgba(border_color)[:3]
        b_top = _mix_rgb(b_rgb, (255, 250, 235), 0.22)
        b_bot = _scale_rgb(b_rgb, 0.76)
        border_grad = _make_vertical_gradient(w, h, b_top, b_rgb, b_bot)
        border_mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(border_mask).polygon(outer_pts, fill=255)
        border_grad.putalpha(border_mask)
        img = Image.alpha_composite(img, border_grad)

        body_pts = points_fn(max(4, inner_w - 2 * bw), max(4, inner_h - 2 * bw), cx, cy)
    else:
        body_pts = outer_pts

    # 3. Smooth vertical smoked obsidian surface gradient
    body_grad = _make_vertical_gradient(w, h, fill_top_rgb, fill_mid_rgb, fill_bot_rgb)
    body_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(body_mask).polygon(body_pts, fill=255)
    body_grad.putalpha(body_mask)
    img = Image.alpha_composite(img, body_grad)

    # 4. Delicate 1px translucent top inner specular sheen
    if highlight:
        # Subtle upper ambient glass reflection inside the surface
        glass_wash_mask = ImageChops.multiply(
            body_mask,
            _make_top_sheen_mask(w, h, top_alpha=18, fade_end=0.45),
        )
        glass_wash = Image.new("RGBA", (w, h), (255, 248, 224, 0))
        glass_wash.putalpha(glass_wash_mask)
        img = Image.alpha_composite(img, glass_wash)

        # Crisp 1px top inner contour highlight
        sheen_mask = Image.new("L", (w, h), 0)
        sheen_w = max(1, int(round(draw_scale * 1.0)))
        ImageDraw.Draw(sheen_mask).line(body_pts + [body_pts[0]], fill=255, width=sheen_w, joint="curve")
        sheen_mask = ImageChops.multiply(sheen_mask, body_mask)
        sheen_mask = ImageChops.multiply(
            sheen_mask,
            _make_top_sheen_mask(w, h, top_alpha=95, fade_end=0.40),
        )
        sheen_layer = Image.new("RGBA", (w, h), (255, 250, 232, 0))
        sheen_layer.putalpha(sheen_mask)
        img = Image.alpha_composite(img, sheen_layer)

    target = (width * out_scale, height * out_scale)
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
    fill_bottom: str = None,
    highlight: bool = True,
):
    """Renders a sculpted smoked-obsidian supersampled squircle pill."""
    return _render_glass_shape(
        width=width,
        height=height,
        points_fn=lambda pw, ph, pcx, pcy: squircle_points(pw, ph, n=n, cx=pcx, cy=pcy),
        fill=fill,
        border_color=border_color,
        border_width=border_width,
        scale=scale,
        output_scale=output_scale,
        fill_bottom=fill_bottom,
        highlight=highlight,
    )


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
    fill_top: str = None,
    fill_bottom: str = None,
    glow_color: str = None,
    inner_ring: bool = True,
):
    """Renders a sculpted metallic scalloped starburst hero button with ambient glow."""
    _require_pil()
    out_scale = max(1, int(output_scale))
    draw_scale = max(scale, out_scale)
    s = size * draw_scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    cx = s / 2.0
    cy = s / 2.0
    # Leave ~10% outer padding inside the canvas for the soft radial ambient halo
    max_r = s * 0.402
    base_r = max_r / (1.0 + amplitude)

    base_rgb = _hex_to_rgba(fill)[:3]
    top_rgb = _hex_to_rgba(fill_top)[:3] if fill_top else _mix_rgb(base_rgb, (255, 250, 218), 0.30)
    bot_rgb = _hex_to_rgba(fill_bottom)[:3] if fill_bottom else _scale_rgb(base_rgb, 0.80)
    glow_rgb = _hex_to_rgba(glow_color or fill)[:3]

    outer_pts = scalloped_polygon_points(
        cx, cy, base_r, lobes=lobes, amplitude=amplitude, angle_deg=angle_deg
    )

    # 1. Soft ambient scalloped radial halo fading smoothly to alpha 0 before canvas edge
    glow_pts = scalloped_polygon_points(
        cx, cy, base_r * 0.94, lobes=lobes, amplitude=amplitude, angle_deg=angle_deg
    )
    glow_mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(glow_mask).polygon(glow_pts, fill=125)
    glow_blur = max(2.0, s * 0.030)
    glow_mask = glow_mask.filter(ImageFilter.GaussianBlur(radius=glow_blur))
    glow_mask = _apply_edge_fade_mask(glow_mask, max(3, int(s * 0.035)))
    glow_layer = Image.new("RGBA", (s, s), glow_rgb + (0,))
    glow_layer.putalpha(glow_mask)
    img = Image.alpha_composite(img, glow_layer)

    # 2. Subtle dark elevation shadow directly under the starburst
    sh_pts = scalloped_polygon_points(
        cx, cy + s * 0.013, base_r * 0.98, lobes=lobes, amplitude=amplitude, angle_deg=angle_deg
    )
    sh_mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(sh_mask).polygon(sh_pts, fill=135)
    sh_mask = sh_mask.filter(ImageFilter.GaussianBlur(radius=max(1.5, s * 0.018)))
    sh_mask = _apply_edge_fade_mask(sh_mask, max(2, int(s * 0.025)))
    sh_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sh_layer.putalpha(sh_mask)
    img = Image.alpha_composite(img, sh_layer)

    # 3. Optional luminous outer scalloped rim (e.g., Gold rim around Connected emerald core)
    if ring_color:
        rc_rgb = _hex_to_rgba(ring_color)[:3]
        if _is_goldish(rc_rgb):
            rc_top = (255, 242, 152)
            rc_bot = (184, 134, 11)
        else:
            rc_top = _mix_rgb(rc_rgb, (255, 255, 255), 0.35)
            rc_bot = _scale_rgb(rc_rgb, 0.72)
        ring_grad = _make_vertical_gradient(s, s, rc_top, rc_rgb, rc_bot)
        ring_mask = Image.new("L", (s, s), 0)
        ImageDraw.Draw(ring_mask).polygon(outer_pts, fill=255)
        ring_grad.putalpha(ring_mask)
        img = Image.alpha_composite(img, ring_grad)

        inner_r = base_r - max(2.2, float(ring_width)) * draw_scale
        body_pts = scalloped_polygon_points(
            cx, cy, inner_r, lobes=lobes, amplitude=amplitude, angle_deg=angle_deg
        )
    else:
        inner_r = base_r
        body_pts = outer_pts

    # 4. Smooth vertical metallic gradient core
    body_grad = _make_vertical_gradient(s, s, top_rgb, base_rgb, bot_rgb)
    body_mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(body_mask).polygon(body_pts, fill=255)
    body_grad.putalpha(body_mask)
    img = Image.alpha_composite(img, body_grad)

    # 5. Subtle radial dome illumination (warm lift in center-upper face)
    dome_d = max(16, int(round(inner_r * 1.9)))
    dome_mask = Image.radial_gradient("L").resize((dome_d, dome_d), Image.Resampling.BILINEAR)
    dome_mask = dome_mask.point(lambda v: _clamp_u8(36 * ((1.0 - v / 255.0) ** 2.0)))
    dome_full = Image.new("L", (s, s), 0)
    dome_full.paste(dome_mask, (int(round(cx - dome_d / 2.0)), int(round(cy - dome_d * 0.56))))
    dome_full = ImageChops.multiply(dome_full, body_mask)
    dome_layer = Image.new("RGBA", (s, s), (255, 252, 232, 0))
    dome_layer.putalpha(dome_full)
    img = Image.alpha_composite(img, dome_layer)

    # 6. Crisp subtle inner specular highlight rim near the scalloped perimeter
    rim_mask = Image.new("L", (s, s), 0)
    rim_w = max(2, int(round(draw_scale * 1.4)))
    ImageDraw.Draw(rim_mask).line(body_pts + [body_pts[0]], fill=255, width=rim_w, joint="curve")
    rim_mask = ImageChops.multiply(rim_mask, body_mask)
    rim_grad = _make_top_sheen_mask(s, s, top_alpha=145, fade_end=0.68)
    rim_layer = Image.new("RGBA", (s, s), (255, 252, 226, 0))
    rim_layer.putalpha(ImageChops.multiply(rim_mask, rim_grad))
    img = Image.alpha_composite(img, rim_layer)

    # 7. Delicate concentric inner ring framing the centered button text
    if inner_ring:
        ir_r = inner_r * 0.72
        ir_w = max(1, int(round(draw_scale * 1.0)))
        ir_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        ir_draw = ImageDraw.Draw(ir_layer)
        # Subtle dark hairline
        ir_color = _scale_rgb(base_rgb, 0.25) + (54,)
        ir_draw.ellipse((cx - ir_r, cy - ir_r, cx + ir_r, cy + ir_r), outline=ir_color, width=ir_w)
        # Whisper-soft light inner highlight companion
        ir_r2 = ir_r + ir_w
        ir_draw.ellipse(
            (cx - ir_r2, cy - ir_r2, cx + ir_r2, cy + ir_r2),
            outline=(255, 250, 224, 34),
            width=max(1, int(round(draw_scale * 0.7))),
        )
        img = Image.alpha_composite(img, ir_layer)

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
    fill_bottom: str = None,
    highlight: bool = True,
):
    """Renders a sculpted smoked-obsidian supersampled pinched-waist hourglass pill."""
    return _render_glass_shape(
        width=width,
        height=height,
        points_fn=lambda pw, ph, pcx, pcy: pinched_pill_points(pw, ph, pinch=pinch, cx=pcx, cy=pcy),
        fill=fill,
        border_color=border_color,
        border_width=border_width,
        scale=scale,
        output_scale=output_scale,
        fill_bottom=fill_bottom,
        highlight=highlight,
    )
