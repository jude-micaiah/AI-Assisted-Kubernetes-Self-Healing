# Self-Healing AI Completion Package

Extract into the **existing repository root**. Existing collectors, deployments, and datasets are not overwritten.

## Installation (Terminal 1)

```bash
bash scripts/setup_ai_system.sh
```

## Later: coordinated final testing

Keep the Prometheus port-forward active in Terminal 2 (`kubectl port-forward service/prometheus 9090:9090`). In Terminal 1:

```bash
bash scripts/final_test.sh
export PYTHONPATH="$PWD/src"
python -m self_healing.main monitor
```

Stop monitoring using Ctrl+C in its terminal. The controller defaults to dry-run. For a *controlled lab test only*, real rolling restarts require BOTH `--execute` and `ALLOW_REMEDIATION=true`:

```bash
ALLOW_REMEDIATION=true python -m self_healing.main monitor --execute
```

Remediation requires three consecutive anomalous readings accompanied by positive 5xx rate and a five-minute cooldown. Target-down is alert-only. A restart request does not prove recovery; confirm rollout and service health during the final test.

## Important limitations

The current 31 active training observations are only enough for a preliminary demonstration model. No detection accuracy or verified recovery claims can be made without controlled fault injection and separate evaluation data. This package intentionally does not overwrite the existing historical collector or change Kubernetes resources. `joblib` files must be loaded only from trusted local sources.
