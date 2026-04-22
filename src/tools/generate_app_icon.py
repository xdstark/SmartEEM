from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT / "assets"
ICO_PATH = ASSETS_DIR / "SmartEEM.ico"
ICNS_PATH = ASSETS_DIR / "SmartEEM.icns"
PNG_PATH = ASSETS_DIR / "SmartEEM.png"


def _load_font(size: int) -> ImageFont.ImageFont:
    for name in ["arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "Arial.ttf"]:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def main() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    size = 256
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    draw.rounded_rectangle((12, 12, size - 12, size - 12), radius=56, fill=(24, 87, 65, 255))
    draw.rounded_rectangle((24, 24, size - 24, size - 24), radius=48, outline=(164, 222, 190, 255), width=4)

    for idx, color in enumerate([(96, 212, 179, 220), (141, 231, 212, 200), (220, 249, 227, 180)]):
        y = 74 + idx * 26
        points = []
        for x in range(44, 214, 8):
            wave = 10 if (x // 16 + idx) % 2 == 0 else -10
            points.append((x, y + wave))
        draw.line(points, fill=color, width=6)

    font = _load_font(74)
    text = "EEM"
    bbox = draw.textbbox((0, 0), text, font=font)
    text_w = bbox[2] - bbox[0]
    tx = (size - text_w) / 2
    ty = 132
    draw.text((tx, ty), text, fill=(245, 255, 250, 255), font=font)
    draw.rounded_rectangle((54, 208, 202, 224), radius=8, fill=(196, 246, 219, 255))

    image.save(PNG_PATH)
    image.save(ICO_PATH, sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    image.save(ICNS_PATH)


if __name__ == "__main__":
    main()
