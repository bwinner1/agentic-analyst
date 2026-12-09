# The model writes an Import plan, code runs it

Time-series data often arrives as CSV and Excel files in many shapes: metadata rows above the header, several frequencies stacked in one column, `-200` meaning missing, transactions instead of a series. To use such a file in TimeNet, it must become Records and Signals. A connector per file is too slow for one client file, and asking the person importing to describe the mapping is the slow part we want to remove. So a language model reads a Profile of the file and writes an Import plan: a typed, declarative description of which rows to read, which column holds the time and in what format, which columns become Signals, what marks a missing value and how transactions are summed. Code then does a Dry run of the plan on the file, sends what fails back to the model, puts Clarifications to the person importing, and writes the dataset to a local TimeNet registry only after they approve the preview. The model never sees the whole file, never writes code and never changes a value.

## Considered Options

- **The model writes pandas code that we run.** Rejected: it handles any layout, but the code cannot be checked before it runs, needs a sandbox, and is different on every run, so no test covers it.
- **The person importing fills in the mapping.** Rejected as the main path: it is the work we want to remove, and it needs knowledge (date formats, missing-value markers, which columns are totals) that the person importing often does not have. Kept for what only they know: the Intent, and the answers to Clarifications.
- **A TimeNet connector per file.** Kept for public, reusable datasets, where pinned sources and licences matter. Too slow for a client's one-off file, and private data does not belong in a public registry.

## Consequences

- The Import plan is a Pydantic model. Every backend (Claude, a model on OpenRouter, a local model) must return a plan that validates, or the import stops. This guarantees the plan's form, not that it is right; the Dry run checks it against the file.
- One schema has to work for Claude's structured outputs and for OpenAI-compatible servers, so it has every field required (null when absent), closed choice lists, no nesting and no length or range limits; our own validators enforce those.
- What the schema can express is what can be imported. A layout it cannot express, such as months across the columns in the Census retail workbook, needs a schema change, not a prompt change.
- The evaluation scores each plan against an Expected plan the model never sees. The model gets only the file and the Intent.
- TimeNet needs Python 3.11 or later, so the importer is an optional extra (`pip install -e '.[importer]'`) and the rest of the project still runs on 3.10.
