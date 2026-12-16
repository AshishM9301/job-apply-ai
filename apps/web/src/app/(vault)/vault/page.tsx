import { VaultManager } from "@/features/vault/vault-manager";

/** Server-safe page: all browser access happens in effects/event handlers in
 * the client component, never at module scope or during render. */
export default function VaultPage() {
  return (
    <section className="flex flex-col gap-4">
      <h1 className="text-3xl font-bold">Your vault</h1>
      <p>
        Your vault is opt-in and stored only in this browser. It is never
        required to use the tools, and nothing is saved to it automatically.
      </p>
      <VaultManager />
    </section>
  );
}
