import os

from langchain_text_splitters import RecursiveCharacterTextSplitter
from transformers import AutoTokenizer

_tok = AutoTokenizer.from_pretrained(os.environ['EMBEDDING_MODEL'])


def chunk_blocks(blocks: list[dict], size: int, overlap: int) -> list[dict]:
    splitter = RecursiveCharacterTextSplitter.from_huggingface_tokenizer(
        _tok, chunk_size=size, chunk_overlap=overlap)
    chunks = []
    for b in blocks:
        for piece in splitter.split_text(b['text']):
            if len(piece.strip()) > 30:  # drop tiny fragments
                chunks.append({**b, 'text': piece})
    for i, c in enumerate(chunks):
        c['chunk_index'] = i
    return chunks