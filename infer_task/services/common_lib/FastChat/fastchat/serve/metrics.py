from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, disable_created_metrics
from prometheus_client.multiprocess import MultiProcessCollector

import time
import numpy as np
from typing import Dict, List
from dataclasses import dataclass

disable_created_metrics()


@dataclass
class Stats:
    first_cost: float
    total_cost: float
    prompt_tokens: int
    generation_tokens: float
    cache_hit_ratio: float = 0.0


class Metrics:
    def __init__(self, labelnames: List[str]):
        self._label_names = labelnames

        self.counter_request_count = Counter(
            name="worker::request_count",
            documentation="Total number of requests",
            labelnames=labelnames)

        self.counter_prompt_tokens = Counter(
            name="worker::prompt_tokens",
            documentation="Total number of prompt tokens",
            labelnames=labelnames)
        self.counter_generation_tokens = Counter(
            name="worker::generation_tokens",
            documentation="Total number of generation tokens",
            labelnames=labelnames)
        self.counter_total_cost = Counter(
            name="worker::total_cost",
            documentation="Total cost of requests",
            labelnames=labelnames)

        self.gauge_prompt_tokens = Gauge(
            name="worker::avg_prompt_tokens",
            documentation="Average prompt tokens per request",
            labelnames=labelnames)
        self.gauge_generation_tokens = Gauge(
            name="worker::avg_generation_tokens",
            documentation="Average generation tokens per request",
            labelnames=labelnames)

        self.gauge_cache_block_hit_ratio = Gauge(
            name="worker::avg_cache_block_hit_ratio",
            documentation="Average cache block hit ratio per request",
            labelnames=labelnames)

        self.gauge_avg_prompt_throughput_toks_per_s = Gauge(
            name="worker::avg_prompt_throughput_toks_per_s",
            documentation="Average prefill throughput in tokens/s.",
            labelnames=labelnames)
        self.gauge_avg_generation_throughput_toks_per_s = Gauge(
            name="worker::avg_generation_throughput_toks_per_s",
            documentation="Average generation throughput in tokens/s.",
            labelnames=labelnames)

        self.histogram_time_to_first_token = Histogram(
            name="worker::time_to_first_token_seconds",
            documentation="Histogram of time to first token in seconds.",
            labelnames=labelnames,
            buckets=[
                0.001, 0.005, 0.01, 0.02, 0.04, 0.06, 0.08, 0.1, 0.25, 0.5,
                0.75, 1.0, 2.5, 5.0, 7.5, 10.0
            ])
        self.histogram_time_per_output_token = Histogram(
            name="worker::time_per_output_token_seconds",
            documentation="Histogram of time per output token in seconds.",
            labelnames=labelnames,
            buckets=[
                0.01, 0.025, 0.05, 0.075, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.75,
                1.0, 2.5
            ])
        self.histogram_e2e_request_latency = Histogram(
            name="worker::e2e_request_latency_seconds",
            documentation="Histogram of end to end request latency in seconds.",
            labelnames=labelnames,
            buckets=[0.5, 1.0, 2.5, 5.0, 10.0, 15.0, 20.0, 30.0, 40.0, 50.0, 60.0])

    def log_prometheus(self, stats: Stats, labels: Dict[str, str]):
        # set default value for missing/null value labels
        for label_name in self._label_names:
            if labels.get(label_name) is None or labels.get(label_name).strip() == "":
                labels[label_name] = "unknown"

        if not stats.cache_hit_ratio:
            stats.cache_hit_ratio = 0.

        self.counter_request_count.labels(**labels).inc()
        self.counter_prompt_tokens.labels(**labels).inc(stats.prompt_tokens)
        self.counter_generation_tokens.labels(**labels).inc(stats.generation_tokens)
        self.counter_total_cost.labels(**labels).inc(stats.total_cost)

        self.gauge_prompt_tokens.labels(**labels).set(stats.prompt_tokens)
        self.gauge_generation_tokens.labels(**labels).set(stats.generation_tokens)
        self.gauge_cache_block_hit_ratio.labels(**labels).set(stats.cache_hit_ratio)
        self.gauge_avg_prompt_throughput_toks_per_s.labels(
            **labels).set(stats.prompt_tokens / stats.total_cost)
        self.gauge_avg_generation_throughput_toks_per_s.labels(
            **labels).set(stats.generation_tokens / stats.total_cost)
        self.histogram_time_to_first_token.labels(
            **labels).observe(stats.first_cost)
        self.histogram_e2e_request_latency.labels(
            **labels).observe(stats.total_cost)
        self.histogram_time_per_output_token.labels(
            **labels).observe(stats.total_cost / stats.generation_tokens)


