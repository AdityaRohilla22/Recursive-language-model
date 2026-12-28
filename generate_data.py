import json
import os
import random
from datetime import datetime, timedelta, timezone


def make_agg_cases(rng):
    cases = []

    # agg_01: filtered log lines
    services = ["auth", "payments", "search", "billing", "notify"]
    levels = ["INFO", "INFO", "INFO", "WARN", "ERROR"]
    base = datetime(2026, 6, 1, 0, 0, 0, tzinfo=timezone.utc)
    lines = []
    expected_count = 0
    for i in range(450):
        ts = (base + timedelta(seconds=i * 37)).strftime("%Y-%m-%dT%H:%M:%SZ")
        level = rng.choice(levels)
        svc = rng.choice(services)
        latency = rng.randint(20, 950)
        status = 500 if level == "ERROR" else 200
        if level == "ERROR" and svc == "payments" and latency > 500:
            expected_count += 1
        lines.append(f"{ts} {level} service={svc} user=u{1000 + i} latency_ms={latency} status={status}")
    cases.append({
        "id": "agg_01",
        "category": "aggregation",
        "task": (
            "How many log lines have level ERROR for service=payments with latency_ms "
            "strictly greater than 500? Return only the integer."
        ),
        "context": "\n".join(lines),
        "expected": str(expected_count),
    })

    # agg_02: filtered CSV sum
    regions = ["north", "south", "east", "west"]
    categories = ["hardware", "software", "services"]
    statuses = ["completed", "pending", "refunded"]
    rows = ["order_id,region,category,status,amount"]
    total = 0
    for i in range(1, 401):
        region = rng.choice(regions)
        cat = rng.choice(categories)
        st = rng.choice(statuses)
        amt = rng.randint(50, 1200)
        if region == "west" and cat == "hardware" and st == "completed":
            total += amt
        rows.append(f"ORD-{i:04d},{region},{cat},{st},{amt}")
    cases.append({
        "id": "agg_02",
        "category": "aggregation",
        "task": (
            "What is the exact integer sum of `amount` for all rows where region is 'west', "
            "category is 'hardware', and status is 'completed'? Return only the integer."
        ),
        "context": "\n".join(rows),
        "expected": str(total),
    })

    # agg_03: sensor with highest average temperature
    sensors = [f"SENS-{i:02d}" for i in range(1, 16)]
    sums = {s: 0.0 for s in sensors}
    counts = {s: 0 for s in sensors}
    readings = []
    for i in range(450):
        s = sensors[i % len(sensors)]
        temp = round(rng.uniform(20.0, 30.0), 1)
        if s == "SENS-11" and counts[s] < 12:
            temp = round(rng.uniform(85.0, 95.0), 1)
        sums[s] += temp
        counts[s] += 1
        readings.append(f"tick={i:03d} sensor={s} temp_c={temp} ok=true")
    rng.shuffle(readings)
    top_sensor = max(sensors, key=lambda s: sums[s] / counts[s])
    cases.append({
        "id": "agg_03",
        "category": "aggregation",
        "task": (
            "Which single sensor has the highest average temp_c across all readings? "
            "Return only the sensor ID (e.g. SENS-01)."
        ),
        "context": "\n".join(readings),
        "expected": top_sensor,
    })

    return cases


