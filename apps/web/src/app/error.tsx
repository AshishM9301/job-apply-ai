"use client";

export default function ErrorBoundary({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <section className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">Something went wrong</h1>
      <p>The page could not be displayed. You can try again.</p>
      <button
        type="button"
        onClick={reset}
        className="w-fit rounded border border-[var(--border)] px-3 py-2"
      >
        Try again
      </button>
    </section>
  );
}