class ApiMetrics:
    def __init__(self, labelnames: List[str]):
        self.registry = CollectorRegistry()
        self.multiprocess_collector = MultiProcessCollector(self.registry)

        self._label_names = labelnames
        self.gauge_prompt_tokens = Gauge(
            name="api::avg_prompt_tokens",
            documentation="Average prompt tokens per request",
            labelnames=labelnames)
        self.gauge_generation_tokens = Gauge(
            name="api::avg_generation_tokens",
            documentation="Average generation tokens per request",
            labelnames=labelnames)

        self.gauge_avg_prompt_throughput_toks_per_s = Gauge(
            name="api::avg_prompt_throughput_toks_per_s",
            documentation="Average prefill throughput in tokens/s.",
            labelnames=labelnames)
        self.gauge_avg_generation_throughput_toks_per_s = Gauge(
            name="api::avg_generation_throughput_toks_per_s",
            documentation="Average generation throughput in tokens/s.",
            labelnames=labelnames)

        self.histogram_time_to_first_token = Histogram(
            name="api::time_to_first_token_seconds",
            documentation="Histogram of time to first token in seconds.",
            labelnames=labelnames,
            buckets=[
                0.001, 0.005, 0.01, 0.02, 0.04, 0.06, 0.08, 0.1, 0.25, 0.5,
                0.75, 1.0, 2.5, 5.0, 7.5, 10.0
            ])
        self.histogram_time_per_output_token = Histogram(
            name="api::time_per_output_token_seconds",
            documentation="Histogram of time per output token in seconds.",
            labelnames=labelnames,
            buckets=[
                0.01, 0.025, 0.05, 0.075, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.75,
                1.0, 2.5
            ])
        self.histogram_e2e_request_latency = Histogram(
            name="api::e2e_request_latency_seconds",
            documentation="Histogram of end to end request latency in seconds.",
            labelnames=labelnames,
            buckets=[0.5, 1.0, 2.5, 5.0, 10.0, 15.0, 20.0, 30.0, 40.0, 50.0, 60.0])
        self.request_counter = Counter(
            name="api::request_counter",
            documentation="number of requests of worker",
            labelnames=labelnames)
        self.error_request_counter = Counter(
            name="api::error_request_counter",
            documentation="number of error requests",
            labelnames=["is_stress", "status_code"],
        )


    def log_prometheus(self, stats: Stats, labels: Dict[str, str]):
        # set default value for missing/null value labels
        for label_name in self._label_names:
            if labels.get(label_name) is None or labels.get(label_name).strip() == "":
                labels[label_name] = "unknown"

        self.gauge_prompt_tokens.labels(**labels).set(stats.prompt_tokens)
        self.gauge_generation_tokens.labels(**labels).set(stats.generation_tokens)
        self.gauge_avg_prompt_throughput_toks_per_s.labels(
            **labels).set(stats.prompt_tokens / stats.total_cost)
        self.gauge_avg_generation_throughput_toks_per_s.labels(
            **labels).set(stats.generation_tokens / stats.total_cost)
        self.histogram_time_to_first_token.labels(
            **labels).observe(stats.first_cost)
        self.histogram_e2e_request_latency.labels(
            **labels).observe(stats.total_cost)
        self.histogram_time_per_output_token.labels(
            **labels).observe(stats.total_cost / stats.generation_tokens)
        self.request_counter.labels(**labels).inc()

    def log_error_request(self, labels: Dict[str, str]):
        self.error_request_counter.labels(**labels).inc()


# metric指标
infer_api_metrics = ApiMetrics(["model_name", "adapter_name", "app_id", "user_scenario", "is_stress", "request_model_name"])
