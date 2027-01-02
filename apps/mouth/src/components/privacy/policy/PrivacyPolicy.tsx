import type { Locale } from "@/i18n/types";
import { INK, inline, LegalPage, RULE } from "../LegalPage";
import { PrivacyChangeNotice } from "../PrivacyChangeNotice";
import { PrivacyRequestForm } from "../PrivacyRequestForm";
import { REQUEST_COPY } from "../request-copy";
import { POLICIES } from "./index";
import { policyPath } from "./path";
import type { PolicyBlock } from "./types";

function Block({ block }: { block: PolicyBlock }) {
  if ("h" in block)
    return (
      <h3 className="font-medium pt-2" style={INK}>
        {block.h}
      </h3>
    );
  if ("list" in block)
    return (
      <ul className="list-disc ml-6 space-y-1">
        {block.list.map((item) => (
          <li key={item}>{inline(item)}</li>
        ))}
      </ul>
    );
  if ("table" in block)
    return (
      <div className="overflow-x-auto" tabIndex={0} role="group">
        <table className="w-full text-left text-sm">
          <thead>
            <tr style={{ ...INK, borderBottom: RULE }}>
              {block.table.head.map((cell) => (
                <th key={cell} scope="col" className="py-2 pr-4 font-bold">
                  {cell}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {block.table.rows.map(([first, ...rest]) => (
              <tr
                key={first}
                className="align-top"
                style={{ borderBottom: RULE }}
              >
                <th scope="row" className="py-2 pr-4 font-medium" style={INK}>
                  {first}
                </th>
                {rest.map((cell) => (
                  <td key={cell} className="py-2 pr-4">
                    {inline(cell)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  return <p>{inline(block.p)}</p>;
}

export function PrivacyPolicy({ locale = "en" }: { locale?: Locale }) {
  const policy = POLICIES[locale];
  return (
    <LegalPage
      locale={locale}
      eyebrow={policy.eyebrow}
      title={policy.title}
      updated={policy.updated}
      path={policyPath}
    >
      <PrivacyChangeNotice locale={locale} />
      <p className="text-lg pb-8">
        {policy.lead}{" "}
        <a
          href="#request"
          className="underline"
          style={{ color: "var(--r19-copper)" }}
        >
          {REQUEST_COPY[locale].title}
        </a>
      </p>
      {policy.sections.map((section) => (
        <section
          key={section.title}
          className="space-y-4 py-8"
          style={{ borderTop: RULE }}
        >
          <h2 className="text-xl font-bold tracking-tight" style={INK}>
            {section.title}
          </h2>
          {section.blocks.map((block, i) => (
            <Block key={i} block={block} />
          ))}
        </section>
      ))}
      <section
        id="request"
        className="space-y-4 py-8 scroll-mt-24"
        style={{ borderTop: RULE }}
      >
        <h2 className="text-xl font-bold tracking-tight" style={INK}>
          {REQUEST_COPY[locale].title}
        </h2>
        <PrivacyRequestForm locale={locale} />
      </section>
    </LegalPage>
  );
}
