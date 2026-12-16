# Daily Dose research (Claude Code and Codex)

Daily Dose is a daily Instagram carousel: Indian current affairs, politics and fun facts, told by a desi cast (1-2 characters a post, at most
3, rotating) in Hinglish. Each post has its **own heading** (the day's news decides it) and one **format**. You
research and write ONE JSON item; the app checks it, shows each fact beside its quote for the user's approval, and
draws the pages (Social → Daily Dose). Never post anywhere.

## 1. Can I research today?

```bash
cd backend
python -m app.social.daily_dose --status    # next: research | post_waiting | done_today, the suggested format, the cast
python -m app.social.daily_dose --covered   # stories already posted (never repeat one)
python -m app.social.daily_dose --sources   # approved sources
python -m app.social.daily_dose --leads     # last 36 h of headlines from every RSS lead, fetched from THIS machine
python -m app.social.daily_dose --read URL  # one article's text, fetched from this machine (when WebFetch is blocked)
```

Stop on `post_waiting` (something is drawn or queued but not posted) or `done_today`, unless the user says go ahead.
If the cast is empty, tell the user to pick it in Social → Daily Dose → Series settings first.

The requested daily **scan only** is standing permission to research through either queue status.
Report the status, leave the queue alone, and stop after the numbered shortlist. For ordinary drafting
keep the queue gate above. Read the previous seven reports in backend/data/daily_dose/scans when available.
Skip repeated stories and inbox items unless a genuinely different development changes the payoff.

## 2. Sweep the day, then let the user pick

**Focus keywords first.** The user can name a few subjects: words after the command (`/daily-dose ISRO, Kohli`,
"do today's Daily Dose about UPI and monsoon") and the saved list `--status` prints as `focus keywords:`. Use
both. Search each keyword for today and yesterday first (news recency: the newest solid story wins), and lead
the shortlist with the best keyword stories that pass every rule below. A keyword with no fresh, citable story
gets "nothing today" in its line. Fill the rest of the shortlist from the lane sweep. With no keywords, the
sweep alone decides.

**Search all five channel themes after focus keywords.** Read the search phrases and starting desks
from `--sources` on every run. Combine them with place names, using Hindi and English and regional terms
where useful. Include a smaller city or rural district and rotate states across reports. Start the sweep from `--leads`:
it reads every RSS lead from this machine, where Indian sites do not block the request (News18 and others refuse the
agent's own fetcher), and marks each headline with the approved publisher it links to. Google News leads are leads
only: find the story on the outlet's own site. A headline is never a source. If WebFetch is blocked on an article,
`--read URL` prints its text so its exact sentence can be quoted. If a feed fails,
try its section or search the approved publisher directly. Verify on an individual article or official record.

| Theme | What earns a place |
|---|---|
| India Ka Jugaad | An everyday constraint and an ingenious workaround you can show in one frame |
| Yeh Bhi Hota Hai? | An improbable incident with a checkable detail, like a GPS heart traced on foot |
| Sarkari Twist | A rule or procedure with an unexpected real consequence. Verify its status and who it affects |
| Mohalle Ki Breaking News | A neighbourhood detail that makes the location essential to the story |
| Desi Logic | A recognisable habit with a specific twist, like a cinema audience doing the dubbing |

Themes describe why someone would share it. Lanes describe where to search. Formats describe how to tell it.
One search can cover multiple lanes and themes. Label each pick with one primary theme. Reject candidates
that fit none. Among verified stories that pass the three checks below, rank by the strongest surprising
detail, visual potential and story-specific payoff. Break ties in favour of fresher stories, themes and
regions missing from recent reports. Never force one pick per theme. Give a compact coverage line listing
any themes without a qualifying lead. Keep the numbered shortlist to four total.

Look at **today and yesterday** (history: today's date in past years). Sweep every lane, every run:

| `lane` | What to look for | Where to look first |
|---|---|---|
| `news` | the day's major developments in India (launches, rules taking effect, records, infrastructure) | PIB releases, All India Radio News, then the news outlets |
| `politics` | Parliament, state assemblies, policy decisions, elections and results, and what changes for people | primary records when available from approved sources, then established reporting (e.g. PTI, Indian Express, The Hindu, Reuters) |
| `sports` | results, records, a first for India, a quirky moment | BCCI, ICC, IPL, Olympics, SAI, ISL, Pro Kabaddi, Hockey India, BWF, FIDE |
| `trending` | what India is searching or laughing about (and why) | Google Trends India (a lead), then an outlet that explains it |
| `local` | city and state stories: metro lines, festivals, food, weather in a city, a viral local hero | news outlets, city / state official pages |
| `money` | UPI, cards, tax deadlines, interest rates, FASTag, prices that change for everyone | RBI, NPCI, Income Tax Dept, NHAI, PIB |
| `science` | ISRO, science records, nature and wildlife firsts | ISRO, PIB, news outlets |
| `weather` | monsoon, heatwave, cold wave, cyclone (useful, never alarmist) | IMD |
| `history` | on this day in India | Wikipedia "On this day" as a lead, then confirm the fact |
| `offbeat` | jugaad, a clever invention, a strange-but-true record | news outlets |

### #someofithappensonlyinindia

Exclude birthdays, anniversaries, commemorations and generic calendar events. Pass on routine launches,
results, openings and celebrity updates. Look for a specific Indian scene with an unexpected turn, even
in policy or sports. Search smaller cities and different states, using regional phrases as leads.
A story must survive removing the famous name and the date. Check all three before shortlisting:

- What did you expect, and what actually happened? Verify the twist on an approved article page.
- What could a character draw or act out in one frame? Think of a specific object or interaction.
- Can the cast land a short Hinglish line that would make no sense on an unrelated story?

Prefer fresh, geographically varied stories. Show publication and actual event dates separately when
different. Label jokes as original ideas, never as quotes. Include a source link, format and hook for each
pick. Give one line per lane even when nothing qualifies. Up to four picks, zero is fine. Never fill slots
with stale viral clips, generic news or invented details.

For politics, make the hook the decision, result, or practical consequence. Give the event date when it matters.
Distinguish a proposal, an announcement, a decision and a rule taking effect. Attribute disputed claims and use
the latest verified status. The user decides whether to confirm the story.

**Never:** communal or religious conflict, caste, crime and its victims, mocking a named private person, health
scares. Keep cast jokes about the situation.

**Formats** (`--status` suggests one by weekday; pick what suits the day's news):

| `format` | Shape | Panels |
|---|---|---|
| `scene` | Aaj Ka Scene: 1-3 light headlines of the day, a reaction each | 1-3 |
| `sach_jhooth` | Sach Ya Jhooth?: a strange claim, swipe for the answer (`claim`, `answer` true/false) | 1-3 |
| `numbers` | Desi Numbers: one striking official number, big (`number` ≤ 10, `number_label` ≤ 28) | 1-2 |
| `samjhao` | Nani Samjhaao: a new rule or deadline explained in 2-4 plain `steps` | 1 |
| `trending` | Trending Kyun Hai?: why something is trending, with one checked fact | 1-2 |
| `aaj_ke_din` | Aaj Ke Din: on this day in Indian history (`year`) | 1-2 |
| `jugaad` | Jugaad of the Week (weekly): one clever invention or local fix | 1 |
| `comic` | Dose Comic: a 1-3 page comic strip about one story, the cast talking it through; the fact shows in a "Sach baat" box (see prompts/write.md) | 1-3 pages |

Show the user one line per keyword, then one per lane (what you found or "nothing today"), then ask which story and format (Claude Code:
one AskUserQuestion with up to 4 options, best first, marked "(Recommended)", each with format, lanes and a
one-line pitch; Codex: a numbered list with your recommendation, then wait).

Use the current `--sources` output for lead URLs and fallbacks. A lead or search result alone cannot
support a fact. For Sarkari Twist prefer the actual circular, order or official release.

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

## 4. Write the item, check its appeal, show it

The writing prompt and the appeal rubric live in their own files, so they can be read and improved in the app
(Social → Daily Dose → Series settings → Prompts):

- [`docs/daily-dose/prompts/write.md`](daily-dose/prompts/write.md): how to write the item (fields, the Dose Comic,
  the Instagram appeal rules, characters and pages). **Read it before writing.**
- [`docs/daily-dose/prompts/appeal.md`](daily-dose/prompts/appeal.md): the skeptical editor's rubric. The local
  model's "Check Instagram appeal" in the app uses the same file.

```bash
python -m app.social.daily_dose --check data/daily_dose/inbox/<id>.json    # until it prints ok
# review your own draft against appeal.md, revise (at most 2 rounds), save the result in the item's `editorial`
python -m app.social.daily_dose --review data/daily_dose/inbox/<id>.json   # show this to the user, as it is
```

On `pick_another_story`, go back to the shortlist instead. Show the review (it ends with your appeal verdict) and
ask "Approve" / "Change something"; apply changes, check, review the appeal and `--review` again until they approve.

**Look of the post.** Then run `python -m app.social.daily_dose --layouts data/daily_dose/inbox/<id>.json`: it lists
the cover layouts this item's material fits (best first, Classic always) and whether one image is possible. Ask with
one AskUserQuestion (up to 4 options: the first 3 layouts it lists, "(Recommended)" on the first, and Classic), and
when it says a single image is possible, a second question: "One image" (the story page carries the heading, no
cover) or "Cover + page". Save the answers in the item's `poster` block (`"layout": "<id>"`, `"single": true`) and
run `--check` again. Generate pages draws with that pick; Poster design → Compare layouts in the app can still change
it before drawing.

Then say it is waiting in Social → Daily Dose. The inbox item is the only file you write.

**Several options at once** (when the user asks for options, e.g. "stories from the last 15 days"): write each as
its own inbox file (one id each, any mix of formats), check every one until `ok`, review each against appeal.md (saved as its `editorial`), and skip the per-item AskUserQuestion:
the user reads them all in Social → Daily Dose, where each option shows its script (page by page, who says what,
with the character's picture), can swap or remove a character and edit a line, and is **Confirm**ed
before **Generate pages** draws it. Only a confirmed story is drawn; unconfirmed options stay for the next days or
are skipped. Stories older than 15 days are left out unless the format is about the past (Aaj Ke Din).

## Local scheduled scan

The user timer `clipforge-daily-dose.timer` starts `scripts/daily-dose-scan.sh` at 08:00 IST,
catching up when the WSL user manager resumes. Reports go to `backend/data/daily_dose/scans/YYYY-MM-DD.md`.
One read-only Codex CLI run uses the signed-in account and live web search. A nonempty report prevents a
repeat that day. Check failures with `journalctl --user -u clipforge-daily-dose.service`.
Pause with `systemctl --user disable --now clipforge-daily-dose.timer`.
