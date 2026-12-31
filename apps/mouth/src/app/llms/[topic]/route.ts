import {
  LLMS_TOPICS,
  buildTopicCorpus,
  buildTopicDirectory,
  collectLlmsArticles,
  resolveArticlesDir,
  type LlmsTopic,
} from "@/lib/seo/llms-corpus";

export const dynamic = "force-static";
export const dynamicParams = false;

const VALID_TOPICS = new Set<string>(LLMS_TOPICS);

const RESPONSE_HEADERS = {
  "Content-Type": "text/plain; charset=utf-8",
  "Cache-Control":
    "public, max-age=3600, s-maxage=3600, stale-while-revalidate=86400",
};

export function generateStaticParams(): Array<{ topic: string }> {
  return [
    { topic: "index.txt" },
    ...LLMS_TOPICS.map((topic) => ({ topic: `${topic}.txt` })),
  ];
}

export async function GET(
  _request: Request,
  context: { params: Promise<{ topic: string }> },
): Promise<Response> {
  const { topic } = await context.params;
  if (!topic.endsWith(".txt")) {
    return new Response("Not Found\n", {
      status: 404,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
    });
  }

  const slug = topic.slice(0, -4);
  if (slug !== "index" && !VALID_TOPICS.has(slug)) {
    return new Response("Not Found\n", {
      status: 404,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
    });
  }

  const { enArticles } = collectLlmsArticles(resolveArticlesDir());
  const body =
    slug === "index"
      ? buildTopicDirectory(enArticles)
      : buildTopicCorpus(enArticles, slug as LlmsTopic);

  return new Response(body, {
    status: 200,
    headers: RESPONSE_HEADERS,
  });
}
