from avatar_agent.worker import latency_report


def test_latency_report_keeps_stages_in_ms_and_drops_the_rest():
    metrics = {"llm_node_ttft": 0.4123, "tts_node_ttfb": 0.2, "llm_node_tps": 90.0}
    assert latency_report(metrics) == {"llm_node_ttft": 412, "tts_node_ttfb": 200}


def test_latency_report_is_none_without_stage_timings():
    assert latency_report({}) is None
    assert latency_report({"started_speaking_at": 1.0}) is None
