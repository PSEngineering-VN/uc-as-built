"""
Dial Plan Explorer: parses the CUCM dial-routing CSVs out of the same
uploaded tar the upload flow already stored, cross-references them into a
resolved model (CSS -> partitions, Route Pattern -> Route List -> Route
Group -> Gateway/Trunk, Hunt Pilot -> Hunt List -> Line Group -> DN, etc.),
and runs a simplified call-trace simulator against Cisco digit-pattern
syntax.

This module is independent from parsing.py's chapter/subsection model: it
re-parses the raw tar bytes directly so it is not subject to parsing.py's
MAX_ROWS/MAX_COLS preview truncation (directorynumber.csv alone is ~1133
rows, well over the PDF preview's 500-row cap). It reuses the same
sensitive-column redaction rule as parsing.py so secrets never reach this
view either.
"""
import csv
import io
import re
import tarfile

from .parsing import SENSITIVE_COLUMN_KEYWORDS, REDACTED_VALUE

MAX_HOPS = 5


# ---------------------------------------------------------------------------
# Raw CSV extraction (independent of parsing.py's truncated preview tables)
# ---------------------------------------------------------------------------

def _redact(header: list[str], rows: list[dict]) -> None:
    sensitive_cols = {
        col for col in header
        if any(kw in col.strip().lower() for kw in SENSITIVE_COLUMN_KEYWORDS)
    }
    if not sensitive_cols:
        return
    for row in rows:
        for col in sensitive_cols:
            if row.get(col, "").strip():
                row[col] = REDACTED_VALUE


def _read_csv(text: str) -> list[dict]:
    """Returns a list of dict rows. Handles the one-off 'Entity:XXX' marker
    line CUCM puts before the real header on a few export files (observed on
    gateway.csv) by skipping any line that starts with 'Entity:' before the
    header is found."""
    lines = text.splitlines()
    while lines and lines[0].startswith("Entity:"):
        lines = lines[1:]
    reader = csv.reader(lines)
    rows = list(reader)
    if not rows:
        return []
    header, data_rows = rows[0], rows[1:]
    out = []
    for r in data_rows:
        if not any(cell.strip() for cell in r):
            continue
        d = dict(zip(header, r))
        out.append(d)
    _redact(header, out)
    return out


def _load_csvs(raw_tar_bytes: bytes, names: set[str]) -> dict[str, list[dict]]:
    tf = tarfile.open(fileobj=io.BytesIO(raw_tar_bytes), mode="r:*")
    found: dict[str, list[dict]] = {}
    for member in tf.getmembers():
        if not member.isfile():
            continue
        fname = member.name.split("/")[-1]
        if fname not in names:
            continue
        f = tf.extractfile(member)
        if f is None:
            continue
        text = f.read().decode("utf-8", errors="replace")
        found[fname] = _read_csv(text)
    tf.close()
    for n in names:
        found.setdefault(n, [])
    return found


NEEDED_FILES = {
    "partition.csv", "css.csv", "directorynumber.csv",
    "routepattern.csv", "translationpattern.csv",
    "routelist.csv", "routegroup.csv",
    "huntpilot.csv", "huntlist.csv", "linegroup.csv",
    "gateway.csv", "trunk.csv", "phone.csv",
}


def _numbered_columns(header_keys, prefix: str) -> int:
    """How many 'PREFIX <n>' columns actually exist, highest n found."""
    best = 0
    pat = re.compile(r"^" + re.escape(prefix) + r"\s*(\d+)$", re.IGNORECASE)
    for k in header_keys:
        m = pat.match(k.strip())
        if m:
            best = max(best, int(m.group(1)))
    return best


def _nz(v: str | None) -> str:
    """Normalize NULL/empty CUCM field values to ''."""
    if v is None:
        return ""
    v = v.strip()
    if v.upper() == "NULL":
        return ""
    return v


# ---------------------------------------------------------------------------
# Plain-English digit manipulation formatter
# ---------------------------------------------------------------------------

