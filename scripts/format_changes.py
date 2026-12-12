"""Format Skycards data changes into Markdown Discord messages (stdlib only)."""

import argparse
import difflib
import json
import math
import re
import sys

import country_data as cd

ARROW = "→"  # right arrow used in "old -> new"
HEADER_EMOJI = "\U0001F6A8"  # rotating light


def na(value, suffix=""):
    """Render a numeric stat; falsy (None/0/"") becomes N/A."""
    if not value:
        return "N/A"
    return f"{value}{suffix}"


def diff(old_list, new_list, key, fields):
    """Return (added, updated, removed).

    added/removed are record lists; updated is a list of (old, new) tuples whose
    tracked `fields` (list of (label, fn)) differ between old and new.
    """
    old_by = {r[key]: r for r in old_list if r.get(key) is not None}
    new_by = {r[key]: r for r in new_list if r.get(key) is not None}
    added = [new_by[k] for k in new_by if k not in old_by]
    removed = [old_by[k] for k in old_by if k not in new_by]
    updated = []
    for k in new_by:
        if k in old_by:
            o, n = old_by[k], new_by[k]
            if any(fn(o) != fn(n) for _, fn in fields):
                updated.append((o, n))
    return added, updated, removed


def _rarity(r):
    rn = r.get("rareness")
    return f"{rn / 100:.2f} ({r.get('xp')} xp)" if rn else "N/A"


def _weight(r):
    m = r.get("mtow")
    return f"{m / 1000:.2f}T" if m else "N/A"


MODEL_STATS = [
    ("Rarity", _rarity),
    ("First flight", lambda r: na(r.get("firstFlight"))),
    ("Wingspan", lambda r: na(r.get("wingspan"), "m")),
    ("Speed", lambda r: na(r.get("maxSpeed"), "kts")),
    ("Seats", lambda r: na(r.get("seats"))),
    ("Weight", _weight),
]
MODEL_CHANGE_FIELDS = MODEL_STATS + [("Name", lambda r: r.get("name") or "")]


def _model_title(r):
    name = f"{r.get('manufacturer', '')} {r.get('name', '')}".strip()
    return f"`{r['id']}` {name}".rstrip()


def _total_block(added_codes, updated_codes, removed_codes):
    def line(label, codes):
        body = f"`{','.join(codes)}`" if codes else "none"
        return f"- {label} ({len(codes)}): {body}"
    return "\n".join([
        "### TOTAL",
        line("Added", added_codes),
        line("Updated", updated_codes),
        line("Removed", removed_codes),
    ])


def _count_lines(rows):
    """Render [(label, count, codes), ...] as `- Label (count): \\`codes\\`` lines
    (count is the record total; codes may be a shorter list)."""
    def line(label, count, codes):
        body = f"`{','.join(codes)}`" if codes else "none"
        return f"- {label} ({count}): {body}"
    return [line(*r) for r in rows]


def _count_total_block(rows):
    """TOTAL block where the count is the number of records and the displayed
    codes are a (possibly shorter) list. `rows` is [(label, count, codes), ...]."""
    return "\n".join(["### TOTAL"] + _count_lines(rows))


def _assemble(thing, sections, total, link, footer=None):
    parts = [f"## {HEADER_EMOJI} Airpedia {thing} update", ""]
    for title, body in sections:
        parts.append(f"### {title}")
        if body:
            parts.append(body)
        parts.append("")
    parts.append(total)
    if footer:
        parts.append("")
        parts.append(footer)
    parts.append("")
    parts.append(f"For all changes see [commit](<{link}>)")
    return "\n".join(parts)


def _tldr(thing, added, updated, removed):
    return (f"{thing} update: {len(added)} added · "
            f"{len(updated)} updated · {len(removed)} removed")


MISC_TLDR_SUFFIX = "(non-gameplay)"


def _misc_message(thing, link):
    """Notice for updates that touched only non-gameplay fields (e.g. logoId,
    airport distance). The file still commits; this just flags it in Discord."""
    head = f"## {HEADER_EMOJI} Airpedia {thing} update"
    body = (f"Some miscellaneous changes were made to {thing}, not important "
            f"to gameplay. View them here: [commit](<{link}>)")
    return f"{head}\n\n{body}", f"Miscellaneous {thing} changes {MISC_TLDR_SUFFIX}"


def is_misc_tldr(tldr):
    """True when a TLDR came from _misc_message (non-gameplay-only change).
    The webhook uses this to suppress @everyone on misc notices."""
    return tldr.endswith(MISC_TLDR_SUFFIX)


