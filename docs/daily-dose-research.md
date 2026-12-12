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
```

Stop on `post_waiting` (something is drawn or queued but not posted) or `done_today`, unless the user says go ahead.
If the cast is empty, tell the user to pick it in Social → Daily Dose → Series settings first.

## 2. Sweep the day, then let the user pick

**Focus keywords first.** The user can name a few subjects: words after the command (`/daily-dose ISRO, Kohli`,
"do today's Daily Dose about UPI and monsoon") and the saved list `--status` prints as `focus keywords:`. Use
both. Search each keyword for today and yesterday first (news recency: the newest solid story wins), and lead
the shortlist with the best keyword stories that pass every rule below. A keyword with no fresh, citable story
gets "nothing today" in its line. Fill the rest of the shortlist from the lane sweep. With no keywords, the
sweep alone decides.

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

Lead with fresh developments that affect people's lives. For a shortlist or batch, use a majority of current
stories when the evidence supports it. Mix politics or policy with other lanes such as local, money, science,
sports or offbeat. Put a strong current-affairs option first. Offer at most one celebrity or birthday-led story
in a shortlist, and use it only if the verified detail can carry the post. If a lane has no solid story, say so.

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
Then say it is waiting in Social → Daily Dose. The inbox item is the only file you write.

**Several options at once** (when the user asks for options, e.g. "stories from the last 15 days"): write each as
its own inbox file (one id each, any mix of formats), check every one until `ok`, review each against appeal.md (saved as its `editorial`), and skip the per-item AskUserQuestion:
the user reads them all in Social → Daily Dose, where each option shows its script (page by page, who says what,
with the character's picture), can swap or remove a character and edit a line, and is **Confirm**ed
before **Generate pages** draws it. Only a confirmed story is drawn; unconfirmed options stay for the next days or
are skipped. Stories older than 15 days are left out unless the format is about the past (Aaj Ke Din).
