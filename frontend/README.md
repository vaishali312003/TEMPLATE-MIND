<<<<<<< HEAD
# React + TypeScript + Vite
=======
# TEMPLATE-MIND Frontend

React and TypeScript interface for the FastAPI backend.

## Development

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```

Set `VITE_API_URL` in `.env.local`. The default is `http://localhost:8000`. For local browser access, set the backend `CORS_ALLOWED_ORIGINS=http://localhost:5173` environment variable.

```env
VITE_API_URL=http://localhost:8000
```

The backend API documentation is available at `http://localhost:8000/docs`.

## Build and lint

```powershell
npm run build
npm run lint
```

Authentication is not implemented by the backend, so the frontend runs without login protection.

Supported workflows are template upload/schema display, event details, attendance/feedback/image uploads, report generation/review/approval, and DOCX/PDF export. PDF preview/export requires LibreOffice on the backend.

## Vite template information
>>>>>>> 8fb2fb8 (Integrate frontend with backend API)

This template provides a minimal setup to get React working in Vite with HMR and some Oxlint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the Oxlint configuration

If you are developing a production application, we recommend enabling type-aware lint rules by installing `tsrs` and editing `.oxlintrc.json`:

```json
{
  "$schema": "./node_modules/oxlint/configuration_schema.json",
  "plugins": ["react", "typescript", "oxc"],
  "options": {
    "typeAware": true
  },
  "rules": {
    "react/rules-of-hooks": "error",
    "react/only-export-components": ["warn", { "allowConstantExport": true }]
  }
}
```

See the [Oxlint rules documentation](https://oxc.rs/docs/guide/usage/linter/rules) for the full list of rules and categories.