def format_models(old_rows, new_rows, link):
    added, updated, removed = diff(old_rows, new_rows, "id", MODEL_CHANGE_FIELDS)
    if not (added or updated or removed):
        return _misc_message("aircraft", link)

    def added_block(r):
        lines = [_model_title(r)]
        lines += [f"\\- {label}: {fn(r)}" for label, fn in MODEL_STATS]
        return "\n".join(lines)

    def updated_block(o, n):
        lines = [_model_title(n)]
        for label, fn in MODEL_CHANGE_FIELDS:
            if fn(o) != fn(n):
                lines.append(f"\\- {label}: {fn(o)} {ARROW} {fn(n)}")
        return "\n".join(lines)

    def removed_block(r):
        return f"{_model_title(r)} — Rarity {_rarity(r)}"

    added.sort(key=lambda r: r["id"])
    removed.sort(key=lambda r: r["id"])
    updated.sort(key=lambda t: t[1]["id"])

    sections = [
        (f"Added ({len(added)})", "\n\n".join(added_block(r) for r in added)),
        (f"Updated ({len(updated)})", "\n\n".join(updated_block(o, n) for o, n in updated)),
        (f"Removed ({len(removed)})", "\n".join(removed_block(r) for r in removed)),
    ]
    total = _total_block(
        [r["id"] for r in added],
        [n["id"] for _, n in updated],
        [r["id"] for r in removed],
    )
    msg = _assemble("aircraft", sections, total, link,
                    footer=f"Total aircraft: {len(new_rows):,}")
    return msg, _tldr("Aircraft", added, updated, removed)


def _codes_span(iata, icao, lid=None):
    return "/".join(f"`{c}`" for c in (iata, icao, lid) if c)


def render_geo(records, get_place, name_key, render_entry, with_region):
    """Render records grouped continent -> country -> [region] as Markdown lines.

    render_entry(record) returns a list of relative lines (marker line first,
    sub-bullets indented by two spaces). Entries are sorted by name_key.
    """
    tree = {}
    for r in records:
        iso, region = cd.parse_place_code(get_place(r))
        cont = cd.continent(iso)
        key_region = region if with_region else None
        tree.setdefault(cont, {}).setdefault(iso, {}).setdefault(key_region, []).append(r)

    lines = []
    for cont in cd.CONTINENT_ORDER:
        if cont not in tree:
            continue
        lines.append(f"**{cont.upper()}**")
        for iso in sorted(tree[cont], key=lambda i: cd.country_name(i)):
            lines.append(f"{cd.flag(iso)} {cd.country_name(iso)}")
            regions = tree[cont][iso]
            # None (no region) first, then named regions alphabetically.
            for region in sorted(regions, key=lambda x: (x is not None, x or "")):
                entries = sorted(regions[region], key=name_key)
                base = "  " if region is None else "    "
                if region is not None:
                    lines.append(f"  {region}")
                for e in entries:
                    for ln in render_entry(e):
                        lines.append(base + ln)
    return "\n".join(lines)


def _airport_line(r, marker):
    name = r.get("name") or "Unknown airport"
    iata = r.get("iata")
    icao = r.get("icao")
    if iata:
        label = f"[{name}](<https://www.flightradar24.com/data/airports/{iata}>)"
    else:
        label = name
    codes = _codes_span(iata, icao, r.get("lid"))
    return f"{marker} {label} ({codes})" if codes else f"{marker} {label}"


def _coords(r):
    """(lat, lon) rounded to 6 decimals (~0.1 m), or None when missing, so
    float formatting noise never reads as a pin move."""
    lat, lon = r.get("lat"), r.get("lon")
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        return None
    return (round(lat, 6), round(lon, 6))


def _fmt_coords(c):
    if not c:
        return "N/A"
    # Fixed 6 decimals, then trim trailing zeros: -25.03722, not -25.0372.
    fmt = lambda v: f"{v:.6f}".rstrip("0").rstrip(".")
    return f"{fmt(c[0])}, {fmt(c[1])}"