def describe_manipulation(discard_digits="", prefix_called="", prefix_calling="",
                           called_mask="", calling_mask="", css_after="") -> list[str]:
    """
    One normalized formatter reused for Route Patterns, Translation Patterns,
    Hunt Pilots, Route Lists and DN external masks, even though CUCM spreads
    these across slightly different column names per table. Omits any clause
    whose underlying value is NULL/empty - never invents explanations.
    Order shown (discard -> prefix -> mask) is a simplification: it is the
    conceptually common order, not a byte-exact replica of CUCM's internal
    digit analysis pipeline.
    """
    discard_digits = _nz(discard_digits)
    prefix_called = _nz(prefix_called)
    prefix_calling = _nz(prefix_calling)
    called_mask = _nz(called_mask)
    calling_mask = _nz(calling_mask)
    css_after = _nz(css_after)

    out = []
    if discard_digits:
        if discard_digits.upper() == "PREDOT":
            out.append("Strips the leading digits before the dot (discard: PreDot)")
        else:
            out.append(f"Discards digits per rule: {discard_digits}")
    if prefix_called:
        out.append(f"Prepends '{prefix_called}' to the called number")
    if prefix_calling:
        out.append(f"Prepends '{prefix_calling}' to the calling number")
    if called_mask:
        out.append(f"Applies called party transform mask '{called_mask}'")
    if calling_mask:
        out.append(f"Applies calling party transform mask '{calling_mask}'")
    if css_after:
        out.append(f"Re-routes the result using CSS '{css_after}'")
    return out


def apply_transform_mask(digits: str, mask: str) -> str:
    """
    Overlays a CUCM transform mask onto digits, right-justified (CUCM masks
    are anchored to the right/least-significant end of the number).
    Mask chars that are literal digits replace the corresponding digit;
    'X' positions pass the original digit through. Simplification: real CUCM
    mask handling has edge cases around '+' E.164 prefixes and num-plan
    settings not modeled here.
    """
    mask = _nz(mask)
    if not mask:
        return digits
    if len(mask) >= len(digits):
        offset = len(mask) - len(digits)
        result = list(mask)
        for i in range(len(digits)):
            mi = i + offset
            if mask[mi].upper() == "X":
                result[mi] = digits[i]
        return "".join(result)
    else:
        offset = len(digits) - len(mask)
        result = list(digits)
        for i, mc in enumerate(mask):
            if mc.upper() != "X":
                result[offset + i] = mc
        return "".join(result)


def apply_prefix(digits: str, prefix: str) -> str:
    prefix = _nz(prefix)
    return prefix + digits if prefix else digits


# ---------------------------------------------------------------------------
# Cisco digit-pattern tokenizer + matcher
# ---------------------------------------------------------------------------

class PatternInfo:
    """Parsed form of a dialable pattern (route pattern / translation pattern
    / hunt pilot / DN-as-pattern)."""

    def __init__(self, raw_pattern: str, discard_digits: str):
        self.raw_pattern = raw_pattern
        self.discard_digits = _nz(discard_digits)
        self.skip_reason: str | None = None
        self.tokens: list[tuple] = []  # ('lit', ch) | ('wild',) | ('class', set, negate)
        self.predot_len = None  # number of tokens before the dot, if PreDot

        p = raw_pattern or ""
        if "@" in p:
            self.skip_reason = "@ macro pattern"
            return
        if "!" in p or "?" in p:
            self.skip_reason = "!/? repetition operator"
            return

        dot_token_index = None
        i = 0
        while i < len(p):
            ch = p[i]
            if ch == ".":
                dot_token_index = len(self.tokens)
                i += 1
                continue
            if ch == "[":
                end = p.index("]", i)
                inner = p[i + 1:end]
                negate = inner.startswith("^")
                if negate:
                    inner = inner[1:]
                chars = set()
                j = 0
                while j < len(inner):
                    if j + 2 < len(inner) and inner[j + 1] == "-":
                        chars.update(str(d) for d in range(int(inner[j]), int(inner[j + 2]) + 1))
                        j += 3
                    else:
                        chars.add(inner[j])
                        j += 1
                self.tokens.append(("class", chars, negate))
                i = end + 1
                continue
            if ch.upper() == "X":
                self.tokens.append(("wild",))
                i += 1
                continue
            self.tokens.append(("lit", ch))
            i += 1

        if dot_token_index is not None and self.discard_digits.upper() == "PREDOT":
            self.predot_len = dot_token_index

    def matches(self, digits: str) -> bool:
        if self.skip_reason:
            return False
        if len(self.tokens) != len(digits):
            return False
        for tok, d in zip(self.tokens, digits):
            if tok[0] == "lit":
                if tok[1] != d:
                    return False
            elif tok[0] == "wild":
                if not d.isdigit():
                    return False
            elif tok[0] == "class":
                _, chars, negate = tok
                in_set = d in chars
                if negate and in_set:
                    return False
                if not negate and not in_set:
                    return False
        return True

    def specificity(self) -> int:
        """More literal (non-wildcard) tokens = more specific = preferred."""
        return sum(1 for t in self.tokens if t[0] == "lit")

    def forwarded_tail(self, digits: str) -> str:
        """Digits actually sent onward after a PreDot discard."""
        if self.predot_len is not None:
            return digits[self.predot_len:]
        return digits


