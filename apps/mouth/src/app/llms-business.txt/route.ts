import { createLlmsTopicResponse } from "@/lib/seo/llms-corpus";

export const dynamic = "force-static";

export function GET(): Response {
  return createLlmsTopicResponse("business");
}