def _haversine_km(a, b):
    """Great-circle distance in km between two (lat, lon) tuples."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


_COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
_COMPASS_WORDS = {"N": "↑ north", "NE": "↗ northeast", "E": "→ east",
                  "SE": "↘ southeast", "S": "↓ south", "SW": "↙ southwest",
                  "W": "← west", "NW": "↖ northwest"}

# Discord hides changes below these (airport_differences.json keeps them):
# FR24 re-sourcing an airport's data shifts pins a few metres and elevations
# by a foot, which nobody acts on.
MIN_PIN_MOVE_KM = 0.05
MIN_ALT_CHANGE_FT = 10


def _compass(a, b):
    """8-point compass direction of travel from (lat, lon) a to b."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    dlon = lon2 - lon1
    x = math.sin(dlon) * math.cos(lat2)
    y = (math.cos(lat1) * math.sin(lat2)
         - math.sin(lat1) * math.cos(lat2) * math.cos(dlon))
    bearing = (math.degrees(math.atan2(x, y)) + 360) % 360
    return _COMPASS[int((bearing + 22.5) // 45) % 8]


def _map_link(c):
    """New pin coordinates as a masked Google Maps link (one click to see
    where the pin has to go)."""
    text = _fmt_coords(c)
    return f"[{text}](<https://www.google.com/maps?q={text.replace(' ', '')}>)"


def _position_line(old, new, km=None):
    """"Position moved 20.2 km ↙ southwest: OLD → [NEW](map)"; km defaults
    to the computed distance. Without both coordinates: "Position: OLD → NEW"."""
    coords = f"{_fmt_coords(old)} {ARROW} {_map_link(new) if new else 'N/A'}"
    if not (old and new):
        return f"Position: {coords}"
    if km is None:
        km = _haversine_km(old, new)
    dist = f"{km * 1000:.0f} m" if km < 1 else f"{km:.1f} km"
    return f"Position moved {dist} {_COMPASS_WORDS[_compass(old, new)]}: {coords}"


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _fmt_alt(v):
    return f"{v} ft" if _is_number(v) else "N/A"


def _elevation_line(old, new):
    """"Elevation: 5623 ft → 4420 ft (-1203 ft)"."""
    delta = f" ({new - old:+g} ft)" if _is_number(old) and _is_number(new) else ""
    return f"Elevation: {_fmt_alt(old)} {ARROW} {_fmt_alt(new)}{delta}"


def _small_move(old, new, km=None):
    """True for a pin move below MIN_PIN_MOVE_KM (both coordinates known)."""
    if not (old and new):
        return False
    if not _is_number(km):
        km = _haversine_km(old, new)
    return km < MIN_PIN_MOVE_KM


def _small_alt_change(old, new):
    """True for an elevation change below MIN_ALT_CHANGE_FT (both known)."""
    return (_is_number(old) and _is_number(new)
            and abs(new - old) < MIN_ALT_CHANGE_FT)


AIRPORT_CHANGE_FIELDS = [
    ("Name", lambda r: r.get("name") or ""),
    ("City", lambda r: r.get("city") or ""),
    ("Country", lambda r: cd.country_name(cd.parse_place_code(r.get("placeCode"))[0])),
    ("Region", lambda r: cd.parse_place_code(r.get("placeCode"))[1] or ""),
    ("Position", _coords),
    ("Elevation", lambda r: r.get("alt")),
]


_MD_SPECIAL = str.maketrans({c: "\\" + c for c in "\\*_~`|"})


# Unchanged runs shorter than this (and without a space) between two changed
# blocks are folded into one block, so a stray shared letter can't split it.
_MIN_NAME_ANCHOR = 3


def _change_mask(text, changed):
    """Grow a per-character changed mask into readable blocks: a word with
    at least half its characters changed is marked whole (so "Songwe" vs
    "Mbeya" isn't split by their shared "e", while "Pangara**y**an" keeps
    its single letter), short in-word anchors between changes are folded
    in, and a space between two changed characters joins their blocks."""
    mask = list(changed)
    for m in re.finditer(r"\S+", text):
        span = range(m.start(), m.end())
        if sum(mask[i] for i in span) * 2 >= len(span):
            for i in span:
                mask[i] = True
    for m in re.finditer(r"\S+", text):
        i = m.start()
        while i < m.end():
            if mask[i]:
                i += 1
                continue
            j = i
            while j < m.end() and not mask[j]:
                j += 1
            if (i > m.start() and j < m.end() and mask[i - 1] and mask[j]
                    and j - i < _MIN_NAME_ANCHOR):
                for k in range(i, j):
                    mask[k] = True
            i = j
    for i, ch in enumerate(text):
        if ch == " " and 0 < i < len(text) - 1 and mask[i - 1] and mask[i + 1]:
            mask[i] = True
    return mask


def _diff_segments(a, b):
    """Character diff of a vs b as two [(text, changed)] lists, with changed
    characters grouped into contiguous blocks."""
    ca, cb = [False] * len(a), [False] * len(b)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(
            None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            ca[i1:i2] = [True] * (i2 - i1)
            cb[j1:j2] = [True] * (j2 - j1)
    out = []
    for text, changed in ((a, ca), (b, cb)):
        segs = []
        for ch, flag in zip(text, _change_mask(text, changed)):
            if segs and segs[-1][1] == flag:
                segs[-1][0] += ch
            else:
                segs.append([ch, flag])
        out.append(segs)
    return out


def _mark(segments, marker):
    """Render [(text, changed)] with changed blocks wrapped in marker; edge
    whitespace stays outside the markers so Discord renders them."""
    parts = []
    for text, changed in segments:
        core = text.strip()
        if not changed or not core:
            parts.append(text.translate(_MD_SPECIAL))
            continue
        lead = text[:len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()):]
        parts.append(f"{lead}{marker}{core.translate(_MD_SPECIAL)}{marker}{trail}")
    return "".join(parts)


def _name_diff(old, new):
    """(old_md, new_md): character diff of two names, with removed blocks
    *italic* in the old name and added blocks **bold** in the new one."""
    a = " ".join((old or "").split())
    b = " ".join((new or "").split())
    old_segs, new_segs = _diff_segments(a, b)
    return _mark(old_segs, "*"), _mark(new_segs, "**")


def _name_line(old, new):
    """'Name: "Bujumbura International" → "Bujumbura **Ndadaye** International"'."""
    if not old or not new:
        quoted = lambda v: f'"{v}"' if v else _change_val(v)
        return f"Name: {quoted(old)} {ARROW} {quoted(new)}"
    old_md, new_md = _name_diff(old, new)
    return f'Name: "{old_md}" {ARROW} "{new_md}"'


def _airport_change_line(label, old, new):
    """One `\- Label: old → new` sub-bullet for an updated airport."""
    if label == "Position":
        return f"  \\- {_position_line(old, new)}"
    if label == "Elevation":
        return f"  \\- {_elevation_line(old, new)}"
    if label == "Name":
        return f"  \\- {_name_line(old, new)}"
    return f"  \\- {label}: {na(old)} {ARROW} {na(new)}"


def _visible_airport_changes(o, n):
    """[(label, old, new)] for the fields worth showing on an updated
    airport: every differing field, minus tiny pin moves and elevation
    changes."""
    out = []
    for label, fn in AIRPORT_CHANGE_FIELDS:
        old, new = fn(o), fn(n)
        if old == new:
            continue
        if label == "Position" and _small_move(old, new):
            continue
        if label == "Elevation" and _small_alt_change(old, new):
            continue
        out.append((label, old, new))
    return out


AIRPORT_MAJOR_SIZE = 4000  # size >= this => "major" (unlockable) airport


def _is_major(r):
    s = r.get("size")
    return s is not None and s >= AIRPORT_MAJOR_SIZE


def _size_transitions(old_rows, new_rows):
    """IATA codes of airports that crossed the major/minor size threshold.

    Only considers airports present in both versions (matched by id); returns
    (became_major, became_minor) as sorted IATA code lists.
    """
    old_by = {r["id"]: r for r in old_rows}
    became_major, became_minor = [], []
    for n in new_rows:
        o = old_by.get(n["id"])
        if o is None or not n.get("iata") or _is_major(o) == _is_major(n):
            continue
        (became_major if _is_major(n) else became_minor).append(n["iata"])
    return sorted(became_major), sorted(became_minor)


def _unlockable_block(became_major, became_minor):
    lines = ["### Unlockable airports changes"]
    if became_major:
        lines.append(f"Became major: `{','.join(became_major)}`")
    if became_minor:
        lines.append(f"Became minor: `{','.join(became_minor)}`")
    return "\n".join(lines)


def _iata_codes(records):
    return sorted(r["iata"] for r in records if r.get("iata"))


def _airport_count_rows(added, updated_new, removed):
    """[(label, count, iata_codes), ...] shared by the TOTAL block and the
    Discord file-attachment caption."""
    return [
        ("Added", len(added), _iata_codes(added)),
        ("Updated", len(updated_new), _iata_codes(updated_new)),
        ("Removed", len(removed), _iata_codes(removed)),
    ]


ATTACH_CODES_BUDGET = 700  # max chars of joined codes per Added/Removed line


def _capped_codes(codes):
    """Render codes as `a,b,c`, truncated to ATTACH_CODES_BUDGET chars with a
    `… +N more` note, so the attachment summary stays under Discord's 2000-char
    content limit even when a category has hundreds of entries."""
    if not codes:
        return "none"
    shown, used = [], 0
    for c in codes:
        extra = len(c) + (1 if shown else 0)  # +1 for the joining comma
        if shown and used + extra > ATTACH_CODES_BUDGET:
            break
        shown.append(c)
        used += extra
    body = f"`{','.join(shown)}`"
    if len(shown) < len(codes):
        body += f" … +{len(codes) - len(shown)} more"
    return body


def _summary_parts(msg_type, old_rows, new_rows):
    """(added_codes, removed_codes, total_count, total_label) for a gameplay
    type, reusing each formatter's diff key, filtering, and identifier."""
    if msg_type == "airports":
        old = [r for r in old_rows if r.get("iata")]
        new = [r for r in new_rows if r.get("iata")]
        added, _, removed = diff(old, new, "id", AIRPORT_CHANGE_FIELDS)
        return _iata_codes(added), _iata_codes(removed), len(new), "airports"
    if msg_type == "airlines":
        old = [r for r in old_rows if _aircraft_count(r)]
        new = [r for r in new_rows if _aircraft_count(r)]
        added, _, removed = diff(old, new, "id", FLEET_CHANGE_FIELDS)
        icaos = lambda recs: sorted(r["icao"] for r in recs if r.get("icao"))
        return icaos(added), icaos(removed), len(new), "fleets"
    added, _, removed = diff(old_rows, new_rows, "id", MODEL_CHANGE_FIELDS)
    ids = lambda recs: sorted(r["id"] for r in recs)
    return ids(added), ids(removed), len(new_rows), "aircraft"


def attachment_summary(msg_type, old_rows, new_rows, tldr):
    """Rich Discord file-attachment body: tldr + Added/Removed code lists + total.

    Updated is intentionally omitted — it rarely matters and a large updated list
    would re-blow the content limit that forced the file attachment in the first
    place. Codes are capped per line via _capped_codes."""
    added, removed, total, label = _summary_parts(msg_type, old_rows, new_rows)
    return "\n".join([
        tldr,
        "",
        f"- Added ({len(added)}): {_capped_codes(added)}",
        f"- Removed ({len(removed)}): {_capped_codes(removed)}",
        "",
        f"Total {label}: {total:,}",
    ])


def format_airports(old_rows, new_rows, link):
    # Upstream never deletes airports; it nulls their iata/icao while keeping
    # the id row. An airport without an iata is not a real (playable) airport
    # (see compare_airports.py, which skips them), so drop those before diffing
    # — a row that loses its iata then reads as a removal instead of vanishing.
    old_rows = [r for r in old_rows if r.get("iata")]
    new_rows = [r for r in new_rows if r.get("iata")]
    added, updated, removed = diff(old_rows, new_rows, "id", AIRPORT_CHANGE_FIELDS)
    updated = [(o, n) for o, n in updated if _visible_airport_changes(o, n)]
    became_major, became_minor = _size_transitions(old_rows, new_rows)
    if not (added or updated or removed or became_major or became_minor):
        return _misc_message("airports", link)
    place = lambda r: r.get("placeCode")
    name_key = lambda r: (r.get("name") or "")

    added_md = render_geo(added, place, name_key,
                          lambda r: [_airport_line(r, "+")], with_region=True)
    removed_md = render_geo(removed, place, name_key,
                            lambda r: [_airport_line(r, "\\-")], with_region=True)

    def updated_entry(pair):
        o, n = pair
        out = [_airport_line(n, "~")]
        for label, old, new in _visible_airport_changes(o, n):
            out.append(_airport_change_line(label, old, new))
        return out

    updated_md = render_geo(updated, lambda t: t[1].get("placeCode"),
                            lambda t: (t[1].get("name") or ""),
                            updated_entry, with_region=True)

    sections = [
        (f"Added ({len(added)})", added_md),
        (f"Updated ({len(updated)})", updated_md),
        (f"Removed ({len(removed)})", removed_md),
    ]

    updated_new = [n for _, n in updated]
    total = _count_total_block(_airport_count_rows(added, updated_new, removed))
    if became_major or became_minor:
        total += "\n\n" + _unlockable_block(became_major, became_minor)
    msg = _assemble("airports", sections, total, link,
                    footer=f"Total airports: {len(new_rows):,}")
    return msg, _tldr("Airports", added, updated, removed)


def _visible_changes(changes):
    """A changed airport's `changes` map minus tiny pin moves and elevation
    changes (Discord only; the JSON keeps everything)."""
    out = {}
    for field, entry in (changes or {}).items():
        e = entry or {}
        if field == "position" and _small_move(
                _coords(e.get("old") or {}), _coords(e.get("new") or {}),
                e.get("distance_km")):
            continue
        if field == "alt" and _small_alt_change(e.get("old"), e.get("new")):
            continue
        out[field] = entry
    return out


def _hidden_change(record):
    """True when every field in a changed record's map is too small to show."""
    return bool(record.get("changes")) and not _visible_changes(record["changes"])


def _visible_changed(country):
    return [r for r in country.get("changed_airports", []) if not _hidden_change(r)]


def _comparison_records(diffs, kind):
    """Flatten airport_differences.json into airport-like records for one side."""
    records = []
    for iso, info in diffs.get("countries", {}).items():
        for ap in info.get(kind, []):
            if kind == "changed_airports" and _hidden_change(ap):
                continue
            records.append({
                "name": ap.get("name"),
                "iata": ap.get("iata") or None,
                "icao": ap.get("icao") or None,
                "lid": ap.get("lid") or None,
                "link": ap.get("link"),
                # Full placeCode (e.g. "US-PA") when present, so subdivisioned
                # countries nest by state; fall back to the bare country ISO.
                "placeCode": ap.get("placeCode") or iso,
                # Only changed_airports records carry a changes map.
                "changes": _visible_changes(ap.get("changes")),
            })
    return records


def _comparison_line(r, marker):
    name = r.get("name") or "Unknown airport"
    iata = r.get("iata")
    link = r.get("link") or (
        f"https://www.flightradar24.com/data/airports/{iata}" if iata else None)
    label = f"[{name}](<{link}>)" if link else name
    codes = _codes_span(iata, r.get("icao"), r.get("lid"))
    return f"{marker} {label} ({codes})" if codes else f"{marker} {label}"


_CHANGE_CLAUSE_ORDER = ("iata", "icao", "lid", "name", "placeCode",
                        "position", "alt")


def _change_val(value):
    return value if value else "—"  # em dash for empty/missing values


def _change_clause(field, old, new):
    """"Label: old → new" for one field of a changed airport's `changes`."""
    if field == "placeCode":
        if "-" in (old or "") and "-" in (new or ""):
            # Both sides state-qualified -> just the subdivision codes.
            return (f"State: {old.split('-', 1)[1]} {ARROW} "
                    f"{new.split('-', 1)[1]}")
        label = "Place" if "-" in (old or "") + (new or "") else "Country"
        return f"{label}: {_change_val(old)} {ARROW} {_change_val(new)}"
    if field == "alt":
        return _elevation_line(old, new)
    if field == "name":
        return _name_line(old, new)
    return f"{field.upper()}: {_change_val(old)} {ARROW} {_change_val(new)}"


def _position_clause(entry):
    """"Position: OLD → NEW (20.2 km SW)" for a changed airport's position
    entry; NEW is where the pin has to go."""
    old = _coords(entry.get("old") or {})
    new = _coords(entry.get("new") or {})
    km = entry.get("distance_km")
    km = km if isinstance(km, (int, float)) else None
    return _position_line(old, new, km)


def _changed_line(r):
    """Lines for a changed airport: the `~` _comparison_line lead, then one
    `\\- Label: old → new` sub-bullet per differing field (same layout as
    the airports update's Updated section)."""
    changes = r.get("changes") or {}
    fields = [f for f in _CHANGE_CLAUSE_ORDER if f in changes]
    # Future tracked fields still get a (generic) clause, after the known ones.
    fields += sorted(f for f in changes if f not in _CHANGE_CLAUSE_ORDER)
    clauses = [_position_clause(changes[f] or {}) if f == "position"
               else _change_clause(f, (changes[f] or {}).get("old"),
                                   (changes[f] or {}).get("new"))
               for f in fields]
    return [_comparison_line(r, "~")] + [f"  \\- {c}" for c in clauses]


def _airport_idents(airports_data):
    """Set of identities (IATA ∪ ICAO) present in an airports.json payload."""
    idents = set()
    for r in _rows(airports_data) or []:
        if r.get("iata"):
            idents.add(r["iata"])
        if r.get("icao"):
            idents.add(r["icao"])
    return idents


def _cmp_index(diffs, kind):
    """Flatten one side of the differences file into {identity: record}."""
    out = {}
    for r in _comparison_records(diffs or {}, kind):
        ident = r.get("iata") or r.get("icao")
        if ident:
            out[ident] = r
    return out


def _classify_side(old_idx, new_idx, old_iatas, new_iatas):
    """Classify one worklist side's transitions.

    Returns (new_records, resolved, skycards_driven):
    - new_records: FR24-driven items that newly entered the worklist (to list).
    - resolved: every transition that left the worklist, plus Skycards-driven
      entries (folded into the merged "resolved" count).
    - skycards_driven: transitions where airports.json membership flipped
      (used to detect a Skycards-update cycle).
    """
    new_records = []
    resolved = 0
    skycards_driven = 0
    for ident in set(old_idx) | set(new_idx):
        in_old = ident in old_idx
        in_new = ident in new_idx
        if in_old and in_new:
            continue
        changed = (ident in old_iatas) != (ident in new_iatas)
        if changed:
            skycards_driven += 1
        if in_new and not in_old:          # entered
            if changed:
                resolved += 1              # Skycards-driven -> airports webhook covers it
            else:
                new_records.append(new_idx[ident])
        else:                              # left the worklist
            resolved += 1
    return new_records, resolved, skycards_driven


def _residual(country):
    """Undetailed backlog: the part of a country's net FR24-vs-Skycards count
    difference not explained by its detailed added/removed lists. Positive =
    additions not yet detailed, negative = removals not yet detailed."""
    net = country.get("fr24_count", 0) - country.get("skycards_count", 0)
    detailed = (len(country.get("added_airports", []))
                - len(country.get("removed_airports", [])))
    return net - detailed


def _by_country(records):
    """Count records per root country code ("US-CA" counts toward "US")."""
    counts = {}
    for r in records:
        code = (r.get("placeCode") or "").split("-")[0]
        if code:
            counts[code] = counts.get(code, 0) + 1
    return counts


def _count_changes(old_diffs, new_diffs, new_add, new_rem):
    """Per-country deltas of the undetailed backlog ([(iso, delta)], sorted by
    iso, zeros skipped). Newly detailed records drain the backlog without being
    news — their lines already appear in the detailed sections — so up to the
    old backlog's worth of them is offset here rather than shown as a drop."""
    old_c = (old_diffs or {}).get("countries", {})
    new_c = (new_diffs or {}).get("countries", {})
    add_n = _by_country(new_add)
    rem_n = _by_country(new_rem)
    results = []
    for iso in sorted(set(old_c) | set(new_c)):
        old_res = _residual(old_c.get(iso, {}))
        delta = _residual(new_c.get(iso, {})) - old_res
        delta += min(add_n.get(iso, 0), max(old_res, 0))
        delta -= min(rem_n.get(iso, 0), max(-old_res, 0))
        if delta:
            results.append((iso, delta))
    return results


def _overall(new_diffs):
    """(to_be_added, to_be_updated, to_be_removed, countries_with_worklist)
    from the new file."""
    countries = (new_diffs or {}).get("countries", {})
    to_add = sum(len(c.get("added_airports", [])) for c in countries.values())
    to_update = sum(len(_visible_changed(c)) for c in countries.values())
    to_remove = sum(len(c.get("removed_airports", [])) for c in countries.values())
    n = sum(1 for c in countries.values()
            if c.get("added_airports") or _visible_changed(c)
            or c.get("removed_airports"))
    return to_add, to_update, to_remove, n


def _change_signature(changes):
    """{(field, new value)} for a changed record, to spot new changes on an
    airport that was already on the worklist."""
    return {(field, json.dumps((entry or {}).get("new"), sort_keys=True))
            for field, entry in (changes or {}).items()}


def _grown_changes(old_idx, new_idx):
    """Records on the worklist in both versions that gained a change (a new
    field, or a new value for one) — news, unlike a partial fix."""
    return [new_idx[i] for i in sorted(set(old_idx) & set(new_idx))
            if _change_signature(new_idx[i].get("changes"))
            - _change_signature(old_idx[i].get("changes"))]


_CHANGE_KIND_LABELS = {
    "position": ("pin moved", "pins moved"), "alt": ("elevation", "elevations"),
    "iata": ("IATA", "IATA"), "icao": ("ICAO", "ICAO"), "lid": ("LID", "LID"),
    "name": ("name", "names"), "placeCode": ("place", "places"),
}


def _change_breakdown(records):
    """"14 pins moved, 15 ICAO, 3 names" over the listed changed records,
    most common first."""
    counts = {}
    for r in records:
        for field in r.get("changes") or {}:
            counts[field] = counts.get(field, 0) + 1
    order = list(_CHANGE_CLAUSE_ORDER)
    ranked = sorted(counts, key=lambda f: (-counts[f], order.index(f)
                                           if f in order else len(order), f))
    parts = []
    for field in ranked:
        one, many = _CHANGE_KIND_LABELS.get(field, (field, field))
        parts.append(f"{counts[field]} {one if counts[field] == 1 else many}")
    return ", ".join(parts)


def _comparison_tldr(n_add, n_upd, n_rem, n_count, resolved, to_add,
                     upd_breakdown=""):
    clauses = []
    if n_add:
        clauses.append(f"{n_add} to add")
    if n_upd:
        detail = f" ({upd_breakdown})" if upd_breakdown else ""
        clauses.append(f"{n_upd} to update{detail}")
    if n_rem:
        clauses.append(f"{n_rem} to remove")
    if n_count:
        clauses.append(f"{n_count} count")
    if resolved:
        clauses.append(f"{resolved} resolved")
    if not clauses:
        return ""
    # The backlog total only adds information when it differs from the
    # newly listed additions.
    total = "" if to_add == n_add else f" ({to_add:,} to add in total)"
    return f"Airport comparison: {' · '.join(clauses)}{total}"


def format_comparison(old_diffs, new_diffs, old_iatas, new_iatas, link):
    to_add, to_update, to_remove, n_countries = _overall(new_diffs)
    overall = (f"**OVERALL**\nTo be added: {to_add:,} · "
               f"To be updated: {to_update:,} · "
               f"To be removed: {to_remove:,} · {n_countries} countries")

    if old_diffs is None:
        head = f"## {HEADER_EMOJI} Airpedia airport comparison baseline"
        msg = "\n".join([head, "", overall, "", f"For all changes see [commit](<{link}>)"])
        clauses = [f"{to_add:,} to add"]
        if to_update:
            clauses.append(f"{to_update:,} to update")
        clauses.append(f"{to_remove:,} to remove")
        tldr = f"Airport comparison baseline: {', '.join(clauses)}"
        return msg, tldr

    new_add, res_add, sky_add = _classify_side(
        _cmp_index(old_diffs, "added_airports"),
        _cmp_index(new_diffs, "added_airports"), old_iatas, new_iatas)
    old_chg_idx = _cmp_index(old_diffs, "changed_airports")
    new_chg_idx = _cmp_index(new_diffs, "changed_airports")
    new_chg, res_chg, sky_chg = _classify_side(
        old_chg_idx, new_chg_idx, old_iatas, new_iatas)
    new_chg += _grown_changes(old_chg_idx, new_chg_idx)
    new_rem, res_rem, sky_rem = _classify_side(
        _cmp_index(old_diffs, "removed_airports"),
        _cmp_index(new_diffs, "removed_airports"), old_iatas, new_iatas)
    resolved = res_add + res_chg + res_rem
    skycards_driven = sky_add + sky_chg + sky_rem
    count_changes = _count_changes(old_diffs, new_diffs, new_add, new_rem)

    if (not new_add and not new_chg and not new_rem and not resolved
            and not count_changes):
        return "", ""

    place = lambda r: r.get("placeCode")
    name_key = lambda r: (r.get("name") or "")

    parts = [f"## {HEADER_EMOJI} Airpedia airport comparison update", ""]
    if new_add:
        parts += ["**To be added** (new)",
                  render_geo(new_add, place, name_key,
                             lambda r: [_comparison_line(r, "+")], with_region=True), ""]
    if new_chg:
        parts += ["**To be updated** (new)",
                  render_geo(new_chg, place, name_key,
                             _changed_line, with_region=True), ""]
    if new_rem:
        parts += ["**To be removed** (new)",
                  render_geo(new_rem, place, name_key,
                             lambda r: [_comparison_line(r, "\\-")], with_region=True), ""]
    if resolved:
        parts += [f"✓ {resolved} resolved this update (see the airports update)", ""]
    if count_changes:
        lines = ["**Count changes** (not yet detailed)"]
        for iso, delta in count_changes:
            lines.append(f"{cd.flag(iso)} {cd.country_name(iso)} {delta:+d}")
        parts += ["\n".join(lines), ""]
    if skycards_driven:
        all_add = _comparison_records(new_diffs, "added_airports")
        if all_add:
            parts += ["**Still to be added**",
                      render_geo(all_add, place, name_key,
                                 lambda r: [_comparison_line(r, "+")], with_region=True), ""]
    parts += [overall, "", f"For all changes see [commit](<{link}>)"]

    tldr = _comparison_tldr(len(new_add), len(new_chg), len(new_rem),
                            len(count_changes), resolved, to_add,
                            _change_breakdown(new_chg))
    return "\n".join(parts), tldr


def _fleet_slug(r):
    iata = r.get("iata")
    icao = r.get("icao") or ""
    return f"{iata}-{icao}".lower() if iata else icao.lower()


def _fleet_label(r):
    name = r.get("name") or "Unknown"
    return f"[{name}](<https://www.flightradar24.com/data/airlines/{_fleet_slug(r)}/fleet>)"


def _aircraft_count(r):
    return len(r.get("fleet") or [])


FLEET_CHANGE_FIELDS = [
    ("Name", lambda r: r.get("name") or ""),
    ("IATA", lambda r: r.get("iata") or ""),
    ("ICAO", lambda r: r.get("icao") or ""),
    ("Country", lambda r: cd.country_name(r.get("placeCode"))),
    ("Aircraft", lambda r: str(_aircraft_count(r))),
]


def format_fleets(old_list, new_list, link):
    # A fleet with no aircraft isn't a real (playable) fleet, mirroring how
    # iata-less airports are handled. Drop empty fleets before diffing so a
    # fleet emptying out reads as a removal, and one refilling reads as added.
    old_list = [r for r in old_list if _aircraft_count(r)]
    new_list = [r for r in new_list if _aircraft_count(r)]
    added, updated, removed = diff(old_list, new_list, "id", FLEET_CHANGE_FIELDS)
    if not (added or updated or removed):
        return _misc_message("fleets", link)
    place = lambda r: r.get("placeCode")
    name_key = lambda r: (r.get("name") or "")

    def added_entry(r):
        codes = _codes_span(r.get("iata"), r.get("icao"))
        return [f"+ {_fleet_label(r)} ({codes})", f"  \\- Aircraft: {_aircraft_count(r)}"]

    def removed_entry(r):
        codes = _codes_span(r.get("iata"), r.get("icao"))
        return [f"\\- {_fleet_label(r)} ({codes})"]

    def updated_entry(pair):
        o, n = pair
        codes = _codes_span(n.get("iata"), n.get("icao"))
        out = [f"~ {_fleet_label(n)} ({codes})"]
        for label, fn in FLEET_CHANGE_FIELDS:
            if fn(o) != fn(n):
                out.append(f"  \\- {label}: {fn(o)} {ARROW} {fn(n)}")
        return out

    added_md = render_geo(added, place, name_key, added_entry, with_region=False)
    removed_md = render_geo(removed, place, name_key, removed_entry, with_region=False)
    updated_md = render_geo(updated, lambda t: t[1].get("placeCode"),
                            lambda t: (t[1].get("name") or ""),
                            updated_entry, with_region=False)

    def icaos(records):
        return sorted(r["icao"] for r in records if r.get("icao"))

    sections = [
        (f"Added ({len(added)})", added_md),
        (f"Updated ({len(updated)})", updated_md),
        (f"Removed ({len(removed)})", removed_md),
    ]
    total = _total_block(icaos(added), icaos([n for _, n in updated]), icaos(removed))
    msg = _assemble("fleets", sections, total, link,
                    footer=f"Total fleets: {len(new_list):,}")
    return msg, _tldr("Fleets", added, updated, removed)


def _load(path):
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            txt = fh.read().strip()
    except FileNotFoundError:
        return None
    return json.loads(txt) if txt else None


def _rows(data):
    if data is None:
        return None
    if isinstance(data, dict):
        return data.get("rows", [])
    return data


FORMATTERS = {
    "models": format_models,
    "airports": format_airports,
    "airlines": format_fleets,
}
FIRST_RUN_LABEL = {"models": "Aircraft", "airports": "Airports", "airlines": "Fleets"}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Format Skycards data changes.")
    parser.add_argument("--type", required=True,
                        choices=["models", "airports", "airlines", "comparison"])
    parser.add_argument("--old")
    parser.add_argument("--new")
    parser.add_argument("--old-airports", dest="old_airports")
    parser.add_argument("--airports")
    parser.add_argument("--link", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--meta-out", dest="meta_out",
                        help="Write 'true'/'false' indicating a misc (non-gameplay) notice")
    parser.add_argument("--caption-out", dest="caption_out",
                        help="Write the Discord file-attachment caption (per-category "
                             "code breakdown for airports; falls back to the tldr)")
    args = parser.parse_args(argv)

    if args.type == "comparison":
        old_diffs = _load(args.old)
        new_diffs = _load(args.new) or {"countries": {}}
        old_iatas = _airport_idents(_load(args.old_airports))
        new_iatas = _airport_idents(_load(args.airports))
        msg, tldr = format_comparison(old_diffs, new_diffs, old_iatas, new_iatas, args.link)
    else:
        old_data = _load(args.old)
        new_rows = _rows(_load(args.new)) or []
        if old_data is None:
            label = FIRST_RUN_LABEL[args.type]
            msg = (f"## {HEADER_EMOJI} Airpedia {label.lower()} data published\n\n"
                   f"For all changes see [commit](<{args.link}>)")
            tldr = f"{label} data published"
        else:
            msg, tldr = FORMATTERS[args.type](_rows(old_data) or [], new_rows, args.link)

    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(msg)
    if args.meta_out:
        with open(args.meta_out, "w", encoding="utf-8") as fh:
            fh.write("true" if is_misc_tldr(tldr) else "false")
    if args.caption_out:
        # Gameplay changes get a rich attachment summary (tldr + Added/Removed
        # codes + total) for the Discord file message; the commit body keeps the
        # one-line tldr. Misc/first-run/comparison notices have no diff to break
        # out, so they reuse the tldr.
        if (args.type in ("airports", "airlines", "models")
                and old_data is not None and not is_misc_tldr(tldr)):
            caption = attachment_summary(args.type, _rows(old_data) or [], new_rows, tldr)
        else:
            caption = tldr
        with open(args.caption_out, "w", encoding="utf-8") as fh:
            fh.write(caption + "\n")
    print(tldr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
