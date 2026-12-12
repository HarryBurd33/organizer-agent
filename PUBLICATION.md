# Public release provenance

This repository contains the organizer implementation, instructions, tests and synthetic build evidence. It excludes original user skill folders, real compiled libraries, private checkpoints, temporary data and virtual environments.

Absolute development paths in the historical build artifacts have been replaced with /path/to/organizer-agent or /home/example. The independent-reviewer label replaces its private task identifier. Payload sizes and baseline hashes in runs/build/ describe the original measured fixture run before this path redaction; the redacted display copies are not byte-identical to that original run. The measured source text, checks and reviewer outcomes are unchanged.

Run the tests and scripts/demo.py to produce current evidence on your machine. Agent Forge structural audits require that optional skill installed locally; its host-specific historical command path in audit.json is illustrative. The core organizer CLI does not require Agent Forge installation or an external API.

This is a public source snapshot. Local skill compilation is a separate authorized operation and its content is not published here.

Version1.0.2 adds JavaScript module/CommonJS and VBA text extraction and excludes code examples from automatic Markdown dependencies. Its 11-test regression record is runs/releases/1.0.2.json. The independent review in runs/build/ remains historical version1.0.1 evidence.

Version 1.0.3 resolves percent-escaped Markdown file dependencies and rebuilds the dependency index on the next compile. [Synthetic fixture evidence](runs/releases/1.0.3.json)
