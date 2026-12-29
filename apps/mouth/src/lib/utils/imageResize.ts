function loadImage(file: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Failed to read file"));
    reader.onload = (event) => {
      const image = new Image();
      image.onerror = () => reject(new Error("Failed to load image"));
      image.onload = () => resolve(image);
      image.src = event.target?.result as string;
    };
    reader.readAsDataURL(file);
  });
}

function createCanvas(width: number, height: number) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Failed to get canvas context");

  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  return { canvas, ctx };
}

function outputType(file: File) {
  return file.type === "image/png" ? "image/png" : "image/jpeg";
}

export async function resizeImage(
  file: File,
  maxWidth = 400,
  maxHeight = 400,
  quality = 0.85,
): Promise<string> {
  const image = await loadImage(file);
  let { width, height } = image;

  // Landscape uses the width limit. Portrait and square use the height limit.
  const landscape = width > height;
  if (landscape && width > maxWidth) {
    height = (height * maxWidth) / width;
    width = maxWidth;
  } else if (!landscape && height > maxHeight) {
    width = (width * maxHeight) / height;
    height = maxHeight;
  }

  const { canvas, ctx } = createCanvas(width, height);
  ctx.drawImage(image, 0, 0, width, height);
  return canvas.toDataURL(outputType(file), quality);
}

async function cropSquareCanvas(file: File, size: number) {
  const image = await loadImage(file);
  const { canvas, ctx } = createCanvas(size, size);
  const side = Math.min(image.width, image.height);
  const x = (image.width - side) / 2;
  const y = (image.height - side) / 2;
  ctx.drawImage(image, x, y, side, side, 0, 0, size, size);
  return canvas;
}

export async function cropToSquare(
  file: File,
  size = 400,
  quality = 0.85,
): Promise<string> {
  const canvas = await cropSquareCanvas(file, size);
  return canvas.toDataURL(outputType(file), quality);
}

/** Encode the same crop as a Blob for multipart avatar uploads. */
export async function cropToSquareBlob(
  file: File,
  size = 400,
  quality = 0.85,
): Promise<Blob> {
  const canvas = await cropSquareCanvas(file, size);
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => {
        if (blob) resolve(blob);
        else reject(new Error("Failed to encode image"));
      },
      outputType(file),
      quality,
    );
  });
}
