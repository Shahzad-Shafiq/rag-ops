import os
import re
import time

from fastapi import HTTPException
from openai import APIConnectionError, APITimeoutError, InternalServerError, OpenAI, RateLimitError
from prometheus_client import Counter, Histogram
from pydantic import BaseModel
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from common.logging_setup import get_logger
from common.service import create_app

app = create_app('generation')
log = get_logger('generation')
# Bounded retries: 15 s timeout per call, at most 3 attempts, 1-8 s backoff (worst case about 57 s,
# below the gateway's 60 s timeout), then HTTP 503.
client = OpenAI(base_url=os.environ['LLM_BASE_URL'], api_key=os.environ['GROQ_API_KEY'],
                timeout=15, max_retries=0)
MODEL = os.environ['LLM_MODEL']
PRICE_IN = float(os.environ['LLM_PRICE_INPUT_PER_M'])
PRICE_OUT = float(os.environ['LLM_PRICE_OUTPUT_PER_M'])

LLM_LAT = Histogram('llm_latency_seconds', 'LLM call time',
                    buckets=[0.25, 0.5, 1, 1.5, 2, 3, 5, 8, 13, 20, 30])
TOKENS = Counter('llm_tokens_total', 'Tokens used', ['type'])
COST = Counter('llm_cost_usd_total', 'Estimated LLM cost in USD')
LLM_ERRORS = Counter('llm_errors_total', 'Failed LLM calls after retries', ['error'])

NO_ANSWER = "I don't have enough information in the policy documents to answer that."
SYSTEM = ('You answer questions about UBL Insurers policy documents. '
          'Use ONLY the numbered context passages. Cite every fact with its passage number in square brackets, like [1] or [2]; '
          'for several passages write [1][3], not [1, 3]. '
          'Never cite file names or page numbers instead of the bracket number. '
          'Do not use tables; answer in short sentences or bullet points, each ending with its citation. '
          'If the passages do not contain the answer, reply exactly: ' + NO_ANSWER +
          ' Never use outside knowledge.')


CITE_GROUP = re.compile(r'[\[【]\s*(\d+(?:\s*(?:[,;–\-]|and)\s*\d+)*)\s*(?:†[^\]】]*)?[\]】]')


def parse_citations(answer: str, n_chunks: int) -> list[int]:
    """Passage numbers cited in the answer: [1], [1][3], [1, 3], [1-3], 【2】 and 【2†source】."""
    found = set()
    for group in CITE_GROUP.findall(answer):
        nums = [int(x) for x in re.findall(r'\d+', group)]
        if re.search(r'[–\-]', group) and len(nums) == 2 and nums[0] <= nums[1]:
            nums = list(range(nums[0], nums[1] + 1))
        found.update(n for n in nums if 0 < n <= n_chunks)
    return sorted(found)


class GenerateRequest(BaseModel):
    query: str
    chunks: list[dict]


@retry(retry=retry_if_exception_type((APIConnectionError, APITimeoutError, RateLimitError, InternalServerError)),
       stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def call_llm(messages):
    return client.chat.completions.create(model=MODEL, messages=messages,
                                          temperature=0.1, max_tokens=2048,
                                          reasoning_effort='low')


@app.post('/generate')
def generate(req: GenerateRequest):
    context = '\n\n'.join(
        f"[{i}] ({c['file_name']}, page {c['page']}, section: {c['section']})\n{c['text']}"
        for i, c in enumerate(req.chunks, start=1))
    messages = [{'role': 'system', 'content': SYSTEM},
                {'role': 'user', 'content': f'Context:\n{context}\n\nQuestion: {req.query}'}]
    start = time.perf_counter()
    try:
        resp = call_llm(messages)
    except Exception as e:
        LLM_ERRORS.labels(type(e).__name__).inc()
        log.error('llm call failed', extra={'error': type(e).__name__})
        raise HTTPException(503, 'The answer service is temporarily unavailable. Please try again.')
    LLM_LAT.observe(time.perf_counter() - start)
    answer = resp.choices[0].message.content or ''
    t_in, t_out = resp.usage.prompt_tokens, resp.usage.completion_tokens
    TOKENS.labels('input').inc(t_in)
    TOKENS.labels('output').inc(t_out)
    cost = t_in * PRICE_IN / 1e6 + t_out * PRICE_OUT / 1e6
    COST.inc(cost)
    cited = parse_citations(answer, len(req.chunks))
    by_model = bool(cited)
    if not cited and NO_ANSWER not in answer:
        # The model answered but used no recognisable citation: fall back to the passages it was given,
        # flagged so the response is honest about it.
        cited = list(range(1, len(req.chunks) + 1))
    citations = [{'ref': n, 'file_name': req.chunks[n - 1]['file_name'],
                  'page': req.chunks[n - 1]['page'], 'section': req.chunks[n - 1]['section'],
                  'cited_by_model': by_model}
                 for n in cited]
    if not by_model and NO_ANSWER not in answer:
        log.warning('answer without citations', extra={'n_chunks': len(req.chunks)})
    return {'answer': answer, 'citations': citations, 'tokens_in': t_in,
            'tokens_out': t_out, 'cost_usd': round(cost, 6)}