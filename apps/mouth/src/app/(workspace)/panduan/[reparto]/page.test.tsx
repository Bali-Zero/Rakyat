import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import PanduanIndexPage from "../page";
import PanduanDepartmentPage, { generateMetadata } from "./page";
import { dynamic as panduanDynamic } from "../layout";
import { BASICS, DEPARTMENTS, getDepartment } from "../_lib/content";

vi.mock("next/link", () => ({
  default: ({
    children,
    href,
    ...props
  }: React.AnchorHTMLAttributes<HTMLAnchorElement> & {
    children: React.ReactNode;
    href: string;
  }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

const notFoundMock = vi.hoisted(() =>
  vi.fn(() => {
    throw new Error("NEXT_NOT_FOUND");
  }),
);

vi.mock("next/navigation", () => ({
  notFound: notFoundMock,
}));

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PUBLIC_DIR = path.resolve(HERE, "..", "..", "..", "..", "..", "public");

async function renderDepartment(slug: string) {
  const tree = await PanduanDepartmentPage({
    params: Promise.resolve({ reparto: slug }),
  });
  render(tree);
}

describe("panduan content contract", () => {
  it("every department has a unique slug and the three guide sections", () => {
    const slugs = DEPARTMENTS.map((d) => d.slug);
    expect(new Set(slugs).size).toBe(slugs.length);
    // The six departments are the guide's contract: losing one silently is
    // a regression, so the list is pinned, not just counted.
    expect(slugs).toEqual([
      "konsultan",
      "pajak",
      "hr",
      "operasional",
      "keuangan",
      "marketing",
    ]);
    for (const dept of DEPARTMENTS) {
      expect(dept.morning.length, dept.slug).toBeGreaterThan(0);
      expect(dept.tasks.length, dept.slug).toBeGreaterThan(0);
      expect(dept.problems.length, dept.slug).toBeGreaterThan(0);
      for (const task of dept.tasks) {
        // The mandate: three or four steps per task, no more.
        expect(task.steps.length, `${dept.slug}/${task.id}`).toBeGreaterThanOrEqual(3);
        expect(task.steps.length, `${dept.slug}/${task.id}`).toBeLessThanOrEqual(4);
      }
    }
  });

  it("every picture exists on disk and carries an alt text", () => {
    for (const dept of DEPARTMENTS) {
      for (const task of dept.tasks) {
        if (!task.image) continue;
        expect(task.image.alt.length, `${dept.slug}/${task.id}`).toBeGreaterThan(0);
        const file = path.join(PUBLIC_DIR, task.image.src);
        expect(existsSync(file), task.image.src).toBe(true);
      }
    }
  });

  it("the basics open with login and point at real workspace routes", () => {
    expect(BASICS.length).toBeGreaterThanOrEqual(4);
    expect(BASICS[0].text).toContain("kita.balizero.com");
    for (const item of BASICS) {
      if (item.href) expect(item.href.startsWith("/")).toBe(true);
    }
  });

  it("getDepartment finds by slug and refuses unknown slugs", () => {
    expect(getDepartment("konsultan")?.slug).toBe("konsultan");
    expect(getDepartment("not-a-dept")).toBeUndefined();
  });
});

describe("panduan index page", () => {
  it("renders the front door with one card per department", () => {
    render(<PanduanIndexPage />);
    expect(screen.getByText("Cara pakai Kita")).toBeInTheDocument();
    for (const dept of DEPARTMENTS) {
      const card = screen.getByText(dept.title).closest("a");
      expect(card).toHaveAttribute("href", `/panduan/${dept.slug}`);
    }
  });
});

describe("panduan department page", () => {
  it("stays behind the session gate: the section is force-dynamic, never prerendered", () => {
    // The build guard (scripts/lib/prerendered-workspace-baseline.mjs) fails
    // on any NEW prerendered (workspace) route. The guide's layout must keep
    // the whole section per-request, like messages/ and privacy-requests/.
    expect(panduanDynamic).toBe("force-dynamic");
  });

  it.each(DEPARTMENTS.map((d) => [d.slug, d.title] as const))(
    "renders %s with morning, steps and problems",
    async (slug, title) => {
      await renderDepartment(slug);
      expect(screen.getByText(title)).toBeInTheDocument();
      expect(screen.getByText("Setiap pagi")).toBeInTheDocument();
      expect(screen.getByText("Kalau bermasalah")).toBeInTheDocument();
      const dept = getDepartment(slug)!;
      for (const task of dept.tasks) {
        expect(screen.getByText(task.title)).toBeInTheDocument();
        for (const step of task.steps) {
          expect(screen.getByText(step)).toBeInTheDocument();
        }
        if (task.image) {
          expect(screen.getByAltText(task.image.alt)).toHaveAttribute(
            "src",
            task.image.src,
          );
        }
      }
      expect(screen.getByText("← Semua panduan")).toHaveAttribute(
        "href",
        "/panduan",
      );
    },
  );

  it("rejects an unknown department via notFound instead of rendering a shell", async () => {
    await expect(
      PanduanDepartmentPage({
        params: Promise.resolve({ reparto: "not-a-dept" }),
      }),
    ).rejects.toThrow("NEXT_NOT_FOUND");
    expect(notFoundMock).toHaveBeenCalled();
  });

  it("metadata names the department, and never mints a title from an unknown slug", async () => {
    const known = await generateMetadata({
      params: Promise.resolve({ reparto: "konsultan" }),
    });
    expect(known.title).toContain("Tim Konsultan");
    const unknown = await generateMetadata({
      params: Promise.resolve({ reparto: "<script>" }),
    });
    expect(unknown.title).toBe("Page not found");
  });
});
