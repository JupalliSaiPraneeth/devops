from __future__ import annotations


def test_health_metrics_and_monitoring_summary(test_client):
    health = test_client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"

    raw = test_client.get("/metrics")
    assert raw.status_code == 200
    assert "config_manager_http_requests_total" in raw.text

    summary = test_client.get("/monitoring/summary")
    assert summary.status_code == 200
    body = summary.json()
    assert "total_requests" in body
    assert "validations" in body
    assert "endpoints" in body
    assert "raw_prometheus_text" in body
