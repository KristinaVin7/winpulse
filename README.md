# WinPulse

Read-only resource-pressure diagnostics for Windows and a portable subset on Linux/macOS. Samples CPU, RAM, free disk space, disk throughput/activity, paging counters when supported, and the busiest processes. On Windows counts Run/RunOnce entries and Startup-folder files and optionally summarizes recent critical/error event IDs.

```sh
python -m pip install .
winpulse --seconds 3 --samples 3 --events --output report.json
```

Python 3.11+ and psutil. Version 0.2.0 adds repeated samples and comparison, per-device disk busy-time deltas (or Windows CIM idle-counter estimates), paging-rate hints where available, and broader startup counts. Missing counters are reported as unavailable; Windows psutil swap I/O counters are not reliable. No disk names or process names by default (`--process-names` opts in). PIDs and system metrics can still be sensitive. No settings changes, deletion or process termination. Thresholds and short-term trends are clues, not a proof of memory leaks or root cause. Event counts are sampled (up to 500 errors per log), grouped by ID. Startup counts are not exhaustive (services and scheduled tasks are not enumerated). Review reports before sharing.

## Development

`python -m unittest -v` runs offline regression tests. Windows WMI/CIM, event log and registry behavior require validation on real Windows. CLI preview.
