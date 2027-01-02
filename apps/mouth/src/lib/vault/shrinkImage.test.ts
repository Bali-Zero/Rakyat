import { afterEach, describe, expect, it, vi } from "vitest";
import {
  SHRINK_ATTEMPTS,
  isShrinkableImageMime,
  needsClientImageConversion,
  shrinkImage,
} from "./shrinkImage";

function file(type: string, size = 16, name = "x"): File {
  return new File([new Uint8Array(size)], name, { type });
}

describe("shrinkImage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("exposes progressive downscale rungs down to 1024px", () => {
    expect(SHRINK_ATTEMPTS).toEqual([
      { maxSide: 2560, quality: 0.85 },
      { maxSide: 2048, quality: 0.8 },
      { maxSide: 1600, quality: 0.75 },
      { maxSide: 1280, quality: 0.72 },
      { maxSide: 1024, quality: 0.68 },
    ]);
  });

  it("recognizes jpeg, png, webp, heic, and heif as shrinkable image mimes", () => {
    expect(isShrinkableImageMime("image/jpeg")).toBe(true);
    expect(isShrinkableImageMime("image/png")).toBe(true);
    expect(isShrinkableImageMime("image/webp")).toBe(true);
    expect(isShrinkableImageMime("image/heic")).toBe(true);
    expect(isShrinkableImageMime("image/heif")).toBe(true);
    expect(isShrinkableImageMime("application/pdf")).toBe(false);
  });

  it("flags webp/heic/heif regardless of size and jpeg/png only when oversized", () => {
    expect(needsClientImageConversion(file("image/webp", 100), 1000)).toBe(
      true,
    );
    expect(needsClientImageConversion(file("image/heic", 100), 1000)).toBe(
      true,
    );
    expect(needsClientImageConversion(file("image/heif", 100), 1000)).toBe(
      true,
    );
    expect(needsClientImageConversion(file("image/jpeg", 100), 1000)).toBe(
      false,
    );
    expect(needsClientImageConversion(file("image/jpeg", 1001), 1000)).toBe(
      true,
    );
    expect(needsClientImageConversion(file("image/png", 1001), 1000)).toBe(
      true,
    );
    expect(needsClientImageConversion(file("application/pdf", 5000), 1000)).toBe(
      false,
    );
  });

  it("never re-encodes PDFs", async () => {
    expect(await shrinkImage(file("application/pdf"), 10)).toBeNull();
  });

  it("returns null (never throws) when the browser cannot decode images", async () => {
    vi.stubGlobal("createImageBitmap", undefined);
    expect(await shrinkImage(file("image/jpeg"), 10)).toBeNull();
    vi.stubGlobal(
      "createImageBitmap",
      vi.fn().mockRejectedValue(new Error("decode failed")),
    );
    expect(await shrinkImage(file("image/png"), 10)).toBeNull();
    expect(await shrinkImage(file("image/heic"), 10)).toBeNull();
  });

  it("keeps trying until the 1024px rung fits and outputs a .jpg file", async () => {
    const close = vi.fn();
    vi.stubGlobal(
      "createImageBitmap",
      vi.fn().mockResolvedValue({ width: 4000, height: 3000, close }),
    );
    const widths: number[] = [];
    const qualities: number[] = [];
    const origCreateElement = document.createElement.bind(document);
    vi.spyOn(document, "createElement").mockImplementation((tag: string) => {
      if (tag !== "canvas") return origCreateElement(tag);
      const canvas = {
        width: 0,
        height: 0,
        getContext: () => ({ drawImage: vi.fn() }),
        toBlob: (cb: (b: Blob | null) => void, _mime: string, q: number) => {
          widths.push(canvas.width);
          qualities.push(q);
          const bytes = q <= 0.68 ? 50 : 200;
          cb(new Blob([new Uint8Array(bytes)], { type: "image/jpeg" }));
        },
      };
      return canvas as unknown as HTMLCanvasElement;
    });

    const result = await shrinkImage(file("image/webp", 500, "scan.webp"), 100);
    expect(result).not.toBeNull();
    expect(result?.name).toBe("scan.jpg");
    expect(result?.type).toBe("image/jpeg");
    expect(result?.size).toBe(50);
    expect(widths).toEqual([2560, 2048, 1600, 1280, 1024]);
    expect(qualities).toEqual([0.85, 0.8, 0.75, 0.72, 0.68]);
    expect(close).toHaveBeenCalledTimes(1);
  });
});
