
import sqlite3
from gateway import init_db, process_line

RUN_ID = "DEMO_TEST_GATEWAY"

with sqlite3.connect(":memory:") as db:
    init_db(db)

    cases = [
        ("Hop le",
         '{"node_id":"N3","boot_id":"B001","seq":1,"temp_c":26.5,"node_uptime_ms":60000,"route_hops":null}', 1),

        ("Goi trung",
         '{"node_id":"N3","boot_id":"B001","seq":1,"temp_c":26.5,"node_uptime_ms":60000,"route_hops":null}', 1),

        ("JSON sai",
         '{"node_id":"N3", "seq":2, "temp_c":}', 1),

        ("Nhiet do ngoai dai",
         '{"node_id":"N3","boot_id":"B001","seq":3,"temp_c":150}', 1),

        ("Node ID sai",
         '{"node_id":"N9","seq":4,"temp_c":25}', 1),

        ("Hop le khac",
         '{"node_id":"N3","boot_id":"B001","seq":2,"temp_c":26.6}', 2),
    ]

    for title, line, expected in cases:
        print("\n" + title + ":")
        process_line(db, line, RUN_ID, True)

        actual = db.execute(
            "SELECT COUNT(*) FROM packets"
        ).fetchone()[0]

        print(f"So ban tin trong DB: {actual} (mong doi: {expected})")

        assert actual == expected, title

print("\nPASS: 6/6")
