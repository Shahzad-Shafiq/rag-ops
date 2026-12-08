import sys

sys.path.insert(0, '.')
from services.ingestion.chunker import chunk_blocks
from services.ingestion.parser import parse_pdf

chunks = chunk_blocks(parse_pdf(sys.argv[1]), 512, 51)
print('chunks:', len(chunks))
print('first chunk (page %s, section %s):' % (chunks[0]['page'], chunks[0]['section']))
print(chunks[0]['text'][:300])