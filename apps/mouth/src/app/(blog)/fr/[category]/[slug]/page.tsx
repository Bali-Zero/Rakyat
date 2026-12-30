import { localizedArticleRoute } from "@/app/(blog)/_lib/localized-article-route";

const route = localizedArticleRoute("fr");

export const generateMetadata = route.generateMetadata;
export default route.ArticlePage;
