# The show and the input (read first, every stage)

**Another show?** Read `backend/data/experiments/<show>/show.md` for the show itself instead of the Teen Taal part
below; the input-file rules and ground rules here still apply.

**Teen Taal** (तीन ताल) is a weekly Hindi comedy podcast by Aaj Tak Radio, about 2-3 hours an episode. Three hosts:
- **Taau** (ताऊ, said on air as "कमलेश ताऊ"): the elder, rustic Haryanvi wit, life wisdom, stories from his village
  and family.
- **Sardar** (सरदार, said on air as "कुलदीप सरदार"; Whisper writes कुल्दीप/कुल्दीब). Opened E20 and read its
  letters.
- **Khancha** (खांचा / खानचा, said on air as "आसिफ़ खांचा"; Whisper writes असिफ/आसिफ). Talks of his Abbu, Ammi and
  brothers Adil, Arif, Suhel, Faizi. Listeners sometimes call him the "third" host.
Others sometimes join (a producer, a guest, "अतुल"). Who opens or reads letters may change between episodes.

The usual flow: an intro, then news and ideas the hosts riff on, full of jokes, digressions, folk tales, legends,
poetry (शेर), and the hosts' own memories. In the second half comes **listeners' letters** (चिट्ठियाँ) and **YouTube
comments**. A host reads each one aloud, then the hosts react. Letters often open with a greeting to the hosts ("ताऊ,
सरदार और खांचा को जय हो / प्रणाम") and end with a sign-off ("आपका…, <name>, <place> से"). Some are announced ("अगली
चिट्ठी है X की"), some are not.

## The input file: transcript.labeled.txt
One line per segment: `[h:mm:ss] Name: text`.
- **The text is machine-made (Whisper).** It is often misheard: wrong spellings, wrong words, English words in
  Devanagari, numbers mangled. Read it for meaning and fix it from context. Never trust a single odd word.
- **The Name is a HINT only.** It is the voice heard most in that segment, matched by a weak voice model. It is right
  most of the time for long monologues and often wrong in quick banter. `?` = unclear. Who is talking is better
  judged from content: hosts address each other by name ("ताऊ, आप…"), and a host reading a letter is "reading", not
  "telling". If the labels look systematically swapped (e.g. "Taau" telling Sardar's known family stories), say so
  in your output notes. Do not silently follow them.
- `[… N s not transcribed …]` = audio the transcriber skipped. Text may be missing there; say so if it matters.
- Whisper also cuts text INSIDE long lines (a line ends mid-sentence, sometimes on `�`, and the next starts 20 s
  later) with no mark. From stage 3 on, every item also has `claude/repaired/<id>.txt`: the same spans transcribed
  again from the audio, independently. Use both: take whichever is complete and makes sense, line by line.
- `## h:mm:ss possible letter start (rule-based hint)` = a boundary found by simple rules. Usually right; it can
  miss unannounced letters or split one letter in two.

## Ground rules for every stage
- Faithfulness: never invent events, quotes, names or numbers. Where the text is unclear, mark it [?].
- Listener privacy: a letter or comment writer is named as **first name + place** only ("Shubham from Champaran").
  A pen name ("Mahabali Langura", "Nishachar") is kept as it is. Hosts are named by show name (Taau, Sardar,
  Khancha); their real first names as said on air may appear in credits.
- Times are `h:mm:ss` (or `mm:ss` below an hour), copied from the line marks.
- Write files as UTF-8. Hindi in Devanagari.
