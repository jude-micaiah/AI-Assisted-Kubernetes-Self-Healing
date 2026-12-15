"""Unit tests for Kubernetes remediation safeguards."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from self_healing import main as controller


def test_dry_run_does_not_modify_kubernetes():
    assert controller.remediate(execute=False) == "dry_run"


def test_remediation_requires_authorization(monkeypatch):
    monkeypatch.setenv("ALLOW_REMEDIATION", "false")

    result = controller.remediate(execute=True)

    assert result == "blocked_requires_ALLOW_REMEDIATION_true"


def test_zero_replicas_prevents_restart(monkeypatch):
    monkeypatch.setenv("ALLOW_REMEDIATION", "true")

    deployment = SimpleNamespace(
        spec=SimpleNamespace(replicas=0)
    )

    with patch("kubernetes.config.load_kube_config"), \
         patch("kubernetes.client.AppsV1Api") as api_class:

        api = api_class.return_value
        api.read_namespaced_deployment.return_value = deployment

        result = controller.remediate(execute=True)

        assert result == "blocked_zero_replicas"
        api.patch_namespaced_deployment.assert_not_called()


def test_authorized_restart_requests_deployment_patch(monkeypatch):
    monkeypatch.setenv("ALLOW_REMEDIATION", "true")
    monkeypatch.setenv("K8S_DEPLOYMENT", "service-a")
    monkeypatch.setenv("K8S_NAMESPACE", "default")

    deployment = SimpleNamespace(
        spec=SimpleNamespace(replicas=1)
    )

    with patch("kubernetes.config.load_kube_config"), \
         patch("kubernetes.client.AppsV1Api") as api_class:

        api = api_class.return_value
        api.read_namespaced_deployment.return_value = deployment

        result = controller.remediate(execute=True)

        assert result == "rolling_restart_requested"

        api.patch_namespaced_deployment.assert_called_once()

        args = api.patch_namespaced_deployment.call_args.args

        assert args[0] == "service-a"
        assert args[1] == "default"


def test_kubernetes_configuration_fallback(monkeypatch):
    monkeypatch.setenv("ALLOW_REMEDIATION", "true")

    deployment = SimpleNamespace(
        spec=SimpleNamespace(replicas=1)
    )

    from kubernetes import config

    with patch(
        "kubernetes.config.load_kube_config",
        side_effect=config.ConfigException("No local configuration")
    ), patch(
        "kubernetes.config.load_incluster_config"
    ) as fallback, patch(
        "kubernetes.client.AppsV1Api"
    ) as api_class:

        api_class.return_value.read_namespaced_deployment.return_value = deployment

        result = controller.remediate(execute=True)

        assert result == "rolling_restart_requested"
        fallback.assert_called_once()
