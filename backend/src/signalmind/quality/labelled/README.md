# The labelled set

326 real items published from 5 to 25 October 2026. By today's answers in `rules.json`, 5
are not news. The rest are about 216 events, so 105 of them are repeats.

| File           | What is there                                                                           |
| -------------- | --------------------------------------------------------------------------------------- |
| `items.jsonl`  | The items: source, address, title, time and text, one on each line                      |
| `labels.json`  | Which event each item is about, and which events are relevant to which reader           |
| `rules.json`   | The unclear cases, as yes-or-no questions. An answer settles every item with that label |
| `readers.json` | Three invented readers. None is a real person, company or project                       |

## How it was labelled

- **Same event.** For advisories, the two databases say themselves which of their entries are the same. For
  the rest, we read the items.
- **Relevant.** We read each item and asked whether it could change something for the reader's project.
- **Off topic.** Posts that tell nobody anything new about a tool.
- An unclear case names its rule in place of an answer: `"inference": "feature"`, or `same_if` for an event
  that is the same as another if the rule says so. `off_topic` always names one. To change a decision, change
  `answer` in `rules.json`. The next run then uses other labels, and says that its scores cannot be compared
  with older ones.

## What it cannot tell

- Nearly three quarters of it is security advisories, because their terms are clear and they repeat each other. It has
  no company news and no research papers, so scores on it say little about those.
- A pair of advisories often shares its wording. News reports of one event differ more, and are harder to merge.

## Sources and licences

These licences cover the texts, not our terms for the rest of this repository. Each item links to its original.

| Source                             | Items | Licence |
| ---------------------------------- | ----- | ------- |
| [GitHub Advisory Database](https://github.com/github/advisory-database) | 118 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), GitHub |
| [Python Packaging Advisory Database](https://github.com/pypa/advisory-database) | 121 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), its contributors |
| [OpenTelemetry blog](https://github.com/open-telemetry/opentelemetry.io) | 10 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), The OpenTelemetry Authors |
| [Kubernetes blog](https://github.com/kubernetes/website) | 3 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), The Kubernetes Authors |
| [DuckDB blog](https://github.com/duckdb/duckdb-web) | 7 | [MIT](licences/MIT-DuckDB-Foundation.txt) |
| [Anthropic Python SDK](https://github.com/anthropics/anthropic-sdk-python) | 11 | [Apache 2.0](licences/Apache-2.0-Anthropic.txt) from 2.0.0, [MIT](licences/MIT-Anthropic.txt) before |
| [Anthropic TypeScript SDK](https://github.com/anthropics/anthropic-sdk-typescript) | 11 | [Apache 2.0](licences/Apache-2.0-Anthropic.txt) from 1.0.0, [MIT](licences/MIT-Anthropic.txt) before |
| [OpenAI Python SDK](https://github.com/openai/openai-python) | 17 | [Apache 2.0](licences/Apache-2.0-OpenAI.txt) |
| [OpenAI Node SDK](https://github.com/openai/openai-node) | 17 | [Apache 2.0](licences/Apache-2.0-OpenAI.txt) |
| [Google Gen AI Python SDK](https://github.com/googleapis/python-genai) | 6 | [Apache 2.0](licences/Apache-2.0-Google.txt) |
| [Mistral Python SDK](https://github.com/mistralai/client-python) | 5 | [Apache 2.0](licences/Apache-2.0-Mistral-AI.txt) |

We changed the texts: long ones are cut after about 4,000 to 5,000 characters, page markup and links to single
commits are removed, and advisories start with a line about the affected packages, taken from their own record.
Entries without a title have a plain one, email addresses are replaced by "[address removed]", and a changelog
entry, which has only a date, is given noon in UTC. The shared CVE numbers are left out of the advisories'
records, since they would give the answer away.
