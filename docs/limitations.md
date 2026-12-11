# Limitations

This PoC was developed within a limited timeline and controlled environment. It may contain simplified workflows, mock integrations, limited testing coverage, and prototype user interfaces.

## Not production ready

- Development-only settings: Cognito MFA is off, logs are kept for 7 days, and there is one region with no disaster recovery or multi-environment pipeline.
- No formal security, privacy or accessibility audit has been done. The web app was built for keyboard and screen-reader use and is checked by an automated accessibility script, but screen-reader user testing is outstanding.
- Frontend hosting is configured outside Terraform.

## Answer and runbook quality

- Generated answers and runbooks are advisory drafts that need human review. They are not legal advice or approved procedures.
- Answers are only as good as the source manual. Sections missing from the drafts come out as "Not provided: input required from the agency".
- Law texts are dated snapshots. The system does not check whether a law is still current, and it does not crawl for updates.
- The guardrail's prompt-attack filter can still block some plain text, and the guardrail may not catch every unsafe input.
- Model output can vary between runs. Code checks reject unsupported text rather than repair it.

## Out of scope

- Integration with agency case-management or document systems
- Automatic monitoring of law changes
- Role-based access beyond signed-in users (each user sees only their own history and runbooks)
- Cost optimization beyond the built-in spend limits
