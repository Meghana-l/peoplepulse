"""The public benchmark (mocked network) and the HTTP route."""
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from lib import benchmark, metrics


@pytest.fixture(autouse=True)
def fresh_cache():
    benchmark._cache.clear()


FRED = {"observations": [{"date": "2026-08-01", "value": "0.9"}, {"date": "2026-09-01", "value": "."},
                         {"date": "2026-10-01", "value": "1.0"}]}


def test_parse_skips_missing_values():
    assert benchmark.parse_observations(FRED) == [{"month": "2026-08", "rate": 0.9}, {"month": "2026-10", "rate": 1.0}]


def test_no_key_means_clearly_labelled_sample():
    b = benchmark.get_benchmark(env={})
    assert b["source"] == "sample" and "SAMPLE" in b["note"] and len(b["rows"]) == 36


def test_live_path_uses_the_fred_series_and_never_leaks_the_key():
    seen = []

    def fake(url, timeout=12):
        seen.append(url)
        return json.dumps(FRED).encode()

    b = benchmark.get_benchmark(env={"FRED_API_KEY": "SECRETKEY123"}, fetch=fake)
    assert b["source"] == "live" and b["series"] == "JTS5200QUR"
    assert "series_id=JTS5200QUR" in seen[0] and "observation_start=2023-11-01" in seen[0]
    assert "SECRETKEY123" not in json.dumps(b)


def test_failure_falls_back_to_sample_without_echoing_the_key():
    def down(url, timeout=12):
        raise OSError("boom " + url)
    b = benchmark.get_benchmark(env={"FRED_API_KEY": "SECRETKEY123"}, fetch=down)
    assert b["source"] == "sample" and "SECRETKEY123" not in json.dumps(b)


def test_result_is_cached_between_calls():
    calls = []

    def fake(url, timeout=12):
        calls.append(1)
        return json.dumps(FRED).encode()
    env = {"FRED_API_KEY": "k"}
    benchmark.get_benchmark(env=env, fetch=fake)
    benchmark.get_benchmark(env=env, fetch=fake)
    assert len(calls) == 1


def test_compare_lines_up_months_and_averages(wh):
    bench = {"source": "live", "note": "n", "series": "S", "rows": [{"month": "2026-09", "rate": 1.0}, {"month": "2026-10", "rate": 1.2}]}
    out = benchmark.compare(metrics.monthly_workforce(wh), bench)
    assert out["months_compared"] == 2 and out["industry_average_12m"] == 1.1
    firm = {r["month"]: r["quits_rate"] for r in metrics.monthly_workforce(wh)}
    assert out["firm_average_12m"] == round((firm["2026-09"] + firm["2026-10"]) / 2, 2)


@pytest.fixture()
def server():
    import dev_server
    srv = ThreadingHTTPServer(("127.0.0.1", 0), dev_server.Dev)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def post(url, body, role=None, raw=None):
    data = raw if raw is not None else json.dumps(body).encode()
    req = urllib.request.Request(url + "/api/graphql", data=data, method="POST",
                                 headers={"Content-Type": "application/json", **({"X-Role": role} if role else {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_http_route_enforces_the_role_header(server):
    s, out = post(server, {"query": "{ employees { employeeId } overview { headcount } }"}, role="executive")
    assert s == 200 and out["data"]["employees"] is None and out["data"]["overview"]["headcount"] > 0
    s, out = post(server, {"query": "{ employees(limit: 2) { employeeId } }"}, role="hr_admin")
    assert len(out["data"]["employees"]) == 2


def test_http_route_rejects_bad_json_and_serves_the_page(server):
    s, out = post(server, None, raw=b"{not json")
    assert s == 400 and out["errors"]
    html = urllib.request.urlopen(server + "/").read().decode()
    assert "PeoplePulse" in html and "/api/graphql" in html
