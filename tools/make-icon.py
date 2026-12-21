"""Generate deceive-server.png (dark rounded square, spy fedora)."""
from PIL import Image, ImageDraw
img = Image.new("RGBA", (256, 256), (11, 14, 20, 255))
d = ImageDraw.Draw(img)
d.rounded_rectangle([8, 8, 248, 248], radius=42, fill=(20, 26, 38, 255),
                    outline=(255, 179, 71, 255), width=6)
d.ellipse([38, 128, 218, 168], fill=(255, 179, 71, 255))
d.rounded_rectangle([78, 62, 178, 140], radius=18, fill=(255, 120, 71, 255))
d.rectangle([78, 118, 178, 140], fill=(11, 14, 20, 255))
d.ellipse([96, 182, 116, 202], fill=(77, 216, 255, 255))
d.ellipse([140, 182, 160, 202], fill=(77, 216, 255, 255))
import os
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
img.save(os.path.join(root, "flatpak", "deceive-server.png"))
img.save(os.path.join(root, "deceive-server.png"))
print("icon generated")
