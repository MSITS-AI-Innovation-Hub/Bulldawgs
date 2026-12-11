# Setup

The project is **sandbox-only**. The Python and frontend tests and the frontend demo mode run locally without AWS. Chat and runbook generation need your own AWS deployment and your own source documents. The repository ships with synthetic configuration only.

## Prerequisites

- Python 3.11+ (3.12 to build Lambda packages), `pip`
- Node.js 22 and npm
- Terraform 1.10+ (native S3 state locking)
- AWS CLI v2, signed in to a sandbox account (for example `aws sso login --profile your-sandbox-profile`)
- Amazon Bedrock access to Claude Sonnet 4.6 (US cross-region inference profile) in `us-east-1`

## 1. Local install and tests

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,chat,history-tests]"
pytest -q
cd frontend && npm ci && npm test && npm run lint && npm run build
```

## 2. Frontend demo (no AWS)

```bash
cd frontend
VITE_API_MODE=demo npm run dev      # http://localhost:5173, synthetic data
```

## 3. Standardization pipeline (your own drafts)

1. Put your drafts in `content/sources/` (gitignored). File names are set in `SOURCES` in `pi_standardize/cli.py`.
2. Run `pi-standardize extract --all`, then read `content/blocks/<DOC>.jsonl` and edit `mappings/*.yaml` so each template section points at the right block IDs. The shipped mappings are synthetic examples.
3. Replace the synthetic `template/authority_register.yaml`, `document_register.yaml`, `glossary.yaml` and `runbook_processes.yaml` with your agency's reviewed versions.
4. Build:

```bash
pi-standardize build --all
pi-standardize harmonize --all
pi-standardize render --all      # content/out/<DOC>.docx
pi-standardize report            # content/out/gap_report.md
pi-standardize manual            # content/out/Program_Integrity_Manual.docx
```

Add `--verbose` before the command for full logs; details also go to `logs/pi_standardize.log`.

## 4. Deploy to AWS

Use your own S3 bucket for Terraform state (create it once, outside these roots).

```bash
# content bucket
terraform -chdir=infra init && terraform -chdir=infra apply

# chat stack: knowledge base, guardrail, Cognito, chat API
cp infra/bedrock-dev/terraform.tfvars.example infra/bedrock-dev/terraform.tfvars   # edit
python scripts/build_chat.py
terraform -chdir=infra/bedrock-dev init -backend-config="bucket=<your-state-bucket>"
terraform -chdir=infra/bedrock-dev plan    # review, then apply
terraform -chdir=infra/bedrock-dev output chat

# runbook stack
cp infra/runbook-dev/terraform.tfvars.example infra/runbook-dev/terraform.tfvars   # fill in the chat outputs
python scripts/build_runbook.py
terraform -chdir=infra/runbook-dev init -backend-config="bucket=<your-state-bucket>"
terraform -chdir=infra/runbook-dev plan    # review, then apply
```

Always review the plan before applying. Leave `generation_enabled = false` until a smoke test shows the model can be called.

## 5. Load the knowledge base

```bash
python scripts/prepare_retrieval.py --content content --authority <law-text folder> --output content/retrieval/<date> --bucket <bucket_name>
python scripts/upload_retrieval.py --package content/retrieval/<date> --aws aws
python scripts/bedrock_ingest.py --aws aws --knowledge-base-id <id> --source manual=<data-source-id> --source authority=<data-source-id> --output content/ingest/<date>
python scripts/build_runbook_index.py --package content/retrieval/<date> --upload --profile <profile>
```

The law-text folder holds a `source-catalog.json` that lists each downloaded public law text (`id`, `citation`, `source_url`, `text_file`, `text_sha256`, `retrieved_at_utc`). See [data-notes.md](data-notes.md).

## 6. Configure and run the web app against AWS

Copy `.env.example` to `frontend/.env.local` and fill in the `VITE_*` values from the Terraform outputs. Then run `npm run dev`. Create users in the Cognito pool (self sign-up is off).

## 7. Smoke tests

```bash
python scripts/smoke_chat.py --aws aws --terraform terraform        # temporary user, one question
python scripts/runbook_api_check.py --base-url <runbook base_url>    # one synthetic runbook end to end
```

Both create a temporary Cognito user with notifications suppressed, and delete it when they finish.

## Known setup limitations

- Region is fixed to `us-east-1` in the Terraform and the model inference profile.
- `prepare_retrieval.py` expects the chapter files produced by the pipeline and a law-text catalog. It refuses to overwrite an existing package folder.
- Bedrock model access and any account permissions boundary depend on your sandbox account settings.
