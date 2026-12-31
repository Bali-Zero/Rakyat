import type { Metadata } from "next";
import { BreadcrumbJsonLd } from "@/components/seo";
import { BookPage } from "./BookPage";
import { bookTeamMembers } from "@/components/book/book-team";

const BOOK_TITLE = "The story | Bali Zero";
const BOOK_DESCRIPTION =
  "From CV Bayu Santero (2006) to Bali Zero (2020). Indonesia's only AI-first agency.";

export const metadata: Metadata = {
  alternates: {
    canonical: "https://balizero.com/book",
  },
  openGraph: {
    type: "website",
    siteName: "Bali Zero",
    url: "https://balizero.com/book",
    title: BOOK_TITLE,
    description: BOOK_DESCRIPTION,
    images: [
      {
        url: "/static/og-image.jpg",
        width: 1024,
        height: 1024,
        alt: "Bali Zero Book",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    site: "@balizero",
    creator: "@balizero",
    title: BOOK_TITLE,
    description: BOOK_DESCRIPTION,
    images: ["/static/og-image.jpg"],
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
