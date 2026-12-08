import shutil
import subprocess
from pathlib import Path

import fitz  # PyMuPDF

RAW = Path('data/raw')
ORIG = Path('data/originals_scanned')
IMAGE = 'jbarlow83/ocrmypdf'


def text_pages(path):
    with fitz.open(path) as doc:
        total = doc.page_count
        with_text = sum(1 for page in doc if len(page.get_text('text').strip()) > 30)
    return with_text, total


ORIG.mkdir(parents=True, exist_ok=True)
for pdf in sorted(RAW.glob('*.pdf')):
    with_text, total = text_pages(pdf)
    print('%s: %d of %d pages have text' % (pdf.name, with_text, total))
    if with_text == total:
        continue
    saved = ORIG / pdf.name
    if saved.exists():
        print('  already OCR-ed before, skipping')
        continue
    shutil.move(str(pdf), str(saved))
    print('  running OCR (this can take several minutes)...')
    cmd = ['docker', 'run', '--rm',
           '-v', '%s:/work/raw' % RAW.resolve(),
           '-v', '%s:/work/orig' % ORIG.resolve(),
           IMAGE, '--skip-text', '--deskew', '--rotate-pages', '--output-type', 'pdf',
           '-l', 'eng', '/work/orig/' + pdf.name, '/work/raw/' + pdf.name]
    if subprocess.run(cmd).returncode != 0:
        print('  OCR FAILED, putting the original back')
        shutil.move(str(saved), str(pdf))
        continue
    with_text, total = text_pages(pdf)
    print('  after OCR: %d of %d pages have text' % (with_text, total))