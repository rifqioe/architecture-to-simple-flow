#!/usr/bin/env python3
"""flowkit: turn a two-level flow spec into simple diagrams.

  python3 flowkit.py check  spec.json [--inventory inventory.json]
  python3 flowkit.py render spec.json --out DIR [--mode general|detail|both]
                            [--wb-start 1] [--wb-page p1] [--wb-page-detail p2]

One spec holds both views. `groups` are the general nodes, `nodes` are the detail
nodes, each pointing at its group. The general view is the detail view with every
group collapsed into one box, so the two views can never disagree.

Outputs per mode (in DIR): <mode>.svg, <mode>.html (SVG wrapped, ready to publish
or preview), <mode>.mmd (Mermaid), <mode>.whiteboard.json (writes for the
Whiteboard type's elements), <mode>.embed.js (CONFIG block for the
product-story-deck flow embed), plus mapping.md (source -> general -> detail,
and what was dropped and why). Stdlib only.
"""
import json, sys, os, re, argparse, html
from collections import defaultdict

LIMITS = {"general": {"nodes": 9, "branches": 3, "label": 24, "chips": 0},
          "detail": {"nodes": 16, "branches": 6, "label": 30, "chips": 2}}
KINDS = {"actor", "service", "store", "external", "decision", "queue"}
EDGE_KINDS = {"main", "alt", "async", "return"}
THEME = {"accent": "#e0262f", "ink": "#1d1b20", "muted": "#6b6670", "line": "#8a8590",
         "paper": "#ffffff", "lane": "#f5f4f7", "laneInk": "#4a4650", "node": "#ffffff",
         "heroInk": "#ffffff", "chip": "#efedf3", "chipInk": "#3d3943",
         "font": "'Segoe UI', Roboto, Helvetica, Arial, sans-serif"}


def die(msg):
    print("ERROR:", msg)
    sys.exit(1)


def tw(s, fs, bold=False):
    """Rough text width for a sans font."""
    w = 0.0
    for ch in s:
        if ch in "il.,:;|!'()[] ":
            w += 0.30
        elif ch in "mwMW@":
            w += 0.86
        elif ch.isupper() or ch.isdigit():
            w += 0.64
        else:
            w += 0.54
    return w * fs * (1.06 if bold else 1.0)


