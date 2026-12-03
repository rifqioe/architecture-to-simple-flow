---
name: architecture-to-simple-flow
description: Turn a big, complicated architecture diagram (HLD, LLD, topology, network, data flow, sequence, draw.io, Mermaid, PlantUML, a screenshot or PDF page) into a small readable flow in two modes, General (plain role names) and Detail (real names with their role, like "Atlas (Search Engine)"), delivered as a whiteboard, a shareable page, a slide flow or Mermaid. Use whenever the user shares or mentions an HLD, topology or architecture picture and wants it simpler, explained to non-technical people, summarised, redrawn, put in a deck or on a board, even if they never say "simplify".
---

# Architecture to simple flow

People draw HLDs for engineers: every load balancer, replica, subnet and sidecar. A room of managers, partners or new joiners needs the story inside it: who asks, what happens, what comes back, and where it can go another way. This skill pulls that story out, in two zoom levels that always agree with each other:

| | General | Detail |
|---|---|---|
| Who reads it | Anyone (leadership, business, partners) | Product, engineering, ops |
| Box name | The job, in plain words: **Search Engine** | Real name + job: **Atlas** (Search Engine) |
| Extra on a box | nothing | up to 2 tech chips: `OpenSearch` `k-NN` |
| Boxes | 5 to 9 | 8 to 16 |
| Arrows | a verb people say: "asks", "answers" | the real thing passed: "intent + vector" |
| Branches | at most 3, only those that change what the user gets | every real fork, skip, retry, fallback (up to 6) |

The two views come from **one spec**: every Detail box belongs to exactly one General box, and the General view is the Detail view with each group folded shut. So a General box never says something its Detail boxes don't.

Everything the renderer needs is in `scripts/flowkit.py` (Python stdlib only). An example inventory and spec are in `references/`.

## The phases

Phases 1 to 3 are mandatory and come before anything is drawn.

1. Read the diagram and write the inventory
2. Ask (one round)
3. Show the reduction plan, wait for a go
4. Write the spec, check, render, look, fix
5. Deliver to the chosen place
6. Report

---

## Phase 1: Read and inventory

Read everything the user gave: the diagram, its legend, any PDF text around it, earlier decks. Then write `inventory.json`: **every** element of the original, one line each, so nothing can disappear silently.

```json
{"source": "Shop Search HLD v3, page 2",
 "items": [
  {"id": "S1", "name": "ShopApp (Android/iOS)", "type": "client", "zone": "Channel"},
  {"id": "S5", "name": "Kong API Gateway", "type": "gateway", "zone": "Edge"},
  {"id": "S14", "name": "OpenSearch k-NN vector index", "type": "store", "zone": "Search"}
 ],
 "arrows": [
  {"from": "S1", "to": "S5", "label": "HTTPS /search", "order": 1}
 ]}
```

How to read each kind of source:

| Source | How |
|---|---|
| Image (PNG/JPG, screenshot) | Look at it whole, then in tiles: crop it into 2x2 or 3x3 overlapping pieces with PIL and upscale 2x, read each. Small labels and arrow numbers hide in the corners. |
| PDF | `pdftotext -layout` for the words, `pdftoppm -r 150 -png` for the diagram pages, then as an image. |
| draw.io / diagrams.net (`.drawio`, `.xml`) | Parse `mxCell`: `vertex="1"` are items (`value` is the label, strip HTML), `edge="1"` are arrows (`source`, `target`), `parent` gives the container (zone). Compressed diagrams: base64 decode, raw inflate (`zlib.decompress(data, -15)`), URL-decode. |
| Mermaid / PlantUML | Parse nodes, edges, subgraphs/packages directly from the text. |
| Whiteboard or Design artifact | `Artifact read` (Whiteboard: `ArtifactData list elements`), items = shapes, arrows = arrows, zones = containers. |
| Figma | Use the Figma tools if connected; otherwise ask for a PNG/PDF export. |

