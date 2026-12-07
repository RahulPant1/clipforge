# Release Watch research procedure

The daily **Release Watch** post (GPU Uncle, Projects → Release Watch) is researched online by an agent: Claude Code
(`/release-watch`) or Codex ("do the Release Watch research"). ClipForge itself never goes online for it. The
agent writes ONE JSON file. ClipForge checks it against the rules below and draws the pages.

Follow every step. If no release qualifies, write nothing and say so. Don't stretch a weak story into a post.

## 1. Before searching

From `backend/` run:

```bash
python -m app.pipeline.release_watch --covered   # posts already made or waiting: never repeat one
python -m app.pipeline.release_watch --sources   # the approved official sources
```

## 2. What qualifies

Look at the **last 7 days** (14 at most, for a release that is still news). Pick ONE story:

- a **new model** (language, image, video, voice, music, embedding) with a clear improvement its maker states, or
- **agents** news: a new agent product, SDK, protocol (e.g. MCP), computer-use or coding-agent capability, or
- a **tool** or **big update** that creators or developers can use now.

Prefer releases a creator can use this week. Rank higher:
- open weights that run on the machine below
- a price drop
- a capability with numbers the maker publishes

Skip:
- rumours, leaks and waitlists with nothing to try
- papers without a release
- benchmark-only claims with no product
- anything already covered

The machine (for "Will it run on my laptop?") is an RTX 4060 Laptop GPU with 8 GB VRAM and 16 GB RAM (about 12-14 GB
visible to WSL).

## 3. Sources: official pages only

- Every fact must come from a page that matches an approved prefix in `backend/app/release_sources.json`. These are
  the maker's own blog, docs, model card, GitHub org or Hugging Face org.
- News sites, aggregators, social media posts, forums and other people's benchmarks are **not** sources. Use them
  only to find the official page, then read the official page itself.
- If a maker you need is missing from the list, stop and ask the user to add it.
- Open and read each page you cite. Never cite a page from a search snippet alone.

## 4. Write the item

Save the item as `backend/data/release_watch/inbox/<id>.json`. The `id` is `<research date>-<short-slug>`, for example
`2026-12-07-gemma-4`, and the file name must match it.

```json
{
  "id": "2026-12-07-example-model",
  "kind": "model",
  "title": "Example Model 2",
  "maker": "Example Lab",
  "released": "2026-12-05",
  "researched_at": "2026-12-07",
  "researched_by": "claude-code",
  "headline": "Twice as fast. Half the price?",
  "reaction": "suspicious",
  "prop": "magnifier",
  "quote": "GPU Uncle's one-liner in the speech bubble: playful, no new facts",
  "stats": [
    {"icon": "speed", "value": "2x", "label": "Faster", "source": 0, "evidence": "exact sentence from the page"},
    {"icon": "context", "value": "128K", "label": "Context", "source": 0, "evidence": "exact sentence"},
    {"icon": "cost", "value": "$0.10", "label": "Per 1M tokens", "source": 1, "evidence": "exact sentence"}
  ],
  "clever": {"diagram": "distill", "text": "How it works, in one short sentence", "source": 0,
             "evidence": "exact sentence"},
  "why": "What it lets a creator or developer do, in one short line",
  "hype_check": {"level": "mixed", "text": "Exactly what is still unproven"},
  "local": {"verdict": "no", "label": "API only", "text": "No weights released", "source": 0,
            "evidence": "exact sentence"},
  "pages": [
    {"title": "What changed", "aside": "GPU Uncle's short line on this page (optional)", "points": [
      {"text": "One fact per point", "source": 0, "evidence": "exact sentence"},
      {"text": "Another fact", "source": 1, "evidence": "exact sentence"}
    ]}
  ],
  "sources": [
    {"url": "https://example-lab.com/blog/example-model-2", "title": "Introducing Example Model 2"},
    {"url": "https://example-lab.com/pricing", "title": "Pricing"}
  ],
  "caption": {"hook": "First line of the caption, under 125 characters",
              "body": "2-4 short lines", "hashtags": ["#AI", "#LocalAI"]}
}
```

**Write for people scrolling.** Short lines, round numbers ("1M", not "1,048,576"), and say what a number lets you
do rather than listing specs. The page is a comic: GPU Uncle tells the story, the boxes back it up.

**Field rules.** The checker enforces all of these:

