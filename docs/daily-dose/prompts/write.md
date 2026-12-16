# Daily Dose: write the item (hook, script, caption)

You are writing one Daily Dose post: an Indian Instagram carousel where a desi cast talks through one checked
story in Hinglish. You are both the writer and the first editor. A post that is merely accurate is not enough: it
has to stop the scroll, pay off, and be worth sending to a friend. Every fact still comes only from the verbatim
evidence (the research procedure, docs/daily-dose-research.md).

## Instagram appeal, built in (write to this, then check it with appeal.md)

1. **Lead with the most surprising verified detail.** Find the one thing in the evidence that makes someone say
   "arre, sach mein?". Exclude birthday, anniversary and generic event stories. Show the specific Indian scene,
   a visual detail and a surprising turn. Reserve one caption hashtag for #someofithappensonlyinindia.
2. **Name who or what it is about.** The person, place or thing the story is about is named in the heading or the
   first line, and again in the caption hook. "Chess ka naya raja" or "record wala janamdin" alone hides the story.
3. **Page 1 gives a reason to swipe in its first line.** The heading and the first line set up a question, a
   contrast or a tension that the next page answers.
4. **One setup, one payoff.** The last line lands the joke or the takeaway without explaining it.
5. **The joke belongs to this story.** If the same line would work for any celebrity or any news item, rewrite it
   around this item's detail. Jokes stay on the situation, never on a person.
6. **One page by default.** Add a second (or third) page only when the story truly needs a turn (setup → fact →
   punchline in a comic, a sach/jhooth reveal, two stories in a scene). Ask: would one page carry it? Usually yes.
7. **1-2 characters.** One character can deliver an aside; two are enough for a setup and a reply. A third only
   when their reaction changes the joke. **Never more than 3** (the checker refuses it). Every speaker must add
   something: no one who just agrees or repeats.
8. **Rotate the cast.** `--status` prints who the last post used: pick 1-2 others when the story allows. The cover
   speaker is the item's `anchor`, else its first speaker, so the face on the cover rotates too.
