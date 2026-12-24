"""The look Lanes' own small windows share (desktop boxes, Setup): colours, fonts, and marks drawn smoothly with Pillow.
The same values as web/style.css."""
import base64, io

LIGHT = {"bg": "#ffffff", "page": "#f3f4f8", "line": "#dfe2ea", "ink": "#12151c", "mut": "#5f6675", "hover": "#eff1f6", "hover2": "#e4e7ef",
         "accent": "#2f55d8", "fill": "#3158dc", "fill2": "#274ac2"}
DARK = {"bg": "#161922", "page": "#0e1015", "line": "#2a2f3c", "ink": "#eef0f5", "mut": "#9097a8", "hover": "#1f232e", "hover2": "#2a2f3c",
        "accent": "#8aa3ff", "fill": "#3c62e6", "fill2": "#4b70f0"}


def light():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 1
    except OSError:
        return True


def fonts(tk_root):
    """(text, headings, large and light): Windows 11's variable Segoe UI, or plain Segoe UI before it."""
    from tkinter import font
    have = set(font.families(tk_root))
    pick = lambda *names: next((n for n in names if n in have), "Segoe UI")
    return pick("Segoe UI Variable Text"), pick("Segoe UI Variable Display Semib", "Segoe UI Semibold"), pick("Segoe UI Variable Display Light", "Segoe UI Light")


def _png(img):
    out = io.BytesIO()
    img.save(out, "PNG")
    return base64.b64encode(out.getvalue())


def mark(kind, size, c):
    """A smooth little picture as PNG data for tk.PhotoImage: "on" and "off" (tick boxes), "x", "grip" (three lanes)."""
    from PIL import Image, ImageDraw
    k = 8
    n = size * k
    img = Image.new("RGBA", (n, n))
    d = ImageDraw.Draw(img)
    at = lambda *p: [(x * n, y * n) for x, y in p]
    if kind in ("on", "off"):
        box, r = [n * .08, n * .08, n * .92, n * .92], n * .24
        if kind == "on":
            d.rounded_rectangle(box, r, fill=c["fill"])
            d.line(at((.29, .52), (.44, .67), (.72, .36)), fill="#ffffff", width=round(n * .1), joint="curve")
        else:
            d.rounded_rectangle(box, r, outline=c["mut"], width=max(k, round(n * .085)))
    elif kind == "x":
        for a, b in (((.28, .28), (.72, .72)), ((.72, .28), (.28, .72))):
            d.line(at(a, b), fill=c["mut"], width=round(n * .09))
    else:
        for s in (.3, .55, .8):
            d.line(at((s, .9), (.9, s)), fill=c["mut"], width=max(k, round(n * .07)))
    return _png(img.resize((size, size), Image.LANCZOS))


def panel(wide, high):
    """The blue Mode panel with its lane lines, as PNG data."""
    from PIL import Image, ImageChops, ImageDraw
    k = 3
    a, b = (28, 54, 168), (68, 112, 242)
    strip = Image.new("RGB", (256, 1))
    strip.putdata([tuple(round(p + (q - p) * i / 255) for p, q in zip(a, b)) for i in range(256)])
    img = strip.resize((wide * k, high * k), Image.BICUBIC)
    grain = Image.effect_noise(img.size, 4).convert("RGB")  # a little grain hides the stripes a slow colour change leaves
    img = ImageChops.add(img, grain, 1, -128).convert("RGBA")
    lines = Image.new("RGBA", img.size)
    d = ImageDraw.Draw(lines)
    for n in range(9):
        p = [(-.02, .72 + n * .045), (.32, 1.32 - n * .012), (.65, .55 + n * .06), (1.03, .02 + n * .055)]
        pts = []
        for i in range(61):
            t = i / 60
            w = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3)
            pts.append((sum(m * q[0] for m, q in zip(w, p)) * wide * k, sum(m * q[1] for m, q in zip(w, p)) * high * k))
        d.line(pts, fill=(179, 208, 255, 105), width=k, joint="curve")
    return _png(Image.alpha_composite(img, lines).resize((wide, high), Image.LANCZOS))
