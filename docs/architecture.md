# Architecture

![Architecture diagram](images/architecture.png)

Diagram source: [images/architecture.html](images/architecture.html) (render it with a headless browser to update the PNG).

## Components

| Component | Code | AWS services |
|---|---|---|
| Web app | `frontend/` | Hosted separately (for example AWS Amplify); Cognito for sign-in |
| Chat API | `chat_service/` | API Gateway HTTP API with a Cognito JWT authorizer, Lambda (Python 3.12), Bedrock Knowledge Bases, Bedrock Guardrails, Claude Sonnet 4.6 through a US inference profile, DynamoDB (history), Transcribe (dictation) |
| Runbook API | `runbook_service/` | API Gateway HTTP API (same Cognito pool), Lambda, S3 (runs and Word files), DynamoDB (usage limits, records and versions) |
| Standardization pipeline | `pi_standardize/` | Runs locally; output goes to the content bucket |
| Retrieval package | `scripts/prepare_retrieval.py`, `upload_retrieval.py`, `bedrock_ingest.py`, `build_runbook_index.py` | S3 prefixes `retrieval/dev/manual/` and `retrieval/dev/authority/`, which are synced into the knowledge base |

## Data flow

1. **Standardize.** Drafts in `content/sources/` are split into numbered blocks (`extract`) and mapped onto the master template (`build`, driven by `mappings/`). Terminology and citations are normalized (`harmonize`), and the result is rendered as accessible Word chapters, a gap report and a combined manual.
2. **Package.** `prepare_retrieval.py` writes one Markdown file per manual section and per law text, each with a metadata sidecar (division, section, citation, approval status). The package is uploaded under `retrieval/dev/` and ingested into the knowledge base.
3. **Chat.** The Lambda validates the request and screens it with the guardrail. It then retrieves passages (optionally limited to one division) and rewrites follow-up questions so they stand alone. Claude returns JSON with citations and quotes. Code checks that every quote appears in the cited passage and that every citation was retrieved. Unsupported output is refused or marked as insufficient evidence, and conflicting sources are shown side by side.
4. **Runbook.** Intake asks for any missing details. The planner then picks the manual sections and laws to read from a file index. A steps pass drafts the procedure and a law pass maps requirements onto the steps. Code checks enforce verbatim quotes, roles named as in the manual, and no unsupported "must". The runbook is saved as JSON, HTML and Word. Edits create new versions with review status and a final lock.

## Guardrails and safety

- The Bedrock guardrail screens prompts for prompt attacks and sensitive data, and runs a grounding check on answers.
- Grounding is enforced in code: quotes must match the source word for word, citations must come from retrieved passages, and output is labeled advisory or draft.
- Per-user and monthly spend limits for model calls are enforced with conditional DynamoDB updates.
- Logs record counts and IDs, never request text.
- IAM roles list only the actions each function uses. An optional permissions boundary can be set with the `permissions_boundary_name` variable.

## Sandbox context

Everything runs in one AWS account in `us-east-1`. The Terraform roots are separate so each one can be planned and applied on its own:

- `infra/` creates the content bucket.
- `infra/bedrock-dev/` creates the knowledge base, guardrail, Cognito pool and chat API, and reads the bucket by name.
- `infra/runbook-dev/` creates the runbook API and reads the chat stack's IDs from `terraform.tfvars`.
