import { localizedArticleRoute } from "@/app/(blog)/_lib/localized-article-route";

export const revalidate = 3600;

export function generateStaticParams() {
  return [];
}

const route = localizedArticleRoute("ru");

export const generateMetadata = route.generateMetadata;
export default route.ArticlePage;
