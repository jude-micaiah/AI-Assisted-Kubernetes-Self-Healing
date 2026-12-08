"""AI-assisted Kubernetes self-healing proof-of-concept controller."""
import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import requests
from sklearn.ensemble import IsolationForest
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

PROM = os.getenv('PROMETHEUS_URL', 'http://127.0.0.1:9090')
CSV = Path('experiments/datasets/service_a_metrics.csv')
MODEL = Path('experiments/models/isolation_forest.joblib')
LOG = Path('experiments/results/incidents.jsonl')
FEATURES = ['request_rate', 'average_latency']
QUERIES = {
 'request_rate': 'sum(rate(service_a_requests_total{job="service-a",endpoint="/"}[1m])) or vector(0)',
 'error_rate': 'sum(rate(service_a_requests_total{job="service-a",status=~"5.."}[1m])) or vector(0)',
 'average_latency': '(sum(rate(service_a_request_duration_seconds_sum{job="service-a",endpoint="/"}[1m])) / clamp_min(sum(rate(service_a_request_duration_seconds_count{job="service-a",endpoint="/"}[1m])), 0.000001)) or vector(0)',
 'up': 'min(up{job="service-a"}) or vector(0)',
}

def log_event(data):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    data = {'time': datetime.now(timezone.utc).isoformat(), **data}
    with LOG.open('a') as out:
        out.write(json.dumps(data) + '\n')
    print(json.dumps(data))

def train():
    df = pd.read_csv(CSV).replace([np.inf, -np.inf], np.nan)
    df = df.dropna(subset=FEATURES)
    df = df[(df.request_rate > 0) & (df.average_latency > 0)]
    if len(df) < 20 or df[FEATURES].nunique().min() < 2:
        raise ValueError(f'Insufficient varied active observations: {len(df)}')
    model = make_pipeline(StandardScaler(), IsolationForest(n_estimators=150, contamination=0.05, random_state=42))
    model.fit(df[FEATURES])
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, MODEL)
    log_event({'event': 'model_trained', 'active_rows': len(df)})

def prom_query(query):
    response = requests.get(PROM + '/api/v1/query', params={'query': query}, timeout=10)
    response.raise_for_status()
    payload = response.json()
    if payload.get('status') != 'success' or not payload['data']['result']:
        raise RuntimeError(f'Prometheus query unavailable: {query}')
    result = float(payload['data']['result'][0]['value'][1])
    if not np.isfinite(result):
        raise RuntimeError('Nonfinite metric')
    return result

def observe():
    return {key: prom_query(query) for key, query in QUERIES.items()}

def decide(metrics, model):
    if metrics['up'] < 1:
        return 'alert_target_down', False
    if metrics['request_rate'] <= 0:
        return 'idle', False
    row = pd.DataFrame([{key: metrics[key] for key in FEATURES}])
    anomaly = model.predict(row)[0] == -1
    if anomaly and metrics['error_rate'] > 0:
        return 'anomaly_with_server_errors', True
    return ('anomaly_no_server_errors' if anomaly else 'normal'), False

def remediate(execute=False):
    if not execute:
        return 'dry_run'
    if os.getenv('ALLOW_REMEDIATION') != 'true':
        return 'blocked_requires_ALLOW_REMEDIATION_true'
    from kubernetes import client, config
    try:
        config.load_kube_config()
    except config.ConfigException:
        config.load_incluster_config()
    deployment = os.getenv('K8S_DEPLOYMENT', 'service-a')
    namespace = os.getenv('K8S_NAMESPACE', 'default')
    api = client.AppsV1Api()
    current = api.read_namespaced_deployment(deployment, namespace)
    if (current.spec.replicas or 0) < 1:
        return 'blocked_zero_replicas'
    stamp = datetime.now(timezone.utc).isoformat()
    api.patch_namespaced_deployment(deployment, namespace, {'spec': {'template': {'metadata': {'annotations': {'self-healing/restartedAt': stamp}}}}})
    return 'rolling_restart_requested'

def monitor(once=False, execute=False, interval=15):
    model = joblib.load(MODEL)  # Load only locally generated trusted model files.
    consecutive = 0
    last_action = 0.0
    while True:
        try:
            metrics = observe()
            status, candidate = decide(metrics, model)
            consecutive = consecutive + 1 if candidate else 0
            event = {'event': 'observation', 'status': status, 'metrics': metrics}
            if consecutive >= 3 and time.monotonic() - last_action > 300:
                event['remediation'] = remediate(execute)
                if event['remediation'] in ('dry_run', 'rolling_restart_requested'):
                    last_action = time.monotonic()
                consecutive = 0
            log_event(event)
        except Exception as exc:
            log_event({'event': 'monitoring_error', 'error': str(exc)})
            if once:
                raise
        if once:
            return
        time.sleep(interval)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['train', 'once', 'monitor'])
    parser.add_argument('--execute', action='store_true', help='Allow real remediation only with ALLOW_REMEDIATION=true')
    parser.add_argument('--interval', type=int, default=15)
    args = parser.parse_args()
    if args.command == 'train':
        train()
    else:
        monitor(once=args.command == 'once', execute=args.execute, interval=args.interval)

if __name__ == '__main__':
    main()
