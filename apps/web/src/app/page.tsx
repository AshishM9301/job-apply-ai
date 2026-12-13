import { HealthStatus } from "@/components/health-status";
import { Button } from "@/components/ui/button";

export default function Home() {
  return (
    <section className="flex flex-col gap-4">
      <h1 className="text-3xl font-bold">ApplySmart</h1>
      <p>
        Anonymous, evidence-backed AI tools for resumes, job descriptions, and
        cover letters.
      </p>
      <a className="underline" href="/health">
        View the service health endpoint
      </a>
      <HealthStatus />
      <div>
        <Button variant="outline">Example action</Button>
      </div>
    </section>
  );
}
