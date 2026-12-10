# Daily Dose research (Claude Code and Codex)

Daily Dose is a daily Instagram carousel: light India news and fun facts, told by a desi cast (an anchor plus up to
three regulars) in Hinglish. Each post has its **own heading** (the day's news decides it) and one **format**. You
research and write ONE JSON item; the app checks it, shows each fact beside its quote for the user's approval, and
draws the pages (Social → Daily Dose). Never post anywhere.

## 1. Can I research today?

```bash
cd backend
python -m app.social.daily_dose --status    # next: research | post_waiting | done_today, the suggested format, the cast
python -m app.social.daily_dose --covered   # stories already posted (never repeat one)
python -m app.social.daily_dose --sources   # approved sources
```

Stop on `post_waiting` (something is drawn or queued but not posted) or `done_today`, unless the user says go ahead.
If the cast is empty, tell the user to pick it in Social → Daily Dose → Series settings first.

## 2. Sweep the day, then let the user pick

Look at **today and yesterday** (history: today's date in past years). Sweep every lane, every run:

| `lane` | What to look for | Where to look first |
|---|---|---|
| `news` | the day's big, non-political India news (launches, rules taking effect, records, infrastructure) | PIB releases, All India Radio News, then the news outlets |
| `sports` | results, records, a first for India, a quirky moment | BCCI, ICC, IPL, Olympics, SAI, ISL, Pro Kabaddi, Hockey India, BWF, FIDE |
| `trending` | what India is searching or laughing about (and why) | Google Trends India (a lead), then an outlet that explains it |
| `local` | city and state stories: metro lines, festivals, food, weather in a city, a viral local hero | news outlets, city / state official pages |
| `money` | UPI, cards, tax deadlines, interest rates, FASTag, prices that change for everyone | RBI, NPCI, Income Tax Dept, NHAI, PIB |
| `science` | ISRO, science records, nature and wildlife firsts | ISRO, PIB, news outlets |
| `weather` | monsoon, heatwave, cold wave, cyclone (useful, never alarmist) | IMD |
| `history` | on this day in India | Wikipedia "On this day" as a lead, then confirm the fact |
| `offbeat` | jugaad, a clever invention, a strange-but-true record | news outlets |

**Never** (the checker refuses these words, but choose stories that avoid them anyway): party politics and elections,
communal or religious conflict, caste, crime and its victims, mocking a named private person, health scares. Public
figures may appear in a fact (a minister opened a bridge), but the jokes are about the news, never the person.

**Formats** (`--status` suggests one by weekday; pick what suits the day's news):

| `format` | Shape | Panels |
|---|---|---|
| `scene` | Aaj Ka Scene: 2-4 light headlines of the day, a reaction each | 2-4 |
| `sach_jhooth` | Sach Ya Jhooth?: a strange claim, swipe for the answer (`claim`, `answer` true/false) | 1-3 |
| `numbers` | Desi Numbers: one striking official number, big (`number` ≤ 10, `number_label` ≤ 28) | 1-2 |
| `samjhao` | Nani Samjhaao: a new rule or deadline explained in 2-4 plain `steps` | 1 |
| `trending` | Trending Kyun Hai?: why something is trending, with one checked fact | 1-2 |
| `aaj_ke_din` | Aaj Ke Din: on this day in Indian history (`year`) | 1-3 |
| `jugaad` | Jugaad of the Week (weekly): one clever invention or local fix | 1 |
| `comic` | Dose Comic: a 2-3 page comic strip about one story, the cast talking it through; the fact shows in a "Sach baat" box (see "Dose Comic" below) | 2-3 pages |

Show the user one line per lane (what you found or "nothing today"), then ask which story and format (Claude Code:
one AskUserQuestion with up to 4 options, best first, marked "(Recommended)", each with format, lanes and a
one-line pitch; Codex: a numbered list with your recommendation, then wait).

**Leads to scan first** (`--sources` lists them): NDTV Offbeat, News18 Viral, the Times of India RSS directory (odd
news, city feeds), India Today trending, PIB's RSS and Google Trends India. A feed item is a lead: open the article
and quote one sentence from it (or better, from the official body it mentions).

**Satire is never a source.** The Fauxy, OpIndia's satire section, Faking News and The UnReal Times publish invented
news; the checker refuses them. Don't copy or retell their jokes either (they are the writers' own work, and much of
it is political). A widely shared fake can still become a *Sach Ya Jhooth?* claim, with the answer "jhooth" backed by
a real source that says what actually happened.

## 3. Sources

- Every fact must come from a page that matches `backend/app/social/daily_sources.json`: official bodies (PIB,
  ISRO, IMD, RBI, NPCI, Railways…), official sports bodies, established news outlets, and reference pages for
  history. Money, science and weather facts should come from the official body when it has a page.
- Open and read each page you cite. A search snippet, a social post, a meme page or another Instagram account is a
  lead, never a source.
- `evidence` = one exact sentence from that page, copied character for character (≤ 400). Quote one short sentence:
  never copy an article.

## 4. Write the item

`backend/data/daily_dose/inbox/<YYYY-MM-DD>-<slug>.json`:

```json
{
  "id": "2026-12-10-chand-chai-cricket",
  "format": "scene",
  "heading": "Chand, chai aur cricket",
  "intro": "Chalo, aaj ki dose shuru!",
  "researched_at": "2026-12-10",
  "researched_by": "claude-code",
  "panels": [
    {"lane": "science", "title": "Short headline of the story", "fact": "The fact in one plain sentence",
     "source": 0, "evidence": "exact sentence from the page",
     "lines": [{"who": "<cast id>", "line": "A Hinglish reaction", "reaction": "excited"}]}
  ],
  "sources": [{"url": "https://www.pib.gov.in/PressReleasePage.aspx?PRID=…", "title": "PIB: …"}],
  "caption": {"hook": "One line that makes people stop", "body": "2-3 short lines, facts only",
              "hashtags": ["#India", "#DailyDose"]}
}
```

| Field | Rules |
|---|---|
| `heading` | ≤ 44, the day's own heading (never the format name), Hinglish welcome |
| `intro` | optional, ≤ 90: the anchor's bubble on the cover |
| `panels[].title` / `fact` | ≤ 48 / ≤ 180; every number in them must be in that panel's `evidence` |
| `panels[].lines` | 0-2 per panel, `who` = a cast id from `--status`, `line` ≤ 90, `reaction` optional: excited, happy, shocked, sly, suspicious, unimpressed, confused, sleepy. The fun lives here: a reaction, a desi comparison, a gentle joke on the situation. Numbers in lines must appear in some quote |
| format fields | `claim` ≤ 120 + `answer` (sach_jhooth), `number` + `number_label` (numbers), `steps` 2-4 × ≤ 80 (samjhao), `year` (aaj_ke_din, must be in the quote) |
| `panels[].frames` (comic) | see "Dose Comic" below |
| `caption` | `hook` ≤ 125, `body` ≤ 600, ≤ 5 hashtags. The app adds the sources and "Characters are AI-generated." |

```bash
python -m app.social.daily_dose --check data/daily_dose/inbox/<id>.json    # until it prints ok
python -m app.social.daily_dose --review data/daily_dose/inbox/<id>.json   # show this to the user, as it is
```

Show the review and ask "Approve" / "Change something"; apply changes, check and review again until they approve.
Then say it is waiting in Social → Daily Dose. The inbox item is the only file you write.

**Several options at once** (when the user asks for options, e.g. "stories from the last 15 days"): write each as
its own inbox file (one id each, any mix of formats), check every one until `ok`, and skip the per-item AskUserQuestion:
the user reads them all in Social → Daily Dose, where each option shows its script (page by page, who says what,
with the character's picture), can swap a character (**Characters:** menu, any cast member), and is **Confirm**ed
before **Generate pages** draws it. Only a confirmed story is drawn; unconfirmed options stay for the next days or
are skipped. Stories older than 15 days are left out unless the format is about the past (Aaj Ke Din).

## Dose Comic (`format: "comic"`)

A comic strip about ONE story: 2-3 `panels`, and each panel is a PAGE (one image, no cover page). Write it like a
three-act joke: page 1 sets up the situation, the next page brings the checked fact, the last frame lands the
punchline. The joke lives in the characters' reactions and lines, never in an invented detail.

Each page has the usual `lane`, `title` (≤ 48, used to spot repeats), `source` and `evidence`, plus:

| Field | Rules |
|---|---|
| `fact` | ≤ 180, optional per page, but at least one page has it: drawn in a "Sach baat" box at the bottom. Its numbers must be in that page's `evidence` |
| `frames` | 2-3 per page, drawn top to bottom |
| `frames[].cast` | 1-3 `{who, reaction?, pose?}`: who appears, left to right. `reaction` as for lines; `pose` one of pointing, thumbs_up, arms_crossed, shrug, thinking, holding_card, waving, facepalm, celebrating, relaxed (drawn only when that character's pose is made, else standing) |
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

