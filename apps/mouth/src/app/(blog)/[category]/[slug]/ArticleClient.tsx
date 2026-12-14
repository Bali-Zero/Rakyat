"use client";

import * as React from "react";
import Image from "next/image";
import Link from "next/link";
import { MDXRemoteSerializeResult } from "next-mdx-remote";
import dynamic from "next/dynamic";
import remarkGfm from "remark-gfm";

const ReactMarkdown = dynamic(() => import("react-markdown"), { ssr: false });
import { MDXContent } from "@/components/blog/MDXContent";
import {
  articleBodyHref,
  remarkArticleAnchors,
  type ArticleBodyLinks,
} from "@/lib/blog/article-language-urls";
import { logger } from "@/lib/logger";
import { api } from "@/lib/api";
import {
  Clock,
  Eye,
  Calendar,
  X,
  Link2,
  ChevronLeft,
  Sparkles,
  User,
} from "lucide-react";
import {
  CategoryBadge,
  TableOfContents,
  FloatingToc,
  ReadingProgress,
  ArticleCard,
  NewsletterSidebar,
  ArticleEngagement,
} from "@/components/blog";
// JSON-LD schemas are now injected in <head> by root layout for better SEO
import { WhatsAppLeadButton } from "@/components/lead/WhatsAppLeadButton";
import { cn } from "@/lib/utils";
import { formatArticleDate } from "@/lib/blog/format-article-date";
import {
  sanitizeArticleAuthor,
  sanitizeArticleMarkdown,
} from "@/lib/blog/sanitize-article";
import type { Article, ArticleListItem } from "@/lib/blog/types";
import { RUMAH_VARS, RUMAH_CLASS } from "@/lib/theme/rumahVars";

const Twitter = X;
const Linkedin = Link2;

// Extended article type with serialized MDX
interface ArticleWithMDX extends Article {
  mdxSource?: MDXRemoteSerializeResult;
}

/** Serialized article from server (dates are ISO strings, not Date objects) */
export type SerializedArticleForClient = Omit<
  ArticleWithMDX,
  "createdAt" | "updatedAt" | "publishedAt"
> & {
  createdAt: string;
  updatedAt: string;
  publishedAt: string | null;
};

interface ArticleClientProps {
  category: string;
  slug: string;
  /** Pre-fetched article from server component for SSR — avoids client-side fetch */
  initialArticle?: SerializedArticleForClient | null;
  /**
   * The article body pre-rendered on the SERVER as a React node (RSC MDXRemote).
   * Present only on the SSR path (when initialArticle is set). React-19 fix:
   * rendering MDX here avoids the client <MDXRemote> useState crash during SSR.
   * Null on the client-fetch path — then we fall back to the client renderer
   * (ReactMarkdown / client MDXContent), which is safe in a real browser.
   */
  mdxBody?: React.ReactNode;
  fallbackLinks?: ArticleBodyLinks;
  languageLinks?: React.ReactNode;
}

// Strip JSX components from content for markdown fallback
function stripJsxComponents(content: string): string {
  let stripped = content.replace(/<[A-Z][a-zA-Z]*\s*[^>]*\/>/g, "");
  stripped = stripped.replace(
    /<[A-Z][a-zA-Z]*[^>]*>[\s\S]*?<\/[A-Z][a-zA-Z]*>/g,
    "",
  );
  stripped = stripped.replace(/<[A-Z][a-zA-Z]*\s*\n[\s\S]*?\/>/gm, "");
  stripped = stripped.replace(
    /<[A-Z][a-zA-Z]*\s*\n[\s\S]*?>[\s\S]*?<\/[A-Z][a-zA-Z]*>/gm,
    "",
  );
  stripped = stripped.replace(/\n{3,}/g, "\n\n");
  return stripped.trim();
}

/** Cover image with gradient fallback when image file is missing */
function CoverImage({ src, alt }: { src: string; alt: string }) {
  const [hasError, setHasError] = React.useState(false);

  if (hasError || !src) {
    return (
      <div className="absolute inset-0 bg-[var(--r19-wash)] flex items-center justify-center">
        <div className="text-center px-8">
          <Sparkles className="w-12 h-12 text-[var(--r19-copper)] mx-auto mb-3" />
          <p className="text-[var(--r19-muted)] text-sm font-medium max-w-md">
            {alt}
          </p>
        </div>
      </div>
    );
  }

  return (
    <Image
      src={src}
      alt={alt}
      fill
      className="object-cover object-top"
      priority
      sizes="(max-width: 1280px) 100vw, 1200px"
      onError={() => setHasError(true)}
    />
  );
}

