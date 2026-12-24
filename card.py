"""Draws the 3D glass "Now Playing" card."""
import io, os, re
from PIL import Image, ImageDraw, ImageFilter, ImageFont

def _find(paths):
    return next((p for p in paths if os.path.exists(p)), None)

LATIN = _find(["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
               "C:/Windows/Fonts/segoeuib.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"])
BANGLA = _find([os.path.join(os.path.dirname(__file__), "fonts", "NotoSansBengali-Bold.ttf"),
                "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf",
                "C:/Windows/Fonts/NirmalaB.ttf", "C:/Windows/Fonts/Nirmala.ttc",
                "/System/Library/Fonts/KohinoorBangla.ttc"])

def _font(path, size):
    return ImageFont.truetype(path, size) if path else ImageFont.load_default(size)

def _text(draw, x, y, text, size, fill, max_x):
    """Draw mixed Bangla/English text on one baseline, cut at max_x."""
    for run in re.findall(r"[\u0980-\u09FF\u200c\u200d ]+|[^\u0980-\u09FF\u200c\u200d]+", text):
        font = _font(BANGLA if re.search(r"[\u0980-\u09FF]", run) else LATIN, size)
        if x + draw.textlength(run, font=font) > max_x:
            while run and x + draw.textlength(run + "…", font=font) > max_x:
                run = run[:-1]
            draw.text((x, y), run + "…", font=font, fill=fill, anchor="ls")
            return
        draw.text((x, y), run, font=font, fill=fill, anchor="ls")
        x += draw.textlength(run, font=font)

def _rounded(size, radius):
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius, fill=255)
    return mask

def render(title, author, duration, requester, volume, thumb: bytes | None, paused=False):
    W, H = 900, 360
    try:
        art = Image.open(io.BytesIO(thumb)).convert("RGBA")
    except Exception:
        art = Image.new("RGBA", (480, 360), (88, 70, 200, 255))
    # blurred artwork background + coloured glow orbs
    bg = art.resize((W, int(W * art.height / art.width))).crop((0, 0, W, H)) if art.width / art.height < W / H \
        else art.resize((int(H * art.width / art.height), H)).resize((W, H))
    bg = bg.resize((W, H)).filter(ImageFilter.GaussianBlur(30))
    bg = Image.alpha_composite(bg, Image.new("RGBA", (W, H), (12, 10, 30, 150)))
    orbs = Image.new("RGBA", (W, H))
    od = ImageDraw.Draw(orbs)
    od.ellipse((-80, -100, 260, 220), fill=(120, 80, 255, 170))
    od.ellipse((660, 180, 980, 470), fill=(0, 210, 255, 150))
    bg = Image.alpha_composite(bg, orbs.filter(ImageFilter.GaussianBlur(60)))
    # drop shadow gives the 3D lift
    box, size = (30, 30, 870, 325), (840, 295)
    shadow = Image.new("RGBA", (W, H))
    ImageDraw.Draw(shadow).rounded_rectangle((36, 44, 876, 342), 34, fill=(0, 0, 0, 170))
    bg = Image.alpha_composite(bg, shadow.filter(ImageFilter.GaussianBlur(12)))
    # frosted glass pane
    pane = bg.crop(box).filter(ImageFilter.GaussianBlur(14))
    pane = Image.alpha_composite(pane, Image.new("RGBA", size, (255, 255, 255, 34)))
    bg.paste(pane, box[:2], _rounded(size, 34))
    edge = Image.new("RGBA", (W, H))
    ed = ImageDraw.Draw(edge)
    ed.rounded_rectangle(box, 34, outline=(255, 255, 255, 90), width=2)
    ed.line((64, 31, 836, 31), fill=(255, 255, 255, 200), width=2)
    bg = Image.alpha_composite(bg, edge)
    # album art
    side = min(art.size)
    left, top = (art.width - side) // 2, (art.height - side) // 2
    cover = art.crop((left, top, left + side, top + side)).resize((235, 235))
    bg.paste(cover, (60, 60), _rounded((235, 235), 26))

    layer = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(layer)
    _text(d, 325, 95, "PAUSED" if paused else "NOW PLAYING", 20, (140, 225, 255, 255), 840)
    _text(d, 325, 150, title, 36, (255, 255, 255, 255), 840)
    _text(d, 325, 195, author, 25, (220, 220, 240, 255), 840)
    _text(d, 325, 245, f"Length {duration}   |   Volume {volume}%", 21, (235, 235, 250, 230), 840)
    _text(d, 325, 285, f"Requested by {requester}", 21, (235, 235, 250, 230), 840)
    out = io.BytesIO()
    Image.alpha_composite(bg, layer).convert("RGB").save(out, "PNG")
    out.seek(0)
    return out
