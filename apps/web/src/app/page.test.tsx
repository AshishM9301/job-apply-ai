import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import Home from "./page";
import { AppShell } from "@/components/app-shell";
import { Providers } from "./providers";

function renderShell() {
  return render(
    <Providers>
      <AppShell>
        <Home />
      </AppShell>
    </Providers>,
  );
}

describe("home shell", () => {
  it("renders the heading, skip link, and main landmark", async () => {
    renderShell();

    expect(
      screen.getByRole("heading", { level: 1, name: "ApplySmart" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Skip to content" }),
    ).toHaveAttribute("href", "#main");
    expect(screen.getByRole("main")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Primary" })).toBeInTheDocument();

    // Let the health query settle so no state update escapes the test.
    expect(await screen.findByText(/service status/i)).toBeInTheDocument();
  });
});
