import json
from pathlib import Path

PROM = {'type': 'prometheus', 'uid': 'prom'}
LOKI = {'type': 'loki', 'uid': 'loki'}
SVC = 'container_label_com_docker_compose_service'
panels = []
pos = {'x': 0, 'y': 0}


def place(width, height):
    if pos['x'] + width > 24:
        pos['x'] = 0
        pos['y'] += 8
    grid = {'x': pos['x'], 'y': pos['y'], 'w': width, 'h': height}
    pos['x'] += width
    return grid


def add(title, targets, unit='short', kind='timeseries', ds=PROM, width=12, height=8, extra=None):
    panel = {
        'id': len(panels) + 1, 'type': kind, 'title': title, 'datasource': ds,
        'gridPos': place(width, height),
        'targets': [{'refId': chr(65 + i), 'datasource': ds, 'expr': e, 'legendFormat': leg}
                    for i, (e, leg) in enumerate(targets)],
        'fieldConfig': {'defaults': {'unit': unit}, 'overrides': []},
    }
    if extra:
        panel.update(extra)
    panels.append(panel)


def q(p, metric):
    return 'histogram_quantile(%s, sum by (le) (rate(%s_bucket[1m])))' % (p, metric)


add('Throughput (req/s)', [
    ('sum(rate(rag_queries_total[1m]))', 'all'),
    ('sum by (outcome) (rate(rag_queries_total[1m]))', '{{outcome}}')], 'reqps')
add('Query latency P50 / P95 / P99', [
    (q(0.5, 'rag_query_duration_seconds'), 'P50'),
    (q(0.95, 'rag_query_duration_seconds'), 'P95'),
    (q(0.99, 'rag_query_duration_seconds'), 'P99')], 's')
add('Stage latency P95 (embedding, Qdrant search, LLM)', [
    (q(0.95, 'query_embedding_latency_seconds'), 'embedding'),
    (q(0.95, 'retrieval_latency_seconds'), 'qdrant search'),
    (q(0.95, 'llm_latency_seconds'), 'LLM')], 's')
add('Error rate (%)', [(
    '100 * sum(rate(rag_queries_total{outcome="error"}[1m])) / clamp_min(sum(rate(rag_queries_total[1m])), 0.001)',
    'errors')], 'percent')
add('Abstention rate (%)', [(
    '100 * sum(rate(rag_queries_total{outcome="abstained"}[1m])) / clamp_min(sum(rate(rag_queries_total[1m])), 0.001)',
    'abstained')], 'percent')
add('CPU per service (cores)', [(
    'sum by (%s) (rate(container_cpu_usage_seconds_total{%s!=""}[1m]))' % (SVC, SVC), '{{%s}}' % SVC)])
add('Memory per service', [(
    'sum by (%s) (container_memory_working_set_bytes{%s!=""})' % (SVC, SVC), '{{%s}}' % SVC)], 'bytes')
add('LLM tokens (input / output, last 5 min)', [
    ('sum by (type) (increase(llm_tokens_total[5m]))', '{{type}}')])
add('LLM cost (USD, total)', [('sum(llm_cost_usd_total)', 'cost')], 'currencyUSD')
add('Ingestion (chunks/s and documents by status)', [
    ('sum(rate(ingest_chunks_total[1m]))', 'chunks/s'),
    ('sum by (status) (ingest_documents_total)', 'docs {{status}}')])
add('Qdrant vectors per node', [('collections_vector_total', '{{instance}}')])
add('Qdrant request latency (average)', [(
    'sum(rate(rest_responses_duration_seconds_sum[1m])) / sum(rate(rest_responses_duration_seconds_count[1m]))',
    'avg')], 's')
add('Qdrant storage (cAdvisor)', [(
    'sum by (%s) (container_fs_usage_bytes{%s=~"qdrant.*"})' % (SVC, SVC), '{{%s}}' % SVC)], 'bytes')
add('Replicas up', [('count by (service) (up{job="services"} == 1)', '{{service}}')])
add('Firing alerts', [('ALERTS{alertstate="firing"}', '')], kind='table')
panels[-1]['targets'][0].update({'instant': True, 'format': 'table'})
add('Logs (all services)', [(
    '{service=~"gateway|retrieval|generation|embedding|ingestion-api|ingestion-worker"}', '')],
    kind='logs', ds=LOKI, width=24, height=10,
    extra={'options': {'showTime': True, 'wrapLogMessage': True, 'sortOrder': 'Descending'}})

dash = {'uid': 'rag-system', 'title': 'RAG System', 'tags': ['rag'], 'timezone': 'browser',
        'schemaVersion': 39, 'version': 1, 'editable': True, 'refresh': '5s',
        'time': {'from': 'now-30m', 'to': 'now'}, 'panels': panels}
out = Path('infra/grafana/dashboards/rag.json')
out.write_text(json.dumps(dash, indent=2), encoding='utf-8')
print('wrote', out, 'with', len(panels), 'panels')