import { localizedArticleRoute } from "@/app/(blog)/_lib/localized-article-route";

const route = localizedArticleRoute("it");

export const generateMetadata = route.generateMetadata;
export default route.ArticlePage;
