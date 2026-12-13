import { NextResponse } from "next/server";
import { APP_VERSION } from "@/lib/version";

export const dynamic = "force-dynamic";

export function GET() {
  return NextResponse.json(
    {
      status: "ok",
      service: "web",
      version: APP_VERSION,
    },
    {
      headers: {
        "Cache-Control": "no-store",
      },
    },
  );
}
