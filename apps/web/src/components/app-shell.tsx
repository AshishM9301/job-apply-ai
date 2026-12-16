import Link from "next/link";

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <>
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-white focus:px-3 focus:py-2 focus:text-black focus:outline-2"
      >
        Skip to content
      </a>
      <header className="border-b border-[var(--border)]">
        <div className="mx-auto flex max-w-3xl items-center justify-between px-4 py-3">
          <span className="font-semibold">ApplySmart</span>
          <nav aria-label="Primary">
            <ul className="flex gap-4">
              <li>
                <Link href="/">Home</Link>
              </li>
              <li>
                <a href="/health">Health</a>
              </li>
              <li>
                <Link href="/vault">Vault</Link>
              </li>
            </ul>
          </nav>
        </div>
      </header>
      <main id="main" tabIndex={-1} className="mx-auto max-w-3xl px-4 py-8">
        {children}
      </main>
      <footer className="border-t border-[var(--border)]">
        <div className="mx-auto max-w-3xl px-4 py-3 text-sm">
          ApplySmart processes your documents on this server and deletes
          temporary data automatically.
        </div>
      </footer>
    </>
  );
}
