import type { Locale } from "@/i18n/types";
import {
  generateArticlePageMetadata,
  renderArticlePage,
} from "../[category]/[slug]/article-route";

type ArticleParams = { category: string; slug: string };
type PageProps = { params: Promise<ArticleParams> };

export function localizedArticleRoute(lang: Exclude<Locale, "en">) {
  function input({ category, slug }: ArticleParams) {
    return { category, slug, lang, explicitPathLocale: true };
  }

  return {
    async generateMetadata({ params }: PageProps) {
      return generateArticlePageMetadata(input(await params));
    },
    async ArticlePage({ params }: PageProps) {
      return renderArticlePage(input(await params));
    },
  };
}
