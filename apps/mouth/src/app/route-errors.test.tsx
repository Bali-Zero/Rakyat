import { fireEvent, render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { logger } from "@/lib/logger";
import BlogCategoryError from "./(blog)/[category]/error";
import ContactError from "./(blog)/contact/error";
import NewsError from "./(blog)/news/error";
import ServiceError from "./(blog)/services/[slug]/error";
import ServicesError from "./(blog)/services/error";
import TeamError from "./(blog)/team/error";
import BookChapterError from "./(book)/book/[chapter]/error";
import BookError from "./(book)/book/error";
import AdminCellError from "./(workspace)/admin/cell/error";
import SystemAdminError from "./(workspace)/admin/system/error";
import TeamActivityError from "./(workspace)/admin/team-activity/error";
import ClientAnalyticsError from "./(workspace)/clients/analytics/error";
import NewClientError from "./(workspace)/clients/new/error";
import GarudaVoaStaffError from "./(workspace)/garuda-voa/error";
import IntelligenceAnalyticsError from "./(workspace)/intelligence/analytics/error";
import ArticleComposerError from "./(workspace)/intelligence/article-composer/error";
import NewsRoomError from "./(workspace)/intelligence/news-room/error";
import VisaOracleError from "./(workspace)/intelligence/visa-oracle/error";
import LKPMReportError from "./(workspace)/lkpm/[id]/error";
import LKPMSubmitError from "./(workspace)/lkpm/submit/error";
import ProcessError from "./(workspace)/process/[id]/error";
import NewProcessError from "./(workspace)/process/new/error";
import NewSecondHomeCaseError from "./(workspace)/second-home/new/error";
import AppearanceSettingsError from "./(workspace)/settings/appearance/error";
import IntegrationsError from "./(workspace)/settings/integrations/error";
import ProfileSettingsError from "./(workspace)/settings/profile/error";
import AgentsError from "./agents/error";
import ChatError from "./chat/error";
import KBLIExplorerError from "./kbli-explorer/error";
import KBLICodeError from "./kbli/[code]/error";
import KBLINavigatorError from "./kbli/error";
import KBLISectorError from "./kbli/sectors/[id]/error";
import KBLISectorsError from "./kbli/sectors/error";
import PrimeError from "./prime/error";

vi.mock("@/lib/logger", () => ({ logger: { error: vi.fn() } }));
afterEach(() => vi.clearAllMocks());

it.each([
  ["Blog Category", BlogCategoryError],
  ["Contact", ContactError],
  ["News", NewsError],
  ["Service", ServiceError],
  ["Services", ServicesError],
  ["Team", TeamError],
  ["Book Chapter", BookChapterError],
  ["Book", BookError],
  ["Admin Cell", AdminCellError],
  ["System Admin", SystemAdminError],
  ["Team Activity", TeamActivityError],
  ["Client Analytics", ClientAnalyticsError],
  ["New Client", NewClientError],
  ["GARUDA VOA Practices", GarudaVoaStaffError, "GARUDA VOA staff error"],
  ["Intelligence Analytics", IntelligenceAnalyticsError],
  ["Article Composer", ArticleComposerError],
  ["News Room", NewsRoomError],
  ["Visa Oracle", VisaOracleError],
  ["LKPM Report", LKPMReportError],
  ["LKPM Submit", LKPMSubmitError],
  ["Process", ProcessError],
  ["New Process", NewProcessError],
  ["New Second Home Case", NewSecondHomeCaseError],
  ["Appearance Settings", AppearanceSettingsError],
  ["Integrations", IntegrationsError],
  ["Profile Settings", ProfileSettingsError],
  ["Agents", AgentsError],
  ["Chat", ChatError],
  ["KBLI Explorer", KBLIExplorerError],
  ["KBLI Code", KBLICodeError],
  ["KBLI Navigator", KBLINavigatorError],
  ["KBLI Sector", KBLISectorError],
  ["KBLI Sectors", KBLISectorsError],
  ["Prime", PrimeError],
] as const)(
  "%s reports each error once and retries in place",
  (title, Screen, customLog?: string) => {
    const log = customLog ?? `${title} Error`;
    const error = new Error("internal error");
    const reset = vi.fn();
    const url = window.location.href;
    const { getByRole, rerender, container } = render(
      <Screen error={error} reset={reset} />,
    );

    expect(getByRole("heading", { level: 2 }).textContent).toBe(
      `Couldn't Load ${title}`,
    );
    expect(container).not.toHaveTextContent(error.message);
    expect(logger.error).toHaveBeenCalledExactlyOnceWith(log, {}, error);

    const button = getByRole("button", { name: "Try Again" });
    button.focus();
    const retry = vi.fn();
    rerender(<Screen error={error} reset={retry} />);
    expect(logger.error).toHaveBeenCalledTimes(1);
    fireEvent.click(button);
    expect(reset).not.toHaveBeenCalled();
    expect(retry.mock.calls).toEqual([[]]);
    expect(button).toHaveFocus();
    expect(window.location.href).toBe(url);

    const next = new Error("second error");
    rerender(<Screen error={next} reset={retry} />);
    expect(logger.error).toHaveBeenCalledTimes(2);
    expect(logger.error).toHaveBeenLastCalledWith(log, {}, next);
  },
);
