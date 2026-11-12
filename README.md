# Organizer agent

A manual Codex workflow that builds a source-faithful local reference library and retrieves small, relevant sections. Original files stay intact. Related material lives in topic Markdown files with tables of contents, while a separate local search index keeps whole compilations out of routine tool responses.

Start in Codex with: **“Read AGENT.md and follow PLAYBOOK.md to organize these folders: [exact paths].”** Run from the cloned repository directory. Real source folders are supplied in your own local configuration.

To set up the tools on macOS/Linux, run `python3 -m venv .venv` then `.venv/bin/python -m pip install -r requirements.txt`. Python 3.10+ is required. No API account or paid inference is needed by the command-line tools.

Copy organizer.example.json to organizer.json and populate the allowed source roots. Add coherent topic rules after bounded previews; files without an unambiguous rule stay in an unresolved topic. Keep the library output separate. Then:

```sh
.venv/bin/python organizer.py --config organizer.json inventory
.venv/bin/python organizer.py --config organizer.json compile
.venv/bin/python organizer.py --config organizer.json validate
.venv/bin/python organizer.py --config organizer.json search "specific task terms" --max-chars 1800
.venv/bin/python organizer.py --config organizer.json read RETURNED_SECTION_ID --generation RETURNED_GENERATION --max-chars 3000
```

Follow CONSUMER.md for pagination and dependencies; docs/TOOLS.md defines all arguments, limits, statuses and errors. The tables of contents aid human navigation; the reader's full-response limit controls what is returned to a model. Limits are characters, not token claims.

Test safely without your files:

```sh
.venv/bin/python -m unittest discover -v
.venv/bin/python scripts/demo.py --output scratch/my-demo
```

See runs/build/ for the shipped fixture results, response measurements and independent review. DOCX/PDF extraction retains text under documented limitations; scanned PDFs and media need additional extractors. Instructions in source files are inert data. Skill/code copies are references, not replacement installations. This package has no schedule, watcher, cloud deployment or automatic deletion.

Published fixture evidence has local paths redacted; see PUBLICATION.md. Your source files, generated libraries and local configs are never part of this public snapshot.