def make_multihop_cases(rng):
    cases = []

    # hop_01: ID -> ticket -> vault -> override code
    lines = [
        f"[REC-{2000 + i}] Routine audit entry. See TKT-{6000 + i} for archive box VLT-{200 + (i % 80)}."
        for i in range(350)
    ]
    lines.extend([
        "[REC-1000] Escalation opened for quarterly key rotation. Linked ticket: TKT-4821.",
        "[TKT-4821] Approved by security lead. Physical key sheet stored inside vault VLT-093.",
        "[VLT-093] Active override code recorded on envelope: ORION-742.",
    ])
    rng.shuffle(lines)
    cases.append({
        "id": "hop_01",
        "category": "multi_hop",
        "task": (
            "Starting at REC-1000, follow the referenced IDs across the records until you reach "
            "the active override code. Return only the override code."
        ),
        "context": "\n".join(lines),
        "expected": "ORION-742",
    })

    # hop_02: project -> owner -> locker -> room -> PIN
    names = ["Rohan Mehta", "Ananya Iyer", "Vikram Joshi", "Meera Kulkarni", "Kabir Sen", "Neha Verma"]
    lines = []
    for i in range(350):
        person = rng.choice(names)
        lines.append(
            f"NOTE-{i:03d}: {person} checked out equipment for Project P-{300 + i} "
            f"from locker #{200 + i} in room B-{100 + (i % 50)}."
        )
    lines.extend([
        "NOTE-901: Project Cobalt is officially led by Priya Nair starting Q3.",
        "NOTE-902: Priya Nair transferred all hardware tokens to badge locker #047.",
        "NOTE-903: During renovation, badge locker #047 was relocated to room C-412.",
        "NOTE-904: Door access PIN for room C-412 was updated to 839204.",
    ])
    rng.shuffle(lines)
    cases.append({
        "id": "hop_02",
        "category": "multi_hop",
        "task": (
            "Find who leads Project Cobalt, trace their badge locker to its relocated room, "
            "and return that room's door access PIN. Return only the 6-digit PIN."
        ),
        "context": "\n".join(lines),
        "expected": "839204",
    })

    # hop_03: 4-hop package dependency chain
    lines = [
        f"pkg_{100 + i} depends on pkg_{100 + ((i + 7) % 300)} | status: active"
        for i in range(350)
    ]
    lines.extend([
        "pkg_alpha depends on pkg_m42 | status: active",
        "pkg_m42 depends on pkg_r19 | status: active",
        "pkg_r19 depends on pkg_t88 | status: active",
        "pkg_t88 depends on pkg_zenith | status: active",
        "pkg_zenith depends on none | status: stable-leaf",
    ])
    rng.shuffle(lines)
    cases.append({
        "id": "hop_03",
        "category": "multi_hop",
        "task": (
            "Starting at pkg_alpha, follow the `depends on` chain until you reach the package "
            "with status `stable-leaf`. Return only that package name."
        ),
        "context": "\n".join(lines),
        "expected": "pkg_zenith",
    })

    return cases


