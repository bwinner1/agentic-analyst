"""Agentic import of CSV and Excel files into TimeNet (docs/import-plan.md, ADR 0003).

A model writes an Import plan; code runs it. `schema` holds the plan, `reading` reads the raw file,
`dry_run` applies the plan without writing and reports what fails, `convert` writes the TimeNet dataset.
"""