# ---------------------------------------------------------------------------
# Model builder
# ---------------------------------------------------------------------------

def build_model(raw_tar_bytes: bytes) -> dict:
    csvs = _load_csvs(raw_tar_bytes, NEEDED_FILES)

    # --- Partitions ---
    partitions = {}
    for r in csvs["partition.csv"]:
        name = r.get("NAME", "").strip()
        if not name:
            continue
        partitions[name] = {
            "description": r.get("DESCRIPTION", ""),
            "time_schedule": r.get("TIME SCHEDULE", ""),
        }

    # --- CSS ---
    css_list = {}
    for r in csvs["css.csv"]:
        name = r.get("NAME", "").strip()
        if not name:
            continue
        n_cols = _numbered_columns(r.keys(), "ROUTE PARTITION")
        parts = []
        for i in range(1, n_cols + 1):
            v = r.get(f"ROUTE PARTITION {i}", "").strip()
            if v:
                parts.append(v)
        css_list[name] = {
            "description": r.get("DESCRIPTION", ""),
            "partitions": parts,  # order = Cisco priority order for tie-breaking
        }

    # --- Directory Numbers ---
    dns: dict[str, list[dict]] = {}
    for r in csvs["directorynumber.csv"]:
        dn = r.get("Directory Number", "").strip()
        if not dn:
            continue
        rec = {
            "dn": dn,
            "partition": r.get("Route Partition", "").strip(),
            "description": r.get("Description", ""),
            "css": r.get("Calling Search Space", ""),
            "external_mask": r.get("ExternalPresentationNumber", ""),
            "forwarding": [],
        }
        for label, dest_col, css_col, vm_col in [
            ("Busy (Internal)", "Forward Busy Internal Destination", "Forward Busy Internal Calling Search Space", "Forward Busy Internal Voice Mail"),
            ("Busy (External)", "Forward Busy External Destination", "Forward Busy External Calling Search Space", "Forward Busy External Voice Mail"),
            ("No Answer (Internal)", "Forward No Answer Internal Destination", "Forward No Answer Internal Calling Search Space", "Forward No Answer Internal Voice Mail"),
            ("No Answer (External)", "Forward No Answer External Destination", "Forward No Answer External Calling Search Space", "Forward No Answer External Voice Mail"),
            ("No Coverage (Internal)", "Forward No Coverage Internal Destination", "Forward No Coverage Internal Calling Search Space", "Forward No Coverage Internal Voice Mail"),
            ("No Coverage (External)", "Forward No Coverage External Destination", "Forward No Coverage External Calling Search Space", "Forward No Coverage External Voice Mail"),
            ("Unregistered (Internal)", "Forward Unregistered Internal Destination", "Forward Unregistered Internal Calling Search Space", "Forward Unregistered Internal Voice Mail"),
            ("Unregistered (External)", "Forward Unregistered External Destination", "Forward Unregistered External Calling Search Space", "Forward Unregistered External Voice Mail"),
            ("All", "Forward All Destination", "Forward All Calling Search Space", "Forward All Voice Mail"),
        ]:
            dest = _nz(r.get(dest_col, ""))
            to_vm = r.get(vm_col, "").strip().lower() in ("t", "true", "1")
            if dest or to_vm:
                rec["forwarding"].append({
                    "case": label,
                    "destination": dest,
                    "css": _nz(r.get(css_col, "")),
                    "to_voicemail": to_vm,
                })
        dns.setdefault(dn, []).append(rec)

    # DN -> owning phone device (best-effort; many DN columns possible on phone.csv)
    dn_owner: dict[str, list[str]] = {}
    for r in csvs["phone.csv"]:
        dev_name = r.get("Device Name", r.get("DEVICE NAME", "")).strip()
        if not dev_name:
            continue
        for k, v in r.items():
            if "directory number" in k.lower() and v.strip():
                dn_owner.setdefault(v.strip(), []).append(dev_name)

    # --- Route Patterns ---
    route_patterns = []
    for r in csvs["routepattern.csv"]:
        pat = r.get("ROUTE PATTERN", "").strip()
        if not pat:
            continue
        info = PatternInfo(pat, r.get("DISCARD DIGITS", ""))
        route_patterns.append({
            "pattern": pat,
            "partition": r.get("ROUTE PARTITION", "").strip(),
            "description": r.get("DESCRIPTION", ""),
            "discard_digits": r.get("DISCARD DIGITS", ""),
            "prefix_called": r.get("PREFIX_DIGITS_CALLED_PARTY", ""),
            "prefix_calling": r.get("PREFIX_DIGITS_CALLING_PARTY", ""),
            "called_mask": r.get("CALLED PARTY TRANSFORM MASK", ""),
            "calling_mask": r.get("CALLING PARTY TRANSFORM MASK", ""),
            "route_list": r.get("GATEWAY/ROUTE LIST", "").strip(),
            "urgent_priority": r.get("URGENT PRIORITY", ""),
            "_info": info,
        })

    # --- Translation Patterns ---
    translation_patterns = []
    for r in csvs["translationpattern.csv"]:
        pat = r.get("TRANSLATION PATTERN", "").strip()
        if not pat:
            continue
        info = PatternInfo(pat, r.get("DISCARD DIGITS", ""))
        translation_patterns.append({
            "pattern": pat,
            "partition": r.get("ROUTE PARTITION", "").strip(),
            "description": r.get("DESCRIPTION", ""),
            "discard_digits": r.get("DISCARD DIGITS", ""),
            "prefix_called": r.get("CALLED PARTY PREFIX DIGITS (OUTGOING CALLS)", ""),
            "prefix_calling": r.get("CALLING PARTY PREFIX DIGITS (OUTGOING CALLS)", ""),
            "called_mask": r.get("CALLED PARTY TRANSFORM MASK", ""),
            "calling_mask": r.get("CALLING PARTY TRANSFORMATION MASK", ""),
            "css_after": r.get("CALLING SEARCH SPACE", ""),
            "block": r.get("BLOCK THIS PATTERN OPTION", ""),
            "_info": info,
        })

    # --- Route Lists / Route Groups ---
    route_lists = {}
    for r in csvs["routelist.csv"]:
        name = r.get("NAME", "").strip()
        if not name:
            continue
        n = _numbered_columns(r.keys(), "ROUTE GROUP")
        members = []
        for i in range(1, n + 1):
            rg = r.get(f"ROUTE GROUP {i}", "").strip()
            if rg:
                members.append({
                    "route_group": rg,
                    "selection_order": r.get(f"SELECTION ORDER {i}", ""),
                    "discard_digits": r.get(f"DISCARD DIGITS {i}", ""),
                    "called_prefix": r.get(f"CALLED PARTY PREFIX DIGITS {i}", ""),
                    "calling_prefix": r.get(f"CALLING PARTY PREFIX DIGITS {i}", ""),
                    "called_mask": r.get(f"CALLED PARTY TRANSFORM MASK {i}", ""),
                    "calling_mask": r.get(f"CALLING PARTY TRANSFORM MASK {i}", ""),
                })
        route_lists[name] = {"description": r.get("DESCRIPTION", ""), "members": members}

    route_groups = {}
    for r in csvs["routegroup.csv"]:
        name = r.get("NAME", "").strip()
        if not name:
            continue
        n = _numbered_columns(r.keys(), "DEVICE NAME")
        devices = []
        for i in range(1, n + 1):
            dev = r.get(f"DEVICE NAME {i}", "").strip()
            if dev:
                devices.append({
                    "device_name": dev,
                    "port": r.get(f"PORT {i}", ""),
                    "selection_order": r.get(f"DEVICE SELECTION ORDER {i}", ""),
                })
        route_groups[name] = {
            "distribute_algorithm": r.get("TYPE DISTRIBUTE ALGORITHM", ""),
            "devices": devices,
        }

    # --- Gateways / Trunks ---
    gateways = {r.get("DOMAIN NAME", "").strip(): r for r in csvs["gateway.csv"] if r.get("DOMAIN NAME", "").strip()}
    trunks = {r.get("DEVICE NAME", "").strip(): r for r in csvs["trunk.csv"] if r.get("DEVICE NAME", "").strip()}

    def resolve_device(device_name: str) -> dict:
        """DEVICE NAME on a route group slot is either a bare trunk device
        name, or 'port@gateway-domain-name' for a gateway port. Returns
        {'name', 'type', 'found'} - never raises if unresolved."""
        if "@" in device_name:
            _, _, domain = device_name.partition("@")
            if domain in gateways:
                gw = gateways[domain]
                return {"name": domain, "type": f"Gateway ({gw.get('PRODUCT', '')})", "found": True}
            return {"name": domain, "type": "Gateway", "found": False}
        if device_name in trunks:
            tr = trunks[device_name]
            return {"name": device_name, "type": f"Trunk ({tr.get('TRUNK TYPE', '')})", "found": True}
        return {"name": device_name, "type": "Unknown device", "found": False}

    # --- Hunt Pilots / Hunt Lists / Line Groups ---
    hunt_pilots = []
    for r in csvs["huntpilot.csv"]:
        pat = r.get("HUNT PILOT", "").strip()
        if not pat:
            continue
        info = PatternInfo(pat, r.get("DISCARD DIGITS", ""))
        hunt_pilots.append({
            "pattern": pat,
            "partition": r.get("ROUTE PARTITION", "").strip(),
            "description": r.get("DESCRIPTION", ""),
            "discard_digits": r.get("DISCARD DIGITS", ""),
            "called_mask": r.get("CALLED PARTY TRANSFORM MASK", ""),
            "hunt_list": r.get("HUNT LIST 1", "").strip(),
            "forward_no_answer_dest": r.get("FORWARD HUNT NO ANSWER DESTINATION", ""),
            "forward_no_answer_css": r.get("FORWARD HUNT NO ANSWER CSS", ""),
            "forward_busy_dest": r.get("FORWARD HUNT BUSY DESTINATION", ""),
            "forward_busy_css": r.get("FORWARD HUNT BUSY CSS", ""),
            "_info": info,
        })

    hunt_lists = {}
    for r in csvs["huntlist.csv"]:
        name = r.get("NAME", "").strip()
        if not name:
            continue
        n = _numbered_columns(r.keys(), "LINE GROUP")
        lgs = []
        for i in range(1, n + 1):
            lg = r.get(f"LINE GROUP {i}", "").strip()
            if lg:
                lgs.append(lg)
        hunt_lists[name] = {"line_groups": lgs}

    line_groups = {}
    for r in csvs["linegroup.csv"]:
        name = r.get("NAME", "").strip()
        if not name:
            continue
        n = _numbered_columns(r.keys(), "DN OR PATTERN")
        members = []
        for i in range(1, n + 1):
            dn = r.get(f"DN OR PATTERN {i}", "").strip()
            if dn:
                members.append({
                    "dn": dn,
                    "partition": r.get(f"ROUTE PARTITION {i}", ""),
                    "selection_order": r.get(f"LINE SELECTION ORDER {i}", ""),
                })
        members.sort(key=lambda m: _int_or(m["selection_order"], 999))
        line_groups[name] = {"members": members}

    return {
        "partitions": partitions,
        "css": css_list,
        "dns": dns,
        "dn_owner": dn_owner,
        "route_patterns": route_patterns,
        "translation_patterns": translation_patterns,
        "route_lists": route_lists,
        "route_groups": route_groups,
        "resolve_device": resolve_device,
        "hunt_pilots": hunt_pilots,
        "hunt_lists": hunt_lists,
        "line_groups": line_groups,
        "gateways": gateways,
        "trunks": trunks,
    }


