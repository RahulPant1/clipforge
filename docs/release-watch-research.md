# Release Watch research procedure

The daily **Release Watch** post (GPU Uncle, Social → Release Watch) is researched online by an agent: Claude Code
(`/release-watch`) or Codex ("do the Release Watch research"). ClipForge itself never goes online for it. The
agent writes ONE JSON file. ClipForge checks it against the rules below and draws the pages.

Follow every step. If no release qualifies, write nothing and say so. Don't stretch a weak story into a post.

The aim is **one post a day at most, ideally one every 1-3 days**, never a repeat, and nothing goes out before the
user has picked the story and checked the facts. Steps 1, 2 and 6 are where you stop for the user.

## 1. Before searching: may I research today?

From `backend/` run:

```bash
python -m app.social.release_watch --status    # last post, items waiting, backlog; "next:" says what to do
python -m app.social.release_watch --covered   # everything posted or in the inbox: never repeat one
python -m app.social.release_watch --backlog   # releases found earlier that the user did not pick yet
python -m app.social.release_watch --sources   # the approved official sources
python -m app.social.release_watch --find "<text>"  # backlog entries matching an id, model name or maker
```

`next:` is one of:
- `research`: go on.
- `post_waiting`: an item is in the inbox and not posted or skipped. Stop. Tell the user to post or skip it in
  Social → Release Watch first. Go on only if they say so.
