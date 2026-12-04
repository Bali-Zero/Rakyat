import { redirect } from "next/navigation";

export default async function HrPage({
  searchParams,
}: {
  searchParams: Promise<{ person?: string | string[] }>;
}) {
  const { person } = await searchParams;
  const selected = Array.isArray(person) ? person[0] : person;

  redirect(
    selected ? `/hr/me?person=${encodeURIComponent(selected)}` : "/hr/me",
  );
}
