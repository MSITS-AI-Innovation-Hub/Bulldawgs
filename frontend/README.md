# Frontend

React + Vite web app: sign-in (Amazon Cognito), Chat and Documents pages.

```bash
npm ci
VITE_API_MODE=demo npm run dev     # synthetic data, no AWS
npm test && npm run lint && npm run build
```

To use a deployment, set the `VITE_*` variables from the repository's `.env.example` (for example in `frontend/.env.local`, which is gitignored) and run `npm run dev`. See [../docs/setup.md](../docs/setup.md).