| Field | Rule |
|---|---|
| `kind` | `model` (MODEL ALERT), `agents` (AGENT NEWS), `tool` (NEW TOOL) or `update` (BIG UPDATE): the small tag in the header |
| `title`, `maker` | ≤ 40 characters. `title` is the model or product name (shown in the pill); `maker` is the company. |
| `headline` | ≤ 48 characters, the big header line. A different hook every day that tells the story ("35 billion parameters. Only 3 billion working?"), never "New model alert". |
| `quote` | ≤ 90 characters. GPU Uncle's line (see "The host" below). Humour is fine, new facts are not. |
| `reaction`, `prop` | His face and what he holds up (tables below). Optional; the face defaults by `kind` (model → shocked, agents → excited, tool/update → happy), no prop by default. |
| `stats` | Exactly 3. `value` ≤ 8 characters ("35B", "1M", "$0.10"), `label` ≤ 16. `icon` comes from the checker's list: speed image video audio voice cost context memory size open licence benchmark agent tool code language accuracy date gpu search safety. |
| `clever` | **The clever bit**: how it works, one sentence ≤ 90 characters, with a small diagram: `experts` (mixture of experts), `quantize`, `reasoning`, `context` (long context), `agent` (plan → act → check), `embedding`, `decision` (scores options), `robotics`, `diffusion` (image/video generation), `distill` (a big model teaches a small one), `multimodal`. Grounded like a stat. Leave it out only when no official page explains the mechanism (a warning). |
| `why`, `hype_check.text` | ≤ 90 characters each. The hype check says exactly what is unproven ("Strong on its own charts. Independent tests pending."). |
| `hype_check.level` | `solid` (shown and measured), `mixed` (some claims only the maker's), `unproven` (claims, little shown): the box colour |
| `local` | The **8GB GPU test**. `verdict` see below; `label` (optional, ≤ 12: "Too big!", "API only", "Runs!") replaces the default word; `text` ≤ 45 says why. |
| `pages` | 0-3 detail pages, each with 2-4 points of ≤ 140 characters. Add them only when the sources have that much. `aside` (optional, ≤ 90) = his speech bubble on that page; without it he says the series signature. |
| `sources` | 1-6. Each `source` field is an index into this list. |
| `caption` | `hook` ≤ 125 characters, `body` ≤ 600, at most 5 hashtags. Sources and the GPU test line are added by ClipForge. |

**`local.verdict`** (the machine: 8 GB of VRAM on a laptop GPU):
- `yes`: open weights that the maker says fit, or plainly fit, 8 GB of VRAM.
- `maybe`: open weights that need quantisation or offloading.
- `no`: an API or app only, or weights far too big.

**Evidence rules.** These are what make the post trustworthy:
- `evidence` is a **verbatim** sentence copied from the cited page (≤ 400 characters). Don't paraphrase it.
- Every number shown in a `value`, `label`, point, `clever.text` or `local` must appear in its own evidence quote.
  A rounded number with a unit counts when it is within 5 % of the quoted one: "1M" for "1,048,576", "35 billion"
  for "35B". Anything else is written as the page writes it ("$0.015", not "1.5¢"); "~3B" for "3.8B" is refused.
- Numbers in `headline`, `quote`, `why`, `hype_check.text`, page `aside`s and the caption must appear in some
  evidence quote (same rounding rule).
- The hype check is honest. Say what the maker only claims, what independent results exist (only if an official page
  links them), and what is missing (price, weights, availability).

## The host: GPU Uncle

Same character every day; his face and what he holds change with the news. Write his lines in his voice:
- **Who he is:** a funny but technically sharp retired hardware uncle who has seen every "revolutionary" launch. He
  explains how things work and distrusts marketing.
- **Running joke:** he is always worried about running out of GPU memory and about his one laptop.
- **Signature:** "Less hype. More bytes." ClipForge prints it on the page, so don't repeat it in `quote`.
- **Reaction by release.** Pick `reaction`, `prop` and the line together:

| Situation | `reaction` | `prop` | Line in his style |
|---|---|---|---|
| small efficient model | `excited` | `party` | "My GPU can finally breathe!" |
| massive frontier model | `shocked` | `money` | "Anyone interested in buying my kidney?" |
| questionable benchmark | `suspicious` | `magnifier` | "Who set the exam paper?" |
| open-weight release | `excited` | `party` | "Freedom from API bills!" |
| expensive API | `unimpressed` | `calculator` | "My wallet needs reinforcement learning." |
| long reasoning model | `sleepy` | `sleep` | "Is it thinking or buffering?" |
| robotics release | `happy` | `remote` | "Finally, AI is doing physical work." |
| quantised model | `happy` | `shrink` | "Honey, I shrunk the LLM!" |
| big efficiency trick | `sly` | `idea` | "Work smarter, not bigger." |
| confusing launch (waitlist, unclear access) | `confused` | `warning` | "So… can I use it or not?" |
| tops a real leaderboard | `excited` | `trophy` | "Fine. I'm impressed." |
| fast / cheap launch | `excited` | `rocket` | "My tea is still hot and it's done." |

Other props: `fire`. The examples are a style guide: don't copy them word for word. Numbers in his lines still
need evidence.

## 5. Check, then hand over

```bash
python -m app.pipeline.release_watch --check data/release_watch/inbox/<id>.json
```

- Fix every `error` and run the check again. Warnings are for you to judge.
- When it prints `ok`, tell the user the title and the one-line why. They draw it in Projects → Release Watch,
  review it and post it themselves.
- Never post anywhere and never edit other files.
