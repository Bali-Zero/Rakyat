import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import {
  LedgerSection,
  Masthead,
  Notice,
  NumberedList,
  SERIF,
} from "@/components/workspace/r19";
import { getDepartment } from "../_lib/content";

interface PageProps {
  params: Promise<{ reparto: string }>;
}

export async function generateMetadata({
  params,
}: PageProps): Promise<Metadata> {
  const { reparto } = await params;
  const dept = getDepartment(reparto);
  if (!dept) {
    return { title: "Page not found", robots: { index: false, follow: false } };
  }
  return {
    title: `${dept.title} — Panduan Kita`,
    robots: { index: false, follow: false },
  };
}

/**
 * One department's guide page: what to do every morning, how to do the two
 * or three most common tasks in numbered steps with a picture, and what to
 * do when something goes wrong. Static content, rendered per request behind
 * the session gate (panduan/layout.tsx is force-dynamic), one column — a
 * phone reads it in about two minutes. An unknown slug hits notFound() and
 * renders the not-found UI, never a guide shell (the HTTP status under the
 * workspace loading.tsx streaming boundary is not asserted here).
 */
export default async function PanduanDepartmentPage({ params }: PageProps) {
  const { reparto } = await params;
  const dept = getDepartment(reparto);
  if (!dept) notFound();

  return (
    <div className="mx-auto w-full max-w-[720px] pb-10">
      <Masthead eyebrow="PANDUAN KITA" title={dept.title} sub={dept.who} />

      <LedgerSection n={1} title="Setiap pagi">
        <NumberedList
          items={dept.morning.map((item, i) => ({
            id: `morning-${i}`,
            title: item.href ? (
              <Link
                href={item.href}
                className="underline decoration-[var(--bz-border-hover)] underline-offset-2 transition-colors hover:text-[var(--bz-copper-text)]"
              >
                {item.text}
              </Link>
            ) : (
              item.text
            ),
            detail: item.detail,
          }))}
        />
      </LedgerSection>

      {dept.tasks.map((task, taskIndex) => (
        <LedgerSection
          key={task.id}
          n={taskIndex + 2}
          title={task.title}
          className="mt-6"
        >
          <NumberedList
            items={task.steps.map((step, i) => ({
              id: `${task.id}-step-${i}`,
              title: step,
            }))}
          />
          {task.image ? (
            <figure className="mt-3">
              {/* Plain img: the mockups are static SVGs with invented data,
                  no optimizer needed and no client JS. */}
              <img
                src={task.image.src}
                alt={task.image.alt}
                loading="lazy"
                className="w-full rounded-lg border border-[var(--bz-border)] bg-[var(--bz-card)]"
              />
              <figcaption className="mt-1.5 text-[11px] text-[var(--tx-secondary)]">
                {task.image.alt}
              </figcaption>
            </figure>
          ) : null}
        </LedgerSection>
      ))}

      <LedgerSection
        n={dept.tasks.length + 2}
        title="Kalau bermasalah"
        className="mt-6"
      >
        <ul className="flex flex-col">
          {dept.problems.map((problem, i) => (
            <li
              key={i}
              className="border-b border-[var(--bz-border)] py-2.5 first:border-t"
            >
              <span className="block font-semibold">{problem.problem}</span>
              <span className="mt-0.5 block text-[12px] text-[var(--tx-secondary)]">
                {problem.fix}
              </span>
            </li>
          ))}
        </ul>
      </LedgerSection>

      <Notice tone="wait" className="mt-6">
        Masih bingung? Klik <strong style={SERIF}>Zantara</strong> di menu kiri
        (atau tekan ⌘J / Ctrl+J) dan tanya dengan bahasamu sendiri.
      </Notice>

      <p className="mt-6">
        <Link
          href="/panduan"
          className="text-[13px] underline decoration-[var(--bz-border-hover)] underline-offset-2 transition-colors hover:text-[var(--bz-copper-text)]"
        >
          ← Semua panduan
        </Link>
      </p>
    </div>
  );
}