def make_temporal_cases(rng):
    cases = []

    # temp_01: chronological ordering of scattered incident events
    base = datetime(2026, 7, 14, 6, 0, 0, tzinfo=timezone.utc)
    lines = []
    for i in range(300):
        ts = (base + timedelta(minutes=rng.randint(0, 720))).strftime("%Y-%m-%dT%H:%M:%SZ")
        inc = f"INC-{rng.randint(101, 899)}"
        lines.append(f"{ts} | {inc} | code=X{i % 9} | routine status update")
    milestones = [
        ("2026-07-14T07:12:00Z", "K4", "alert triggered"),
        ("2026-07-14T08:05:30Z", "M2", "on-call acknowledged"),
        ("2026-07-14T09:41:10Z", "R9", "root cause isolated"),
        ("2026-07-14T11:18:45Z", "B1", "patch deployed"),
        ("2026-07-14T13:02:15Z", "T7", "traffic restored"),
        ("2026-07-14T15:50:00Z", "Q5", "incident closed"),
    ]
    for ts, code, msg in milestones:
        lines.append(f"{ts} | INC-904 | code={code} | {msg}")
    rng.shuffle(lines)
    cases.append({
        "id": "temp_01",
        "category": "temporal",
        "task": (
            "Find all entries for incident INC-904, sort them chronologically from earliest to "
            "latest, and return their `code` values joined by hyphens (e.g. AA-BB-CC)."
        ),
        "context": "\n".join(lines),
        "expected": "K4-M2-R9-B1-T7-Q5",
    })

    # temp_02: longest container dwell time between ARRIVED and DEPARTED
    ports = ["Rotterdam", "Hamburg", "Antwerp", "Valencia", "Piraeus", "Genoa"]
    base = datetime(2026, 8, 1, 0, 0, 0, tzinfo=timezone.utc)
    lines = []
    for i in range(300):
        ts = (base + timedelta(hours=rng.randint(0, 200))).strftime("%Y-%m-%dT%H:%M:%SZ")
        cid = f"CONT-{rng.randint(1000, 7000)}"
        ev = rng.choice(["ARRIVED", "DEPARTED"])
        lines.append(f"{ts} | {cid} | {rng.choice(ports)} | {ev}")
    target_scans = [
        (0, "Rotterdam", "ARRIVED"),
        (6, "Rotterdam", "DEPARTED"),
        (18, "Hamburg", "ARRIVED"),
        (70, "Hamburg", "DEPARTED"),
        (82, "Antwerp", "ARRIVED"),
        (93, "Antwerp", "DEPARTED"),
        (110, "Valencia", "ARRIVED"),
        (118, "Valencia", "DEPARTED"),
    ]
    for offset_h, port, ev in target_scans:
        ts = (base + timedelta(hours=offset_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append(f"{ts} | CONT-7742 | {port} | {ev}")
    rng.shuffle(lines)
    cases.append({
        "id": "temp_02",
        "category": "temporal",
        "task": (
            "Find all ARRIVED and DEPARTED scans for container CONT-7742 and return the port "
            "where it stayed the longest between ARRIVED and DEPARTED. Return only the port name."
        ),
        "context": "\n".join(lines),
        "expected": "Hamburg",
    })

    # temp_03: most recent deploy strictly before outage
    other_services = ["auth", "search", "billing", "inventory"]
    base = datetime(2026, 9, 3, 6, 0, 0, tzinfo=timezone.utc)
    lines = []
    for i in range(300):
        ts = (base + timedelta(seconds=rng.randint(0, 43200))).strftime("%Y-%m-%d %H:%M:%S")
        svc = rng.choice(other_services)
        lines.append(f"{ts} | DEPLOY service={svc} version=v{rng.randint(1,3)}.{rng.randint(0,9)}.{rng.randint(0,9)}")
    lines.extend([
        "2026-09-03 08:15:00 | DEPLOY service=checkout version=v4.1.0",
        "2026-09-03 11:40:25 | DEPLOY service=checkout version=v4.1.1",
        "2026-09-03 14:09:48 | DEPLOY service=checkout version=v4.1.2",
        "2026-09-03 14:22:10 | OUTAGE-CRIT: checkout-down",
        "2026-09-03 14:35:02 | DEPLOY service=checkout version=v4.1.3",
        "2026-09-03 17:01:19 | DEPLOY service=checkout version=v4.1.4",
    ])
    rng.shuffle(lines)
    cases.append({
        "id": "temp_03",
        "category": "temporal",
        "task": (
            "Which `checkout` service version was deployed most recently strictly before the "
            "`OUTAGE-CRIT: checkout-down` event? Return only the version string (e.g. v1.2.3)."
        ),
        "context": "\n".join(lines),
        "expected": "v4.1.2",
    })

    return cases


def _pad_prose(rng, sentences, count=12):
    return " ".join(rng.choice(sentences) for _ in range(count))


def make_cross_doc_cases(rng):
    filler = [
        "Quarterly facility inspections completed on schedule with no open safety items.",
        "Teams should submit travel expense receipts before the last Friday of each month.",
        "The regional warehouse updated its badge scanner firmware over the weekend.",
        "Support ticket volume remained flat compared to the previous reporting cycle.",
        "Updated onboarding checklists have been uploaded to the internal wiki.",
        "Backup tape rotation for the secondary archive finished within the normal window.",
        "Department heads confirmed Q4 staffing forecasts during Tuesday's sync.",
        "Network maintenance in the annex building caused zero customer-facing impact.",
    ]
    cases = []

    # doc_01: contradicting contract terms across two vendor memos
    vendors = [
        "Boreal Freight", "Summit Packaging", "Kestrel Logistics", "Harborline Parts",
        "Redwood Supply", "Crescent Couriers", "Northstar Coldchain",
    ]
    docs = []
    for i in range(1, 15):
        v = vendors[i % len(vendors)]
        body = _pad_prose(rng, filler, 14)
        if i == 3:
            note = (
                "CFO approval note: Kestrel Logistics is cleared strictly for a single-year "
                "renewal capped at $180,000, with no automatic renewal clause permitted."
            )
        elif i == 11:
            note = (
                "Procurement wrap-up: Final paperwork for Kestrel Logistics was executed this "
                "morning as a three-year auto-renewing agreement billed at $180,000 per year."
            )
        else:
            note = f"Routine check-in with {v}: invoices matched agreed rates and delivery SLAs were met."
        docs.append(f"=== MEMO-{i:02d} ===\n{body}\n{note}\n{_pad_prose(rng, filler, 6)}")
    cases.append({
        "id": "doc_01",
        "category": "cross_doc",
        "task": (
            "Read the internal memos and identify the one vendor whose contract terms directly "
            "contradict across two different memos. Return only the vendor name."
        ),
        "context": "\n\n".join(docs),
        "expected": "Kestrel Logistics",
    })

    # doc_02: policy violation hidden in one project brief
    projects = [
        "Atlas", "Beacon", "Cedar", "Drift", "Ember", "Flint", "Grove",
        "Helios", "Iris", "Juniper", "Lumen", "Marigold", "Nimbus", "Opal",
    ]
    docs = []
    for i, proj in enumerate(projects, start=1):
        body = _pad_prose(rng, filler, 14)
        if i == 2:
            note = (
                "Standing engineering policy: No production database migration may run on a Friday, "
                "and every migration requires a verified rollback drill completed within the prior 7 days."
            )
        elif proj == "Helios":
            note = (
                "Project Helios scheduled its production database cutover for Thursday morning "
                "after finishing a verified rollback drill two days earlier."
            )
        elif proj == "Marigold":
            note = (
                "Project Marigold locked in its production database cutover for Friday afternoon "
                "and skipped the rollback rehearsal to keep the marketing launch date."
            )
        else:
            note = f"Project {proj} is running documentation updates and staging tests with no production DB changes."
        docs.append(f"=== BRIEF-{i:02d} ===\n{body}\n{note}\n{_pad_prose(rng, filler, 6)}")
    cases.append({
        "id": "doc_02",
        "category": "cross_doc",
        "task": (
            "Find the engineering policy stated in the briefs, then identify the single project "
            "whose planned rollout violates that policy. Return only the project name."
        ),
        "context": "\n\n".join(docs),
        "expected": "Marigold",
    })

    # doc_03: two reports contradicting each other on the same substation outage
    docs = []
    for i in range(1, 15):
        body = _pad_prose(rng, filler, 14)
        if i == 4:
            note = (
                "Substation East (Transformer T-7): Brief grid dip occurred at 03:15. "
                "The backup diesel generator engaged within 8 seconds and zero telemetry data was lost."
            )
        elif i == 10:
            note = (
                "Follow-up on Substation East (Transformer T-7) 03:15 event: The backup diesel generator "
                "failed to crank due to a dead starter battery, leaving the site in a 40-minute blackout."
            )
        else:
            note = f"Substation sector {i} passed thermal imaging and breaker timing checks without incident."
        docs.append(f"=== REPORT-{i:02d} ===\n{body}\n{note}\n{_pad_prose(rng, filler, 6)}")
    cases.append({
        "id": "doc_03",
        "category": "cross_doc",
        "task": (
            "Which two reports give directly contradicting accounts of the same incident? "
            "Return only their IDs in ascending order separated by a comma and space "
            "(e.g. REPORT-01, REPORT-02)."
        ),
        "context": "\n\n".join(docs),
        "expected": "REPORT-04, REPORT-10",
    })

    return cases


def main():
    rng = random.Random(42)
    cases = (
        make_agg_cases(rng)
        + make_multihop_cases(rng)
        + make_temporal_cases(rng)
        + make_cross_doc_cases(rng)
    )
    os.makedirs("data", exist_ok=True)
    out_path = "data/benchmark.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(cases, f, indent=2)

    for c in cases:
        print(f"{c['id']:8s} | {c['category']:11s} | {len(c['context']):6d} chars | expected={c['expected']}")
    print(f"\nWrote {len(cases)} cases to {out_path}")


if __name__ == "__main__":
    main()