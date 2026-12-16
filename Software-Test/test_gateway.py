"""Unit tests for PC Gateway JSON v1 validation, diagnostics (LINK/ROUTE/TX/ACK), >40s Offline timeout, and T1-T8 evaluation."""
from datetime import datetime, timedelta, timezone
import json
import sqlite3
import unittest

from evaluate_tests import (
    calculate_t7_energy,
    evaluate_network_pdr_rtt,
    evaluate_t1_accuracy,
    evaluate_t6_recovery,
    evaluate_topology_proof,
)
from gateway import (
    LOG_DIR,
    NODE_ROLES,
    OFFLINE_TIMEOUT_S,
    check_offline_timeouts,
    create_demo,
    init_db,
    process_line,
    validate,
)
from node_logger import ingest_node_line

RUN_ID = "TEST_JSON_V1_GATEWAY"


def make_data_line(
    node_id=1,
    boot_id=7,
    seq_num=0,
    timestamp=10000,
    temperature=26.50,
    status="ok",
    source_id=None,
    destination_id=0,
    source_addr=31424,
    received_ms=10120,
    rx_unique=1,
    **overrides,
) -> str:
    payload = {
        "v": 1,
        "node_id": node_id,
        "boot_id": boot_id,
        "seq_num": seq_num,
        "timestamp": timestamp,
        "temperature": temperature,
        "status": status,
        "hop_count": None,
        "source_id": node_id if source_id is None else source_id,
        "destination_id": destination_id,
        "type": "data",
        "online": True,
        "source_addr": source_addr,
        "received_ms": received_ms,
        "rssi": None,
        "lqi": None,
        "rx_unique": rx_unique,
        "rx_duplicate": 0,
        "rx_stale": 0,
    }
    payload.update(overrides)
    return json.dumps(payload, separators=(",", ":"))


