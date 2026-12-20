"""EE4552 - Automated evaluation metrics for Test Plan T1-T8 (accuracy, true PDR, RTT, RSSI/LQI, T6 recovery, T7 energy)."""
import argparse
import math
import sqlite3
import statistics
from datetime import datetime
from pathlib import Path

from gateway import (
    DB_PATH,
    NODE_IDS,
    NODE_LABELS,
    NODE_ROLES,
    ZIGBEE_RELATIONSHIPS,
    _parse_iso_utc,
    init_db,
)


def evaluate_t1_accuracy(db: sqlite3.Connection, run_id: str, ref_temp_c: float) -> list[dict]:
    """T1: Compare SHT40 readings against calibrated reference thermometer (Target: |error| <= 0.5 C)."""
    rows = []
    for nid in NODE_IDS:
        temps = [
            float(r[0])
            for r in db.execute(
                """
                SELECT temperature FROM packets
                WHERE run_id = ? AND node_id = ? AND status = 'ok' AND temperature IS NOT NULL
                ORDER BY id
                """,
                (run_id, nid),
            ).fetchall()
        ]
        if not temps:
            continue
        abs_errors = [abs(t - ref_temp_c) for t in temps]
        signed_errors = [t - ref_temp_c for t in temps]
        mae = statistics.mean(abs_errors)
        max_err = max(abs_errors)
        bias = statistics.mean(signed_errors)
        std_dev = statistics.stdev(temps) if len(temps) >= 2 else 0.0
        rows.append({
            "node_id": nid,
            "node": f"{NODE_LABELS[nid]} ({NODE_ROLES[nid]})",
            "samples": len(temps),
            "ref_temp_c": round(ref_temp_c, 2),
            "mean_temp_c": round(statistics.mean(temps), 3),
            "min_temp_c": round(min(temps), 2),
            "max_temp_c": round(max(temps), 2),
            "bias_c": round(bias, 3),
            "mae_c": round(mae, 3),
            "max_abs_err_c": round(max_err, 3),
            "repeatability_std_c": round(std_dev, 3),
            "pass_05c": max_err <= 0.5,
        })
    return rows


