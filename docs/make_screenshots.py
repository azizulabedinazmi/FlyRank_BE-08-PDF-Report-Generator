"""Turn pages of a generated PDF into PNGs for the README.

    pip install pypdfium2
    python docs/make_screenshots.py my-report.pdf
"""
import sys
from pathlib import Path

import pypdfium2 as pdfium

src = Path(sys.argv[1] if len(sys.argv) > 1 else "my-report.pdf")
out_dir = Path(__file__).parent
pdf = pdfium.PdfDocument(src)
print(f"{src}: {len(pdf)} pages")
for i, name in [(0, "page1.png"), (1, "page2.png")]:
    pdf[i].render(scale=1.6).to_pil().save(out_dir / name, optimize=True)
    print("wrote", out_dir / name)
