import { useEffect, useState } from "react";
import DocumentWorkspace from "./components/DocumentWorkspace";

type ConnectionState = "checking" | "connected" | "unavailable";

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || "/api";

function App() {
  const [connection, setConnection] = useState<ConnectionState>("checking");

  useEffect(() => {
    const controller = new AbortController();

    fetch(`${apiBaseUrl}/health`, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) {
          throw new Error(`Health check failed with ${response.status}`);
        }
        return response.json() as Promise<{ status: string }>;
      })
      .then((health) => {
        setConnection(health.status === "ok" ? "connected" : "unavailable");
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        setConnection("unavailable");
      });

    return () => controller.abort();
  }, []);

  return (
    <main className="min-h-screen bg-[#f7f8f6] text-slate-900">
      <header className="border-b border-slate-200/80 bg-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <a className="flex items-center gap-3" href="/" aria-label="Studywell home">
            <span className="grid size-10 place-items-center rounded-xl bg-emerald-700 text-sm font-bold text-white">
              S
            </span>
            <span>
              <span className="block text-base font-semibold tracking-tight">Studywell</span>
              <span className="block text-xs text-slate-500">Your course, understood.</span>
            </span>
          </a>
          <div
            className="flex items-center gap-2 rounded-full border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600"
            role="status"
            aria-live="polite"
          >
            <span
              className={`size-2 rounded-full ${
                connection === "connected"
                  ? "bg-emerald-500"
                  : connection === "unavailable"
                    ? "bg-rose-500"
                    : "bg-amber-400"
              }`}
            />
            {connection === "connected"
              ? "All systems ready"
              : connection === "unavailable"
                ? "API unavailable"
                : "Connecting"}
          </div>
        </div>
      </header>

      <section className="mx-auto max-w-7xl px-6 py-12 sm:py-16">
        <p className="mb-3 text-sm font-semibold uppercase tracking-[0.16em] text-emerald-800">
          Your study space
        </p>
        <div className="flex flex-col justify-between gap-6 sm:flex-row sm:items-end">
          <div>
            <h1 className="max-w-2xl text-3xl font-semibold tracking-tight sm:text-4xl">
              Make your course material stick.
            </h1>
            <p className="mt-3 max-w-xl text-base leading-7 text-slate-600">
              Keep the original material intact. Build understanding and recall
              around what your course actually says.
            </p>
          </div>
          <div className="rounded-xl border border-emerald-900/10 bg-white px-4 py-3 text-sm text-slate-600 shadow-sm">
            <span className="font-medium text-slate-900">Source-first by design</span>
            <p className="mt-1">Original content stays separate from study aids.</p>
          </div>
        </div>

        <div className="mt-10 grid items-start gap-5 lg:grid-cols-[1.5fr_0.8fr]">
          <DocumentWorkspace />
          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
            <p className="text-sm font-medium text-slate-500">Coming into focus</p>
            <h2 className="mt-2 text-lg font-semibold">A calmer way to revise</h2>
            <ul className="mt-5 space-y-4">
              {[
                ["01", "Understand", "Clear explanations grounded in your source."],
                ["02", "Remember", "Headings, formulas, and diagrams made recallable."],
                ["03", "Practice", "Rehearse answers before exam day."],
              ].map(([step, title, description]) => (
                <li className="flex gap-4" key={step}>
                  <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-slate-100 text-xs font-semibold text-slate-600">
                    {step}
                  </span>
                  <div>
                    <h3 className="text-sm font-semibold">{title}</h3>
                    <p className="mt-1 text-sm leading-5 text-slate-600">
                      {description}
                    </p>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        </div>

        {connection === "unavailable" && (
          <p className="mt-5 text-sm text-rose-700" role="alert">
            Could not reach the API. Start the backend and refresh this page.
          </p>
        )}
      </section>
    </main>
  );
}

export default App;
