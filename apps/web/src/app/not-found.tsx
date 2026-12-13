import Link from "next/link";

export default function NotFound() {
  return (
    <section className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">Page not found</h1>
      <p>The page you are looking for does not exist.</p>
      <Link className="underline" href="/">
        Return to the home page
      </Link>
    </section>
  );
}
