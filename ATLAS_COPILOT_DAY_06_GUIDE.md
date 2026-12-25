# Atlas Copilot: Day 6 Step-by-Step Guide

**React Foundations - Typed, Composable Components**

Day 6 gives Atlas Copilot a web client. The React + TypeScript workspace lives in `web/`, uses Vite and Tailwind CSS, and connects to the Day 5 `/summarize` endpoint through a local development proxy.

Run project commands from the repository:

```powershell
Set-Location D:\Project\AgenticProject\atlas-copilot
```

## 1. Scaffold the client

Keep the frontend separate from the Python package so each side has its own dependencies and build. The client uses React 19, TypeScript, Vite, Tailwind CSS v4, Lucide icons, Vitest, and Testing Library.

```powershell
Set-Location .\web
npm.cmd install
```

The checked-in `package.json` and `package-lock.json` make installs repeatable. The root `.gitignore` excludes `web/node_modules`, `web/dist`, and generated coverage output.

## 2. Configure Vite, TypeScript, and Tailwind

Use strict TypeScript settings so component props and API response shapes are checked. Vite serves the client at port 5173 and proxies `/api/*` to the FastAPI app at port 8000.

```typescript
server: {
  proxy: {
    "/api": {
      target: "http://localhost:8000",
      changeOrigin: true,
      rewrite: (path) => path.replace(/^\/api/, ""),
    },
  },
},
```

Tailwind v4 is enabled by the Vite plugin. Define the shared palette and type families in `src/styles.css`:

```css
@import "tailwindcss";

@theme {
  --font-body: "DM Sans", sans-serif;
  --font-display: "Space Grotesk", sans-serif;
  --font-mono: "DM Mono", monospace;
  --color-paper: #f3f6f3;
  --color-surface: #ffffff;
  --color-ink: #19241f;
  --color-muted: #77837c;
  --color-line: #e4eae5;
  --color-forest: #164b3b;
  --color-leaf: #dff2e8;
  --color-coral: #e77961;
  --color-sun: #edc75b;
  --color-sky: #dfeefa;
}
```

The remaining client styles use these design tokens and responsive layout rules. Reduced-motion preferences are respected.

## 3. Define frontend types and the API adapter

Create `src/types.ts` for the severity union and summary record, and `src/lib/api.ts` for the typed network boundary. Keep the backend's snake_case request fields in the API adapter; convert the result to the frontend's camelCase view model in the app.

```typescript
export type Severity = "low" | "medium" | "high" | "critical";

export interface TicketSummary {
  severity: Severity;
  category: string;
  entities: string[];
  summary: string;
}
```

The adapter posts `ticket_id`, `subject`, and `description` to `/api/summarize`, returns the validated summary, and reads `X-Request-ID`. Non-success responses become useful errors for the UI.

## 4. Build the reusable component library

Put components in `src/components/` and export them through `src/components/index.ts`. Keep presentational components independent of API state; the app owns loading, errors, and summary data.

- `Button`: typed native button props plus `primary`, `secondary`, `quiet`, and `danger` variants, optional icons, and disabled behavior.
- `Badge`: typed neutral, green, amber, red, and blue tones.
- `Card`: a semantic `article`, `section`, or `div` surface.
- `MessageBubble`: an agent or copilot message with a label.
- `Skeleton`: accessible loading placeholder with size and shape props.
- `Toast`: dismissible success or error feedback with live-region semantics.
- `Modal`: labeled dialog that closes on Escape or backdrop click and returns focus to its close control.
- `EmptyState`: reusable icon, title, description, and optional action composition.

For example, the button accepts standard HTML button attributes while making variants explicit:

```typescript
export type ButtonVariant = "primary" | "secondary" | "quiet" | "danger";

export interface ButtonProps extends ComponentPropsWithRef<"button"> {
  variant?: ButtonVariant;
  icon?: ReactNode;
}
```

Use Lucide icons with accessible names on icon-only controls. Keep interaction logic in `src/App.tsx`, not in the reusable display components.

## 5. Compose the workspace shell

`src/App.tsx` assembles the sidebar, responsive top bar, navigation, metrics, summaries list, selected-summary details, and the ticket form modal. The visual language is a quiet support-operations workspace, with compact typography, a forest-green action color, restrained coral/amber/blue status tones, and clear selected, empty, loading, and error states.

The app keeps submitted summaries in local session state. The search field filters by ticket ID, subject, or category. Navigation switches between overview, summaries, and a knowledge-source empty state. When a summary is submitted:

1. Validate required ticket fields in the browser.
2. Call the typed API adapter and show a loading state.
3. Add the returned structured result to the summary list and open its details.
4. Show a dismissible success toast; on an API error, keep the form available and show the server's error message.

## 6. Test reusable components and the app flow

Tests run in jsdom with Vitest and Testing Library. The component suite covers semantic rendering, variants, dismissal, and modal Escape handling. The app suite mocks `fetch` to test both a successful summary and an API cost-limit error without a live model key.

```powershell
Set-Location D:\Project\AgenticProject\atlas-copilot\web
npm.cmd test
```

## 7. Start the backend and client

In a first terminal, configure the model provider and run the API from the project root:

```powershell
Set-Location D:\Project\AgenticProject\atlas-copilot
$env:OPENAI_API_KEY = "your-key"
$env:ATLAS_DATA_DIR = Join-Path $PWD "data"
uv run uvicorn atlas_copilot.api:app --reload
```

In a second terminal, start Vite:

```powershell
Set-Location D:\Project\AgenticProject\atlas-copilot\web
npm.cmd run dev
```

Open `http://localhost:5173`, choose **New summary**, enter a ticket ID, subject, and description, then generate the summary. Vite forwards the request to `http://localhost:8000/summarize`; the browser never receives the model API key.

## 8. Build and check dependencies

```powershell
npm.cmd run build
npm.cmd audit
```

The build runs strict TypeScript checks before bundling. `npm audit` checks frontend dependencies. Keep `package-lock.json` committed so installs and CI use the same versions.

## Final outcome

Atlas Copilot now has a responsive React + TypeScript workspace, a typed API boundary, a small reusable component library, design tokens, component and interaction tests, and a Vite proxy to the Day 5 summarization API.
