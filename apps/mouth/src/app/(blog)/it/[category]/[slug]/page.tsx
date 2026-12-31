import { localizedArticleRoute } from "@/app/(blog)/_lib/localized-article-route";

export const revalidate = 3600;

const route = localizedArticleRoute("it");

export const generateMetadata = route.generateMetadata;
export default route.ArticlePage;
