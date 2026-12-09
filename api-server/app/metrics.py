from prometheus_client import Counter, Gauge, Histogram

SERVICE_UP = Gauge(
    "planespotter_service_up",
    "Whether a backend service is reachable (1=up, 0=down)",
    ["service"],
)
SERVICE_LATENCY = Histogram(
    "planespotter_service_latency_seconds",
    "Latency of health probe to a backend service",
    ["service"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)
CACHE_HITS = Counter("planespotter_cache_hits_total", "Redis cache hits for position lookups")
CACHE_MISSES = Counter("planespotter_cache_misses_total", "Redis cache misses for position lookups")
AIRCRAFT_TRACKED = Gauge("planespotter_aircraft_tracked_total", "Aircraft positions currently in Redis")
LLM_LATENCY = Histogram(
    "planespotter_llm_request_seconds",
    "Time the language model took to answer, by feature",
    ["feature"],
    buckets=(0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 30.0, 60.0, 120.0),
)
LLM_FIRST_TOKEN = Histogram(
    "planespotter_llm_first_token_seconds",
    "Time until the language model's first words when streaming, by feature",
    ["feature"],
    buckets=(0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 30.0, 60.0),
)
LLM_TOKENS = Counter(
    "planespotter_llm_tokens_total",
    "Tokens the language model read (prompt) and wrote (completion), by feature",
    ["feature", "kind"],
)


def llm_summary() -> dict:
    """The model's counts by feature, since this process started: answers, their mean time and
    mean time to first words, tokens read and written, and tokens written per second of answer."""
    features: dict[str, dict] = {}
    for metric, field in ((LLM_LATENCY, "answer"), (LLM_FIRST_TOKEN, "first_words")):
        for family in metric.collect():
            for sample in family.samples:
                feature = features.setdefault(sample.labels["feature"], {})
                if sample.name.endswith("_count"):
                    feature[f"{field}_count"] = sample.value
                elif sample.name.endswith("_sum"):
                    feature[f"{field}_sum"] = sample.value
    for family in LLM_TOKENS.collect():
        for sample in family.samples:
            if sample.name.endswith("_total"):
                feature = features.setdefault(sample.labels["feature"], {})
                feature[f"{sample.labels['kind']}_tokens"] = sample.value
    summary = {}
    for name, f in features.items():
        answers, seconds = f.get("answer_count", 0), f.get("answer_sum", 0)
        firsts = f.get("first_words_count", 0)
        written = f.get("completion_tokens", 0)
        summary[name] = {
            "answers": int(answers),
            "answer_seconds": seconds / answers if answers else None,
            "first_words_seconds": f["first_words_sum"] / firsts if firsts else None,
            "prompt_tokens": f.get("prompt_tokens", 0),
            "completion_tokens": written,
            "tokens_per_second": written / seconds if seconds else None,
        }
    return summary