def run_tests():
    # 0. Verify exact verbatim Serial JSON v1 lines from Firmware documentation
    fw_status = '{"type":"status","node_id":1,"online":false,"received_ms":35000}'
    fw_data = (
        '{"v":1,"node_id":1,"boot_id":7,"seq_num":42,"timestamp":215000,'
        '"temperature":25.50,"status":"ok","hop_count":null,"source_id":1,'
        '"destination_id":0,"type":"data","online":true,"source_addr":31424,'
        '"received_ms":221381,"rssi":null,"lqi":null,"rx_unique":43,'
        '"rx_duplicate":0,"rx_stale":0}'
    )
    assert validate(json.loads(fw_status))["type"] == "status"
    assert validate(json.loads(fw_data))["seq_num"] == 42

    # 1. Verify role mapping matches Firmware (N1/N2 Router, N3/N4 End Device)
    assert NODE_ROLES == {
        1: "Router",
        2: "Router",
        3: "End Device",
        4: "End Device",
    }, f"Sai phan cong vai tro node: {NODE_ROLES}"
    assert OFFLINE_TIMEOUT_S == 40.0

    t0 = datetime(2026, 12, 16, 3, 0, 0, tzinfo=timezone.utc)

    with sqlite3.connect(":memory:") as db:
        init_db(db)

        cases = [
            (
                "1. Ban tin status khoi dong (Offline ban dau)",
                '{"type":"status","node_id":1,"online":false,"received_ms":100}',
                0,
                1,
            ),
            (
                "2. Ban tin status join mang (Online)",
                '{"type":"status","node_id":1,"online":true,"received_ms":10000}',
                0,
                2,
            ),
            (
                "3. Ban tin data JSON v1 hop le (Router N1)",
                make_data_line(node_id=1, boot_id=7, seq_num=0, temperature=25.50, status="ok", source_addr=0x1101),
                1,
                2,
            ),
            (
                "4. Goi data trung (cung node_id, boot_id, seq_num)",
                make_data_line(node_id=1, boot_id=7, seq_num=0, temperature=25.50, status="ok", source_addr=0x1101),
                1,
                2,
            ),
            (
                "5. Goi sensor_error voi temperature=null (End Device N3 van Online)",
                make_data_line(
                    node_id=3, boot_id=2, seq_num=0, temperature=None, status="sensor_error", source_addr=0x3303
                ),
                2,
                2,
            ),
            (
                "6. Tu choi sensor_error nhung temperature khac null",
                make_data_line(node_id=3, boot_id=2, seq_num=1, temperature=25.0, status="sensor_error"),
                2,
                2,
            ),
            (
                "7. Tu choi status='ok' nhung temperature=null",
                make_data_line(node_id=3, boot_id=2, seq_num=2, temperature=None, status="ok"),
                2,
                2,
            ),
            (
                "8. Tu choi JSON cu phap sai",
                '{"v":1,"node_id":1,"seq_num":2,"temperature":}',
                2,
                2,
            ),
            (
                "9. Tu choi nhiet do ngoai dai [-40, 125]",
                make_data_line(node_id=2, boot_id=1, seq_num=0, temperature=150.0, status="ok"),
                2,
                2,
            ),
            (
                "10. Tu choi node_id kieu chuoi 'N1' hoac ngoai 1..4",
                make_data_line(node_id="N1", boot_id=1, seq_num=0, temperature=26.0, status="ok", source_id="N1"),
                2,
                2,
            ),
            (
                "11. Tu choi source_id khac node_id",
                make_data_line(node_id=4, boot_id=1, seq_num=0, temperature=26.0, status="ok", source_id=1),
                2,
                2,
            ),
            (
                "12. Trich xuat dong log ESP-IDF LINK va ROUTE xen lan tren USB Serial",
                "\x1b[0;32mI (30512) ZIGBEE: LINK node=0 peer=0x1101 relationship=1 depth=1 rssi=-52 lqi=210\x1b[0m",
                2,
                2,
            ),
        ]

        for idx, (title, line, exp_packets, exp_status) in enumerate(cases):
            stamp = (t0 + timedelta(seconds=idx)).isoformat(timespec="milliseconds")
            print(f"\n{title}:")
            process_line(db, line, RUN_ID, True, received_at=stamp)
            actual_packets = db.execute("SELECT COUNT(*) FROM packets").fetchone()[0]
            actual_status = db.execute("SELECT COUNT(*) FROM status_events").fetchone()[0]
            print(f"  packets={actual_packets} (mong doi {exp_packets}), status_events={actual_status} (mong doi {exp_status})")
            assert actual_packets == exp_packets, title
            assert actual_status == exp_status, title

        # Verify LINK diagnostic was parsed and ANSI color stripped
        link_row = db.execute(
            "SELECT observer_node, peer_addr, relationship, rssi, lqi FROM link_diagnostics WHERE run_id = ?",
            (RUN_ID,),
        ).fetchone()
        assert link_row == (0, 0x1101, 1, -52, 210), f"Sai parse LINK diagnostic: {link_row}"

        # Verify ROUTE & Source TX/ACK ingestion for T2/T3 evaluation
        process_line(
            db,
            "I (30515) ZIGBEE: ROUTE node=0 destination=0x3303 next_hop=0x1101 state=0",
            RUN_ID,
            True,
            received_at=(t0 + timedelta(seconds=12)).isoformat(timespec="milliseconds"),
        )
        ingest_node_line(
            db,
            "I (10000) ZIGBEE: TX node=1 boot=7 seq=0 attempted=1",
            RUN_ID,
            demo=True,
            logged_at=(t0 + timedelta(seconds=2)).isoformat(timespec="milliseconds"),
        )
        ingest_node_line(
            db,
            "I (10190) ZIGBEE: ACK node=1 boot=7 seq=0 rtt_ms=190 attempted=1 acked=1 timeout=0",
            RUN_ID,
            demo=True,
            logged_at=(t0 + timedelta(seconds=2)).isoformat(timespec="milliseconds"),
        )

        topo = evaluate_topology_proof(db, RUN_ID)
        assert len(topo["routes"]) == 1 and "Multi-hop" in topo["routes"][0]["hop_type"], topo

        # Verify N3 with sensor_error has temperature IS NULL in SQLite and online == 1
        n3_pkt = db.execute("SELECT temperature, status FROM packets WHERE node_id = 3").fetchone()
        assert n3_pkt == (None, "sensor_error"), f"Sai du lieu sensor_error: {n3_pkt}"
        n3_state = db.execute("SELECT online, temperature, sensor_status FROM node_states WHERE node_id = 3").fetchone()
        assert n3_state == (1, None, "sensor_error"), f"N3 sensor_error phai van Online: {n3_state}"

        # 2. Verify out-of-order sample protection
        t_seq = t0 + timedelta(seconds=20)
        process_line(
            db,
            make_data_line(node_id=2, boot_id=1, seq_num=5, temperature=29.10, status="ok"),
            RUN_ID,
            True,
            received_at=t_seq.isoformat(timespec="milliseconds"),
        )
        process_line(
            db,
            make_data_line(node_id=2, boot_id=1, seq_num=4, temperature=21.00, status="ok"),
            RUN_ID,
            True,
            received_at=(t_seq + timedelta(seconds=1)).isoformat(timespec="milliseconds"),
        )
        n2_state = db.execute("SELECT last_seq_num, temperature FROM node_states WHERE node_id = 2").fetchone()
        assert n2_state == (5, 29.10), f"Mau cu dao thu tu khong duoc ghi de mau moi: {n2_state}"

        # 3. Verify >40s auto-Offline detection
        expired_at_40 = check_offline_timeouts(db, RUN_ID, demo=True, now=t0 + timedelta(seconds=42))
        assert expired_at_40 == [], f"Tai dung 40.0s chua duoc bao Offline: {expired_at_40}"

        expired_n1 = check_offline_timeouts(db, RUN_ID, demo=True, now=t0 + timedelta(seconds=42, milliseconds=500))
        assert expired_n1 == [1], f"N1 phai tu dong bao Offline khi >40s: {expired_n1}"

        expired_dup = check_offline_timeouts(db, RUN_ID, demo=True, now=t0 + timedelta(seconds=43))
        assert expired_dup == [], f"Khong duoc phat trung su kien Offline: {expired_dup}"

        expired_rest = sorted(check_offline_timeouts(db, RUN_ID, demo=True, now=t0 + timedelta(seconds=65)))
        assert expired_rest == [2, 3], f"N2 va N3 phai tu dong bao Offline khi >40s: {expired_rest}"

        # When N1 sends a new report at t0 + 70s, N1 returns Online & T6 recovery captures the outage
        process_line(
            db,
            make_data_line(node_id=1, boot_id=7, seq_num=1, temperature=25.80, status="ok", source_addr=0x1101),
            RUN_ID,
            True,
            received_at=(t0 + timedelta(seconds=70)).isoformat(timespec="milliseconds"),
        )
        n1_back = db.execute("SELECT online, offline_reason FROM node_states WHERE run_id = ? AND node_id = 1", (RUN_ID,)).fetchone()
        assert n1_back == (1, None), f"N1 gui goi moi phai tro lai Online: {n1_back}"

        t1_eval = evaluate_t1_accuracy(db, RUN_ID, ref_temp_c=25.60)
        n1_t1 = next(r for r in t1_eval if r["node_id"] == 1)
        assert n1_t1["pass_05c"] is True and n1_t1["samples"] == 2, n1_t1

        t6_eval = evaluate_t6_recovery(db, RUN_ID)
        n1_t6 = next(r for r in t6_eval if r["node_id"] == 1)
        assert n1_t6["detection_latency_s"] == 40.5 and n1_t6["total_outage_s"] == 68.0, n1_t6

    # 4. Verify --demo, --demo-failover, PDR/RTT evaluation, and T7 energy calculator
    with sqlite3.connect(":memory:") as demo_db:
        init_db(demo_db)
        create_demo(demo_db, "TEST_DEMO_NORMAL", simulate_failover=False)
        pdr_rows = evaluate_network_pdr_rtt(demo_db, "TEST_DEMO_NORMAL")
        assert len(pdr_rows) == 4
        n3_pdr = next(r for r in pdr_rows if r["node_id"] == 3)
        assert n3_pdr["pdr_true_rf_pct"] == 95.0 and n3_pdr["rtt_mean_ms"] is not None, n3_pdr

        create_demo(demo_db, "TEST_DEMO_FAILOVER", simulate_failover=True)
        n2_failover = demo_db.execute(
            "SELECT online, offline_reason FROM node_states WHERE run_id='TEST_DEMO_FAILOVER' AND node_id=2"
        ).fetchone()
        assert n2_failover == (0, "timeout_40s"), f"Router N2 mat nguon >40s trong failover phai Offline: {n2_failover}"

    t7_rows = calculate_t7_energy(i_idle_ma=0.15, periods_s=(10.0, 60.0))
    assert t7_rows[1]["i_avg_ma"] < t7_rows[0]["i_avg_ma"], "Chu ky 60s phai tiet kiem nang luong hon 10s"

    # Clean up temporary raw logs created by unit test runs
    for test_run in (RUN_ID, "TEST_DEMO_NORMAL", "TEST_DEMO_FAILOVER"):
        log_file = LOG_DIR / f"{test_run}.jsonl"
        if log_file.exists():
            log_file.unlink()
    if LOG_DIR.exists() and not any(LOG_DIR.iterdir()):
        LOG_DIR.rmdir()

    print("\nPASS: ALL JSON v1, DIAGNOSTICS, >40s OFFLINE TIMEOUT & T1-T8 EVALUATION TESTS PASSED!")


class GatewayJsonV1Tests(unittest.TestCase):
    def test_all_gateway_json_v1_scenarios(self):
        run_tests()


if __name__ == "__main__":
    run_tests()