export function ArticleClient({
  category,
  slug,
  initialArticle,
  mdxBody,
  fallbackLinks,
  languageLinks,
}: ArticleClientProps) {
  const [article, setArticle] = React.useState<ArticleWithMDX | null>(() => {
    if (!initialArticle) return null;
    return {
      ...initialArticle,
      createdAt: new Date(initialArticle.createdAt),
      updatedAt: new Date(initialArticle.updatedAt),
      publishedAt: initialArticle.publishedAt
        ? new Date(initialArticle.publishedAt)
        : undefined,
    } as ArticleWithMDX;
  });
  const [relatedArticles, setRelatedArticles] = React.useState<
    ArticleListItem[]
  >([]);
  const [loading, setLoading] = React.useState(!initialArticle);
  const [copied, setCopied] = React.useState(false);

  // Reserved workspace paths - redirect to workspace if accessed
  const RESERVED_PATHS = [
    "cases",
    "clients",
    "dashboard",
    "documents",
    "knowledge",
    "team",
    "analytics",
    "intelligence",
    "whatsapp",
    "email",
    "chat",
  ];

  React.useEffect(() => {
    if (RESERVED_PATHS.includes(category)) {
      window.location.href = `/${category}/${slug}`;
    }
  }, [category, slug]);

  // Fetch article only if not provided via SSR
  React.useEffect(() => {
    if (initialArticle) return;

    async function fetchArticle() {
      setLoading(true);
      try {
        const data = await api.blog.getArticle<
          ArticleWithMDX & { relatedArticles?: ArticleListItem[] }
        >(category, slug);
        setArticle(data);
        setRelatedArticles(data.relatedArticles || []);
      } catch (err) {
        logger.error(
          "Failed to fetch article:",
          {},
          err instanceof Error ? err : new Error(String(err)),
        );
      } finally {
        setLoading(false);
      }
    }

    fetchArticle();
  }, [slug, category, initialArticle]);

  // Copy link to clipboard
  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (err) {
      logger.error(
        "Failed to copy:",
        {},
        err instanceof Error ? err : new Error(String(err)),
      );
    }
  };

  // Share functions
  const shareOnTwitter = () => {
    const url = `https://twitter.com/intent/tweet?text=${encodeURIComponent(article?.title || "")}&url=${encodeURIComponent(window.location.href)}`;
    window.open(url, "_blank", "noopener,noreferrer");
  };

  const shareOnLinkedIn = () => {
    const url = `https://www.linkedin.com/sharing/share-offsite/?url=${encodeURIComponent(window.location.href)}`;
    window.open(url, "_blank", "noopener,noreferrer");
  };

  if (loading) {
    return (
      <div className="min-h-screen">
        <div className="max-w-4xl mx-auto px-4 py-16 animate-pulse">
          <div className="h-8 w-32 bg-[var(--r19-wash)] rounded mb-4" />
          <div className="h-12 w-3/4 bg-[var(--r19-wash)] rounded mb-8" />
          <div className="aspect-[21/9] bg-[var(--r19-wash)] rounded-2xl mb-8" />
          <div className="space-y-4">
            <div className="h-4 bg-[var(--r19-wash)] rounded" />
            <div className="h-4 bg-[var(--r19-wash)] rounded w-5/6" />
            <div className="h-4 bg-[var(--r19-wash)] rounded w-4/6" />
          </div>
        </div>
      </div>
    );
  }

  if (!article) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="text-center">
          <h1 className="text-2xl font-medium text-[var(--r19-ink)] mb-4">
            Article not found
          </h1>
          <Link
            href="/news"
            className="text-[var(--accent-funnel-text,#5c8aff)] hover:opacity-80"
          >
            Back to News
          </Link>
        </div>
      </div>
    );
  }

  return (
    // MYTHOS Stage-B Batch 1: Rumah Putih light long-form reader. RUMAH_VARS
    // scoped per-page (NEVER on the shared (blog)/layout.tsx); the .rumah-putih
    // class hooks the scoped re-tint in globals.css for the .mdx-content body,
    // the markdown fallback, and the article chrome. The cover hero stays a
    // dark island (FT pattern) — see the scoped CSS. NavShell + Footer stay navy.
    <div
      className={`min-h-screen ${RUMAH_CLASS}`}
      style={{
        ...RUMAH_VARS,
        background: "var(--surface-base)",
        color: "var(--text-primary)",
      }}
    >
      {/* NOTE: JSON-LD schemas (Article + BreadcrumbList) are now injected in <head>
          by the root layout (apps/mouth/src/app/layout.tsx) for better SEO and
          Schema.org Validator compatibility */}

      {/* Reading progress */}
      <ReadingProgress />

      {/* Floating TOC for mobile */}
      <FloatingToc content={article.content} />

      {/* Hero */}
      <section className="relative pt-8 pb-12 md:pt-12 md:pb-16">
        <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8">
          {languageLinks}
          {/* Back link */}
          <Link
            href="/news"
            className="inline-flex items-center gap-2 text-sm text-[var(--r19-muted)] hover:text-[var(--r19-ink)] transition-colors mb-8"
          >
            <ChevronLeft className="w-4 h-4" />
            Back to News
          </Link>

          {/* Category & badges */}
          <div className="flex flex-wrap items-center gap-3 mb-4 animate-in fade-in slide-in-from-bottom-4 duration-500">
            <CategoryBadge category={article.category} />
            {article.aiGenerated && (
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-[color-mix(in_srgb,var(--accent-funnel,#3a6dff)_20%,transparent)] text-[var(--accent-funnel-text,#5c8aff)]">
                <Sparkles className="w-3 h-3" />
                Drafted with Zantara Research
              </span>
            )}
            {(() => {
              const verifiedDate = formatArticleDate(
                article.updatedAt || article.publishedAt || article.createdAt,
              );
              return verifiedDate ? (
                <span className="text-xs text-[var(--r19-muted)]">
                  {`Last verified: ${verifiedDate}`}
                </span>
              ) : null;
            })()}
            {article.reviewedBy && (
              <span className="text-xs text-[var(--r19-muted)]">
                {`Reviewed by ${article.reviewedBy}`}
              </span>
            )}
          </div>

          {/* Title */}
          <h1
            lang={article.titleLocale ?? article.locale}
            className="font-serif text-3xl md:text-5xl font-medium tracking-tight text-[var(--r19-ink)] mb-4 leading-tight animate-in fade-in slide-in-from-bottom-4 duration-500 delay-100"
          >
            {article.title}
          </h1>

          {/* Subtitle / AI Excerpt */}
          {article.subtitle && (
            <p
              data-ai-excerpt=""
              className="text-lg md:text-xl text-[var(--r19-muted)] mb-6 animate-in fade-in slide-in-from-bottom-4 duration-500 delay-150"
            >
              {article.subtitle}
            </p>
          )}

          {/* Meta */}
          <div className="flex flex-wrap items-center gap-6 text-sm text-[var(--r19-muted)] mb-8 animate-in fade-in slide-in-from-bottom-4 duration-500 delay-200">
            {/* Author */}
            {(() => {
              const displayAuthor = sanitizeArticleAuthor(article.author);
              return (
                <div className="flex items-center gap-3">
                  {displayAuthor.avatar ? (
                    <Image
                      src={displayAuthor.avatar}
                      alt={displayAuthor.name}
                      width={40}
                      height={40}
                      className="rounded-full"
                    />
                  ) : (
                    <div className="w-10 h-10 rounded-full bg-[var(--r19-wash)] flex items-center justify-center">
                      <User className="w-5 h-5" />
                    </div>
                  )}
                  <div>
                    <p className="text-[var(--r19-ink)] font-medium">
                      {displayAuthor.name}
                    </p>
                    <p className="text-xs">{displayAuthor.role}</p>
                  </div>
                </div>
              );
            })()}

            {/* Stats */}
            <div className="flex items-center gap-4">
              <span className="flex items-center gap-1">
                <Calendar className="w-4 h-4" />
                {formatArticleDate(article.publishedAt || article.createdAt)}
              </span>
              <span className="flex items-center gap-1">
                <Clock className="w-4 h-4" />
                {article.readingTime} min read
              </span>
              <span className="flex items-center gap-1">
                <Eye className="w-4 h-4" />
                {article.viewCount.toLocaleString("en-US")}
              </span>
            </div>
          </div>
        </div>

        {/* Cover image with gradient fallback for missing images */}
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 animate-in fade-in slide-in-from-bottom-4 duration-500 delay-300">
          <div className="relative aspect-[21/9] rounded-2xl overflow-hidden">
            <CoverImage src={article.coverImage} alt={article.coverImageAlt} />
          </div>
        </div>
      </section>

      {/* Content */}
      <section className="py-8 md:py-12">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-12">
            {/* Main content - wider now */}
            <article lang={article.locale} className="lg:col-span-8">
              {/* Article content with 30% larger text (prose-xl = 1.25rem vs prose-lg = 1.125rem) */}
              <div
                className="prose prose-invert prose-xl max-w-none"
                style={{ fontSize: "1.3rem", lineHeight: "1.8" }}
                suppressHydrationWarning
              >
                {mdxBody ? (
                  // SSR path: the body was rendered on the server (RSC) and
                  // passed in as a node — React-19-safe, full body in the HTML.
                  mdxBody
                ) : article.mdxSource ? (
                  // Client-fetch path only (no SSR body): MDXContent's client
                  // <MDXRemote> runs in a real browser here, where hooks work.
                  <MDXContent source={article.mdxSource} />
                ) : (
                  <ReactMarkdown
                    remarkPlugins={[remarkGfm, remarkArticleAnchors]}
                    components={{
                      // Body `#` → <h2>: the title above is the page's only <h1>.
                      h1: ({ children }) => (
                        <h2 className="font-serif text-4xl md:text-5xl font-bold text-white mt-12 mb-6 first:mt-0">
                          {children}
                        </h2>
                      ),
                      h2: ({ children, id }) => {
                        return (
                          <h2
                            id={id}
                            className="font-serif text-3xl md:text-4xl font-bold text-white mt-10 mb-4 scroll-mt-24"
                          >
                            {children}
                          </h2>
                        );
                      },
                      h3: ({ children, id }) => {
                        return (
                          <h3
                            id={id}
                            className="font-serif text-2xl md:text-3xl font-semibold text-white mt-8 mb-3 scroll-mt-24"
                          >
                            {children}
                          </h3>
                        );
                      },
                      p: ({ children }) => (
                        <p className="text-white/80 leading-relaxed mb-5 text-xl">
                          {children}
                        </p>
                      ),
                      ul: ({ children }) => (
                        <ul className="list-disc list-outside ml-6 mb-5 space-y-3 text-white/80 text-xl">
                          {children}
                        </ul>
                      ),
                      ol: ({ children }) => (
                        <ol className="list-decimal list-outside ml-6 mb-5 space-y-3 text-white/80 text-xl">
                          {children}
                        </ol>
                      ),
                      li: ({ children }) => (
                        <li className="leading-relaxed pl-2 text-xl">
                          {children}
                        </li>
                      ),
                      a: ({ href, children }) => (
                        <a
                          href={articleBodyHref(href, fallbackLinks)}
                          className="text-[var(--accent-funnel-text,#5c8aff)] hover:opacity-80 underline underline-offset-2 transition-colors"
                        >
                          {children}
                        </a>
                      ),
                      blockquote: ({ children }) => (
                        <blockquote className="border-l-4 border-[var(--accent-funnel,#3a6dff)] pl-6 py-3 my-6 italic text-white/70 bg-white/5 rounded-r-lg text-xl">
                          {children}
                        </blockquote>
                      ),
                      code: ({ children, className }) =>
                        className ? (
                          <code className="font-mono text-base">
                            {children}
                          </code>
                        ) : (
                          <code className="px-1.5 py-0.5 bg-white/10 rounded text-[#ff6b6b] font-mono text-base">
                            {children}
                          </code>
                        ),
                      pre: ({ children }) => (
                        <pre className="bg-[rgba(10,25,41,0.6)] backdrop-blur-md border border-[rgba(255,255,255,0.05)] shadow-inner rounded-xl p-4 overflow-x-auto my-6 text-base">
                          {children}
                        </pre>
                      ),
                      table: ({ children }) => (
                        <div
                          className="overflow-x-auto my-6 rounded-xl border border-white/10"
                          role="region"
                          aria-label="Data table"
                          tabIndex={0}
                        >
                          <table className="w-full text-left">{children}</table>
                        </div>
                      ),
                      thead: ({ children }) => (
                        <thead className="bg-white/5 border-b border-white/10">
                          {children}
                        </thead>
                      ),
                      th: ({ children }) => (
                        <th className="px-4 py-3 text-sm font-semibold uppercase tracking-wider text-white/60">
                          {children}
                        </th>
                      ),
                      td: ({ children }) => (
                        <td className="px-4 py-3 text-white/80 text-lg">
                          {children}
                        </td>
                      ),
                      strong: ({ children }) => (
                        <strong className="font-semibold text-white">
                          {children}
                        </strong>
                      ),
                      hr: () => <hr className="my-8 border-white/10" />,
                    }}
                  >
                    {sanitizeArticleMarkdown(stripJsxComponents(article.content))}
                  </ReactMarkdown>
                )}
              </div>

              {/* Tags — coerce to array at the render boundary: a malformed
                  article (mis-indented MDX frontmatter / non-array backend
                  ai_tags) must never crash the reader with "tags is not
                  iterable". Normalized at the data layer too (normalizeTags). */}
              {Array.isArray(article.tags) && article.tags.length > 0 && (
                <div className="mt-12 pt-8 border-t border-[var(--r19-line)]">
                  <p className="text-xs font-medium uppercase tracking-wider text-[var(--r19-muted)] mb-3">
                    Topics
                  </p>
                  <ul
                    aria-label="Article topics"
                    className="flex flex-wrap gap-2 list-none p-0 m-0"
                  >
                    {article.tags.map((tag) => (
                      <li
                        key={tag}
                        className="article-topic-pill px-3 py-1 rounded-full border border-[var(--r19-line)] text-[var(--r19-muted)] text-sm"
                      >
                        {tag}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Author card */}
              {(() => {
                const displayAuthor = sanitizeArticleAuthor(article.author);
                return (
                  <div className="mt-12 p-6 rounded-[8px] bg-[var(--r19-surface)] border border-[var(--r19-line)]">
                    <div className="flex items-start gap-4">
                      {displayAuthor?.avatar ? (
                        <Image
                          src={displayAuthor.avatar}
                          alt={displayAuthor.name}
                          width={64}
                          height={64}
                          className="rounded-full"
                        />
                      ) : (
                        <div className="w-16 h-16 rounded-full bg-[var(--r19-wash)] flex items-center justify-center">
                          <User className="w-8 h-8" />
                        </div>
                      )}
                      <div>
                        <p className="font-medium text-[var(--r19-ink)]">
                          {displayAuthor?.name}
                        </p>
                        <p className="text-sm text-[var(--r19-muted)] mb-2">
                          {displayAuthor?.role}
                        </p>
                        {displayAuthor?.bio && (
                          <p className="text-sm text-[var(--r19-muted)]">
                            {displayAuthor.bio}
                          </p>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })()}

              {/* WhatsApp consultation CTA — tracked lead handoff */}
              <div className="mt-12 p-6 rounded-[8px] bg-[var(--r19-surface)] border border-[var(--r19-line)]">
                <h2 className="font-serif text-xl font-medium text-[var(--r19-ink)]">
                  Questions about how this applies to your case?
                </h2>
                <p className="mt-2 text-sm text-[var(--r19-muted)]">
                  Bali Zero handles visas, company setup, tax and property
                  compliance in Indonesia. Ask us directly on WhatsApp.
                </p>
                <WhatsAppLeadButton
                  source="article"
                  context={{
                    category: article.category,
                    slug: article.slug,
                    title: article.title,
                  }}
                  whatsappContext={[
                    { label: "Article", value: article.title.slice(0, 150) },
                    { label: "Topic", value: article.category },
                  ]}
                  utm={{ page: `/${article.category}/${article.slug}` }}
                  className="mt-4 inline-flex items-center gap-2 rounded-xl px-6 py-3 text-sm font-semibold text-[var(--accent-whatsapp-ink)] transition-opacity hover:opacity-90"
                  style={{ backgroundColor: "#25d366" }}
                >
                  Chat with Bali Zero on WhatsApp
                </WhatsAppLeadButton>
              </div>

              {/* Engagement Section - Likes, Comments, Shares */}
              <div className="mt-12 pt-8 border-t border-[var(--r19-line)]">
                <ArticleEngagement
                  articleId={article.id}
                  articleTitle={article.title}
                  articleUrl={
                    typeof window !== "undefined"
                      ? window.location.href
                      : `https://balizero.com/${article.category}/${article.slug}`
                  }
                  initialLikes={article.likeCount || 0}
                  initialComments={[]}
                />
              </div>
            </article>

            {/* Right sidebar */}
            <aside className="hidden lg:block lg:col-span-4">
              <div className="sticky top-24 max-h-[calc(100vh-8rem)] overflow-y-auto space-y-8 scrollbar-thin scrollbar-thumb-white/10 scrollbar-track-transparent">
                <TableOfContents content={article.content} />
                <NewsletterSidebar defaultCategories={[article.category]} />
              </div>
            </aside>
          </div>
        </div>
      </section>

      {/* Related articles */}
      {relatedArticles.length > 0 && (
        <section className="py-12 md:py-16 bg-[var(--r19-surface)] border-t border-[var(--r19-line)]">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <h2 className="font-serif text-2xl md:text-3xl font-medium text-[var(--r19-ink)] mb-8">
              Related Articles
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6 md:gap-8">
              {relatedArticles.slice(0, 3).map((related, index) => (
                <ArticleCard key={related.id} article={related} index={index} />
              ))}
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
