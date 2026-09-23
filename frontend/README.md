# Frontend

React + TypeScript + Vite foundation. The single page confirms React has rendered.
It does not poll backend health or present simulated incident data.

## Run and build

From this directory (Node 22.12+ and npm required):

```powershell
npm.cmd ci
npm.cmd run dev
```

Open http://127.0.0.1:5173.
Use `npm.cmd run build` to type-check and create dist/.
Use `npm.cmd run preview` to serve that build at http://127.0.0.1:4173.
On macOS/Linux use `npm` instead of `npm.cmd`.

## Structure

- src/main.tsx mounts React.
- src/App.tsx renders the foundation page.
- src/styles.css contains the small responsive stylesheet.
- vite.config.ts defines loopback development/preview hosts and ports.
- tsconfig.json enables strict type checking.

TypeScript will help catch API contract mistakes as features grow. Add feature
folders and shared components when there is real code to put in them. There is
no router, dashboard, API client, proxy, UI framework, or CORS configuration yet.
Never put future secrets in VITE_ variables: they are visible to the browser.