- `done_today`: they posted today. Stop and say so. Go on only if they say so (it then becomes tomorrow's post).

The history (`data/release_watch/history.json`) keeps every post the user marked posted, even after its inbox file is
deleted. The checker refuses an item with the same title (any spelling: "Qwen4-35B-A3B" = "Qwen 4 35B A3B") or the
same main official page as a post in it.

**The user named a backlog entry** (`/release-watch molmo-3`, "/release-watch Nano Banana", "draft MolmoWeb from the
backlog", or the **Copy command** button in Social → Release Watch → Backlog): run `--find "<their words>"`.
- One match: that is the pick. Skip the sweep, the shortlist and the question: read its official page, then go to
  step 3 (sources) and step 4 (write the item). A post or an item already waiting still stops you unless they said
  to go ahead; naming the entry counts as going ahead.
- Several matches: ask which one (Claude Code: AskUserQuestion with the matches; Codex: a numbered list), then as above.
- No match: say so, and treat their words as a lead: search for that release first in step 2, then sweep the lanes.

## 2. Find candidates, then let the user pick ONE

Look at the **last 7 days** (14 at most, for a release that is still news).

**Sweep every lane, every run.** Search each lane below, even when an early one already has a good story: the
user wants to see the whole week before choosing.

| `lane` | What to look for | Usual `kind` |
|---|---|---|
| `llm` | LLMs: frontier and open-weight releases, reasoning models, small / on-device models, big version updates | `model` |
| `agents` | agent products, SDKs, protocols (MCP, A2A), computer use, coding agents (Claude Code, Codex, Copilot, Cursor) | `agents` |
| `image_video` | image and video generation and editing models | `model` |
| `voice_music` | text-to-speech, voice cloning, speech recognition, music and sound models | `model` |
| `embedding_vision` | embeddings, rerankers, vision-language and other multimodal models | `model` |
| `local_tools` | running AI yourself: Ollama, llama.cpp, vLLM, LM Studio, ComfyUI, official quantised releases | `tool` / `update` |
| `platform` | price cuts, free tiers, bigger context or rate limits, licence changes, model retirements | `update` |

Also open the news / blog pages of the biggest makers on the approved list (OpenAI, Anthropic, Google, Meta,
Mistral, Qwen, DeepSeek) directly. Search engines can lag a day behind them.

Search each lane by WHAT is new, not only by maker name ("new open-weight LLM released this week", "new AI video
model launch", "new text-to-speech model"), so a brand-new maker or product shows up too, not only the names you
already know.

**Newsletter tips (Claude Code with the Gmail connector; skip it when Gmail is not connected, e.g. Codex).** The
user's Gmail label **"AI News & Info"** collects ~20 AI newsletters a day. Before the web sweep:
- Search it for the last 7 days (`label:"AI News & Info" newer_than:7d`), subjects and snippets first; open a
  newsletter only when its subject is a round-up ("AI Agents Weekly: …", "… + … + …").
- List every launch named (product + maker) with how many different newsletters named it (= **buzz**). Write the list
  to `backend/data/release_watch/tips/<YYYY-MM-DD>.md`: one line per launch, `name · maker · lane guess · buzz N ·
  senders`, then after the sweep add `→ official page <url>` or `→ no official page found` to each line.
- A tip is only a lead, **never a source**: each one still needs the maker's own page (step 3). Nothing from a
  newsletter's text goes into the post (their writing is theirs; rumours, funding and opinion are skipped as below).
- Search the web for every tip with buzz ≥ 2 that the lane sweep did not find. The buzz count does not add points;
  on a tie it decides, and it goes in the pitch line ("named in 4 newsletters").
- Never touch the mail: no labels, read marks, replies or deletions. Never copy the user's address anywhere.

**A maker not on the approved list** (a new startup, a lab you never saw): don't drop it silently.
- Find its own official page (its domain's blog or docs, its GitHub or Hugging Face org) and check that it is the
  maker's own site, not a news story, reseller or fan page about it.
- Score it like any other candidate. In the per-lane line write `new maker: <name> (<domain>)`.
- If it makes the top 4, offer it in the question with "(maker not approved yet)" in its option.
- If the user picks it, ask them in a second question to approve adding the maker, with the exact prefixes you
  would add (its own domain, plus its GitHub / Hugging Face org if it has one). Never social media, news sites or
  app stores. Only after a yes, add ONE line to `backend/app/social/release_sources.json` in the same one-line format as
  the others, run `--sources` to see it, then go on with `--shortlist` and step 4.

Related news counts when it changes what a creator or developer can do or use now. Skip:
- rumours, leaks and waitlists with nothing to try
- papers without released weights, code or product
- benchmark-only claims with no product
- funding, hiring, lawsuits and policy news
- anything in `--covered`, and backlog entries the user dropped

**Priority score** (0-14). Score each candidate and rank by it, highest first:

| Points | When |
|---|---|
| +3 | usable now: download, API or app (0 for a waitlist or "coming soon") |
| +2 | open weights |
| +2 | fits a common local GPU (24 GB or less), as is or in an official quantised version (step 4's GPU check) |
| +2 | a major lab, or a big change to a widely used product |
| +1 | agents or coding capability (the audience cares most about these) |
| +1 | the maker publishes numbers (benchmarks, speed, price) the post can show |
| +1 | a price drop or a new free tier |
| +1 | released in the last 3 days |
| +1 | a different lane AND maker than the last post (`--status`) |

On a tie, prefer the one a creator can try today.

Local setups people run at home are 8, 12, 16, 24 and sometimes 48 GB of GPU memory. GPU Uncle's own laptop has
8 GB (his running joke), but the GPU check on the page is for everyone.

**Shortlist.** Write the best 2-6 by score (new finds plus still-good `--backlog` entries, re-scored) as a JSON
list. Use the official
page you found for each (step 3 rules), then add them to the backlog:

```json
[
  {"title": "Example Model 2", "maker": "Example Lab", "kind": "model", "lane": "llm", "score": 11,
   "released": "2026-12-05", "url": "https://example-lab.com/blog/example-model-2",
   "pitch": "One line: why it would make a good post (≤ 140 characters)"}
]
```

```bash
python -m app.social.release_watch --shortlist data/release_watch/shortlist.json --by claude-code   # or --by codex
```

Entries it refuses are printed with the reason (not official, older than 14 days, already posted, dropped before).

**Ask the user which one to post**, and wait for the answer:
- First show the sweep in one line per lane: what you found or "nothing new" ("LLMs: 3 found · Agents: 2 ·
  Image & video: nothing new · …"), so the user sees nothing was missed. Then one line for the newsletter tips:
  "Newsletters: N launches named, M confirmed on an official page, K new to the sweep".
- Claude Code: one AskUserQuestion with the top 4 by score, best first, the top one marked "(Recommended)". Each
  option says the score, the lane, the maker, the release date and the pitch.
- Codex: list them numbered by score with the same details and your recommendation, then wait.
- The user may pick none ("nothing today"): stop there. The ones not picked stay in the backlog for the next days
  (dropped in the app, or gone 14 days after release).
- Only one story is researched and written per run, even when several are good.

## 3. Sources: official pages only

- Every fact must come from a page that matches an approved prefix in `backend/app/social/release_sources.json`. These are
  the maker's own blog, docs, model card, GitHub org or Hugging Face org.
- News sites, aggregators, social media posts, forums and other people's benchmarks are **not** sources. Use them
  only to find the official page, then read the official page itself.
- If a maker you need is missing from the list, follow "A maker not on the approved list" in step 2.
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
  "local": {"weights": "open", "params_b": 8, "bits": 4, "text": "Small enough for a gaming laptop", "source": 0,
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
| `local` | The **GPU check**: the minimum GPU memory and the common cards it fits. See below. `text` ≤ 45 says why in plain words ("All 35B must fit, not just the 3B working"). |
| `pages` | 0-3 detail pages, each with 2-4 points of ≤ 140 characters. Add them only when the sources have that much. `aside` (optional, ≤ 90) = his speech bubble on that page; without it he says the series signature. |
| `exchange` | Optional, only when Series settings has sidekicks (`python -m app.social.release_watch --status` shows them as `sidekicks:`): 2-4 lines `{"who": "host" or a sidekick id, "line": ≤ 110, "reaction": optional}`, at least one from a sidekick. Drawn as an extra last page, "Meanwhile, at the bench". Keep the roles: the host is the sceptic who checks; sidekicks bring the hype or the plain question a reader would ask. Numbers follow the same rule as asides. |
| `sources` | 1-6. Each `source` field is an index into this list. |
| `caption` | `hook` ≤ 125 characters, `body` ≤ 600, at most 5 hashtags. Sources and the GPU check line are added by ClipForge. |

**The GPU check (`local`).** ClipForge works out the minimum GPU memory and shows it big, with chips for the
common cards (8, 12, 16, 24, 48 GB) it fits:
- `"weights": "api"`: an API or app only, nothing to download. The page says API ONLY. Quote the page that says how
  to use it.
- `"weights": "open"` with the maker's own figure: `"vram_gb": 16` when an official page states the GPU memory
  needed. The quote must contain that number.
- `"weights": "open"` otherwise (most releases): `"params_b"` = the **total** parameters in billions (a mixture of
  experts needs ALL its experts in memory: 35 for a 35B-A3B model, not 3) and `"bits"` = the lowest precision the
  maker ships officially: `16` (BF16 / FP16 only), `8` (FP8 / INT8) or `4` (GGUF, AWQ, GPTQ, MLX 4-bit, NF4). The
  quote must give the parameter count, and for 8 or 4 some evidence quote must name that version (e.g. "GGUF
  quantized versions"). ClipForge estimates params × bits ÷ 8 × 1.2 (weights + working memory), rounded up, and
  labels it an estimate: 35B at 4-bit → 21 GB → fits 24 and 48 GB cards.
- Community quantisations don't count: only versions the maker publishes.
- His lines and the caption may say the computed figure and the card sizes with their unit ("a 24 GB card job",
  "my 8 GB laptop"); other numbers still need a quote.

**Evidence rules.** These are what make the post trustworthy:
- `evidence` is a **verbatim** sentence copied from the cited page (≤ 400 characters). Don't paraphrase it.
- Every number shown in a `value`, `label`, point, `clever.text` or `local` must appear in its own evidence quote.
  A rounded number with a unit counts when it is within 5 % of the quoted one: "1M" for "1,048,576", "35 billion"
  for "35B". Anything else is written as the page writes it ("$0.015", not "1.5¢"); "~3B" for "3.8B" is refused.
- Numbers in `headline`, `quote`, `why`, `hype_check.text`, page `aside`s, `exchange` lines and the caption must appear in some
  evidence quote (same rounding rule).
- The hype check is honest. Say what the maker only claims, what independent results exist (only if an official page
  links them), and what is missing (price, weights, availability).

**The poster block (optional, `poster`).** Your pick for the designed cover, plus the facts it needs. The app
recommends this layout first in Poster design (the user can still change it). Each fact row has `source` + a
verbatim `evidence` quote, and every number it shows must be in that quote.
```json
"poster": {"layout": "comparison", "hero": 1, "takeaway": "One short so-what line (≤ 90)",
           "compare": {"label": "What is compared (≤ 40)",
                       "before": {"label": "≤ 30", "value": "≤ 12", "source": 0, "evidence": "verbatim quote"},
                       "after":  {"label": "≤ 30", "value": "≤ 12", "source": 0, "evidence": "verbatim quote"}},
           "timeline": [{"year": "2024", "text": "≤ 60", "source": 0, "evidence": "verbatim quote"}]}
```
- `layout`: number, comparison, hardware, diagram, impact, timeline, quiz, bulletin, field or comic. Pick the one
  that makes the single most surprising fact readable at a glance; leave it out to let the app choose.
- `hero` (Release Watch): the index of the stat for Big Number. Without it the stat the headline names is used,
  else the first one. Pick the surprising stat, not just the size.
- `takeaway`: the line under the big number ("so what?"); numbers must be in some quote.
- `compare` unlocks Before and After (old vs new, total vs active, price before vs after). `timeline` (2-4 rows, in
  year order) unlocks Timeline. Only add them when an official page gives both sides or every date.

## The host: GPU Uncle

Same character every day; his face and what he holds change with the news. Write his lines in his voice:
- **Language: plain English, everywhere.** Headline, quote, asides, the exchange and the caption are English, never
  romanized Hindi (no "ab", "hai", "kya", "yaar"). `--check` refuses an item with Hinglish in it. (Daily Dose is the
  Hinglish series; Release Watch is not.)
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

## 5. Check

```bash
python -m app.social.release_watch --check data/release_watch/inbox/<id>.json
```

Fix every `error` and run the check again. Warnings are for you to judge.

## 6. Show the user the content to validate

When the check prints `ok`, run:

```bash
python -m app.social.release_watch --review data/release_watch/inbox/<id>.json
```

Show the user its output as it is: a table of every fact shown on the pages beside its verbatim official quote and
the page link, then the lines in GPU Uncle's voice (headline, his line, why, hype check, caption). Then ask:
- Claude Code: AskUserQuestion: "Approve" / "Change something" (they say what).
- Codex: ask and wait.

Apply each change in the item, run `--check` and `--review` again and show what changed. Repeat until they approve.
Then tell them it is ready to draw in Social → Release Watch. They draw it, look at it once more and post it
themselves; **Mark posted** adds it to the history.

Never post anywhere and never edit other files. The inbox item and `data/release_watch/shortlist.json` are the only
files you write.
