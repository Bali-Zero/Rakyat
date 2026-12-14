import type { Metadata } from "next";
import type { ReactNode } from "react";
import {
  assertValidBlogCategoryOrNotFound,
  buildLocaleCategoryMetadata,
} from "@/app/(blog)/_lib/locale-category-layout";

const baseUrl = process.env.NEXT_PUBLIC_PUBLIC_URL || "https://balizero.com";

export async function generateMetadata({
  params,
}: {
  params: Promise<{ category: string }>;
}): Promise<Metadata> {
  const { category } = await params;
  const canonical = `${baseUrl}/id/${category}`;
  const meta = buildLocaleCategoryMetadata("id", category, canonical);
  if (!meta.openGraph) return meta;
  return {
    ...meta,
    alternates: {
      canonical: `${baseUrl}/id/${category}`,
    },
  };
}

export default async function IndonesianCategoryLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ category: string }>;
}) {
  const { category } = await params;
  return assertValidBlogCategoryOrNotFound(category, children);
}