def wrap(s, fs, maxw, bold=False, maxlines=2):
    words, lines, cur = s.split(), [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if tw(t, fs, bold) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    if len(lines) > maxlines:
        lines = lines[:maxlines - 1] + [" ".join(lines[maxlines - 1:])]
    return lines


# ----------------------------------------------------------------- spec -> view
def load(path):
    with open(path, encoding="utf-8") as f:
        spec = json.load(f)
    spec.setdefault("zones", [])
    spec.setdefault("groups", [])
    spec.setdefault("nodes", [])
    spec.setdefault("edges", [])
    spec.setdefault("dropped", [])
    th = dict(THEME)
    th.update(spec.get("theme", {}))
    spec["theme"] = th
    return spec


def build_view(spec, mode):
    groups = {g["id"]: g for g in spec["groups"]}
    nodes = {n["id"]: n for n in spec["nodes"]}
    V, E = {}, []
    if mode == "detail":
        for n in spec["nodes"]:
            g = groups.get(n.get("group"), {})
            code, role = n.get("code"), n.get("role", "")
            V[n["id"]] = dict(id=n["id"], title=code or role, sub=("(" + role + ")") if code and role else "",
                              kind=n.get("kind", g.get("kind", "service")), zone=n.get("zone", g.get("zone")),
                              chips=n.get("chips", [])[:2], hero=n.get("hero", False),
                              short=n.get("short") or code or role, line=n.get("line") or role, hint=n.get("col"))
        for e in spec["edges"]:
            E.append(dict(src=e["from"], dst=e["to"], label=e.get("label", ""), kind=e.get("kind", "main"),
                          step=e.get("step"), both=e.get("both", False), tech=e.get("tech", "")))
    else:
        for g in spec["groups"]:
            V[g["id"]] = dict(id=g["id"], title=g["role"], sub="", kind=g.get("kind", "service"), zone=g.get("zone"),
                              chips=[], hero=g.get("hero", False), short=g.get("short") or g["role"],
                              line=g.get("line") or "", hint=g.get("col"))
        # one arrow per pair of boxes: the strongest kind wins; a request and its
        # answer between the same two boxes become one two-headed arrow
        strength = {"main": 0, "return": 1, "alt": 2, "async": 3}
        pair = {}
        for e in spec["edges"]:
            if e.get("general") is False:
                continue
            a, b = nodes[e["from"]]["group"], nodes[e["to"]]["group"]
            if a == b:
                continue
            k = frozenset((a, b))
            kind = e.get("kind", "main")
            lab = e.get("glabel", e.get("label", ""))
            cur = pair.get(k)
            if cur is None:
                pair[k] = dict(src=a, dst=b, label=lab, kind=kind, step=e.get("step"),
                               both=e.get("both", False), tech="", _g="glabel" in e)
                E.append(pair[k])
                continue
            reverse = (cur["src"], cur["dst"]) != (a, b)
            if strength[kind] < strength[cur["kind"]]:
                cur.update(src=a, dst=b, kind=kind, label=lab, _g="glabel" in e)
            elif reverse and kind in ("main", "return") and cur["kind"] in ("main", "return"):
                cur["both"] = True
                if cur["kind"] == "return":
                    cur["kind"] = "main"
            elif not reverse and "glabel" in e and not cur["_g"] and strength[kind] == strength[cur["kind"]]:
                cur["label"], cur["_g"] = lab, True
            if e.get("step") is not None and (cur["step"] is None or e["step"] < cur["step"]):
                cur["step"] = e["step"]
        for e in E:
            e.pop("_g", None)
            if e["kind"] not in ("main", "return"):
                e["step"] = None
        # renumber steps 1..n in order
        st = sorted([e for e in E if e["step"] is not None], key=lambda e: e["step"])
        for i, e in enumerate(st, 1):
            e["step"] = i
    return V, E


# ----------------------------------------------------------------------- check
def check(spec, inventory=None, quiet=False):
    errs, warns = [], []
    gid = {g["id"] for g in spec["groups"]}
    nid = {n["id"] for n in spec["nodes"]}
    zid = {z["id"] for z in spec["zones"]}
    for g in spec["groups"]:
        if not g.get("role"):
            errs.append(f"group {g['id']}: no role")
        if g.get("kind", "service") not in KINDS:
            errs.append(f"group {g['id']}: kind must be one of {sorted(KINDS)}")
        if zid and g.get("zone") not in zid:
            errs.append(f"group {g['id']}: zone '{g.get('zone')}' not in zones")
        if g["id"] in nid:
            errs.append(f"id '{g['id']}' used for a group and a node: use different ids")
    for n in spec["nodes"]:
        if n.get("group") not in gid:
            errs.append(f"node {n['id']}: group '{n.get('group')}' not found")
        if not n.get("role"):
            errs.append(f"node {n['id']}: no role (the plain-words job, shown in brackets)")
        if len(n.get("chips", [])) > 2:
            errs.append(f"node {n['id']}: max 2 chips")
        if not n.get("sources") and n.get("kind") != "actor":
            warns.append(f"node {n['id']}: no sources (traceability)")
        if n.get("kind", "service") not in KINDS:
            errs.append(f"node {n['id']}: kind must be one of {sorted(KINDS)}")
    for g in gid:
        if not any(n.get("group") == g for n in spec["nodes"]):
            errs.append(f"group {g}: has no detail node (every general box must open into at least one)")
    for e in spec["edges"]:
        if e["from"] not in nid or e["to"] not in nid:
            errs.append(f"edge {e['from']}->{e['to']}: endpoints must be detail node ids")
        if e.get("kind", "main") not in EDGE_KINDS:
            errs.append(f"edge {e['from']}->{e['to']}: kind must be one of {sorted(EDGE_KINDS)}")
    for mode in ("general", "detail"):
        if errs:
            break
        V, E = build_view(spec, mode)
        L = LIMITS[mode]
        if len(V) > L["nodes"]:
            errs.append(f"{mode}: {len(V)} boxes, max {L['nodes']}. Merge more, or split into two diagrams.")
        br = [e for e in E if e["kind"] in ("alt",)]
        if len(br) > L["branches"]:
            warns.append(f"{mode}: {len(br)} dashed branches, aim for <= {L['branches']}")
        for e in E:
            if len(e["label"]) > L["label"]:
                warns.append(f"{mode}: edge label too long ({len(e['label'])}>{L['label']}): '{e['label']}'")
        main = [e for e in E if e["kind"] == "main"]
        if not main:
            errs.append(f"{mode}: no main edges, so there is no story to follow")
        else:
            touched = {e["src"] for e in main} | {e["dst"] for e in main}
            starts = [v for v in touched if not any(e["dst"] == v for e in main)]
            if len(starts) > 1:
                warns.append(f"{mode}: the main path has {len(starts)} starts ({', '.join(V[v]['title'] for v in starts)}): "
                             "it breaks somewhere. Check edges marked general:false or a missing main edge.")
            steps = [e["step"] for e in main if e["step"] is not None]
            if len(steps) != len(set(steps)):
                warns.append(f"{mode}: two main edges share a step number")
        inc = defaultdict(int)
        for e in E:
            inc[e["dst"]] += 1
        for v in V:
            if not any(e["src"] == v or e["dst"] == v for e in E):
                warns.append(f"{mode}: box '{V[v]['title']}' has no arrows")
    # em dash anywhere
    blob = json.dumps(spec, ensure_ascii=False)
    if "\u2014" in blob:
        errs.append("em dash found in the spec text: use a comma, colon or new sentence")
    # coverage vs inventory
    if inventory:
        inv = inventory.get("items", inventory if isinstance(inventory, list) else [])
        ids = {i["id"] for i in inv}
        used = set()
        for n in spec["nodes"]:
            used.update(n.get("sources", []))
        dropped = {d["source"] for d in spec["dropped"]}
        for d in spec["dropped"]:
            if not d.get("why"):
                errs.append(f"dropped {d['source']}: give a reason")
        missing = sorted(ids - used - dropped)
        unknown = sorted((used | dropped) - ids)
        if missing:
            errs.append(f"inventory items neither mapped nor dropped: {missing}")
        if unknown:
            warns.append(f"sources not in inventory: {unknown}")
        if not quiet:
            print(f"coverage: {len(ids)} items, {len(used & ids)} mapped, {len(dropped & ids)} dropped")
    if not quiet:
        for w in warns:
            print("WARN:", w)
        for e in errs:
            print("ERROR:", e)
        print("OK" if not errs else f"{len(errs)} error(s)")
    return errs, warns


# ---------------------------------------------------------------------- layout
def layout(spec, V, E, mode, board=False):
    detail = mode == "detail"
    FS_T, FS_S, FS_C, FS_E = (16, 13, 12, 13) if detail else (18, 14, 12, 14)
    NW = 200 if detail else 196
    MAXC = 5 if detail else 6
    zones = [z["id"] for z in spec["zones"]] or [None]
    for v in V.values():
        if v["zone"] not in zones:
            v["zone"] = zones[0]
    for v in V.values():
        v["tl"] = wrap(v["title"], FS_T, NW - 28, True)
        v["sl"] = wrap(v["sub"], FS_S, NW - 24) if v["sub"] else []
        h = 22 + len(v["tl"]) * FS_T * 1.25 + len(v["sl"]) * FS_S * 1.3 + (26 if v["chips"] else 0) + 14
        h += 14 if v["kind"] == "store" else (8 if v["kind"] == "decision" else 0)
        v["w"], v["h"] = NW, max(74 if detail else 64, round(h))
    order = list(V.keys())
    # ---- ranks: longest path on the main story, everything else hangs off it
    mains = [i for i, e in enumerate(E) if e["kind"] == "main"]
    back = {i for i, e in enumerate(E) if e["kind"] == "return"}
    adj = defaultdict(list)
    for i in mains:
        adj[E[i]["src"]].append(i)
    state = {}

    def dfs(u):
        state[u] = 1
        for i in sorted(adj[u], key=lambda i: E[i]["step"] or 99):
            w = E[i]["dst"]
            if state.get(w) == 1:
                back.add(i)
            elif w not in state:
                dfs(w)
        state[u] = 2
    touched = [v for v in order if any(E[i]["src"] == v or E[i]["dst"] == v for i in mains)]
    roots = [v for v in touched if not any(E[i]["dst"] == v for i in mains)] or touched[:1]
    for r in roots + touched:
        if r not in state:
            dfs(r)
    rank = {v: 0 for v in touched}
    for _ in range(len(order) + 1):
        ch = False
        for i in mains:
            if i in back:
                continue
            a, b = E[i]["src"], E[i]["dst"]
            if rank[b] < rank[a] + 1:
                rank[b], ch = rank[a] + 1, True
        if not ch:
            break
    for v in order:  # "col" in the spec pins a box to a step column (0-based)
        if V[v].get("hint") is not None:
            rank[v] = int(V[v]["hint"])
    R = (max(rank.values()) + 1) if rank else 1
    nb = -(-R // MAXC)
    ncol = -(-R // nb)
    pos = {v: (rank[v] // ncol, rank[v] % ncol) for v in rank}
    # nodes off the main story sit next to what they serve, in the same band
    side = [e for e in E if e["kind"] not in ("main",)]
    side.sort(key=lambda e: (V[e["src"]]["kind"] == "actor" or V[e["dst"]]["kind"] == "actor"))
    for _ in range(len(order) + 1):
        ch = False
        for e in side:
            a, b = e["src"], e["dst"]
            if a in pos and b not in pos:
                pos[b], ch = (pos[a][0], min(pos[a][1] + 1, ncol - 1)), True
            elif b in pos and a not in pos:
                pos[a], ch = (pos[b][0], max(pos[b][1] - 1, 0)), True
        if not ch:
            break
    for v in order:
        pos.setdefault(v, (0, 0))
        V[v]["band"], V[v]["col"] = pos[v]
    lin = {v: pos[v][0] * ncol + pos[v][1] for v in order}
    for i, e in enumerate(E):
        e["back"] = i in back or lin[e["dst"]] < lin[e["src"]] or (lin[e["dst"]] == lin[e["src"]] and e["kind"] == "main" and i in back)
        e["same_col"] = lin[e["dst"]] == lin[e["src"]]
    labw = [tw(e["label"], FS_E) + (24 if e["step"] else 0) + 14 + 64 for e in E if e["label"] and e["kind"] == "main"]
    CG = int(min(250 if detail else 260, max(110, max(labw) if labw else 110)))
    VG = 28
    LW = 0 if board or zones == [None] else 132
    M0 = CG / 2 + 16
    TOPCH, BOTCH = 34, 34
    LANEGAP = 64 if board else 10
    BANDGAP = 56
    colx = [LW + M0 + c * (NW + CG) for c in range(ncol)]
    W = colx[-1] + NW + M0
    cells = defaultdict(list)
    for v in order:
        cells[(V[v]["band"], V[v]["zone"], V[v]["col"])].append(v)
    lanes, lane_list, y = {}, [], 0
    bands = []
    for b in range(nb):
        btop = y
        for z in zones:
            vs_in = [v for v in order if V[v]["band"] == b and V[v]["zone"] == z]
            if not vs_in:
                continue
            hmax = 0
            for c in range(ncol):
                vs = cells.get((b, z, c), [])
                hmax = max(hmax, sum(V[v]["h"] for v in vs) + VG * max(0, len(vs) - 1))
            lanes[(b, z)] = dict(top=y, h=TOPCH + hmax + BOTCH, zone=z, band=b)
            lane_list.append((b, z))
            for c in range(ncol):
                vs = cells.get((b, z, c), [])
                tot = sum(V[v]["h"] for v in vs) + VG * max(0, len(vs) - 1)
                yy = y + TOPCH + (hmax - tot) / 2
                for v in vs:
                    V[v]["x"], V[v]["y"] = colx[c], yy
                    yy += V[v]["h"] + VG
            y += lanes[(b, z)]["h"] + LANEGAP
        bands.append((btop, y - LANEGAP))
        y += BANDGAP - LANEGAP if b < nb - 1 else 0
    H = y - LANEGAP if nb == 1 or True else y
    for v in V.values():
        v["cx"], v["cy"] = v["x"] + v["w"] / 2, v["y"] + v["h"] / 2
    # ---- channels: horizontal tracks guaranteed free of boxes
    chans = []
    for k in lane_list:
        ln = lanes[k]
        chans.append(ln["top"] + 13)
        chans.append(ln["top"] + ln["h"] - 13)
    for i in range(len(bands) - 1):
        chans.append((bands[i][1] + bands[i + 1][0]) / 2)
    chuse = defaultdict(int)
    gapuse = defaultdict(int)

    def gap(ix):  # vertical track in the gap left of column ix (ix may be ncol)
        k = gapuse[ix]
        gapuse[ix] += 1
        base = (colx[ix] if ix < ncol else colx[-1] + NW + CG) - CG / 2
        if ix == 0:
            base = colx[0] - M0 / 2 - 4
        if ix == ncol:
            base = colx[-1] + NW + M0 / 2 + 4
        return base + [0, -10, 10, -20, 20, -30, 30][k % 7]

    def chan(y1, y2):
        best = min(chans, key=lambda c: (abs(c - y1) + abs(c - y2), c))
        k = chuse[best]
        chuse[best] += 1
        return best + [0, 7, -7, 14, -14][k % 5]

    def hblocked(x1, x2, yy, skip):
        a, b = min(x1, x2), max(x1, x2)
        return any(v["id"] not in skip and v["x"] - 6 < b and v["x"] + v["w"] + 6 > a and v["y"] - 6 < yy < v["y"] + v["h"] + 6
                   for v in V.values())
    def vblocked(xx, y1, y2, skip):
        a, b = min(y1, y2), max(y1, y2)
        return any(v["id"] not in skip and v["y"] - 6 < b and v["y"] + v["h"] + 6 > a and v["x"] - 6 < xx < v["x"] + v["w"] + 6
                   for v in V.values())

    def lane_of(v):
        return lanes[(v["band"], v["zone"])]
    portuse = defaultdict(int)

    def port(v, sidekey, main, toward):
        """y on a box's left or right side: the main path uses the middle, others step
        off it toward where they are going, so they do not cut across the main line."""
        if main:
            return v["cy"]
        sg = 1 if toward >= v["cy"] else -1
        k = portuse[(v["id"], sidekey, sg)]
        portuse[(v["id"], sidekey, sg)] += 1
        lim = v["h"] / 2 - 10
        return v["cy"] + sg * min(lim, 16 + 14 * k)

    def sep(ba, bb):
        b = min(ba, bb)
        if b < len(bands) - 1:
            return (bands[b][1] + bands[b + 1][0]) / 2
        return None
    for e in sorted(E, key=lambda e: e["kind"] != "main"):
        A, B = V[e["src"]], V[e["dst"]]
        skip = {A["id"], B["id"]}
        ismain = e["kind"] == "main"
        x1, x2 = A["x"] + A["w"], B["x"]
        y1, y2 = port(A, "r", ismain, B["cy"]), port(B, "l", ismain, A["cy"])
        same_band = A["band"] == B["band"]
        pts = None
        if e["same_col"] and same_band and A["id"] != B["id"]:
            up = B["y"] < A["y"]
            ya, yb = (A["y"], B["y"] + B["h"]) if up else (A["y"] + A["h"], B["y"])
            xx = A["cx"]
            if not vblocked(xx, ya, yb, skip):
                pts = [(xx, ya), (xx, yb)]
        if pts is None and same_band and not e["back"]:
            if abs(y1 - y2) < 1 and not hblocked(x1, x2, y1, skip):
                pts = [(x1, y1), (x2, y2)]
            else:
                xm = gap(B["col"]) + abs(y2 - B["cy"]) * 0.6
                if not hblocked(x1, xm, y1, skip):
                    pts = [(x1, y1), (xm, y1), (xm, y2), (x2, y2)]
                else:
                    gapuse[B["col"]] -= 1
                    xm = gap(A["col"] + 1)
                    if not hblocked(xm, x2, y2, skip):
                        pts = [(x1, y1), (xm, y1), (xm, y2), (x2, y2)]
                    else:
                        gapuse[A["col"] + 1] -= 1
        if pts is None and e["back"]:
            # come back into the facing side of B through a box-free channel of B's lane
            LB, LA = lane_of(B), lane_of(A)
            above = (LB["top"], B["y"]) < (LA["top"], A["y"])
            if above:
                cyc, yb = LB["top"] + LB["h"] - 13, B["y"] + B["h"]
            else:
                cyc, yb = LB["top"] + 13, B["y"]
            k = chuse[cyc]
            cyc2 = cyc + [0, -7, 7, -14, 14][k % 5]
            xb = B["cx"] + [18, 34, 2, 50][k % 4] * (1 if above else -1)
            if not vblocked(xb, cyc2, yb, skip):
                chuse[cyc] += 1
                xa = gap(A["col"] + 1) - abs(y1 - A["cy"]) * 0.6
                pts = [(x1, y1), (xa, y1), (xa, cyc2), (xb, cyc2), (xb, yb)]
        if pts is None:
            xa = gap(A["col"] + 1) - abs(y1 - A["cy"]) * 0.6
            xb = gap(B["col"]) + abs(y2 - B["cy"]) * 0.6
            sy = sep(A["band"], B["band"]) if not same_band and abs(A["band"] - B["band"]) == 1 else None
            if sy is not None:
                k = chuse[sy]
                chuse[sy] += 1
                cy = sy + [0, -9, 9, -18, 18][k % 5]
            else:
                cy = chan(y1, y2)
            pts = [(x1, y1), (xa, y1), (xa, cy), (xb, cy), (xb, y2), (x2, y2)]
        e["pts"] = pts
    # ---- labels: first free spot on a horizontal run, else the longest run
    taken = [(v["x"] - 4, v["y"] - 4, v["x"] + v["w"] + 4, v["y"] + v["h"] + 4) for v in V.values()]
    for e in sorted(E, key=lambda e: (e["kind"] != "main", e["step"] or 99)):
        if not e["label"] and not e["step"]:
            e["lx"] = e["ly"] = None
            continue
        lw = tw(e["label"], FS_E) + (24 if e["step"] else 0) + 14
        segs = [(p, q) for p, q in zip(e["pts"], e["pts"][1:]) if abs(p[1] - q[1]) < 1]
        segs.sort(key=lambda s: -abs(s[1][0] - s[0][0]))
        cands = []
        for p, q in segs:
            a, b = min(p[0], q[0]), max(p[0], q[0])
            for f in (0.5, 0.3, 0.7, 0.15, 0.85):
                cx = a + (b - a) * f
                if b - a >= lw:
                    cx = max(a + lw / 2, min(b - lw / 2, cx))
                cands.append((cx, p[1]))
        for p, q in zip(e["pts"], e["pts"][1:]):
            if abs(p[0] - q[0]) < 1 and abs(q[1] - p[1]) > 40:
                for f in (0.5, 0.3, 0.7):
                    cands.append((p[0] + lw / 2 + 8, p[1] + (q[1] - p[1]) * f))
                    cands.append((p[0] - lw / 2 - 8, p[1] + (q[1] - p[1]) * f))
        if not cands:
            p, q = e["pts"][0], e["pts"][-1]
            cands = [((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)]
        pick = None
        for cx, cy in cands:
            r = (cx - lw / 2, cy - 13, cx + lw / 2, cy + 13)
            if not any(r[0] < t[2] and r[2] > t[0] and r[1] < t[3] and r[3] > t[1] for t in taken):
                pick = (cx, cy)
                break
        if pick is None:
            pick = cands[0]
            e["label_clash"] = True
        e["lx"], e["ly"] = pick
        taken.append((pick[0] - lw / 2, pick[1] - 13, pick[0] + lw / 2, pick[1] + 13))
    return dict(W=W, H=H, lanes=lanes, lane_list=lane_list, zones=zones, LW=LW, fs=(FS_T, FS_S, FS_C, FS_E), rank=rank)


# ------------------------------------------------------------------------- svg
def esc(s):
    return html.escape(s, quote=True)


def svg(spec, V, E, L, mode):
    th = spec["theme"]
    FS_T, FS_S, FS_C, FS_E = L["fs"]
    PAD_T = 96 if spec.get("title") else 24
    legend_h = 44
    W, H = L["W"], L["H"] + PAD_T + legend_h + 24
    o = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W:.0f} {H:.0f}' width='{W:.0f}' height='{H:.0f}' font-family=\"{th['font']}\">",
         "<defs>"]
    for k, c in (("main", th["accent"]), ("alt", th["line"]), ("async", th["line"]), ("return", th["line"])):
        o.append(f"<marker id='h-{k}' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='8' markerHeight='8' orient='auto-start-reverse'><path d='M0,0 L10,5 L0,10 z' fill='{c}'/></marker>")
    o.append("</defs>")
    o.append(f"<rect width='100%' height='100%' fill='{th['paper']}'/>")
    if spec.get("title"):
        o.append(f"<text x='32' y='44' font-size='26' font-weight='700' fill='{th['ink']}'>{esc(spec['title'])}"
                 f"<tspan font-size='15' font-weight='600' fill='{th['accent']}' dx='14'>{'GENERAL' if mode == 'general' else 'DETAIL'}</tspan></text>")
        if spec.get("summary"):
            o.append(f"<text x='32' y='72' font-size='15' fill='{th['muted']}'>{esc(spec['summary'])}</text>")
    o.append(f"<g transform='translate(0,{PAD_T})'>")
    for key in L["lane_list"]:
        ln = L["lanes"][key]
        z = key[1]
        name = next((zz["name"] for zz in spec["zones"] if zz["id"] == z), "")
        if z is not None:
            o.append(f"<rect x='8' y='{ln['top'] + 4:.0f}' width='{W - 16:.0f}' height='{ln['h'] - 8:.0f}' rx='14' fill='{th['lane']}'/>")
            lines = wrap(name, 14, L["LW"] - 28, True, 3)
            ly = ln["top"] + ln["h"] / 2 - (len(lines) - 1) * 9
            for i, t in enumerate(lines):
                o.append(f"<text x='26' y='{ly + i * 18:.0f}' font-size='14' font-weight='700' fill='{th['laneInk']}' dominant-baseline='middle' letter-spacing='.04em'>{esc(t.upper())}</text>")
    # edges under nodes
    for e in E:
        c = th["accent"] if e["kind"] == "main" else th["line"]
        dash = {"alt": "8 6", "async": "2 5"}.get(e["kind"], "")
        wdt = 2.6 if e["kind"] == "main" else 2
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in e["pts"])
        ms = f" marker-start='url(#h-{e['kind']})'" if e["both"] else ""
        o.append(f"<path d='{d}' fill='none' stroke='{c}' stroke-width='{wdt}' stroke-linejoin='round'"
                 f"{' stroke-dasharray=%s' % chr(39) + dash + chr(39) if dash else ''} marker-end='url(#h-{e['kind']})'{ms}/>")
    # nodes
    for v in V.values():
        x, y, w, h = v["x"], v["y"], v["w"], v["h"]
        hero = v["hero"]
        fill = th["accent"] if hero else th["node"]
        ink = th["heroInk"] if hero else th["ink"]
        sub = th["heroInk"] if hero else th["muted"]
        stroke = th["accent"] if hero else "#cfccd4"
        k = v["kind"]
        if k == "actor":
            o.append(f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='{h / 2:.0f}' fill='{fill}' stroke='{th['ink']}' stroke-width='2'/>")
        elif k == "store":
            ry = 10
            o.append(f"<path d='M{x},{y + ry} a{w / 2},{ry} 0 0 1 {w},0 V{y + h - ry} a{w / 2},{ry} 0 0 1 {-w},0 Z' fill='{fill}' stroke='{stroke}' stroke-width='1.6'/>"
                     f"<path d='M{x},{y + ry} a{w / 2},{ry} 0 0 0 {w},0' fill='none' stroke='{stroke}' stroke-width='1.6'/>")
        elif k == "external":
            o.append(f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='12' fill='{th['paper']}' stroke='{th['line']}' stroke-width='2' stroke-dasharray='7 5'/>")
        elif k == "decision":
            c = 16
            o.append(f"<path d='M{x + c},{y} H{x + w - c} L{x + w},{y + h / 2} L{x + w - c},{y + h} H{x + c} L{x},{y + h / 2} Z' fill='{fill}' stroke='{th['ink'] if not hero else fill}' stroke-width='1.8'/>")
        elif k == "queue":
            o.append(f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='12' fill='{fill}' stroke='{stroke}' stroke-width='1.6'/>"
                     + "".join(f"<line x1='{x + w - 14 - i * 7}' y1='{y + 10}' x2='{x + w - 14 - i * 7}' y2='{y + h - 10}' stroke='{stroke}' stroke-width='1.5'/>" for i in range(3)))
        else:
            o.append(f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='12' fill='{fill}' stroke='{stroke}' stroke-width='1.6'/>")
        tl, sl = v["tl"], v["sl"]
        block = len(tl) * FS_T * 1.25 + len(sl) * FS_S * 1.3 + (26 if v["chips"] else 0)
        ty = y + (h - block) / 2 + FS_T * 0.95 + (5 if k == "store" else 0)
        for t in tl:
            o.append(f"<text x='{x + w / 2}' y='{ty:.1f}' text-anchor='middle' font-size='{FS_T}' font-weight='700' fill='{ink}'>{esc(t)}</text>")
            ty += FS_T * 1.25
        ty += FS_S * 0.05
        for t in sl:
            o.append(f"<text x='{x + w / 2}' y='{ty:.1f}' text-anchor='middle' font-size='{FS_S}' fill='{sub}'>{esc(t)}</text>")
            ty += FS_S * 1.3
        if v["chips"]:
            ws = [tw(c, FS_C) + 16 for c in v["chips"]]
            tot = sum(ws) + 6 * (len(ws) - 1)
            cx = x + (w - tot) / 2
            cy = ty - FS_S * 0.6 + 6
            for c, cw in zip(v["chips"], ws):
                o.append(f"<rect x='{cx:.1f}' y='{cy:.1f}' width='{cw:.1f}' height='20' rx='10' fill='{th['chip'] if not hero else '#ffffff33'}'/>"
                         f"<text x='{cx + cw / 2:.1f}' y='{cy + 14.2:.1f}' text-anchor='middle' font-size='{FS_C}' font-weight='600' fill='{th['chipInk'] if not hero else '#fff'}'>{esc(c)}</text>")
                cx += cw + 6
    # edge labels on top
    for e in E:
        if e.get("lx") is None:
            continue
        txt = e["label"]
        lw = tw(txt, FS_E) + (24 if e["step"] else 0) + 14
        x, y = e["lx"] - lw / 2, e["ly"] - 12
        o.append(f"<rect x='{x:.1f}' y='{y:.1f}' width='{lw:.1f}' height='24' rx='12' fill='{th['paper']}' stroke='{'#00000014'}'/>")
        tx = x + 8
        if e["step"]:
            c = th["accent"] if e["kind"] == "main" else th["line"]
            o.append(f"<circle cx='{tx + 9:.1f}' cy='{e['ly']:.1f}' r='9' fill='{c}'/><text x='{tx + 9:.1f}' y='{e['ly'] + 4.2:.1f}' text-anchor='middle' font-size='11.5' font-weight='700' fill='#fff'>{e['step']}</text>")
            tx += 24
        col = th["ink"] if e["kind"] == "main" else th["muted"]
        o.append(f"<text x='{tx:.1f}' y='{e['ly'] + 4.6:.1f}' font-size='{FS_E}' fill='{col}'{' font-style=%s' % chr(39) + 'italic' + chr(39) if e['kind'] != 'main' else ''}>{esc(txt)}</text>")
    o.append("</g>")
    # legend
    ly = PAD_T + L["H"] + 30
    items = [("main", "Main path"), ("alt", "Branch / fallback"), ("async", "Async / background"), ("return", "Reply")]
    used = {e["kind"] for e in E}
    lx = 32
    for k, name in items:
        if k not in used:
            continue
        c = th["accent"] if k == "main" else th["line"]
        dash = {"alt": "8 6", "async": "2 5"}.get(k, "")
        o.append(f"<line x1='{lx}' y1='{ly}' x2='{lx + 40}' y2='{ly}' stroke='{c}' stroke-width='2.6'{' stroke-dasharray=%s' % chr(39) + dash + chr(39) if dash else ''} marker-end='url(#h-{k})'/>"
                 f"<text x='{lx + 50}' y='{ly + 5}' font-size='13' fill='{th['muted']}'>{name}</text>")
        lx += 60 + tw(name, 13) + 28
    if spec.get("source"):
        o.append(f"<text x='{W - 32}' y='{ly + 5}' text-anchor='end' font-size='13' fill='{th['muted']}'>Source: {esc(spec['source'])}</text>")
    o.append("</svg>")
    return "\n".join(o), W, H


# --------------------------------------------------------------------- mermaid
def mermaid(spec, V, E):
    def q(s):
        return s.replace('"', "'")
    shp = {"actor": ('(["', '"])'), "store": ('[("', '")]'), "external": ('[/"', '"/]'),
           "decision": ('{{"', '"}}'), "queue": ('[["', '"]]'), "service": ('["', '"]')}
    out = ["flowchart LR"]
    byz = defaultdict(list)
    for v in V.values():
        byz[v["zone"]].append(v)
    for z, vs in byz.items():
        name = next((zz["name"] for zz in spec["zones"] if zz["id"] == z), None)
        ind = "  "
        if name:
            out.append(f'  subgraph {z}["{q(name)}"]')
            ind = "    "
        for v in vs:
            a, b = shp.get(v["kind"], shp["service"])
            lab = v["title"] + (("<br/>" + v["sub"]) if v["sub"] else "")
            if v["chips"]:
                lab += "<br/><small>" + " · ".join(v["chips"]) + "</small>"
            out.append(f"{ind}{v['id']}{a}{q(lab)}{b}")
        if name:
            out.append("  end")
    for e in E:
        lab = ((str(e["step"]) + ". ") if e["step"] else "") + e["label"]
        arrow = {"main": "-->", "alt": "-.->", "async": "-.->", "return": "-->"}[e["kind"]]
        if e["both"]:
            arrow = {"-->": "<-->", "-.->": "<-.->"}[arrow]
        out.append(f'  {e["src"]} {arrow}' + (f'|"{q(lab)}"|' if lab else "") + f' {e["dst"]}')
    heroes = [v["id"] for v in V.values() if v["hero"]]
    out.append(f"  classDef hero fill:{spec['theme']['accent']},color:#fff,stroke:{spec['theme']['accent']}")
    if heroes:
        out.append("  class " + ",".join(heroes) + " hero")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ whiteboard
def whiteboard(spec, V, E, L, mode, start=1, page=None):
    """Element writes for the Whiteboard type. Layout already has section gaps."""
    n = [start]

    def nid():
        i = n[0]
        n[0] += 1
        return f"e{i}"
    els, order = [], []
    shape = {"actor": "pill", "service": "rounded", "store": "database", "external": "rounded",
             "decision": "hexagon", "queue": "queue"}
    X0, Y0 = 0, 0
    title_id = nid()
    t = spec.get("title", "Flow") + (" (general)" if mode == "general" else " (detail)")
    els.append((title_id, {"type": "text", "x": X0, "y": Y0 - 190, "text": t, "size": "title"}))
    if spec.get("summary"):
        sid = nid()
        els.append((sid, {"type": "text", "x": X0, "y": Y0 - 118, "text": spec["summary"], "size": "body", "wrap": 900}))
    zid = {}
    for key in L["lane_list"]:
        z = key[1]
        if z is None:
            continue
        ln = L["lanes"][key]
        name = next((zz["name"] for zz in spec["zones"] if zz["id"] == z), "")
        i = nid()
        zid[key] = i
        els.append((i, {"type": "container", "x": X0, "y": Y0 + ln["top"], "w": L["W"], "h": ln["h"], "text": name, "color": "white"}))
    vid = {}
    for v in V.values():
        i = nid()
        vid[v["id"]] = i
        txt = "**" + v["title"] + "**" + ("\n" + v["sub"] if v["sub"] else "") + ("\n`" + "` `".join(v["chips"]) + "`" if v["chips"] else "")
        el = {"type": "shape", "kind": shape.get(v["kind"], "rounded"), "x": X0 + v["x"], "y": Y0 + v["y"],
              "w": v["w"], "h": max(v["h"], 80 if v["chips"] else 64), "size": "body", "text": txt,
              "color": "pink" if v["hero"] else "white"}
        if v["kind"] == "external":
            el.update({"hollow": True, "stroke": "ink"})
        if v["kind"] == "actor":
            el["stroke"] = "ink"
        els.append((i, el))
    for e in E:
        i = nid()
        lab = ((str(e["step"]) + ". ") if e["step"] else "") + e["label"]
        el = {"type": "arrow", "from": vid[e["src"]], "to": vid[e["dst"]], "label": lab,
              "color": "terracotta" if e["kind"] == "main" else "ink"}
        if not e["back"]:
            el.update({"fromSide": "right", "toSide": "left"})
        if e["kind"] in ("alt", "async"):
            el["dash"] = True
        if e["both"]:
            el["head"] = "both"
        els.append((i, el))
    writes = []
    for i, el in els:
        if page:
            el = dict({"page": page}, **el)
        writes.append({"op": "set", "collection": "elements", "doc_id": i, "data": el})
        order.append(i)
    # containers must be behind: order = containers first
    cont = [i for i, el in els if el["type"] == "container"]
    rest = [i for i in order if i not in cont]
    return writes, cont + rest, n[0]


# ---------------------------------------------------------------- flow embed
def embed_config(spec, V, E, mode):
    """S and BR arrays for the product-story-deck flow embed (a snake of steps)."""
    main = sorted([e for e in E if e["kind"] in ("main", "return")], key=lambda e: (e["step"] or 99))
    if not main:
        return "// no main path\n"
    path = [main[0]["src"]]
    result_line = ""
    for e in main:
        if e["src"] == path[-1] and e["dst"] not in path:
            path.append(e["dst"])
        elif e["src"] == path[-1] and e["dst"] == path[0]:
            result_line = e["label"]
    idx = {v: i for i, v in enumerate(path)}
    acc = spec["theme"]["accent"]
    S = []
    for i, v in enumerate(path):
        vv = V[v]
        tag = "START" if i == 0 else f"STEP {i}"
        line = vv["line"] or vv["sub"].strip("()")
        S.append([tag, vv["short"], line, vv["chips"] if mode == "detail" else [], "#e8e6ea" if i == 0 else acc])
    if result_line:
        S.append(["RESULT", "Results", result_line, [], "#e8e6ea"])
    else:
        S[-1][0] = "RESULT"
    BR = []
    for e in E:
        if e["kind"] in ("alt", "async") or (e["back"] and e["kind"] == "main"):
            if e["src"] in idx and e["dst"] in idx:
                BR.append([idx[e["src"]], idx[e["dst"]], e["label"][:24], "#fda22b"])
    off = [v for v in V if v not in idx]
    js = "// CONFIG generated by flowkit (" + mode + "). Paste over S and BR in the flow embed skeleton.\n"
    js += "const S=" + json.dumps(S, ensure_ascii=False) + ";\n"
    js += "const BR=" + json.dumps(BR, ensure_ascii=False) + ";\n"
    if off:
        js += "// not on the main path (say them in the notes or add as chips): " + ", ".join(V[v]["title"] for v in off) + "\n"
    return js


# --------------------------------------------------------------------- mapping
def mapping(spec, inventory=None):
    groups = {g["id"]: g for g in spec["groups"]}
    inv = {}
    if inventory:
        for i in inventory.get("items", []):
            inv[i["id"]] = i
    rows = ["| Source item | General box | Detail box |", "|---|---|---|"]
    for n in spec["nodes"]:
        g = groups[n["group"]]
        det = (n.get("code") + " (" + n["role"] + ")") if n.get("code") else n["role"]
        srcs = n.get("sources", []) or ["(added for the story)"]
        for s in srcs:
            rows.append(f"| {inv.get(s, {}).get('name', s)} | {g['role']} | {det} |")
    out = "# Mapping\n\n" + "\n".join(rows) + "\n"
    if spec["dropped"]:
        out += "\n## Left out\n\n| Source item | Why |\n|---|---|\n"
        for d in spec["dropped"]:
            out += f"| {inv.get(d['source'], {}).get('name', d['source'])} | {d['why']} |\n"
    return out


def crossings(E):
    segs = []
    for i, e in enumerate(E):
        for p, q in zip(e["pts"], e["pts"][1:]):
            if abs(p[0] - q[0]) + abs(p[1] - q[1]) > 2:
                segs.append((i, p, q))
    n = 0
    for a in range(len(segs)):
        i, p, q = segs[a]
        for b in range(a + 1, len(segs)):
            j, r, t = segs[b]
            if i == j:
                continue
            h1, h2 = abs(p[1] - q[1]) < 1, abs(r[1] - t[1]) < 1
            if h1 == h2:
                continue
            H, Vt = ((p, q), (r, t)) if h1 else ((r, t), (p, q))
            hx1, hx2 = sorted((H[0][0], H[1][0]))
            vy1, vy2 = sorted((Vt[0][1], Vt[1][1]))
            if hx1 + 2 < Vt[0][0] < hx2 - 2 and vy1 + 2 < H[0][1] < vy2 - 2:
                n += 1
    return n


# ------------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["check", "render"])
    ap.add_argument("spec")
    ap.add_argument("--inventory")
    ap.add_argument("--out", default="out")
    ap.add_argument("--mode", default="both", choices=["general", "detail", "both"])
    ap.add_argument("--wb-start", type=int, default=1)
    ap.add_argument("--wb-page")
    ap.add_argument("--wb-page-detail")
    a = ap.parse_args()
    spec = load(a.spec)
    inventory = None
    if a.inventory:
        with open(a.inventory, encoding="utf-8") as f:
            inventory = json.load(f)
            if isinstance(inventory, list):
                inventory = {"items": inventory}
    errs, _ = check(spec, inventory, quiet=(a.cmd == "render"))
    if a.cmd == "check":
        sys.exit(1 if errs else 0)
    if errs:
        for e in errs:
            print("ERROR:", e)
        die("fix the spec first (run: flowkit.py check)")
    os.makedirs(a.out, exist_ok=True)
    modes = ["general", "detail"] if a.mode == "both" else [a.mode]
    start = a.wb_start
    for m in modes:
        V, E = build_view(spec, m)
        L = layout(spec, V, E, m)
        s, W, H = svg(spec, V, E, L, m)
        with open(os.path.join(a.out, m + ".svg"), "w", encoding="utf-8") as f:
            f.write(s)
        with open(os.path.join(a.out, m + ".html"), "w", encoding="utf-8") as f:
            f.write(f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
                    f"<title>{esc(spec.get('title', 'Flow'))}</title><style>body{{margin:0;background:{spec['theme']['paper']}}}svg{{display:block;width:100%;height:auto;max-width:{W:.0f}px;margin:0 auto}}</style></head><body>{s}</body></html>")
        with open(os.path.join(a.out, m + ".mmd"), "w", encoding="utf-8") as f:
            f.write(mermaid(spec, V, E))
        Vb, Eb = build_view(spec, m)
        Lb = layout(spec, Vb, Eb, m, board=True)
        page = a.wb_page_detail if (m == "detail" and a.wb_page_detail) else a.wb_page
        writes, order, start = whiteboard(spec, Vb, Eb, Lb, m, start, page)
        with open(os.path.join(a.out, m + ".whiteboard.json"), "w", encoding="utf-8") as f:
            json.dump({"writes": writes, "order": order}, f, ensure_ascii=False, indent=1)
        with open(os.path.join(a.out, m + ".embed.js"), "w", encoding="utf-8") as f:
            f.write(embed_config(spec, V, E, m))
        cross = crossings(E)
        clash = sum(1 for e in E if e.get("label_clash"))
        print(f"{m}: {len(V)} boxes, {len(E)} arrows, {cross} crossings, {clash} label clashes, "
              f"svg {W:.0f}x{H:.0f}, board {Lb['W']:.0f}x{Lb['H']:.0f}, {len(writes)} board writes")
    with open(os.path.join(a.out, "mapping.md"), "w", encoding="utf-8") as f:
        f.write(mapping(spec, inventory))
    # one shareable page with a General / Detail switch and the mapping underneath
    if len(modes) == 2:
        with open(os.path.join(a.out, "flow.html"), "w", encoding="utf-8") as f:
            f.write(page_both(spec, a.out, inventory))
    # ready-to-send Whiteboard batches: board/meta (+ board/pages when two pages), then elements, 50 per batch
    allw, order = [], []
    for m in modes:
        with open(os.path.join(a.out, m + ".whiteboard.json"), encoding="utf-8") as f:
            d = json.load(f)
        allw += d["writes"]
        order += d["order"]
    wbdir = os.path.abspath(os.path.join(a.out, "wb"))
    os.makedirs(wbdir, exist_ok=True)
    head = [("board", "meta", {"v": 1, "title": spec.get("title", "Flow"), "order": order})]
    if a.wb_page and a.wb_page_detail and len(modes) == 2:
        head.append(("board", "pages", {"pages": {a.wb_page: {"name": "General", "at": 1},
                                                  a.wb_page_detail: {"name": "Detail", "at": 2}}}))
    items = head + [("elements", w["doc_id"], w["data"]) for w in allw]
    writes = []
    for col, doc, data in items:
        fp = os.path.join(wbdir, f"{col}-{doc}.json")
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        writes.append({"op": "set", "collection": col, "doc_id": doc, "file_path": fp})
    batches = [writes[i:i + 50] for i in range(0, len(writes), 50)]
    with open(os.path.join(a.out, "whiteboard.batches.json"), "w", encoding="utf-8") as f:
        json.dump(batches, f, ensure_ascii=False)
    print(f"whiteboard: {len(writes)} writes in {len(batches)} batch(es) -> whiteboard.batches.json (new board only)")
    print("wrote", a.out)


def page_both(spec, out, inventory):
    def body(m):  # same drawing without its own title: the page carries it
        bare = dict(spec, title=None, summary=None)
        V, E = build_view(bare, m)
        L = layout(bare, V, E, m)
        return svg(bare, V, E, L, m)[0]
    rows = ""
    groups = {g["id"]: g for g in spec["groups"]}
    inv = {i["id"]: i for i in (inventory or {}).get("items", [])}
    for n in spec["nodes"]:
        det = (n.get("code") + " (" + n["role"] + ")") if n.get("code") else n["role"]
        src = ", ".join(inv.get(s, {}).get("name", s) for s in n.get("sources", [])) or "added for the story"
        rows += f"<tr><td>{esc(groups[n['group']]['role'])}</td><td>{esc(det)}</td><td>{esc(src)}</td></tr>"
    drops = "".join(f"<li>{esc(inv.get(d['source'], {}).get('name', d['source']))}: {esc(d['why'])}</li>" for d in spec["dropped"])
    t = esc(spec.get("title", "Flow"))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{t}</title><style>
:root{{--bg:#f4f3f6;--card:#fff;--ink:#1d1b20;--muted:#6b6670;--line:#dedbe3;--acc:{spec['theme']['accent']}}}
@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{--bg:#151417;--card:#1f1d22;--ink:#f1eff4;--muted:#a7a2ad;--line:#36333b}}}}
:root[data-theme="dark"]{{--bg:#151417;--card:#1f1d22;--ink:#f1eff4;--muted:#a7a2ad;--line:#36333b}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif}}
main{{max-width:1680px;margin:0 auto;padding:24px 16px 48px}}h1{{font-size:28px;margin:0 0 4px}}p.s{{margin:0 0 16px;color:var(--muted)}}
.tabs{{display:inline-flex;gap:4px;padding:4px;border-radius:999px;background:var(--card);border:1px solid var(--line);margin-bottom:16px}}
.tabs button{{border:0;background:none;color:var(--ink);font:600 15px system-ui,sans-serif;padding:8px 18px;border-radius:999px;cursor:pointer}}
.tabs button[aria-selected=true]{{background:var(--acc);color:#fff}}
.fig{{background:#fff;border-radius:16px;border:1px solid var(--line);overflow:auto}}.fig svg{{display:block;width:100%;height:auto;min-width:720px}}
.fig[hidden]{{display:none}}details{{margin-top:20px;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 16px}}
summary{{cursor:pointer;font-weight:600}}table{{border-collapse:collapse;width:100%;margin-top:12px;font-size:14px}}
td,th{{text-align:left;padding:6px 8px;border-top:1px solid var(--line);vertical-align:top}}th{{color:var(--muted);font-weight:600}}
</style></head><body><main><h1>{t}</h1><p class="s">{esc(spec.get('summary', ''))}</p>
<div class="tabs" role="tablist"><button role="tab" aria-selected="true" data-v="general">General</button><button role="tab" aria-selected="false" data-v="detail">Detail</button></div>
<div class="fig" id="general">{body('general')}</div><div class="fig" id="detail" hidden>{body('detail')}</div>
<details><summary>What each box contains</summary><table><tr><th>General</th><th>Detail</th><th>From the original diagram</th></tr>{rows}</table>
{('<p><b>Left out on purpose</b></p><ul>' + drops + '</ul>') if drops else ''}</details></main>
<script>document.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>{{document.querySelectorAll('.tabs button').forEach(x=>x.setAttribute('aria-selected',x===b));
document.querySelectorAll('.fig').forEach(f=>f.hidden=f.id!==b.dataset.v)}});</script></body></html>"""


if __name__ == "__main__":
    main()