def _int_or(v, default):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Resolved chain helpers (used by browse views + the simulator)
# ---------------------------------------------------------------------------

def resolve_route_list_chain(model: dict, route_list_name: str) -> dict:
    rl = model["route_lists"].get(route_list_name)
    if not rl:
        return {"name": route_list_name, "found": False, "groups": []}
    groups = []
    for member in rl["members"]:
        rg_name = member["route_group"]
        rg = model["route_groups"].get(rg_name)
        devices = []
        if rg:
            for dev in rg["devices"]:
                devices.append({**dev, "resolved": model["resolve_device"](dev["device_name"])})
        groups.append({
            "route_group": rg_name,
            "found": rg is not None,
            "selection_order": member["selection_order"],
            "manipulation": describe_manipulation(
                discard_digits=member["discard_digits"],
                prefix_called=member["called_prefix"],
                prefix_calling=member["calling_prefix"],
                called_mask=member["called_mask"],
                calling_mask=member["calling_mask"],
            ),
            "devices": devices,
        })
    return {"name": route_list_name, "found": True, "groups": groups}


def resolve_hunt_list_chain(model: dict, hunt_list_name: str) -> dict:
    hl = model["hunt_lists"].get(hunt_list_name)
    if not hl:
        return {"name": hunt_list_name, "found": False, "line_groups": []}
    lgs = []
    for lg_name in hl["line_groups"]:
        lg = model["line_groups"].get(lg_name)
        members = []
        if lg:
            for m in lg["members"]:
                dn_recs = model["dns"].get(m["dn"], [])
                members.append({**m, "dn_found": len(dn_recs) > 0})
        lgs.append({"name": lg_name, "found": lg is not None, "members": members})
    return {"name": hunt_list_name, "found": True, "line_groups": lgs}


