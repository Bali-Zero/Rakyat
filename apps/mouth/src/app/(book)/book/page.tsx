import type { Metadata } from "next";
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
  },
};

export default function BookRootPage() {
  return <BookPage teamMembers={bookTeamMembers()} />;
}
