import React from "react";

/**
 * The kita shell drawn in grey while WorkspaceLayout waits for the profile
 * and the INTAKE gate probe (DAI-241). It replaces a centred spinner on a
 * blank canvas, so the first screen already has the workspace's shape: the
 * 216px rail on the left (md and up only, like the real sidebar) and the
 * header bar on top, in the same shell tokens AppSidebar and Header paint.
 *
 * Spec INTAKE §5 still holds: nothing usable is drawn before the gate
 * answers. No link, no menu label, no user data, no button and no children:
 * only aria-hidden shapes, plus one status element for screen readers. The
 * caller keeps the surrounding <main aria-busy="true">.
 * layout.skeleton.test.tsx pins all of this.
 */

const BAR = "block rounded-[3px] motion-safe:animate-pulse";
const BAR_FILL = { background: "var(--bz-surface-2, var(--bz-surface))" };
const RAIL_EDGE = "var(--nav-edge, var(--bz-border))";
const HEADER_HEIGHT = "var(--bz-header-height, 48px)";
const RAIL_ROWS = ["w-24", "w-32", "w-28", "w-20", "w-32", "w-24", "w-28"];

export function WorkspaceShellSkeleton() {
  return (
    <>
      <div aria-hidden="true" data-testid="workspace-shell-skeleton">
        {/* Rail: same width, background and edge as AppSidebar. */}
        <div
          data-testid="workspace-shell-skeleton-rail"
          className="hidden md:flex fixed left-0 top-0 h-screen flex-col border-r"
          style={{
            width: "var(--bz-sidebar-width, 216px)",
            background: "var(--nav-rail-bg, var(--bz-surface))",
            borderColor: RAIL_EDGE,
          }}
        >
          <div
            className="flex items-center justify-center border-b px-3"
            style={{ height: HEADER_HEIGHT, borderColor: RAIL_EDGE }}
          >
            <span className={`${BAR} h-4 w-20`} style={BAR_FILL} />
          </div>
          <div className="flex flex-col gap-[14px] px-3 pt-[18px]">
            <span className={`${BAR} h-2 w-14`} style={BAR_FILL} />
            {RAIL_ROWS.map((width, i) => (
              <span
                key={i}
                className={`${BAR} h-3 ${width}`}
                style={BAR_FILL}
              />
            ))}
          </div>
        </div>

        {/* Header bar and page canvas, offset like the real shell. */}
        <div className="md:ml-[216px] min-h-screen flex flex-col">
          <div
            className="flex items-center gap-3 border-b px-5"
            style={{
              height: HEADER_HEIGHT,
              background: "var(--nav-bg, var(--bz-surface))",
              borderColor: "var(--bz-border)",
            }}
          >
            <span className={`${BAR} h-3 w-28`} style={BAR_FILL} />
            <span
              className={`${BAR} hidden md:block h-9 flex-1 max-w-[420px] mx-2`}
              style={BAR_FILL}
            />
            <span
              className={`${BAR} ml-auto h-6 w-6 rounded-full`}
              style={BAR_FILL}
            />
          </div>
          <div className="flex-1 p-[var(--bz-product-page-gap)]">
            <span className={`${BAR} h-5 w-48 mb-3`} style={BAR_FILL} />
            <span className={`${BAR} h-3 w-72 max-w-full`} style={BAR_FILL} />
          </div>
        </div>
      </div>
      <div role="status" aria-label="Loading workspace" className="sr-only">
        Loading…
      </div>
    </>
  );
}
