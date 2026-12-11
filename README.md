# Program Integrity Assistant

> **Disclaimer.** This repository contains code and supporting materials developed as part of a Mississippi Artificial Intelligence Innovation Hub Proof of Concept project. The contents are provided for prototype demonstration purposes. They are not production ready by default and may include simplified workflows, incomplete security guardrails, placeholder integrations, or reduced controls appropriate only for a Proof-of-Concept environment.

## Overview

This repository contains the code and documentation for an Artificial Intelligence Innovation Hub Proof of Concept focused on standardizing and using program integrity procedures. The PoC explored whether retrieval-augmented generation on AWS could help a state agency's program integrity staff by turning inconsistent procedure drafts into one standardized manual, answering procedure questions with citations, and drafting step-by-step runbooks grounded in the manual and in the governing laws. The project demonstrates feasibility within a limited prototype environment and is not a production-ready solution.

## Agency Problem

A program integrity office with several divisions (for example program evaluation, internal audit, quality assurance and compliance review) kept its procedures in separate drafts written in different formats. Staff needed one consistent manual, a quick way to find what the procedure and the law say about a task, and a structured, citable runbook for a specific review, without the tool inventing steps or legal requirements.

## PoC Scope and Demonstrated Capabilities

- **Standardization pipeline** (`pi_standardize`): extracts drafts into numbered blocks, maps them onto a master template, harmonizes terminology and citations, and renders accessible Word chapters, a combined manual and a gap report.
- **Chat assistant** (`chat_service`): authenticated question answering over the manual and law texts with Amazon Bedrock Knowledge Bases, Claude Sonnet 4.6 and Bedrock Guardrails. Every answer cites passages, and code checks that quoted text matches the source. Includes follow-up questions, saved chat history and streaming dictation.
- **Runbook generator** (`runbook_service`): intake questions, a planner that chooses which manual sections and laws to read, step drafting with code checks, editing with version history and review status, and Word export.
- **Web app** (`frontend/`): React app with sign-in, Chat and Documents pages, built for keyboard and screen-reader use. It has a demo mode that runs on synthetic data with no AWS.
- **Infrastructure as code** (`infra/`): Terraform for the content bucket, the chat stack and the runbook stack.

## Architecture Overview

![Architecture diagram](docs/images/architecture.png)

The browser app signs in with Amazon Cognito and calls two authenticated HTTP APIs (API Gateway). The chat Lambda retrieves passages from a Bedrock knowledge base, screens input with a guardrail, and asks Claude for a JSON answer whose citations and quotes are checked in code. The runbook Lambdas plan, draft and check runbooks, then store them in S3 and DynamoDB. An offline pipeline builds the standardized manual and the retrieval package. See [docs/architecture.md](docs/architecture.md).

## Repository Structure

| Path | Purpose |
|---|---|
| `pi_standardize/` | Standardization pipeline and `pi-standardize` CLI |
| `chat_service/` | Chat Lambda: validation, guardrail, retrieval, answer checks, history, dictation |
| `runbook_service/` | Runbook Lambda: intake, planner, drafting passes, checks, editing, rendering |
| `frontend/` | React + Vite web app |
| `template/` | Master template, chapter schema and **synthetic sample** registers, glossary and process catalog |
| `mappings/` | **Synthetic sample** mappings from draft blocks to template sections |
| `infra/` | Terraform: `main.tf` (content bucket), `bedrock-dev/` (knowledge base, guardrail, chat), `runbook-dev/` (runbook API) |
| `scripts/` | Build, retrieval package, ingestion and smoke-test scripts |
| `tests/` | Pytest suite on synthetic fixtures |
| `docs/` | Architecture, setup, testing, data notes and limitations |

## Setup

Prerequisites: Python 3.11+ (3.12 for Lambda builds), Node.js 22, Terraform 1.10+, AWS CLI v2, and an AWS sandbox account with Bedrock model access. Full steps are in [docs/setup.md](docs/setup.md).

```bash
git clone https://github.com/MSITS-AI-Innovation-Hub/Bulldawgs.git
cd Bulldawgs
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,chat,history-tests]"
pytest -q
```

## Configuration

Copy `.env.example` to `.env` (frontend and local scripts) and the `terraform.tfvars.example` files in `infra/bedrock-dev/` and `infra/runbook-dev/` to `terraform.tfvars`. Fill them in with the Terraform outputs of your own deployment. No secrets are needed in files: AWS credentials come from your CLI session. See [docs/setup.md](docs/setup.md).

## Data Notes

This repository does not include real data. The template, mappings, registers, glossary and process catalog are synthetic samples for a fictional agency. Test fixtures are generated at test time. Agency drafts and generated content belong in the gitignored `content/` folder or a private S3 bucket. See [docs/data-notes.md](docs/data-notes.md).

## Usage

- Frontend demo with synthetic data and no AWS: `cd frontend && npm ci && VITE_API_MODE=demo npm run dev`, then open http://localhost:5173.
- Standardization pipeline on your own drafts: `pi-standardize extract --all`, then `build`, `harmonize`, `render`, `report` and `manual` (see [docs/setup.md](docs/setup.md)).
- Example chat prompts: "What is the usual routine case review sample size, and what conditions apply?" and "When are timeliness checks performed, and who is notified if activity is missing?"

## Testing and Evaluation

`pytest -q` runs the Python suite (367 tests). `npm test`, `npm run lint` and `npm run build` in `frontend/` run the web app checks (63 tests). CI runs all of them along with `terraform fmt` and `validate`. Answers were checked against a private, source-backed question set, and initial feedback from agency staff was collected. See [docs/testing.md](docs/testing.md).

## Limitations

This PoC was developed within a limited timeline and controlled environment. It may contain simplified workflows, mock integrations, limited testing coverage, and prototype user interfaces. All generated text is advisory and needs human review. See [docs/limitations.md](docs/limitations.md).

## Disclaimer

This repository should not be used with production data or in production environments without additional architecture, security, privacy, testing, and stakeholder review. Generated answers and runbooks are drafts, not legal advice or approved operating procedures.

## License

[MIT](LICENSE).

## Contributors

**Bulldawgs**, Mississippi AI Innovation Hub
- Anoop Mishra
- Isha Shrestha
- Soyab Karki

Faculty advisor: Shelly Hollis
