import type { Metadata } from "next";
import { BreadcrumbJsonLd } from "@/components/seo";
import { BookPage } from "./BookPage";
import { bookTeamMembers } from "@/components/book/book-team";

export const metadata: Metadata = {
  alternates: {
    canonical: "https://balizero.com/book",
  },
  openGraph: {
    type: "website",
    siteName: "Bali Zero",
    url: "https://balizero.com/book",
    images: [
      {
        url: "/static/og-image.jpg",
        width: 1024,
        height: 1024,
        alt: "Bali Zero Book",
      },
    ],
  },
};

export default function BookRootPage() {
  return (
    <>
      <BreadcrumbJsonLd
        items={[
          { name: "Home", url: "https://balizero.com" },
          { name: "Book", url: "https://balizero.com/book" },
        ]}
      />
      <BookPage teamMembers={bookTeamMembers()} />
    </>
  );
}
