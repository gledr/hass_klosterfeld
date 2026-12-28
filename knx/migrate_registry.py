#!/usr/bin/env python3
"""Zieht die KNX-Entitaets-IDs in core.entity_registry auf die neuen GAs um.

Home Assistant stoppen, dann im Konfigurationsordner:

  python3 knx/migrate_registry.py            # pruefen, sichern, schreiben
  python3 knx/migrate_registry.py --probe    # nur anzeigen

Optional: Pfad zur core.entity_registry als Argument. Das Skript schreibt nur,
wenn Home Assistant nicht laeuft und es keine Konflikte gibt, und nur einmal.
KNX-Entitaeten, die HA nach dem verfruehten Start am 26.12.2026 doppelt
angelegt hat (_2), werden vorher entfernt.
"""
import collections, json, os, re, shutil, sys
from pathlib import Path

SINCE = "2026-12-26T09:00"  # UTC, kurz vor dem ersten Start mit neuen GAs
GA = re.compile(r"(?<![\d/])\d{1,2}/[0-7]/\d{1,3}(?![\d/])")
here = Path(__file__).resolve().parent
probe = "--probe" in sys.argv
args = [a for a in sys.argv[1:] if not a.startswith("--")]


def find_registry():
    places = [Path(args[0])] if args else [
        p / ".storage/core.entity_registry"
        for p in (here.parent, Path.cwd(), Path.home() / ".homeassistant", Path.home())
    ]
    for p in places:
        if p.is_file():
            return p.resolve()
    sys.exit("core.entity_registry nicht gefunden, bitte den Pfad angeben.")


def ha_running():
    for p in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            cmd = p.read_bytes().split(b"\0")
        except OSError:
            continue
        names = [os.path.basename(c).decode(errors="replace") for c in cmd[:3]]
        if "hass" in names or (b"-m" in cmd and b"homeassistant" in cmd):
            return p.parent.name
    return None


path = find_registry()
mapping = json.loads((here / "ga_map.json").read_text(encoding="utf-8"))
backup = path.with_name(path.name + ".vor_knx_umbau")
print("Datei:", path)
if backup.exists():
    sys.exit(f"Abbruch: {backup} existiert, der Umzug ist schon gelaufen.")
if not probe and (pid := ha_running()):
    sys.exit(f"Abbruch: Home Assistant laeuft noch (PID {pid}). Bitte zuerst stoppen.")

data = json.loads(path.read_text(encoding="utf-8"))
ents = data["data"]["entities"]


def is_new(e):
    """Seit SINCE angelegt, oder frueher geloescht und seither wiederbelebt."""
    if e["platform"] != "knx":
        return False
    gas = GA.findall(str(e["unique_id"]))
    revived = e.get("modified_at", "") >= SINCE and any(g not in mapping for g in gas)
    return e.get("created_at", "") >= SINCE or revived


removed = [e for e in ents if is_new(e)]
data["data"]["entities"] = ents = [e for e in ents if not is_new(e)]
moved, ids = [], collections.defaultdict(list)
for e in ents + data["data"].get("deleted_entities", []):
    if e["platform"] == "knx" and not str(e["unique_id"]).startswith("knx_es_"):
        new = GA.sub(lambda m: mapping.get(m[0], m[0]), str(e["unique_id"]))
        if new != str(e["unique_id"]):
            moved.append((e["entity_id"], e["unique_id"], new))
            e["unique_id"] = new
for e in ents:
    if e["platform"] == "knx":
        ids[e["entity_id"].split(".")[0], str(e["unique_id"])].append(e["entity_id"])
clash = [v for v in ids.values() if len(v) > 1]
if probe:
    for e in removed:
        print("  entfernen:", e["entity_id"], e["unique_id"])
    for m in moved:
        print("  %s: %s -> %s" % m)
print(f"doppelte entfernt: {len(removed)}, umgezogen: {len(moved)}, Konflikte: {len(clash)}")
if clash:
    sys.exit(f"Abbruch, nichts geschrieben: {clash}")
if probe:
    sys.exit("Nur Probe, nichts geschrieben.")
shutil.copy2(path, backup)
tmp = path.with_name(path.name + ".tmp")
tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
st = path.stat()
os.chmod(tmp, st.st_mode)
if hasattr(os, "chown") and os.geteuid() == 0:
    os.chown(tmp, st.st_uid, st.st_gid)
os.replace(tmp, path)
print("Fertig. Sicherung:", backup, "- Home Assistant kann wieder starten.")
