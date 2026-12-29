"""Optional integration check using English Windows OCR and a generated image only."""
from pathlib import Path
import sys
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import shots

if __name__ == "__main__":
    sample = Image.new("RGB", (800, 190), "white")
    ImageDraw.Draw(sample).text((20, 45), "LANES SCREEN 123", font=ImageFont.truetype("arial.ttf", 65), fill="black")
    result = shots.screen_words(sample)
    assert result.get("words", "").strip().upper() == "LANES SCREEN 123", result
    print("PASS Windows screen text recognition on generated data")
    blank = shots.screen_words(Image.new("RGB", (800, 190), "white"))
    assert "No words" in blank.get("error", ""), blank
    print("PASS blank image handled without copying or saving")
