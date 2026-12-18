"""Serial v1 contract; radio's ten-field JSON is a different layer."""
import json
import math

UINT32_MAX = (1 << 32) - 1
UINT64_MAX = (1 << 64) - 1
DATA_FIELDS = set("v node_id boot_id seq_num timestamp temperature status hop_count source_id destination_id type online source_addr received_ms rssi lqi rx_unique rx_duplicate rx_stale".split())
# GW firmware since 14/12/2026 appends its path estimate; older GWs omit both.
PATH_FIELDS = {"route_hops", "relay_addr"}
# GW firmware since 15/12/2026 forwards node-side telemetry (radio JSON v2):
# null for a v1 node. Measured by the source: next hop, its RSSI/LQI, RTT of the
# previous acknowledged report, cumulative retransmissions and ACK failures.
NODE_FIELDS = {"period_ms", "parent", "p_rssi", "p_lqi", "rtt_ms", "retx", "ack_fail"}
STATUS_FIELDS = {"type", "node_id", "online", "received_ms"}


def integer(value, name, minimum=0, maximum=UINT32_MAX):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{name}: integer in [{minimum}, {maximum}] required")
    return value


def finite(value, name, minimum, maximum):
    if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError(f"{name}: finite number in [{minimum}, {maximum}] required")
    return value


def _unique_pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key: {key}")
        obj[key] = value
    return obj


def _bad_constant(value):
    raise ValueError(f"Non-standard JSON number: {value}")


def parse_record(line, schema="firmware-v1"):
    obj = json.loads(line, object_pairs_hook=_unique_pairs, parse_constant=_bad_constant)
    return validate(obj, schema)


def validate(obj, schema="firmware-v1"):
    if not isinstance(obj, dict):
        raise ValueError("JSON object required")
    if schema == "legacy":
        return validate_legacy(obj)
    if schema != "firmware-v1":
        raise ValueError("Unknown input schema")
    kind = obj.get("type")
    if kind not in ("data", "status"):
        raise ValueError("type must be data or status")
    if kind == "data":
        valid_sets = (DATA_FIELDS, DATA_FIELDS | PATH_FIELDS, DATA_FIELDS | PATH_FIELDS | NODE_FIELDS)
    else:
        valid_sets = (STATUS_FIELDS,)
    if set(obj) not in valid_sets:
        raise ValueError("Unexpected/missing Serial v1 fields")
    node = integer(obj["node_id"], "node_id", 1, 4)
    if type(obj["online"]) is not bool:
        raise ValueError("online must be boolean")
    result = {"type": kind, "node_id": f"N{node}", "online": obj["online"],
              "received_ms": str(integer(obj["received_ms"], "received_ms", 0, UINT64_MAX)),
              "input_schema": schema}
    if kind == "status":
        return result
    version = integer(obj["v"], "v", 1, 2)
    integer(obj["source_id"], "source_id", node, node)
    integer(obj["destination_id"], "destination_id", 0, 0)
    if not obj["online"] or obj["hop_count"] is not None:
        raise ValueError("v1 data requires online=true, hop_count=null")
    status, temp = obj["status"], obj["temperature"]
    if status == "ok":
        temp = float(finite(temp, "temperature", -40, 125))
    elif status != "sensor_error" or temp is not None:
        raise ValueError("status/temperature mismatch")
    rssi, lqi = obj["rssi"], obj["lqi"]
    if rssi is not None:
        integer(rssi, "rssi", -128, 127)
    if lqi is not None:
        integer(lqi, "lqi", 0, 255)
    hops, relay = obj.get("route_hops"), obj.get("relay_addr")
    if hops is not None:
        integer(hops, "route_hops", 1, 255)
    if relay is not None:
        integer(relay, "relay_addr", 0, 0xFFF7)
    if hops == 1 and relay not in (None, 0):
        raise ValueError("route_hops=1 requires relay_addr=0 (direct to GW)")
    result.update(boot_id=str(integer(obj["boot_id"], "boot_id", 1)),
                  seq=integer(obj["seq_num"], "seq_num"), temp_c=temp,
                  node_uptime_ms=integer(obj["timestamp"], "timestamp", 0, (1 << 53) - 1),
                  status=status, route_hops=hops, relay_addr=relay, relay_id=None,
                  source_id=node, destination_id=0,
                  source_addr=integer(obj["source_addr"], "source_addr", 0, 0xFFF7),
                  rssi=rssi, lqi=lqi)
    tele = {key: obj.get(key) for key in NODE_FIELDS}
    if version == 1 and any(value is not None for value in tele.values()):
        raise ValueError("v1 radio report carries no node telemetry")
    if version == 2 and not NODE_FIELDS <= set(obj):
        raise ValueError("v2 radio report requires node telemetry fields")
    if version == 2:
        integer(tele["period_ms"], "period_ms", 1000, 3600000)
        integer(tele["retx"], "retx")
        integer(tele["ack_fail"], "ack_fail")
    for key, low, high in (("parent", 0, 0xFFF7), ("p_rssi", -128, 127), ("p_lqi", 0, 255), ("rtt_ms", 0, UINT32_MAX)):
        if tele[key] is not None:
            integer(tele[key], key, low, high)
    if tele["p_rssi"] == 127:  # ZBOSS placeholder for a link never measured (older firmware)
        tele["p_rssi"] = None
        if tele["p_lqi"] == 0:
            tele["p_lqi"] = None
    result.update(period_ms=tele["period_ms"], parent_addr=tele["parent"], parent_id=None,
                  parent_rssi=tele["p_rssi"], parent_lqi=tele["p_lqi"], rtt_ms=tele["rtt_ms"],
                  tx_retx=tele["retx"], ack_fail=tele["ack_fail"], v=version)
    for key in ("rx_unique", "rx_duplicate", "rx_stale"):
        # SQLite INTEGER is signed 64-bit; decimal TEXT preserves uint64.
        result[key] = str(integer(obj[key], key, 0, UINT64_MAX))
    return result