Note what the source already numbers (step 1, 2, 3 on arrows): that order is the story's order and must survive.

Say the count back in one line before asking ("I read 35 components, 41 arrows, 7 zones in the HLD").

## Phase 2: Ask (one round)

Use `AskUserQuestion` once, at most 4 questions, written from what you read. Never ask what the diagram already answers. Choose from:

| Decision | Options to offer |
|---|---|
| **Which story** (an HLD usually holds several: the user request path, data ingestion, model training, admin, monitoring) | Name the ones you found; recommend the user-facing request path first. One story per diagram. |
| **Mode** | Both (recommended), General only, Detail only |
| **Where it goes** | Whiteboard (editable, both modes as two pages, recommended for working sessions) / Shareable page with a General-Detail switch / Slide flow for a deck (hands the steps to `product-story-deck`) / Mermaid text for docs or draw.io |
| **Names you are unsure of** | Your proposed role for each codename ("Atlas = Search Engine? Orbit = Recommendation?"), and whether codenames may appear in General (default: no) |

Defaults when unanswered or nobody is there: the user-facing request path, both modes, a Whiteboard, codenames only in Detail. Write the defaults at the top of the plan.

## Phase 3: The reduction plan

Send one message (use `SendUserMessage` if text between tool calls is not shown), then wait for "go" or changes. One revision round, then build.

1. **The story in one sentence** ("A customer types a query; Atlas understands it, searches two indexes, ranks, and answers or hands off to chat").
2. **General boxes** (5 to 9): role name, what is folded into it from the inventory.
3. **Detail boxes** (8 to 16): `Codename (Role)`, chips, which General box it belongs to.
4. **Main path** as numbered steps, then **branches** (dashed) and **background flows** (dotted).
5. **Left out, and why** (monitoring, secrets, NAT, replicas...). Every inventory item is either in a box or in this list.
6. **Open questions** (names you guessed, arrows you could not read).

## Reduction rules

These decide what survives. Apply them in this order.

**1. One story per diagram.** Follow one trigger to one outcome. Other stories (nightly training, admin CRUD, monitoring) become their own diagram, or one dotted "background" arrow if they feed this story.

**2. Fold infrastructure into what it serves.** Load balancers, API gateways, WAF, CDN, DNS, NAT, VPC/subnets/AZs, service mesh, sidecars, secrets, IAM, autoscaling groups, replicas and shards are not steps in the story. Fold them into the box they protect or carry ("Secure entry" = WAF + LB + gateway + auth) or into "Left out". Keep one only if it changes the outcome (a gateway that rejects, a rate limit the audience must know about).

**3. Fold sequences that do one job.** Consecutive components with one purpose become one box: "Kafka topic + consumer + indexer" = "Keeps catalog fresh"; "BM25 index + vector index" = "Keyword + meaning search" (Detail can keep the two as chips).

**4. Keep every real decision.** A fork that changes what the user gets is a decision box (Detail) or a dashed branch (General): cache hit skips work, below-threshold retries, no match hands off, short vs long query takes another route. Write the rule on the arrow ("cached: skip LLM", "low: rephrase x1"), including what happens on the second try.