def evaluate_network_pdr_rtt(db: sqlite3.Connection, run_id: str) -> list[dict]:
    """T2/T3/T4/T5/T8: Compute sequence-estimated PDR, True RF PDR (if TX logs exist), RTT, and RSSI/LQI."""
    addr_to_node = {0: 0}
    for nid, s_addr in db.execute(
        "SELECT node_id, source_addr FROM packets WHERE run_id = ? AND source_addr IS NOT NULL",
        (run_id,),
    ).fetchall():
        addr_to_node[int(s_addr)] = int(nid)

    results = []
    for nid in NODE_IDS:
        gw_keys = set(
            db.execute(
                "SELECT boot_id, seq_num FROM packets WHERE run_id = ? AND node_id = ?",
                (run_id, nid),
            ).fetchall()
        )
        tx_keys = set(
            db.execute(
                "SELECT boot_id, seq_num FROM source_tx_logs WHERE run_id = ? AND node_id = ? AND event_type = 'TX'",
                (run_id, nid),
            ).fetchall()
        )
        rtts = [
            int(r[0])
            for r in db.execute(
                """
                SELECT rtt_ms FROM source_tx_logs
                WHERE run_id = ? AND node_id = ? AND event_type = 'ACK' AND rtt_ms IS NOT NULL
                ORDER BY id
                """,
                (run_id, nid),
            ).fetchall()
        ]
        ack_timeouts = db.execute(
            "SELECT COUNT(*) FROM source_tx_logs WHERE run_id = ? AND node_id = ? AND event_type = 'ACK_TIMEOUT'",
            (run_id, nid),
        ).fetchone()[0]

        # Sequence-span estimate per boot session
        seq_expected = 0
        for (b_id,) in db.execute(
            "SELECT DISTINCT boot_id FROM packets WHERE run_id = ? AND node_id = ?",
            (run_id, nid),
        ).fetchall():
            lo, hi = db.execute(
                "SELECT MIN(seq_num), MAX(seq_num) FROM packets WHERE run_id = ? AND node_id = ? AND boot_id = ?",
                (run_id, nid, b_id),
            ).fetchone()
            if lo is not None and hi is not None and hi >= lo:
                seq_expected += int(hi - lo + 1)

        if not gw_keys and not tx_keys:
            continue

        rx_count = len(gw_keys)
        est_pdr = (rx_count / seq_expected * 100.0) if seq_expected > 0 else None
        true_tx_count = len(tx_keys) if tx_keys else None
        matched_rx = len(gw_keys & tx_keys) if tx_keys else None
        true_pdr = (matched_rx / true_tx_count * 100.0) if true_tx_count else None

        # RSSI/LQI observed either by this node (towards parent) or by GW/Router towards this node's short address
        node_addrs = [addr for addr, owner in addr_to_node.items() if owner == nid]
        rssi_vals = [
            int(r[0])
            for r in db.execute(
                "SELECT rssi FROM link_diagnostics WHERE run_id = ? AND observer_node = ? AND relationship = 0",
                (run_id, nid),
            ).fetchall()
        ]
        lqi_vals = [
            int(r[0])
            for r in db.execute(
                "SELECT lqi FROM link_diagnostics WHERE run_id = ? AND observer_node = ? AND relationship = 0",
                (run_id, nid),
            ).fetchall()
        ]
        if not rssi_vals and node_addrs:
            placeholders = ",".join("?" for _ in node_addrs)
            rssi_vals = [
                int(r[0])
                for r in db.execute(
                    f"SELECT rssi FROM link_diagnostics WHERE run_id = ? AND peer_addr IN ({placeholders})",
                    (run_id, *node_addrs),
                ).fetchall()
            ]
            lqi_vals = [
                int(r[0])
                for r in db.execute(
                    f"SELECT lqi FROM link_diagnostics WHERE run_id = ? AND peer_addr IN ({placeholders})",
                    (run_id, *node_addrs),
                ).fetchall()
            ]

        rtt_p95 = None
        if rtts:
            sorted_rtts = sorted(rtts)
            idx95 = min(len(sorted_rtts) - 1, max(0, math.ceil(0.95 * len(sorted_rtts)) - 1))
            rtt_p95 = sorted_rtts[idx95]

        results.append({
            "node_id": nid,
            "node": f"{NODE_LABELS[nid]} ({NODE_ROLES[nid]})",
            "rx_unique_pc": rx_count,
            "seq_span_est": seq_expected,
            "pdr_seq_est_pct": round(est_pdr, 2) if est_pdr is not None else None,
            "tx_attempted_src": true_tx_count,
            "pdr_true_rf_pct": round(true_pdr, 2) if true_pdr is not None else None,
            "plr_pct": round(100.0 - (true_pdr if true_pdr is not None else (est_pdr or 0.0)), 2)
            if (true_pdr is not None or est_pdr is not None)
            else None,
            "rtt_mean_ms": round(statistics.mean(rtts), 1) if rtts else None,
            "rtt_p95_ms": rtt_p95,
            "rtt_max_ms": max(rtts) if rtts else None,
            "ack_timeouts": ack_timeouts if tx_keys else None,
            "rssi_mean_dbm": round(statistics.mean(rssi_vals), 1) if rssi_vals else None,
            "lqi_mean": round(statistics.mean(lqi_vals), 1) if lqi_vals else None,
        })
    return results


def evaluate_topology_proof(db: sqlite3.Connection, run_id: str) -> dict:
    """T3/T6/T8: Reconstruct verified 1-hop / 2-hop topology from source_addr + LINK + ROUTE tables."""
    addr_map = {0: "GW (0x0000)"}
    for nid, addr in db.execute(
        "SELECT node_id, source_addr FROM packets WHERE run_id = ? AND source_addr IS NOT NULL GROUP BY node_id, source_addr",
        (run_id,),
    ).fetchall():
        addr_map[int(addr)] = f"{NODE_LABELS.get(int(nid), nid)} (0x{int(addr):04X})"

    links = []
    for obs, peer, rel, depth, rssi, lqi, ts in db.execute(
        """
        SELECT observer_node, peer_addr, relationship, depth, rssi, lqi, MAX(received_at)
        FROM link_diagnostics
        WHERE run_id = ?
        GROUP BY observer_node, peer_addr, relationship
        ORDER BY observer_node, peer_addr
        """,
        (run_id,),
    ).fetchall():
        links.append({
            "observer": f"{NODE_LABELS.get(int(obs), obs)}",
            "peer": addr_map.get(int(peer), f"0x{int(peer):04X}"),
            "relationship": ZIGBEE_RELATIONSHIPS.get(int(rel), str(rel)),
            "depth": int(depth),
            "rssi_dbm": int(rssi),
            "lqi": int(lqi),
            "last_seen": ts,
        })

    routes = []
    for obs, dst, nxt, st, ts in db.execute(
        """
        SELECT observer_node, dest_addr, next_hop_addr, state, MAX(received_at)
        FROM route_diagnostics
        WHERE run_id = ?
        GROUP BY observer_node, dest_addr, next_hop_addr
        ORDER BY observer_node, dest_addr
        """,
        (run_id,),
    ).fetchall():
        is_multihop = int(dst) != int(nxt)
        routes.append({
            "observer": f"{NODE_LABELS.get(int(obs), obs)}",
            "destination": addr_map.get(int(dst), f"0x{int(dst):04X}"),
            "next_hop": addr_map.get(int(nxt), f"0x{int(nxt):04X}"),
            "hop_type": "Multi-hop (>=2 hop qua Relay)" if is_multihop else "Direct (1-hop)",
            "state": int(st),
            "last_seen": ts,
        })
    return {"addr_map": addr_map, "links": links, "routes": routes}


