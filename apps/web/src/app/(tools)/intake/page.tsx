import { PdfIntake } from "@/features/intake/pdf-intake";

export default function IntakePage() {
  return (
    <section className="flex flex-col gap-4">
      <h1 className="text-3xl font-bold">Document intake</h1>
      <p>
        Upload a text-based PDF resume. The text is extracted locally in your
        browser; the file is never uploaded.
      </p>
      <PdfIntake />
    </section>
  );
}
