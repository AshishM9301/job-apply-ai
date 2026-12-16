import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AppShell } from "./app-shell";

describe("AppShell primary navigation", () => {
  it("keeps Home and Health and adds exactly one Vault link", () => {
    render(
      <AppShell>
        <p>content</p>
      </AppShell>,
    );

    const nav = screen.getByRole("navigation", { name: "Primary" });
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/");
    expect(screen.getByRole("link", { name: "Health" })).toHaveAttribute("href", "/health");
    expect(screen.getAllByRole("link", { name: "Vault" })).toHaveLength(1);
    expect(screen.getByRole("link", { name: "Vault" })).toHaveAttribute("href", "/vault");
    expect(nav.contains(screen.getByRole("link", { name: "Vault" }))).toBe(true);
    expect(screen.getByRole("link", { name: "Skip to content" })).toHaveAttribute("href", "#main");
  });
});