def evaluate_t6_recovery(db: sqlite3.Connection, run_id: str) -> list[dict]:
    """T6: Measure Offline detection latency and recovery/rejoin downtime for disconnected nodes."""
    incidents = []
    for nid in NODE_IDS:
        pkt_times = [
            _parse_iso_utc(r[0])
            for r in db.execute(
                "SELECT received_at FROM packets WHERE run_id = ? AND node_id = ? ORDER BY received_at, id",
                (run_id, nid),
            ).fetchall()
        ]
        if not pkt_times:
            continue

        offline_events = [
            (_parse_iso_utc(r[0]), r[1])
            for r in db.execute(
                """
                SELECT received_at, source FROM status_events
                WHERE run_id = ? AND node_id = ? AND online = 0 AND source != 'init'
                ORDER BY received_at, id
                """,
                (run_id, nid),
            ).fetchall()
        ]

        for off_dt, off_src in offline_events:
            prior_pkts = [t for t in pkt_times if t <= off_dt]
            if not prior_pkts:
                continue
            last_before = prior_pkts[-1]
            # Ensure we don't duplicate an incident if both gateway (35s) and timeout_40s fired for same outage
            after_pkts = [t for t in pkt_times if t > last_before]
            first_after = after_pkts[0] if after_pkts else None
            detect_s = (off_dt - last_before).total_seconds()
            recovery_s = (first_after - last_before).total_seconds() if first_after else None

            incidents.append({
                "node_id": nid,
                "node": f"{NODE_LABELS[nid]} ({NODE_ROLES[nid]})",
                "offline_source": off_src,
                "last_packet_utc": last_before.isoformat(timespec="seconds"),
                "offline_detected_utc": off_dt.isoformat(timespec="seconds"),
                "detection_latency_s": round(detect_s, 2),
                "recovered_packet_utc": first_after.isoformat(timespec="seconds") if first_after else "Chưa khôi phục",
                "total_outage_s": round(recovery_s, 2) if recovery_s is not None else None,
            })
    return incidents


def calculate_t7_energy(
    voltage_v: float = 3.3,
    battery_mah: float = 2500.0,
    usable_ratio: float = 0.8,
    i_idle_ma: float = 28.0,
    i_sense_ma: float = 32.0,
    t_sense_ms: float = 25.0,
    i_tx_ma: float = 78.0,
    t_tx_ms: float = 220.0,
    periods_s: tuple[float, ...] = (10.0, 60.0),
) -> list[dict]:
    """T7: Compute I_avg = sum(I_i * t_i) / T, P_avg = V * I_avg, and battery lifetime across report periods."""
    rows = []
    usable_mah = battery_mah * usable_ratio
    for period_s in periods_s:
        period_ms = period_s * 1000.0
        samples_per_report = max(1.0, period_s / 5.0)
        sense_total_ms = min(period_ms, samples_per_report * t_sense_ms)
        tx_total_ms = min(max(0.0, period_ms - sense_total_ms), t_tx_ms)
        idle_ms = max(0.0, period_ms - sense_total_ms - tx_total_ms)

        i_avg_ma = (i_idle_ma * idle_ms + i_sense_ma * sense_total_ms + i_tx_ma * tx_total_ms) / period_ms
        p_avg_mw = voltage_v * i_avg_ma
        life_hours = (usable_mah / i_avg_ma) if i_avg_ma > 0 else 0.0
        rows.append({
            "period_s": period_s,
            "i_idle_ma": round(i_idle_ma, 3),
            "i_tx_ma": round(i_tx_ma, 2),
            "t_tx_ms": round(tx_total_ms, 1),
            "i_avg_ma": round(i_avg_ma, 3),
            "p_avg_mw": round(p_avg_mw, 2),
            "usable_mah": round(usable_mah, 1),
            "est_life_hours": round(life_hours, 1),
            "est_life_days": round(life_hours / 24.0, 2),
        })
    return rows


