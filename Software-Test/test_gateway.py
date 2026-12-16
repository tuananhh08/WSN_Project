"""Unit tests for PC Gateway JSON v1 validation, sensor_error, status events, demo mode, and >40s Offline timeout."""
from datetime import datetime, timedelta, timezone
import json
import sqlite3
import unittest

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
    # 0. Verify exact verbatim Serial JSON v1 lines from Firmware/Firmware_Summary.md §6.4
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
                make_data_line(node_id=1, boot_id=7, seq_num=0, temperature=25.50, status="ok"),
                1,
                2,
            ),
            (
                "4. Goi data trung (cung node_id, boot_id, seq_num)",
                make_data_line(node_id=1, boot_id=7, seq_num=0, temperature=25.50, status="ok"),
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
                "12. Bo qua dong log ESP-IDF xen lan tren USB Serial",
                "I (30512) ZIGBEE: LINK node=0 peer=0x1101 relationship=1 depth=1 rssi=-52 lqi=210",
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

        # Verify N3 with sensor_error has temperature IS NULL in SQLite and online == 1
        n3_pkt = db.execute("SELECT temperature, status FROM packets WHERE node_id = 3").fetchone()
        assert n3_pkt == (None, "sensor_error"), f"Sai du lieu sensor_error: {n3_pkt}"
        n3_state = db.execute("SELECT online, temperature, sensor_status FROM node_states WHERE node_id = 3").fetchone()
        assert n3_state == (1, None, "sensor_error"), f"N3 sensor_error phai van Online: {n3_state}"

        # 2. Verify out-of-order sample protection (older seq_num must not overwrite newer temperature)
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
        # Latest activity: N1 at t0+2s, N3 at t0+4s, N2 at t0+21s
        # At t0 + 42s: N1 is 40.0s (not >40s), N3 is 38.0s, N2 is 21.0s -> nobody expired yet
        expired_at_40 = check_offline_timeouts(db, RUN_ID, demo=True, now=t0 + timedelta(seconds=42))
        assert expired_at_40 == [], f"Tai dung 40.0s chua duoc bao Offline: {expired_at_40}"

        # At t0 + 42.5s: N1 elapsed = 40.5s (>40s) -> N1 becomes Offline; N3 (38.5s) and N2 (21.5s) remain Online
        expired_n1 = check_offline_timeouts(db, RUN_ID, demo=True, now=t0 + timedelta(seconds=42, milliseconds=500))
        assert expired_n1 == [1], f"N1 phai tu dong bao Offline khi >40s: {expired_n1}"

        # Re-checking immediately must not emit duplicate Offline event for N1
        expired_dup = check_offline_timeouts(db, RUN_ID, demo=True, now=t0 + timedelta(seconds=43))
        assert expired_dup == [], f"Khong duoc phat trung su kien Offline: {expired_dup}"

        # At t0 + 65s: both N3 (61s > 40s) and N2 (44s > 40s) expire
        expired_rest = sorted(check_offline_timeouts(db, RUN_ID, demo=True, now=t0 + timedelta(seconds=65)))
        assert expired_rest == [2, 3], f"N2 va N3 phai tu dong bao Offline khi >40s: {expired_rest}"

        online_left = db.execute("SELECT COUNT(*) FROM node_states WHERE run_id = ? AND online = 1", (RUN_ID,)).fetchone()[0]
        assert online_left == 0, "Tat ca node mat ket noi >40s phai o trang thai Offline"

        # When N1 sends a new report at t0 + 70s, N1 automatically returns Online
        process_line(
            db,
            make_data_line(node_id=1, boot_id=7, seq_num=1, temperature=25.80, status="ok"),
            RUN_ID,
            True,
            received_at=(t0 + timedelta(seconds=70)).isoformat(timespec="milliseconds"),
        )
        n1_back = db.execute("SELECT online, offline_reason FROM node_states WHERE run_id = ? AND node_id = 1", (RUN_ID,)).fetchone()
        assert n1_back == (1, None), f"N1 gui goi moi phai tro lai Online: {n1_back}"

    # 4. Verify --demo and --demo-failover produce 100% valid JSON v1 records
    with sqlite3.connect(":memory:") as demo_db:
        init_db(demo_db)
        create_demo(demo_db, "TEST_DEMO_NORMAL", simulate_failover=False)
        demo_nodes = sorted(
            r[0] for r in demo_db.execute("SELECT DISTINCT node_id FROM packets WHERE run_id='TEST_DEMO_NORMAL'").fetchall()
        )
        assert demo_nodes == [1, 2, 3, 4], f"--demo phai sinh du lieu cho node_id 1..4: {demo_nodes}"
        err_rows = demo_db.execute(
            "SELECT COUNT(*) FROM packets WHERE run_id='TEST_DEMO_NORMAL' AND status='sensor_error' AND temperature IS NULL"
        ).fetchone()[0]
        assert err_rows == 1, "--demo phai kiem thu ca ban tin sensor_error (temperature=null)"

        create_demo(demo_db, "TEST_DEMO_FAILOVER", simulate_failover=True)
        n2_failover = demo_db.execute(
            "SELECT online, offline_reason FROM node_states WHERE run_id='TEST_DEMO_FAILOVER' AND node_id=2"
        ).fetchone()
        assert n2_failover == (0, "timeout_40s"), f"Router N2 mat nguon >40s trong failover phai Offline: {n2_failover}"
        n4_boots = demo_db.execute(
            "SELECT COUNT(DISTINCT boot_id) FROM packets WHERE run_id='TEST_DEMO_FAILOVER' AND node_id=4"
        ).fetchone()[0]
        assert n4_boots == 2, f"End Device N4 rejoin trong failover phai co 2 phien boot_id: {n4_boots}"

    # Clean up temporary raw logs created by unit test runs
    for test_run in (RUN_ID, "TEST_DEMO_NORMAL", "TEST_DEMO_FAILOVER"):
        log_file = LOG_DIR / f"{test_run}.jsonl"
        if log_file.exists():
            log_file.unlink()
    if LOG_DIR.exists() and not any(LOG_DIR.iterdir()):
        LOG_DIR.rmdir()

    print("\nPASS: ALL JSON v1, SENSOR_ERROR, >40s OFFLINE TIMEOUT & DEMO TESTS PASSED!")


class GatewayJsonV1Tests(unittest.TestCase):
    def test_all_gateway_json_v1_scenarios(self):
        run_tests()


if __name__ == "__main__":
    run_tests()
