# Data Notes

This repository does not include real data. Any included datasets are placeholder samples or illustrative only.

## What is included

| Item | Status |
|---|---|
| `template/master_template.yaml`, `chapter.schema.json` | Generic manual structure and schema |
| `template/authority_register.yaml` | **Synthetic.** "State Code Ann." and "State Admin. Code R." entries are fictional. Federal entries (2 CFR 200) are real public citations used as examples |
| `template/document_register.yaml`, `glossary.yaml`, `runbook_processes.yaml` | **Synthetic** fictional agency (divisions PE, IA, QA, CR; "Program A/B" processes) |
| `mappings/*.yaml` | **Synthetic** block ranges. They show the format only and do not match any real draft |
| `tests/` | Synthetic text and fixtures generated at test time |
| `frontend/src/mock.ts` | Fictional demo content for demo mode |

## What is excluded

- Agency procedure drafts, extracted blocks, standardized chapters and Word outputs
- Collected law texts and their catalogs, retrieval packages and evaluation answer keys
- Chat history, runbooks and logs
- Account identifiers, endpoints, Cognito IDs, Terraform state and variable files

These belong in the gitignored `content/` folder locally, and in a private S3 bucket in the sandbox account.

## Schemas you need to supply

- **Drafts:** `.docx` files named as in `pi_standardize/cli.py` (`SOURCES`).
- **Mappings:** `sections` (template section → block ranges), `processes` (fields → block ranges, `not_applicable`, or `{ref: <shared step>}`), plus optional `shared_steps`, `step_roles`, `extras` and `exclude`.
- **Law-text catalog** (`source-catalog.json`): `downloaded_documents[]` with `id`, `citation`, `source_url`, `text_file`, `text_sha256`, `retrieved_at_utc`, and optional `exclude_from_retrieval`.
- **Retrieval package:** produced by `scripts/prepare_retrieval.py`. It contains Markdown files with `.metadata.json` sidecars and a manifest.
