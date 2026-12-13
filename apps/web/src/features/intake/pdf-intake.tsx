"use client";

import { useCallback, useRef, useState } from "react";
import { PdfExtractionError } from "./errors";
import type { NormalizedDocument } from "./types";

type IntakeState =
  | { kind: "idle" }
  | { kind: "extracting" }
  | { kind: "success"; document: NormalizedDocument }
  | { kind: "error"; message: string };

const FALLBACK_ERROR = "This file could not be read as a PDF.";

export function PdfIntake() {
  const [state, setState] = useState<IntakeState>({ kind: "idle" });
  const inputRef = useRef<HTMLInputElement>(null);

  const handleFile = useCallback(async (file: File) => {
    setState({ kind: "extracting" });
    try {
      // Loaded on demand so PDF.js never evaluates during server rendering.
      await import("./worker");
      const { extractPdfText } = await import("./extract");
      const document = await extractPdfText(file);
      setState({ kind: "success", document });
    } catch (error) {
      setState({
        kind: "error",
        message: error instanceof PdfExtractionError ? error.message : FALLBACK_ERROR,
      });
    }
  }, []);

  const clear = useCallback(() => {
    setState({ kind: "idle" });
    if (inputRef.current !== null) inputRef.current.value = "";
  }, []);

  const isExtracting = state.kind === "extracting";

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-col gap-2">
        <label htmlFor="pdf-file" className="font-medium">
          Resume PDF
        </label>
        <input
          id="pdf-file"
          ref={inputRef}
          type="file"
          accept="application/pdf"
          disabled={isExtracting}
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file !== undefined) void handleFile(file);
          }}
        />
      </div>

      <div>
        <button type="button" onClick={clear} disabled={state.kind === "idle"}>
          Clear
        </button>
      </div>

      <p aria-live="polite" className="text-sm">
        {state.kind === "extracting"
          ? "Extracting text..."
          : state.kind === "success"
            ? `Extracted ${state.document.pageSpans.length} page(s), ${state.document.text.length} characters.`
            : ""}
      </p>

      {state.kind === "error" ? <p role="alert">{state.message}</p> : null}

      {state.kind === "success" ? (
        <pre
          aria-label="Extracted text"
          className="max-h-96 overflow-auto whitespace-pre-wrap border border-[var(--border)] p-3 text-sm"
        >
          {state.document.text}
        </pre>
      ) : null}
    </section>
  );
}
