import os
import time

import httpx

# Groq free tier for gpt-oss-20b allows ~8K tokens/min (~2 RAG questions/min), so pace the questions.
DELAY_S = float(os.environ.get('ASK_DELAY', '25'))

QUESTIONS = [
    'What risks are covered under the motor insurance policy?',
    'What are the major exclusions under the home insurance policy?',
    'Does international travel insurance cover medical emergencies?',
    'What documents are required to submit a motor insurance claim?',
    'Does motor insurance cover damage caused by flooding?',
    'What is the difference between domestic and international travel insurance coverage?',
    'Under what circumstances can an insurance claim be rejected?',
    'Does home insurance cover theft? What conditions apply?',
    'Does travel insurance cover damage to a spacecraft?',
    'What is the price of Bitcoin today?',
]

for i, q in enumerate(QUESTIONS):
    if i:
        time.sleep(DELAY_S)
    resp = httpx.post('http://localhost:8080/query', json={'question': q}, timeout=90)
    print('\nQ:', q)
    if resp.status_code != 200:
        print('  ERROR', resp.status_code, resp.text[:200])
        continue
    r = resp.json()
    top = r['retrieved'][0]['score'] if r['retrieved'] else None
    print('  abstained=%s  top_score=%s  total_ms=%s' % (r['abstained'], top, r['latency_ms']['total']))
    print('  ' + r['answer'][:300].replace('\n', ' '))
    print('  citations:', r['citations'])
    print('  request_id:', r['request_id'])
