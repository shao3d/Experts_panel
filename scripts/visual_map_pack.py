#!/usr/bin/env python3
"""Validate visual_map JSON files and pack standalone `index.html` + `bundle.js`.

Zero external dependencies (Python stdlib only). Keeps all private owner lessons
and corpus data strictly inside gitignored `output/visual_map/`.
Computes empirical forward-only production highways (`stage_order[from] < stage_order[to]`)
strictly from each video's `primary_backbone` (zero vertical intra-column loops, zero weight=0 cobwebs).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MAP_DIR = REPO_ROOT / "output" / "visual_map"
DEFAULT_TEMPLATE = REPO_ROOT / "scripts" / "visual_map_template.html"
CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

VERSION_LOCK_RANK = {
    "low": 0,
    "low-moderate": 1,
    "moderate": 2,
    "moderate-high": 3,
    "high": 4,
}


def load_json(path: Path) -> Any:
    raw = path.read_text(encoding="utf-8")
    if CJK_RE.search(raw):
        raise ValueError(f"Forbidden CJK character found in {path}")
    return json.loads(raw)


def parse_iso_date(val: str | None) -> date | None:
    if not val:
        return None
    s = str(val).strip()[:10]
    if not DATE_RE.match(s):
        return None
    return date.fromisoformat(s)


def norm_vlock(val: Any) -> str | None:
    if not val:
        return None
    s = str(val).strip().lower()
    for token in sorted(VERSION_LOCK_RANK, key=len, reverse=True):
        if s.startswith(token):
            return token
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate and pack output/visual_map bundle.js + index.html")
    ap.add_argument("--map-dir", type=Path, default=DEFAULT_MAP_DIR)
    ap.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE)
    args = ap.parse_args()

    map_dir: Path = args.map_dir
    schema = load_json(map_dir / "graph_schema.json")
    bindings = load_json(map_dir / "corpus_bindings.json")

    stories_dir = map_dir / "stories"
    stories: list[dict[str, Any]] = []
    if stories_dir.is_dir():
        for sp in sorted(stories_dir.glob("*.json")):
            stories.append(load_json(sp))

    errors: list[str] = []
    stages = schema.get("stages", [])
    stage_ids = {s["id"] for s in stages}
    stage_order = {s["id"]: int(s["order"]) for s in stages}

    nodes = schema.get("nodes", [])
    node_map = {n["id"]: n for n in nodes}
    if len(node_map) != len(nodes):
        errors.append("Duplicate node id in graph_schema.json")
    for n in nodes:
        if n.get("stage") not in stage_ids:
            errors.append(f"Node {n['id']} references unknown stage {n.get('stage')}")

    videos_dict: dict[str, dict[str, Any]] = bindings.get("videos", {})
    if not videos_dict:
        errors.append("corpus_bindings.json has no videos")

    all_video_dates = [d for v in videos_dict.values() if (d := parse_iso_date(v.get("published_at"))) is not None]
    if not all_video_dates:
        errors.append("No valid published_at dates in corpus_bindings.json")
        corpus_max_date = date.today()
    else:
        corpus_max_date = max(all_video_dates)

    # Validate video primary_backbone (strictly <=1 node per stage, strictly forward!) & secondary_nodes
    node_primary_vids: dict[str, set[str]] = {nid: set() for nid in node_map}
    node_all_vids: dict[str, set[str]] = {nid: set() for nid in node_map}
    edge_weights: dict[str, int] = {}
    edge_videos: dict[str, list[str]] = {}
    authors_map: dict[str, list[str]] = {}

    for vid, vrec in videos_dict.items():
        if not parse_iso_date(vrec.get("published_at")):
            errors.append(f"Video {vid} has invalid published_at: {vrec.get('published_at')}")
        author = str(vrec.get("author") or "Unknown")
        authors_map.setdefault(author, []).append(vid)

        backbone = vrec.get("primary_backbone") or vrec.get("route_nodes") or []
        secondary = vrec.get("secondary_nodes") or []
        if not backbone:
            errors.append(f"Video {vid} has empty primary_backbone")

        prev_ord = -1
        for nid in backbone:
            if nid not in node_map:
                errors.append(f"Video {vid} primary_backbone references unknown node {nid}")
                continue
            ord_now = stage_order[node_map[nid]["stage"]]
            if ord_now <= prev_ord:
                errors.append(
                    f"Video {vid} primary_backbone must be strictly increasing by stage (no intra-column loops): {backbone}"
                )
                break
            prev_ord = ord_now
            node_primary_vids[nid].add(vid)
            node_all_vids[nid].add(vid)

        bb_stages = {node_map[nid]["stage"] for nid in backbone if nid in node_map}
        for nid in secondary:
            if nid not in node_map:
                errors.append(f"Video {vid} secondary_nodes references unknown node {nid}")
            else:
                if node_map[nid]["stage"] not in bb_stages:
                    errors.append(
                        f"Video {vid} has secondary_node {nid} in stage {node_map[nid]['stage']} "
                        "not covered by primary_backbone (promote into primary_backbone)"
                    )
                node_all_vids[nid].add(vid)

        # Empirical forward-only edges strictly from primary_backbone
        for a, b in zip(backbone, backbone[1:]):
            if a in node_map and b in node_map:
                if stage_order[node_map[a]["stage"]] < stage_order[node_map[b]["stage"]]:
                    key = f"{a}->{b}"
                    edge_weights[key] = edge_weights.get(key, 0) + 1
                    edge_videos.setdefault(key, []).append(vid)

    # Validate node_evidence
    node_evidence: dict[str, dict[str, Any]] = bindings.get("node_evidence", {})
    for nid, ev in node_evidence.items():
        if nid not in node_map:
            errors.append(f"node_evidence references unknown node {nid}")
            continue
        for ex in ev.get("video_examples", []):
            evid = ex.get("video_id")
            if evid not in videos_dict:
                errors.append(f"node_evidence[{nid}] references unknown video_id {evid}")
            else:
                node_all_vids[nid].add(evid)
        for tg in ev.get("tg_insights", []):
            if not tg.get("source_key") or not parse_iso_date(tg.get("date")):
                errors.append(f"Invalid tg_insight in {nid}: {tg}")
        for ls in ev.get("owner_lessons", []):
            if not str(ls.get("source_key", "")).startswith("lesson:"):
                errors.append(f"Invalid owner_lesson in {nid}: {ls}")

    # Validate stories
    for st in stories:
        sid = st.get("story_id", "?")
        for rt in st.get("routes", []):
            rid = rt.get("id", "?")
            for nid in rt.get("nodes", []):
                if nid not in node_map:
                    errors.append(f"Story {sid} route {rid} references unknown node {nid}")
            for edge in rt.get("edges", []):
                if len(edge) != 2 or edge[0] not in node_map or edge[1] not in node_map:
                    errors.append(f"Story {sid} route {rid} has invalid edge {edge}")
                elif stage_order[node_map[edge[0]]["stage"]] >= stage_order[node_map[edge[1]]["stage"]]:
                    errors.append(f"Story {sid} route {rid} has non-forward edge {edge}")
            for nid in (rt.get("node_notes") or {}).keys():
                if nid not in node_map:
                    errors.append(f"Story {sid} route {rid} node_notes unknown node {nid}")

    if errors:
        print("VALIDATION FAILED:", file=sys.stderr)
        for e in errors[:40]:
            print(f"  - {e}", file=sys.stderr)
        return 1

    # Enrich nodes with rolled-up deterministic metrics
    enriched_nodes = []
    all_tg_experts: set[str] = set()
    all_lessons: set[str] = set()
    total_examples = 0

    for n in nodes:
        nid = n["id"]
        ev = node_evidence.get(nid, {})
        vids = sorted(
            node_all_vids[nid],
            key=lambda v: (v in node_primary_vids[nid], videos_dict[v].get("published_at") or "", v),
            reverse=True,
        )
        primary_vids = sorted(
            node_primary_vids[nid],
            key=lambda v: (videos_dict[v].get("published_at") or "", v),
            reverse=True,
        )
        examples = sorted(
            ev.get("video_examples", []),
            key=lambda ex: (videos_dict[ex["video_id"]].get("published_at") or "", ex.get("timestamp_s") or 0),
            reverse=True,
        )
        tg_list = sorted(ev.get("tg_insights", []), key=lambda t: t.get("date") or "", reverse=True)
        lesson_list = sorted(ev.get("owner_lessons", []), key=lambda l: int(l["source_key"].split(":")[1]))

        total_examples += len(examples)
        for t in tg_list:
            all_tg_experts.add(t["expert_id"])
        for l in lesson_list:
            all_lessons.add(l["source_key"])

        dates = [parse_iso_date(videos_dict[v].get("published_at")) for v in vids]
        dates = [d for d in dates if d is not None]
        latest_d = max(dates) if dates else None
        age_days = (corpus_max_date - latest_d).days if latest_d else None
        if age_days is None:
            freshness_band = "empty"
        elif age_days <= 45:
            freshness_band = "fresh"
        elif age_days <= 120:
            freshness_band = "steady"
        else:
            freshness_band = "aging"

        vlocks = [norm_vlock(videos_dict[v].get("version_lock")) for v in vids]
        vlocks = [vl for vl in vlocks if vl is not None]
        dominant_vlock = max(vlocks, key=lambda x: VERSION_LOCK_RANK[x]) if vlocks else None

        enriched_nodes.append({
            **n,
            "stage_order": stage_order[n["stage"]],
            "stats": {
                "video_count": len(vids),
                "primary_video_count": len(primary_vids),
                "example_count": len(examples),
                "tg_count": len(tg_list),
                "lesson_count": len(lesson_list),
                "latest_published_at": latest_d.isoformat() if latest_d else None,
                "age_days": age_days,
                "freshness_band": freshness_band,
                "dominant_version_lock": dominant_vlock,
                "is_thin": len(vids) <= 2,
            },
            "video_ids": vids,
            "primary_video_ids": primary_vids,
            "video_examples": examples,
            "tg_insights": tg_list,
            "owner_lessons": lesson_list,
        })

    # Empirical forward-only edges (weight >= 1 only, zero weight=0 cobwebs, zero intra-column loops)
    edges_out = []
    for k, w in sorted(edge_weights.items(), key=lambda kv: (-kv[1], kv[0])):
        a, b = k.split("->", 1)
        edges_out.append({
            "from": a,
            "to": b,
            "weight": w,
            "video_ids": edge_videos[k],
            "adjacent": (stage_order[node_map[b]["stage"]] - stage_order[node_map[a]["stage"]]) == 1,
        })
    max_edge_weight = max((e["weight"] for e in edges_out), default=1)
    highway_count = sum(1 for e in edges_out if e["weight"] >= 3)

    bundle = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "corpus_max_date": corpus_max_date.isoformat(),
        "meta": {
            "title": schema.get("title", "Visual Production Node Atlas"),
            "subtitle": schema.get("subtitle", ""),
            "schema_version": schema.get("schema_version", "2.0"),
            "video_count": len(videos_dict),
            "node_count": len(enriched_nodes),
            "stage_count": len(stages),
            "edge_count": len(edges_out),
            "highway_count": highway_count,
            "max_edge_weight": max_edge_weight,
            "tg_channel_count": len(all_tg_experts),
            "tg_insight_count": sum(n["stats"]["tg_count"] for n in enriched_nodes),
            "lesson_count": len(all_lessons),
            "example_count": total_examples,
            "story_count": len(stories),
        },
        "stages": sorted(stages, key=lambda s: int(s["order"])),
        "nodes": enriched_nodes,
        "edges": edges_out,
        "videos": videos_dict,
        "authors": sorted(
            [{"author": a, "video_ids": vids, "count": len(vids)} for a, vids in authors_map.items()],
            key=lambda x: (-x["count"], x["author"]),
        ),
        "stories": stories,
    }

    bundle_js = "window.VISUAL_MAP_BUNDLE = " + json.dumps(bundle, ensure_ascii=False, separators=(",", ":")) + ";\n"
    (map_dir / "bundle.js").write_text(bundle_js, encoding="utf-8")

    if args.template.is_file():
        shutil.copyfile(args.template, map_dir / "index.html")
        print(f"Copied template -> {map_dir / 'index.html'}")
    else:
        print(f"Warning: template not found at {args.template}; skipped index.html copy", file=sys.stderr)

    m = bundle["meta"]
    print(
        f"PACK OK: {m['video_count']} videos | {m['node_count']} nodes ({m['stage_count']} stages) | "
        f"{m['edge_count']} forward edges ({m['highway_count']} highways >=3, max_w={m['max_edge_weight']}) | "
        f"{m['example_count']} examples | {m['tg_insight_count']} TG ({m['tg_channel_count']} ch) | "
        f"{m['lesson_count']} lessons | {m['story_count']} stories | max_date={bundle['corpus_max_date']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
