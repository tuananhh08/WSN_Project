"""Pure presentation logic, testable without a browser or radio."""
from datetime import datetime

import pandas as pd

NODE_ROLES = {
    "N1": "Router (Phòng 101)", "N2": "Router (Phòng 102)",
    "N3": "End Device (Phòng 201)", "N4": "End Device (Phòng 202)",
}


def node_state(last_packet, last_event, now, timeout_seconds):
    event = last_event or last_packet
    if event is None:
        return {"online": False, "label": "Chưa có dữ liệu", "temperature": None}
    stamp = datetime.fromisoformat(str(event["received_at"]))
    age = max(0, (now - stamp).total_seconds())
    online = bool(event.get("online", True)) and age < timeout_seconds
    status = last_packet.get("status", "ok") if last_packet else None
    temperature = last_packet.get("temp_c") if last_packet and status == "ok" else None
    label = "Offline" if not online else "Online · Lỗi cảm biến" if status == "sensor_error" else "Online"
    return {"online": online, "label": label, "temperature": temperature, "age": age}


def sequence_span(sequences):
    """Observed circular uint32 span; None for ambiguous >= half-range spans.

    Counts only gaps between observed boundaries, never packets lost before the
    first or after the last observation. Duplicates must not increase RX.
    """
    values = sorted(set(int(value) for value in sequences))
    if not values:
        return 0
    if any(value < 0 or value >= 2**32 for value in values):
        return None
    if len(values) == 1:
        return 1
    gaps = [b - a for a, b in zip(values, values[1:])]
    gaps.append(values[0] + 2**32 - values[-1])
    distance = 2**32 - max(gaps)
    return distance + 1 if distance < 2**31 else None


def time_series(view, field):
    """Long-format rows (received_at, node_id, field) for one line per node.

    Real reports reach the gateway at different instants, so a wide table
    indexed by time has one value per row and NaN for every other node; a line
    chart then breaks at each NaN and draws nothing. Long format lets each node's
    line connect its own points regardless of the other nodes' timestamps.
    """
    rows = view.loc[view[field].notna(), ["received_at", "node_id", field]].copy()
    rows["received_at"] = pd.to_datetime(rows["received_at"], utc=True, format="ISO8601")
    return rows.sort_values(["node_id", "received_at"]).reset_index(drop=True)
