#!/usr/bin/env python3
"""Capstone final integration test: simulated decision path + optional real restart.

Run from the project root with PYTHONPATH=src. Real restart requires both
--execute-restart and ALLOW_REMEDIATION=true; never silently modifies workloads.
"""
import argparse
import importlib
import json
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

RESULTS = Path('experiments/results/final_integration_test.json')


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def check(name, fn, outcomes):
    try:
        detail = fn()
        outcomes.append({'check': name, 'status': 'PASS', 'detail': detail})
        print(f'[PASS] {name}: {detail}')
    except Exception as exc:
        outcomes.append({'check': name, 'status': 'FAIL', 'error': f'{type(exc).__name__}: {exc}'})
        print(f'[FAIL] {name}: {exc}')


class StubModel:
    """A deliberately anomalous prediction for controller logic testing ONLY."""
    def predict(self, frame):
        return [-1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute-restart', action='store_true', help='Opt into one real Service A rolling restart')
    parser.add_argument('--timeout', type=int, default=180)
    args = parser.parse_args()
    if args.execute_restart and os.getenv('ALLOW_REMEDIATION') != 'true':
        parser.error('Real restart requires ALLOW_REMEDIATION=true')

    m = importlib.import_module('self_healing.main')
    outcomes = []
    print('Final integration test started:', utc_now())

    def normal_idle():
        status, candidate = m.decide({'up': 1, 'request_rate': 0, 'error_rate': 0, 'average_latency': 0}, StubModel())
        assert status == 'idle' and not candidate, (status, candidate)
        return 'idle does not trigger remediation'
    check('Idle traffic safety', normal_idle, outcomes)

    def down_target():
        status, candidate = m.decide({'up': 0, 'request_rate': 0, 'error_rate': 0, 'average_latency': 0}, StubModel())
        assert status == 'alert_target_down' and not candidate, (status, candidate)
        return 'target-down alert without restart'
    check('Unavailable target safety', down_target, outcomes)

    def anomalous_without_errors():
        status, candidate = m.decide({'up': 1, 'request_rate': 2, 'error_rate': 0, 'average_latency': 0.1}, StubModel())
        assert status == 'anomaly_no_server_errors' and not candidate, (status, candidate)
        return 'simulated AI anomaly alone does not restart'
    check('Anomaly without server errors', anomalous_without_errors, outcomes)

    def anomalous_with_errors():
        status, candidate = m.decide({'up': 1, 'request_rate': 2, 'error_rate': 0.25, 'average_latency': 0.1}, StubModel())
        assert status == 'anomaly_with_server_errors' and candidate, (status, candidate)
        return 'simulated anomaly + HTTP 5xx is remediation candidate'
    check('Anomaly with server errors', anomalous_with_errors, outcomes)

    def dry_run_guard():
        assert m.remediate(execute=False) == 'dry_run'
        with patch.dict(os.environ, {'ALLOW_REMEDIATION': 'false'}):
            assert m.remediate(execute=True) == 'blocked_requires_ALLOW_REMEDIATION_true'
        return 'dry-run and explicit permission gate verified'
    check('Remediation permission safeguards', dry_run_guard, outcomes)

    def consecutive_logic():
        """Exercise actual monitor() logic with mocks, without Kubernetes mutation."""
        metrics = {'up': 1.0, 'request_rate': 2.0, 'error_rate': 0.25, 'average_latency': 0.1}
        events = []
        calls = []
        original_monotonic = m.time.monotonic
        tick = [400.0]
        def fake_monotonic():
            tick[0] += 16
            return tick[0]
        def fake_remediate(execute=False):
            calls.append(execute)
            return 'dry_run'
        def fake_sleep(seconds):
            if len(events) >= 3:
                raise StopIteration('three observations completed')
        with patch.object(m.joblib, 'load', return_value=StubModel()), \
             patch.object(m, 'observe', return_value=metrics), \
             patch.object(m, 'remediate', side_effect=fake_remediate), \
             patch.object(m, 'log_event', side_effect=lambda event: events.append(event)), \
             patch.object(m.time, 'monotonic', side_effect=fake_monotonic), \
             patch.object(m.time, 'sleep', side_effect=fake_sleep):
            try:
                m.monitor(once=False, execute=False, interval=0)
            except StopIteration:
                pass
        assert len(events) == 3, events
        assert calls == [False], calls
        assert events[-1].get('remediation') == 'dry_run', events[-1]
        return 'three simulated qualifying observations -> exactly one dry-run action'
    check('Three-observation orchestration', consecutive_logic, outcomes)

    def live_prometheus():
        values = m.observe()
        assert values['up'] == 1.0, values
        return {'up': values['up'], 'request_rate': values['request_rate'], 'error_rate': values['error_rate']}
    check('Live Prometheus connectivity', live_prometheus, outcomes)

    def live_kubernetes():
        from kubernetes import client, config
        config.load_kube_config()
        api = client.AppsV1Api()
        namespace = os.getenv('K8S_NAMESPACE', 'default')
        deployment = os.getenv('K8S_DEPLOYMENT', 'service-a')
        dep = api.read_namespaced_deployment(deployment, namespace)
        assert (dep.status.available_replicas or 0) >= 1, 'No available replicas'
        return f'{namespace}/{deployment}: {dep.status.available_replicas} available replica(s)'
    check('Live Kubernetes deployment health', live_kubernetes, outcomes)

    if args.execute_restart:
        def real_restart_and_recovery():
            from kubernetes import client, config
            config.load_kube_config()
            api = client.AppsV1Api()
            namespace = os.getenv('K8S_NAMESPACE', 'default')
            deployment = os.getenv('K8S_DEPLOYMENT', 'service-a')
            assert deployment == 'service-a', 'Only service-a is permitted for this lab test'
            before = api.read_namespaced_deployment(deployment, namespace)
            assert (before.status.available_replicas or 0) >= 1, 'Deployment not healthy before test'
            response = m.remediate(execute=True)
            assert response == 'rolling_restart_requested', response
            deadline = time.monotonic() + args.timeout
            saw_new_revision = False
            original_generation = before.metadata.generation or 0
            while time.monotonic() < deadline:
                dep = api.read_namespaced_deployment(deployment, namespace)
                if (dep.metadata.generation or 0) > original_generation:
                    saw_new_revision = True
                desired = dep.spec.replicas or 0
                ready = dep.status.ready_replicas or 0
                updated = dep.status.updated_replicas or 0
                observed = dep.status.observed_generation or 0
                if saw_new_revision and observed >= dep.metadata.generation and ready >= desired and updated >= desired and desired > 0:
                    return f'rolling restart completed; {ready}/{desired} replicas ready'
                time.sleep(3)
            raise TimeoutError('Deployment rollout did not become ready within timeout')
        # A failed prerequisite means do not mutate Kubernetes.
        if any(row['status'] == 'FAIL' for row in outcomes):
            outcomes.append({'check': 'Real rolling restart and recovery', 'status': 'SKIP', 'detail': 'Preflight checks failed'})
            print('[SKIP] Real rolling restart: prerequisite check failed')
        else:
            check('Real rolling restart and recovery', real_restart_and_recovery, outcomes)
    else:
        outcomes.append({'check': 'Real rolling restart and recovery', 'status': 'SKIP', 'detail': 'Not authorized; run with --execute-restart and ALLOW_REMEDIATION=true'})
        print('[SKIP] Real rolling restart: not authorized')

    report = {
        'started': utc_now(),
        'mode': 'real_restart_opt_in' if args.execute_restart else 'safe_dry_run',
        'note': 'StubModel exercises controller decisions; does not measure real Isolation Forest detection accuracy.',
        'results': outcomes,
        'summary': {k: sum(x['status'] == k for x in outcomes) for k in ('PASS', 'FAIL', 'SKIP')}
    }
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(report, indent=2) + '\n')
    print('Saved report:', RESULTS)
    print('Summary:', report['summary'])
    return 1 if report['summary']['FAIL'] else 0


if __name__ == '__main__':
    sys.exit(main())