**5. Keep the edges of the world.** The actor who starts it, external systems you call (partner APIs, other teams' platforms), and the place the answer goes. External systems get the dashed-outline style.

**6. Stores show up only where the story reads or writes them.** One store box per role ("Package catalog"), not per database. A store that only feeds through a pipeline is a dotted background arrow.

**7. Monitoring, logging, tracing and alerting are left out** unless the story is about operations.

**Limits** (the checker enforces them): General at most 9 boxes, Detail at most 16. Over the limit means fold more, or split into two diagrams (e.g. "Answering a query" and "Keeping the index fresh").

## Naming rules

- **General box:** the job in 1 to 3 plain words, a noun the audience would use: "Customer app", "Search Engine", "Help articles", "Package catalog". No codenames, no vendors, no acronyms (unless the room uses them daily, like "AI").
- **Detail box:** `code` = the name engineers use (Atlas, Kong Gateway, Gemini Flash, Aurora); `role` = the same job words as its General box, or a narrower one ("Query understanding"). Rendered as **Atlas** (Search Engine).
- A component with no codename: `role` only.
- **Chips** (Detail only, max 2, 1 to 3 words): the technique or product inside (`BM25`, `k-NN`, `RRF`, `LTR`, `CDC`). Never a sentence.
- **Arrow labels:** General a verb phrase people say ("asks", "packages + help", "no match"); Detail what travels ("intent + vector", "top 50 candidates"). General up to 24 characters, Detail up to 30.
- Decision boxes are questions: "Good enough?", "Short or long query?".
- Same word for the same thing everywhere (box, arrow, notes). No em dash.

## Phase 4: Spec, check, render, look

Write `spec.json` (full example: `references/example-spec.json`):

```json
{
 "title": "How Shop Search answers a query",
 "summary": "From what the customer types to the packages and help they see.",
 "source": "Shop Search HLD v3, page 2",
 "theme": {"accent": "#e0262f"},
 "zones": [{"id": "user", "name": "Customer"}, {"id": "core", "name": "Our search platform"},
           {"id": "data", "name": "Data & learning"}, {"id": "ext", "name": "Other systems"}],
 "groups": [
  {"id": "g_app", "role": "Customer app", "zone": "user", "kind": "actor", "short": "App", "line": "Customer types"},
  {"id": "g_search", "role": "Search Engine", "zone": "core", "hero": true, "short": "Search", "line": "Understand + find"}
 ],
 "nodes": [
  {"id": "app", "code": "ShopApp", "role": "Customer app", "group": "g_app", "kind": "actor", "sources": ["S1", "S2"]},
  {"id": "isy", "code": "Atlas", "role": "Search Engine", "group": "g_search", "hero": true,
   "chips": ["spelling", "cache"], "sources": ["S7", "S8", "S9"]}
 ],
 "edges": [
  {"from": "app", "to": "isy", "label": "sends query", "glabel": "asks", "step": 1, "kind": "main"},
  {"from": "isy", "to": "app", "label": "results", "glabel": "packages + help", "step": 8, "kind": "return"}
 ],
 "dropped": [{"source": "S29", "why": "monitoring, not part of the request"}]
}
```

Field notes:

- `groups` are General boxes, `nodes` are Detail boxes; every node names its `group`; ids must differ between the two lists.
- `kind`: `actor` (pill), `service` (box, default), `store` (cylinder), `queue` (box with bars), `decision` (hexagon), `external` (dashed outline).
- `hero: true` on the one box the story is about (filled with the accent). One per view.
- Edges always join **Detail** node ids. `kind`: `main` (the numbered story, accent), `alt` (branch or fallback, dashed), `async` (background, dotted), `return` (the answer going back). `step` numbers the main path in source order; General renumbers 1..n by itself.
- `glabel` is the General wording of an edge; `"general": false` hides an edge from General (use it for noise, never for a link the story needs: the checker warns when the main path breaks).
- In General, arrows inside one group vanish, one arrow is kept per pair of boxes (strongest kind wins), and a request plus its answer between the same two boxes become one two-headed arrow.
- `short` and `line` feed the slide flow (one word, 2 to 4 words). `col` (0-based) pins a box to a step column when the automatic place reads wrong.
- `sources` lists inventory ids; `dropped` lists the rest with a reason. Together they must cover the inventory.

Then:

```bash
# SKILL_DIR = this skill's folder (the one holding this SKILL.md)
python3 "$SKILL_DIR/scripts/flowkit.py" check  spec.json --inventory inventory.json
python3 "$SKILL_DIR/scripts/flowkit.py" render spec.json --inventory inventory.json --out out --wb-page p1 --wb-page-detail p2
```

`check` stops on: an inventory item neither mapped nor dropped, a group with no Detail node, too many boxes, unknown ids or kinds, an em dash. It warns on long labels, too many branches, a broken main path, boxes with no arrows.

`render` writes, for each mode: `<mode>.svg`, `<mode>.html`, `<mode>.mmd` (Mermaid), `<mode>.embed.js` (slide flow CONFIG), `<mode>.whiteboard.json`; plus `flow.html` (one page, General/Detail switch, mapping table), `mapping.md`, and `whiteboard.batches.json`. It prints boxes, arrows, crossings and label clashes per mode.

**Look before delivering.** Screenshot `out/general.html` and `out/detail.html` with the pre-installed Playwright (viewport 1600 wide, full page) and open the PNGs. Check, in this order:

1. The numbered main path reads left to right (long ones fold into a second band) and you can follow it with a finger.
2. No label sits on another label or on a box; `label clashes` is 0.
3. Branches and background arrows don't run along the main line for long.
4. The General view alone tells the one-sentence story from Phase 3.

Fixes, cheapest first: reorder `zones` (the lane holding most of the main path second, the actor's lane first); shorten labels; `"general": false` on noise edges; `col` on a box that lands in a bad column; fold one more box. Re-render and look again; stop after three rounds and say what still crosses. A few crossings are normal; a crossing through the main path is not.

## Phase 5: Deliver

**Whiteboard (default).** Create from the Whiteboard type (`Artifact quickstart`/`list` types, then publish with its `type_url`, a `title`, and `auto_open: "after_first_write"`), read the type's instructions it returns, then send each array in `out/whiteboard.batches.json` as one `ArtifactData` `batch` to the new board's url (they already hold `board/meta`, `board/pages` with a General page and a Detail page, and every element as a `file_path`). These batches are for a **new** board only. For an existing board, follow the type's rules instead: read it first, render with `--wb-start` above its highest `e` id and its page id, write only the elements, and add to `order`. The board routes the arrows itself; nudge any that cross a box with `bends`, as its instructions say.

**Shareable page.** Publish `out/flow.html` as an HTML artifact (it follows the artifact page contract: tokens, dark mode, 16px gutters). One link, both modes, the mapping under a fold.

**Slide flow.** For a deck built with `product-story-deck`: paste `out/<mode>.embed.js` over `S` and `BR` in that skill's flow embed skeleton (General for leadership decks, Detail for technical ones). Boxes off the main path are listed in a comment: say them in the speaker notes or add them as chips. For a static slide instead, put `out/<mode>.svg` on the slide as an image.

**Mermaid / draw.io / docs.** Send `out/<mode>.mmd`. In draw.io it imports through Arrange > Insert > Advanced > Mermaid; in Markdown docs it renders in a `mermaid` code block.

**In chat only** (the user just wants to see it): send `out/general.png` and `out/detail.png` with `SendUserFile`.

## Phase 6: Report

Short, in the user's language: the one-sentence story, what each General box holds (one line each, or point to the mapping), what was left out and why, the names you guessed, and where it went. Offer one next step (the second story in the HLD, or the slide version).

## Pitfalls

- **A pretty diagram that lost a decision.** Before rendering, walk every diamond, `if`, retry and fallback in the source and find it in the spec.
- **General that lies.** Folding must not change what happens: if Detail has a retry loop, General may hide the loop, but must not show a step that never happens.
- **Two stories on one canvas.** Training pipelines and request paths drawn together make arrows everywhere. Split.
- **Codenames in General.** "Atlas" means nothing to the room; "Search Engine" does. Codenames live in Detail.
- **Infrastructure as steps.** "ALB → Kong → Auth" as three main-path steps buries the story; fold into "Secure entry".
- **Return arrows doubled.** A request and its reply between the same boxes are one two-headed arrow in General.
- **Unreadable source labels.** If an arrow or name can't be read even in tiles, list it under open questions; never guess a component into existence.
- **Over the limit.** Squeezing 14 boxes into General defeats it. Split the story instead.