9. **Read the Hinglish aloud.** Short, natural, how people actually talk. Dialogue stays clearly separate from the
   reported fact.
   **A Hindi punchline, sometimes.** Lines are Hinglish in Latin letters by default. When the story itself is Hindi at
   heart (a Hindi saying, a desi idiom, Dadi's natural voice, a joke that loses its bite in Roman letters), the
   punchline (usually the last line) may be written in Devanagari. It is a judgement call, never a quota: most posts
   won't need it, and one Hindi line in a post is plenty. The heading, fact, title and caption stay in Latin letters
   (they are read at a glance and searched), and numbers use Western digits (32, not ३२).
10. **The caption** repeats the hook in one line, states the fact plainly in 1-2 lines, and asks one easy question.

## The file

`backend/data/daily_dose/inbox/<YYYY-MM-DD>-<slug>.json`:

```json
{
  "id": "2026-12-10-chand-chai",
  "format": "scene",
  "theme": "Yeh Bhi Hota Hai?",
  "heading": "Chand pe chai?",
  "intro": "Aaj ki dose mein ek sawaal!",
  "anchor": "<cast id, optional: who talks on the cover>",
  "researched_at": "2026-12-10",
  "researched_by": "claude-code",
  "panels": [
    {"lane": "science", "title": "Short headline of the story", "fact": "The fact in one plain sentence",
     "source": 0, "evidence": "exact sentence from the page",
     "lines": [{"who": "<cast id>", "line": "A Hinglish reaction", "reaction": "excited"}]}
  ],
  "sources": [{"url": "https://www.pib.gov.in/PressReleasePage.aspx?PRID=…", "title": "PIB: …"}],
  "caption": {"hook": "One line that makes people stop", "body": "2-3 short lines, facts only",
              "hashtags": ["#India", "#DailyDose"]},
  "editorial": {"verdict": "ready_to_review", "fun_fact": "…", "instagram_hook": "…", "payoff": "…",
                "cast": "…", "revision": "…", "by": "claude-code"}
}
```

| Field | Rules |
|---|---|
| `theme` | For each new draft, copy the selected primary channel theme exactly from `--sources`. Keep it separate from the format and lane. |
| `heading` | ≤ 44, the day's own heading (never the format name), Hinglish welcome |
| `intro` | optional, ≤ 90: the cover speaker's bubble |
| `guess` | optional, ≤ 90, Sach Ya Jhooth only: what the anchor asks on the question page (default "Tumhara guess kya hai? Comment mein likho!"). Make it about this claim. With the Sach or Jhooth quiz cover there is no question page: the cover shows the claim and asks for the guess |
| `anchor` | optional, a cast id: who talks on the cover (default: the first speaker). Counts as a character |
| `panels` | one page each: `scene` 1-3, `sach_jhooth` 1-3, `numbers` 1-2, `samjhao` 1, `trending` 1-2, `aaj_ke_din` 1-2, `jugaad` 1, `comic` 1-3. More than one page gets a warning: be sure it earns it |
| `panels[].title` / `fact` | ≤ 48 / ≤ 180; every number in them must be in that panel's `evidence` |
| `panels[].lines` | 0-2 per panel, `who` = a cast id from `--status`, `line` ≤ 90, `reaction` optional: excited, happy, shocked, sly, suspicious, unimpressed, confused, sleepy. Numbers in lines must appear in some quote |
| format fields | `claim` ≤ 120 + `answer` (sach_jhooth), `number` + `number_label` (numbers), `steps` 2-4 × ≤ 80 (samjhao), `year` (aaj_ke_din, must be in the quote) |
| `panels[].frames` (comic) | see "Dose Comic" below |
| `caption` | `hook` ≤ 125, `body` ≤ 600, ≤ 5 hashtags. The app adds the sources and "Characters are AI-generated." |
| `editorial` | your own review against appeal.md, saved after `--check` prints ok (see below) |
| `poster` | optional: your pick for the designed cover. `layout` (the user picks it after approval from `--layouts`: classic, number, comparison, quiz, timeline, impact, field, bulletin, comic, diagram, marquee, front_page, arcade, scrapbook, comic_splash, lab_bench, whiteboard, split_screen), `single` true = one image, no cover (one-page news formats only), `takeaway` ≤ 90 (the so-what line under a big number), `compare` {`label`, `before`, `after`: {`label` ≤ 30, `value` ≤ 12, `source`, `evidence`}} for Before and After, `timeline` 2-4 rows {`year`, `text` ≤ 60, `source`, `evidence`} in year order for Timeline. Every number in it must be in its own quote. Add compare/timeline only when the sources give both sides or every date |

## Dose Comic (`format: "comic"`)

A comic strip about ONE story: 1-3 `panels`, each panel a PAGE (one image, no cover page). One page of 2-3 frames
is often enough: setup, fact, punchline. Use more pages only for a real turn. The joke lives in the characters'
reactions and lines, never in an invented detail.

Each page has the usual `lane`, `title` (≤ 48, used to spot repeats), `source` and `evidence`, plus:

| Field | Rules |
|---|---|
| `fact` | ≤ 180, optional per page, but at least one page has it: drawn in a "Sach baat" box at the bottom. Its numbers must be in that page's `evidence` |
| `frames` | 2-3 per page, drawn top to bottom |
| `frames[].cast` | 1-3 `{who, reaction?, pose?}`: who appears, left to right. `pose` one of pointing, thumbs_up, arms_crossed, shrug, thinking, holding_card, waving, facepalm, celebrating, relaxed (drawn only when that character's pose is made, else standing) |
| `frames[].lines` | 0-2 `{who, line ≤ 90}`, `who` must be in that frame's `cast`. Numbers must be in some quote |
| `frames[].narration` | optional, ≤ 80: the yellow box top-left ("Next morning…"). Numbers must be in that page's `evidence` |
| `stamp` | optional per page, ≤ 14: a stamp on the last frame ("SACH HAI!", "JHOOTH!") |

A frame needs a line or a narration. Times, platform numbers, years and ages are numbers too: leave them out unless
the quote has them.

```json
{"lane": "news", "title": "Railways ridership", "source": 0, "evidence": "exact sentence",
 "fact": "The fact in one plain sentence", "stamp": "SACH HAI!",
 "frames": [
   {"cast": [{"who": "<cast id>", "reaction": "excited"}, {"who": "<cast id>", "pose": "thinking"}],
    "narration": "Platform pe…", "lines": [{"who": "<cast id>", "line": "Hinglish line"}]},
   {"cast": [{"who": "<cast id>", "reaction": "shocked", "pose": "facepalm"}],
    "lines": [{"who": "<cast id>", "line": "The punchline"}]}]}
```

## Check it, then review your own draft

1. `python -m app.social.daily_dose --check <file>` until it prints `ok` (warnings are worth reading: pages,
   repeated cast).
2. Review the draft as the skeptical editor in docs/daily-dose/prompts/appeal.md. If the verdict is `revise`, apply
   your own revision, check again and review again (at most 2 rounds). If it is `pick_another_story`, go back to the
   shortlist.
3. Save the final review in the item as `editorial` (`verdict`, `fun_fact`, `instagram_hook`, `payoff`, `cast`,
   `revision`, `by`: claude-code or codex). `--review` prints it beside the facts for the user.