def validate_legacy(obj):
    if "type" in obj or "v" in obj:
        raise ValueError("Versioned firmware records are not legacy input")
    node = obj.get("node_id")
    if node not in ("N1", "N2", "N3", "N4"):
        raise ValueError("legacy node_id must be N1..N4")
    seq = integer(obj.get("seq"), "seq", 0, (1 << 63) - 1)
    temp = finite(obj.get("temp_c"), "temp_c", -40, 125)
    uptime, hops = obj.get("node_uptime_ms"), obj.get("route_hops")
    if uptime is not None:
        integer(uptime, "node_uptime_ms", 0, (1 << 53) - 1)
    if hops is not None:
        integer(hops, "route_hops", 1, 255)
    relay = obj.get("relay_id")
    if relay is not None and not isinstance(relay, str):
        raise ValueError("relay_id must be string or null")
    rssi, rtt = obj.get("rssi"), obj.get("rtt_ms")
    if rssi is not None:
        rssi = int(finite(rssi, "rssi", -128, 127))
    if rtt is not None:
        rtt = finite(rtt, "rtt_ms", 0, (1 << 53) - 1)
    boot = obj.get("boot_id", "UNKNOWN")
    if type(boot) not in (str, int) or not str(boot):
        raise ValueError("legacy boot_id must be a nonempty string or integer")
    return dict(type="data", node_id=node, online=True, boot_id=str(boot), seq=seq,
                temp_c=float(temp), node_uptime_ms=uptime, route_hops=hops, relay_id=relay,
                rssi=rssi, rtt_ms=rtt, input_schema="legacy", status="ok")


class SerialLines:
    """Preserve partial reads; discard an overlong line through its newline."""
    def __init__(self, limit=4096):
        self.limit = limit
        self.pending = bytearray()
        self.dropping = False

    def feed(self, chunk):
        for byte in chunk:
            if byte == 10:
                if not self.dropping:
                    yield bytes(self.pending).decode("utf-8", errors="replace")
                else:
                    yield "[SERIAL_LINE_TOO_LONG] " + bytes(self.pending).decode("utf-8", errors="replace")
                self.pending.clear()
                self.dropping = False
            elif not self.dropping:
                if len(self.pending) < self.limit:
                    self.pending.append(byte)
                else:
                    self.dropping = True
