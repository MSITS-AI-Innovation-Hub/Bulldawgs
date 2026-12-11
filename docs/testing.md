# Testing and Validation

## Automated tests

| Suite | Command | Result at release |
|---|---|---|
| Python (pipeline, chat, runbook) | `pytest -q` | 367 passed, 1 skipped (needs a local retrieval package) |
| Frontend unit and component tests | `cd frontend && npm test` | 63 passed |
| Frontend lint and type-checked build | `npm run lint && npm run build` | Pass |
| Terraform | `terraform fmt -check -recursive infra` and `terraform validate` for each root | Pass |

CI (`.github/workflows/ci.yml`) runs all of these on every push and pull request. All tests use synthetic fixtures. A hygiene test checks that `.gitignore` keeps agency content and `.docx` files out of Git.

## Areas covered

- Pipeline: extraction (lists, tables, struck text, images), mapping, citation normalization, glossary rules, Word rendering and accessibility checks, the gap report and the combined manual.
- Chat: request validation, retrieval context, citation and quote verification, refusal, conflicting-source and insufficient-evidence paths, follow-up rewriting, history storage (moto), dictation session signing.
- Runbook: catalog, intake rounds, planner reading list, steps and law passes, code checks, assembly, editing (versions, conflicts, review status, final lock), rendering, budget limits and the API handler.
- Frontend: sign-in flow, chat, sources display, history, runbooks, export and accessibility behavior.

## Live validation (development deployment)

- `scripts/smoke_chat.py` and `scripts/runbook_api_check.py` exercise the deployed APIs end to end with a temporary user.
- `scripts/bedrock_retrieval_check.py` runs retrieval checks against the knowledge base and writes only counts and IDs to the console.
- Answer quality was reviewed against a private, source-backed question set, with expected statuses and required citations. The set and its results stay private because they quote agency material.
- Agency staff used the chat and runbook features and gave initial feedback. Formal validation with agency staff is a recommended next step.
