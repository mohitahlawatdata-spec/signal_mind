# Prompts

One file per task and version: `<task>.v<number>.md`, for example `triage.v1.md`. The tasks are in
`../catalog.py`. The highest number is used.

- Write instructions only. The gateway adds the rules about data sections, and sends the data itself
  in the message. Never paste source text here.
- Refer to data by its section name, for example "the `item` section".
- Make a new version for a change you want to compare. Keep the old file while its results matter.
- Every call records the version with a short fingerprint of the full text, for example
  `v1-1f0c9a7e`, so an edit to an existing file also shows.
