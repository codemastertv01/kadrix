# Ready designs

Every `*.json` file in this folder (and its sub-folders) is one design. The app
(“Ready designs” section, Cover Studio templates, element palette) and the
design guide (`/montaj_20.html`) read them automatically: add a file and
reload the page. No restart needed.

* `shorts/` — 9:16 designs (`"kind": "short"`)
* `long/` — 16:9 designs (`"kind": "long"`)
* `custom/` — written by the app: **Save current as design** and **Import**

The easiest way to make a new one: set everything up in the app, press
**Save current as design**, or download any design (⤓), edit the JSON and import it.

## Fields

| field | meaning |
|---|---|
| `id` | unique id (letters, digits, `-`, `_`) |
| `kind` | `short` or `long` |
| `order` | position in the list |
| `name`, `for` | title and “what it is for” |
| `star` | marks the universal pick |
| `accent` | accent color (current word, `*stars*`) |
| `scene` | 3 colors for the placeholder background |
| `subject` | optional: where the face/subject sits in the placeholder, `{"yt": [x, y, w, h], "vertical": [...]}` (fractions) |
| `settings` | `formats`, `quality`, `pack`, `look`, `transitions`, `link`, `pace`, `sfx`, `punch`, `grain`, `letterbox`, `fit`, `fps`, `tighten`, `max_tempo`, `music_volume`, `beat_sync`, `progress`, `logo_pos` |
| `subtitles` | `template` + any subtitle field (`font`, `size`, `box`, `word_fx`, `position`, …) |
| `elements` | hooks / CTA: the same fields as an element in the app, plus `name`, `role` (`hook`, `subscribe`, `like`, …) and `preset` |
| `cover` | `main` (`vertical` / `yt`), `intro`, `thumb_text`, `frame_hint`, `why`, and a `{bg, layers}` cover for `vertical` and/or `yt` |
| `tips` | short tips shown with the design |
