import sys

sys.path.insert(0, '.')
from services.ingestion.parser import parse_pdf

blocks = parse_pdf(sys.argv[1])
print('blocks:', len(blocks))
for b in blocks[:10]:
    print(b['page'], '|', b['section'], '|', b['text'][:80].replace('\n', ' '))