def main():
    parser = argparse.ArgumentParser(description="Evaluate EE4552 T1-T8 experiment metrics from wsn.db")
    parser.add_argument("--run-id", help="Run ID can thong ke (bo trong de xem danh sach Run ID)")
    parser.add_argument("--ref-temp", type=float, help="Nhiet do tham chieu (C) de cham T1 (VD: 27.5)")
    parser.add_argument("--t7-demo", action="store_true", help="In bang tinh mau T7 (so sanh 10s vs 60s)")
    args = parser.parse_args()

    if args.t7_demo:
        print("\n=== T7: SO SANH NANG LUONG CHU KY 10s vs 60s ===")
        print("[1] End Device Baseline (Always-On RX):")
        for r in calculate_t7_energy(i_idle_ma=28.0):
            print(f"  Chu ky {r['period_s']:g}s -> I_avg={r['i_avg_ma']} mA | P_avg={r['p_avg_mw']} mW | Pin={r['est_life_days']} ngay ({r['est_life_hours']}h)")
        print("[2] End Device gia thiet Sleepy ED (Light/Deep Sleep I_idle=0.15 mA):")
        for r in calculate_t7_energy(i_idle_ma=0.15):
            print(f"  Chu ky {r['period_s']:g}s -> I_avg={r['i_avg_ma']} mA | P_avg={r['p_avg_mw']} mW | Pin={r['est_life_days']} ngay ({r['est_life_hours']}h)")

    if not DB_PATH.exists():
        if not args.t7_demo:
            print(f"Chua co {DB_PATH}. Hay chay gateway.py truoc.")
        return

    with sqlite3.connect(DB_PATH) as db:
        init_db(db)
        if not args.run_id:
            runs = [
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT run_id FROM packets UNION SELECT DISTINCT run_id FROM status_events ORDER BY 1"
                ).fetchall()
            ]
            print("Danh sach Run ID trong wsn.db:", ", ".join(runs) if runs else "(trong)")
            return

        print(f"\n================ BAO CAO THUC NGHIEM RUN_ID: {args.run_id} ================")
        if args.ref_temp is not None:
            print(f"\n--- [T1] Doi chieu nhiet do voi nhiet ke tham chieu ({args.ref_temp:.2f} C) ---")
            for r in evaluate_t1_accuracy(db, args.run_id, args.ref_temp):
                verdict = "DAT (<=0.5C)" if r["pass_05c"] else "VUOT NGUONG (>0.5C)"
                print(
                    f"  {r['node']}: n={r['samples']} | TB={r['mean_temp_c']}C | "
                    f"MAE={r['mae_c']}C | MaxErr={r['max_abs_err_c']}C | Std={r['repeatability_std_c']}C -> {verdict}"
                )

        print("\n--- [T2/T3/T4/T5/T8] Do tin cay (PDR), Do tre (RTT) va Lien ket (RSSI/LQI) ---")
        for r in evaluate_network_pdr_rtt(db, args.run_id):
            pdr_txt = (
                f"PDR_RF={r['pdr_true_rf_pct']}% ({r['rx_unique_pc']}/{r['tx_attempted_src']})"
                if r["pdr_true_rf_pct"] is not None
                else f"PDR_uoc_tinh={r['pdr_seq_est_pct']}% ({r['rx_unique_pc']}/{r['seq_span_est']})"
            )
            rtt_txt = f"RTT_TB={r['rtt_mean_ms']}ms (p95={r['rtt_p95_ms']}ms, max={r['rtt_max_ms']}ms)" if r["rtt_mean_ms"] is not None else "RTT=chua_import_log_nguon"
            rssi_txt = f"RSSI={r['rssi_mean_dbm']}dBm, LQI={r['lqi_mean']}" if r["rssi_mean_dbm"] is not None else "RSSI/LQI=chua_co_LINK"
            print(f"  {r['node']}: {pdr_txt} | {rtt_txt} | {rssi_txt}")

        topo = evaluate_topology_proof(db, args.run_id)
        if topo["routes"] or topo["links"]:
            print("\n--- [T3/T8] Bang chung Topology 1-hop / 2-hop (LINK & ROUTE) ---")
            for rt in topo["routes"]:
                print(f"  ROUTE tai {rt['observer']}: dich {rt['destination']} -> qua {rt['next_hop']} [{rt['hop_type']}]")
            for lk in topo["links"]:
                print(
                    f"  LINK tai {lk['observer']}: peer {lk['peer']} ({lk['relationship']}, depth={lk['depth']}) "
                    f"| RSSI={lk['rssi_dbm']}dBm, LQI={lk['lqi']}"
                )

        incidents = evaluate_t6_recovery(db, args.run_id)
        if incidents:
            print("\n--- [T6] Phat hien Offline va Thoi gian khoi phuc ---")
            for inc in incidents:
                rec_txt = f"Tong gian doan={inc['total_outage_s']}s" if inc["total_outage_s"] is not None else "Chua khoi phuc"
                print(
                    f"  {inc['node']} [{inc['offline_source']}]: phat hien Offline sau {inc['detection_latency_s']}s | {rec_txt}"
                )


if __name__ == "__main__":
    main()