def which_css_include(model: dict, partition_name: str) -> list[str]:
    return [name for name, c in model["css"].items() if partition_name in c["partitions"]]


# ---------------------------------------------------------------------------
# Call-trace simulator
#
# Documented simplifications (also surfaced in the UI):
#  - @ macro patterns are excluded from matching entirely.
#  - !/? repetition-operator patterns are excluded from matching entirely.
#  - Route filters are not evaluated (route patterns match purely on digits).
#  - Time-schedule-based partition activation is not evaluated - a partition
#    is considered reachable from a CSS regardless of time of day.
#  - MLPP precedence is not modeled.
#  - Ranking: fewer wildcard positions (more literal digits) wins; ties are
#    broken by the matching partition's position in the chosen CSS (earlier
#    wins). Real CUCM also factors in route filters and time schedules here.
# ---------------------------------------------------------------------------

def _gather_candidates(model: dict) -> list[dict]:
    """All dialable pattern-bearing objects, tagged with their source table."""
    out = []
    for dn, recs in model["dns"].items():
        for rec in recs:
            out.append({"kind": "Directory Number", "pattern": dn, "partition": rec["partition"], "record": rec,
                        "_info": PatternInfo(dn, "")})
    for tp in model["translation_patterns"]:
        out.append({"kind": "Translation Pattern", "pattern": tp["pattern"], "partition": tp["partition"],
                     "record": tp, "_info": tp["_info"]})
    for rp in model["route_patterns"]:
        out.append({"kind": "Route Pattern", "pattern": rp["pattern"], "partition": rp["partition"],
                     "record": rp, "_info": rp["_info"]})
    for hp in model["hunt_pilots"]:
        out.append({"kind": "Hunt Pilot", "pattern": hp["pattern"], "partition": hp["partition"],
                     "record": hp, "_info": hp["_info"]})
    return out


