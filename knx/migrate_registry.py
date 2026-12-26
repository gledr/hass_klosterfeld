#!/usr/bin/env python3
"""Zieht die KNX-Entitaets-IDs in core.entity_registry auf die neuen GAs um.

NUR EINMAL und NUR BEI GESTOPPTEM Home Assistant schreiben (HA ueberschreibt
die Datei sonst beim Beenden). Ein zweiter Lauf wuerde Nummern doppelt
verschieben, deshalb bricht das Skript ab, wenn die Sicherung schon existiert.

  python3 migrate_registry.py <core.entity_registry> <ga_map.json>          # nur anzeigen
  python3 migrate_registry.py <core.entity_registry> <ga_map.json> --write  # schreiben

Ist Home Assistant schon ohne Umzug mit den neuen GAs gestartet, entstehen
doppelte Entitaeten (_2). Dann zusaetzlich --neu-seit 2026-12-26T09:00 (UTC)
angeben: KNX-Entitaeten, die seither angelegt wurden, werden vorher entfernt.
"""
import collections, json, os, re, shutil, sys

GA = re.compile(r"(?<![\d/])\d{1,2}/[0-7]/\d{1,3}(?![\d/])")
path, mapping = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8"))
backup = path + ".vor_knx_umbau"
if os.path.exists(backup):
    sys.exit(f"Abbruch: {backup} existiert, der Umzug ist schon gelaufen.")
data = json.load(open(path, encoding="utf-8"))
if "--neu-seit" in sys.argv:
    since = sys.argv[sys.argv.index("--neu-seit") + 1]
    ents = data["data"]["entities"]
    # Wiederbelebte, frueher geloeschte Eintraege behalten ihr altes created_at.
    # Erkennbar: seither geaendert und auf einer GA, die es frueher nicht gab.
    def is_new(e):
        gas = GA.findall(str(e["unique_id"]))
        revived = e.get("modified_at", "") >= since and any(g not in mapping for g in gas)
        return e["platform"] == "knx" and (e.get("created_at", "") >= since or revived)
    new = [e for e in ents if is_new(e)]
    data["data"]["entities"] = [e for e in ents if e not in new]
    for e in new:
        print("  entfernt (neu angelegt):", e["entity_id"], e["unique_id"])
    print("entfernt:", len(new))
moved, unknown, final = [], [], collections.defaultdict(list)
for group in ("entities", "deleted_entities"):
    for e in data["data"].get(group, []):
        if e.get("platform") != "knx":
            continue
        uid = str(e["unique_id"])
        if GA.search(uid) and not uid.startswith("knx_es_"):
            unknown += [(e["entity_id"], g) for g in GA.findall(uid) if g not in mapping]
            new = GA.sub(lambda m: mapping.get(m[0], m[0]), uid)
            if new != uid:
                moved.append((e["entity_id"], uid, new))
                e["unique_id"] = new
        if group == "entities":
            final[e["entity_id"].split(".")[0], str(e["unique_id"])].append(e["entity_id"])
clash = {k: v for k, v in final.items() if len(v) > 1}
for m in moved:
    print("  %s: %s -> %s" % m)
print(f"umgezogen: {len(moved)}, ohne Zuordnung: {unknown}, Konflikte: {clash}")
if clash:
    sys.exit("Abbruch wegen Konflikten, nichts geschrieben.")
if "--write" in sys.argv:
    shutil.copy2(path, backup)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    shutil.copymode(path, tmp)
    os.replace(tmp, path)
    print("Geschrieben. Sicherung:", backup)
