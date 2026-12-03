# architecture-to-simple-flow

A skill for AI agents that turns a big architecture diagram (HLD, LLD, topology, data flow, sequence, draw.io, Mermaid, PlantUML, a screenshot or a PDF page) into a small flow people can read, in two zoom levels that always agree:

| | General | Detail |
| --- | --- | --- |
| For | Leadership, business, partners | Product, engineering, ops |
| Box name | The job: **Search Engine** | Real name + job: **Atlas** (Search Engine) |
| Boxes | 5 to 9 | 8 to 16 |

Both views come from one spec, and a checker makes sure every component of the original is either in a box or listed as left out, with a reason.

It is written in the [Agent Skills](https://docs.claude.com/en/docs/agents-and-tools/agent-skills/overview) format (`SKILL.md` with YAML frontmatter), so Claude loads it natively. Other agents can follow the same file as plain instructions.

## Contents

```
architecture-to-simple-flow/
├── SKILL.md                         # instructions the agent follows
├── scripts/flowkit.py               # check + render (Python stdlib only)
└── references/
    ├── example-inventory.json       # every element of a sample HLD
    └── example-spec.json            # the General + Detail spec for it
```

`flowkit.py render` writes SVG, HTML, Mermaid, a Whiteboard batch, a one-page General/Detail switch (`flow.html`), a mapping table, and a slide flow CONFIG for [product-story-deck](https://github.com/rifqioe/product-story-deck).

Try it on the example (Python 3.9+, nothing to install):

```bash
python3 scripts/flowkit.py check  references/example-spec.json --inventory references/example-inventory.json
python3 scripts/flowkit.py render references/example-spec.json --inventory references/example-inventory.json --out out
```

The example is a fictional product ("ShopApp", "Atlas"), not a real system.

## Install

### From the marketplace (recommended)

This skill is in the [claude-skills](https://github.com/rifqioe/claude-skills) marketplace.

Claude Code, inside a session:

```
/plugin marketplace add rifqioe/claude-skills
/plugin install architecture-to-simple-flow@claude-skills
```

Or in one step: `/plugin install architecture-to-simple-flow --marketplace rifqioe/claude-skills`.

Claude apps (claude.ai, desktop): Customize > Plugins > Add > Add marketplace, enter `rifqioe/claude-skills`, then install `architecture-to-simple-flow`.

### Manual

#### Claude Code

```bash
git clone https://github.com/rifqioe/architecture-to-simple-flow ~/.claude/skills/architecture-to-simple-flow
```

For one project only, clone into `.claude/skills/architecture-to-simple-flow` instead. Restart Claude Code.

To get it together with [product-story-deck](https://github.com/rifqioe/product-story-deck) and [figma-to-html-prototype](https://github.com/rifqioe/figma-to-html-prototype), use the install script in product-story-deck.

#### Claude apps (claude.ai, desktop)

Download this repo as a ZIP (Code > Download ZIP) and upload it under Settings > Capabilities > Skills.

## Usage examples

- "Simplify this HLD so leadership can follow it."
- "Explain this topology to non-technical people, on a whiteboard."
- "Turn the request path in this PDF into a flow for my deck."

## License

MIT
