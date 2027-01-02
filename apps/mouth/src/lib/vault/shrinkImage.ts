/**
 * Re-encode a phone photo in the browser so it fits under `maxBytes` (and is
 * emitted as JPEG for upload formats the server accepts).
 *
 * Phone photos of a passport are often 4–8 MB (or HEIC/WebP), above what the
 * upload proxy can carry (see `uploadLimits.ts`). Downscaling progressively
 * keeps a document photo readable while bringing it to 1–2 MB.
 *
 * Returns a new JPEG `File` at or under `maxBytes`, or `null` when the
 * browser cannot decode/encode the image or no attempt fits. Never throws.
 */
export const SHRINK_ATTEMPTS: ReadonlyArray<{
  maxSide: number;
  quality: number;
}> = [
  { maxSide: 2560, quality: 0.85 },
  { maxSide: 2048, quality: 0.8 },
  { maxSide: 1600, quality: 0.75 },
  { maxSide: 1280, quality: 0.72 },
  { maxSide: 1024, quality: 0.68 },
];

const CONVERT_ALWAYS_MIMES = new Set([
  "image/webp",
  "image/heic",
  "image/heif",
]);

const SHRINKABLE_IMAGE_MIMES = new Set([
  "image/jpeg",
  "image/png",
  ...CONVERT_ALWAYS_MIMES,
]);

export function isShrinkableImageMime(mime: string): boolean {
  return SHRINKABLE_IMAGE_MIMES.has(mime.toLowerCase());
}

/**
 * True when a photo should pass through `shrinkImage` before upload:
 * - WebP/HEIC/HEIF are always converted to JPEG regardless of byte size.
 * - JPEG/PNG are re-encoded only when above `maxBytes`.
 */
export function needsClientImageConversion(
  file: Pick<File, "type" | "size">,
  maxBytes: number,
): boolean {
  const mime = file.type.toLowerCase();
  if (CONVERT_ALWAYS_MIMES.has(mime)) return true;
  if (mime === "image/jpeg" || mime === "image/png") {
    return file.size > maxBytes;
  }
  return false;
}

function jpegName(name: string): string {
  const base = name.replace(/\.[^./\\]+$/, "");
  return `${base || "photo"}.jpg`;
}

function toBlob(
  canvas: HTMLCanvasElement,
  quality: number,
): Promise<Blob | null> {
  return new Promise((resolve) => {
    canvas.toBlob((blob) => resolve(blob), "image/jpeg", quality);
  });
}

export async function shrinkImage(
  file: File,
  maxBytes: number,
): Promise<File | null> {
  if (!isShrinkableImageMime(file.type)) return null;
  if (typeof createImageBitmap !== "function") return null;
  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    return null;
  }
  try {
    for (const { maxSide, quality } of SHRINK_ATTEMPTS) {
      const scale = Math.min(
        1,
        maxSide / Math.max(bitmap.width, bitmap.height),
      );
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      const ctx = canvas.getContext("2d");
      if (!ctx) return null;
      ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      const blob = await toBlob(canvas, quality);
      if (blob && blob.size <= maxBytes) {
        return new File([blob], jpegName(file.name), { type: "image/jpeg" });
      }
    }
    return null;
  } catch {
    return null;
  } finally {
    bitmap.close?.();
  }
}
