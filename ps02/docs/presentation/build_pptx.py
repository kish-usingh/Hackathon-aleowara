"""Build Ripple_PS02_deck.pptx from the slide files: each slide is rendered to a 1920x1080 image (Chrome headless) and placed full-bleed,
with the speaker notes attached. Text in the image is not editable; for an editable file use Share > Export > PowerPoint on the online deck.
Run: python3 build_pptx.py   (needs python-pptx and Google Chrome)"""
import json, re, subprocess, tempfile
from pathlib import Path
from pptx import Presentation
from pptx.util import Emu

here = Path(__file__).resolve().parent
chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
order = json.loads((here / "deck.json").read_text())["order"]
tmp = Path(tempfile.mkdtemp())
prs = Presentation()
prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)  # 16:9
blank = prs.slide_layouts[6]
for i, sid in enumerate(order, 1):
    png = tmp / f"{sid}.png"
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--virtual-time-budget=4000", "--window-size=1920,1080",
                    f"--screenshot={png}", f"file://{here / 'index.html'}#{i}"], capture_output=True, check=True)
    s = prs.slides.add_slide(blank)
    s.shapes.add_picture(str(png), 0, 0, prs.slide_width, prs.slide_height)
    m = re.search(r"<aside>(.*?)</aside>", (here / "slides" / f"{sid}.html").read_text(), re.S)
    if m:
        s.notes_slide.notes_text_frame.text = re.sub(r"<[^>]+>", "", m.group(1)).strip()
out = here / "Ripple_PS02_deck.pptx"
prs.save(out)
print(f"wrote {out} ({len(order)} slides, {out.stat().st_size // 1024} KB)")