def excluded_pattern_counts(model: dict) -> dict:
    """Counts of patterns skipped for @ or !/? across all candidate tables,
    for the 'what wasn't modeled' banner in the UI."""
    counts = {"@ macro pattern": 0, "!/? repetition operator": 0}
    for c in _gather_candidates(model):
        reason = c["_info"].skip_reason
        if reason:
            counts[reason] = counts.get(reason, 0) + 1
    return counts


def _match_one_hop(model: dict, css_name: str, digits: str) -> dict:
    css = model["css"].get(css_name)
    if not css:
        return {"error": f"CSS '{css_name}' not found"}
    partition_order = css["partitions"]
    candidates = _gather_candidates(model)

    scored = []
    for c in candidates:
        if c["partition"] not in partition_order:
            continue
        info = c["_info"]
        if info.skip_reason:
            continue
        if info.matches(digits):
            scored.append({
                **c,
                "specificity": info.specificity(),
                "partition_rank": partition_order.index(c["partition"]),
            })

    if not scored:
        return {"matched": False}

    scored.sort(key=lambda x: (-x["specificity"], x["partition_rank"]))
    winner = scored[0]
    return {"matched": True, "winner": winner, "all_matches": scored}


def simulate_call(model: dict, css_name: str, dialed_digits: str) -> dict:
    trace = []
    current_css = css_name
    current_digits = dialed_digits
    hops = 0

    while True:
        hops += 1
        if hops > MAX_HOPS:
            trace.append({"hop": hops, "stop_reason": f"Hop limit ({MAX_HOPS}) reached - stopping to avoid an infinite translation loop."})
            break

        result = _match_one_hop(model, current_css, current_digits)
        if "error" in result:
            trace.append({"hop": hops, "css": current_css, "digits": current_digits, "error": result["error"]})
            break
        if not result["matched"]:
            trace.append({
                "hop": hops, "css": current_css, "digits": current_digits,
                "matched": False,
                "message": "No pattern in the partitions visible to this CSS matches these digits.",
            })
            break

        winner = result["winner"]
        kind = winner["kind"]
        rec = winner["record"]
        step = {
            "hop": hops, "css": current_css, "digits": current_digits,
            "matched": True, "kind": kind, "pattern": winner["pattern"],
            "partition": winner["partition"],
        }

        if kind == "Translation Pattern":
            info = winner["_info"]
            tail = info.forwarded_tail(current_digits)
            tail = apply_prefix(tail, rec.get("prefix_called", ""))
            tail = apply_transform_mask(tail, rec.get("called_mask", ""))
            step["manipulation"] = describe_manipulation(
                discard_digits=rec["discard_digits"], prefix_called=rec["prefix_called"],
                calling_mask=rec.get("calling_mask", ""), called_mask=rec["called_mask"],
                css_after=rec.get("css_after", ""),
            )
            step["result_digits"] = tail
            next_css = _nz(rec.get("css_after", "")) or current_css
            step["next_css"] = next_css
            trace.append(step)
            current_css = next_css
            current_digits = tail
            continue  # auto re-run (hop)

        if kind == "Route Pattern":
            info = winner["_info"]
            tail = info.forwarded_tail(current_digits)
            tail = apply_prefix(tail, rec.get("prefix_called", ""))
            tail = apply_transform_mask(tail, rec.get("called_mask", ""))
            step["manipulation"] = describe_manipulation(
                discard_digits=rec["discard_digits"], prefix_called=rec["prefix_called"],
                prefix_calling=rec.get("prefix_calling", ""),
                calling_mask=rec.get("calling_mask", ""), called_mask=rec["called_mask"],
            )
            step["result_digits"] = tail
            step["route_list"] = resolve_route_list_chain(model, rec["route_list"])
            trace.append(step)
            break

        if kind == "Hunt Pilot":
            info = winner["_info"]
            tail = info.forwarded_tail(current_digits)
            tail = apply_transform_mask(tail, rec.get("called_mask", ""))
            step["manipulation"] = describe_manipulation(
                discard_digits=rec["discard_digits"], called_mask=rec["called_mask"],
            )
            step["result_digits"] = tail
            step["hunt_list"] = resolve_hunt_list_chain(model, rec["hunt_list"])
            trace.append(step)
            break

        if kind == "Directory Number":
            step["terminates_at_dn"] = rec["dn"]
            step["dn_css"] = rec.get("css", "")
            step["forwarding"] = rec.get("forwarding", [])
            step["owning_devices"] = model["dn_owner"].get(rec["dn"], [])
            trace.append(step)
            break

        trace.append(step)
        break

    return {"dialed_digits": dialed_digits, "starting_css": css_name, "trace": trace}
