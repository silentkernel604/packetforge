"""Evaluate the ingress of the one-way UDP multiple profile."""
import re


def distribution(config, counters, sent, *, arch=None, interfaces=()):
    """Never combine multiple counter sources for a queue."""
    result = {"status": "unavailable", "eligible": False}
    if (not isinstance(config, dict) or not isinstance(counters, dict)
            or type(sent) is not int or sent <= 0):
        return result
    if arch == "dpdk":
        if len(config) != 2:
            return dict(result, status="incomplete_counters")
    elif interfaces and set(config) != set(interfaces):
        return dict(result, status="incomplete_counters")
    candidates = []
    for dev, info in config.items():
        if not isinstance(info, dict):
            return result
        n = info.get("rxq", 0)
        if type(n) is not int or n < 1:
            return dict(result, status="incomplete_counters", port=dev)
        workers = info.get("workers")
        if (arch == "dpdk" or workers is not None) and (
                type(workers) is not int or not 1 <= workers <= n):
            return dict(result, status="invalid_workers", port=dev)
        bins = {}
        for path, value in counters.items():
            port, _, key = path.partition("/")
            if port != dev:
                continue
            # Restrict Linux matches to packet totals, excluding drops, bytes
            # and queue subcategories. DPDK uses our software counters only.
            m = re.fullmatch(r"(?:polled|driver)/rx[_-]?(?:queue[_-]?|q)?(\d+)[_-]packets",
                             key, re.I)
            if m:
                if int(m[1]) >= n or type(value) is not int or value < 0:
                    return dict(result, status="invalid_counters", port=dev)
                if int(m[1]) in bins:
                    return dict(result, status="ambiguous_counters")
                bins[int(m[1])] = value
        if len(bins) != n:
            return dict(result, status="incomplete_counters", port=dev)
        if sum(bins.values()):
            candidates.append((sum(bins.values()), dev, [bins[q] for q in range(n)]))
    if not candidates:
        return result
    total, dev, values = max(candidates)
    n = len(values)
    workers = config[dev].get("workers")
    result.update(port=dev, packets=values, shares_pct=[100*v/total for v in values],
                  active=sum(v > 0 for v in values), rxq=n, workers=workers)
    if not 0.9*sent <= total <= 1.1*sent or sum(x[0] for x in candidates)-total > 0.1*sent:
        return dict(result, status="traffic_mismatch")
    if n == 1:
        return dict(result, status="single_queue")
    if workers:
        loads = [sum(values[i::workers]) for i in range(workers)]
        result["worker_packets"] = loads
        if workers == 1:
            return dict(result, status="single_worker")
    if min(values) == 0:
        return dict(result, status="idle_queue")
    if min(values) * 2*n < total or max(values) * n > 2*total:
        return dict(result, status="skewed")
    return dict(result, status="distributed", eligible=True)
