from muletrace.serving.benchmark import minute_window, parse_report, summarise

COLD = (
    "REPORT RequestId: 819f6481\tDuration: 279600.05 ms\tBilled Duration: 283832 ms\t"
    "Memory Size: 3008 MB\tMax Memory Used: 667 MB\tInit Duration: 4231.05 ms\t"
)
WARM = (
    "REPORT RequestId: 3eaf65d9\tDuration: 52.33 ms\tBilled Duration: 53 ms\t"
    "Memory Size: 1024 MB\tMax Memory Used: 412 MB\t"
)


def test_a_cold_report_carries_its_init_duration() -> None:
    assert parse_report(COLD) == {
        "duration_ms": 279600.05,
        "billed_ms": 283832.0,
        "memory_mb": 3008.0,
        "max_memory_mb": 667.0,
        "init_ms": 4231.05,
    }


def test_a_warm_report_has_no_init_duration() -> None:
    report = parse_report(WARM)
    assert report is not None
    assert "init_ms" not in report
    assert report["billed_ms"] == 53.0


def test_other_log_lines_are_ignored() -> None:
    assert parse_report("START RequestId: 3eaf65d9 Version: $LATEST") is None
    assert parse_report("INIT_REPORT Init Duration: 10000.18 ms\tPhase: init") is None


def test_summary_percentiles() -> None:
    summary = summarise([float(value) for value in range(1, 101)])
    assert summary == {
        "count": 100,
        "p50": 50.5,
        "p95": 95.0,
        "p99": 99.0,
        "mean": 50.5,
        "max": 100.0,
    }
    assert summarise([]) == {"count": 0}


def test_minute_window_covers_the_run_in_whole_minutes() -> None:
    assert minute_window(120.0, 245.5) == (120, 300, 180)
    assert minute_window(130.0, 150.0) == (120, 180, 60)
    assert minute_window(120.0, 120.0) == (120, 120, 60)
