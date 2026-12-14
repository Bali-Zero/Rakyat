interface BrandWordmarkProps {
  prefix?: string;
  prefixClassName?: string;
  suffix?: string;
  suffixClassName?: string;
  brandClassName: string;
  loading?: "lazy" | "eager";
}

/**
 * Renders the split geometric "BALI ZERO" mark using CSS-generated glyphs for
 * decorative fragments while exposing a single unbroken string (`Bali Zero`)
 * to crawlers, extractors, and screen readers.
 */
export function BrandWordmark({
  prefix = "",
  prefixClassName,
  suffix = "",
  suffixClassName,
  brandClassName,
  loading,
}: BrandWordmarkProps) {
  return (
    <>
      <span className="sr-only">{`${prefix}Bali Zero${suffix}`}</span>
      {prefix ? (
        <span
          aria-hidden="true"
          className={
            prefixClassName
              ? `${prefixClassName} brand-wordmark-glyph`
              : "brand-wordmark-glyph"
          }
          data-glyph={prefix.trimEnd()}
        />
      ) : null}
      <span aria-hidden="true" className={brandClassName}>
        <img
          alt=""
          className="brand-logo-3-img"
          decoding="async"
          height="120"
          loading={loading}
          src="/assets/r19/brand-3.webp"
          width="120"
        />
        <span className="brand-wordmark-glyph" data-glyph="ALI" />
        <span className="brand-zero">
          <span className="brand-wordmark-glyph" data-glyph="ZER" />
          <span className="brand-om-circle" />
        </span>
      </span>
      {suffix ? (
        <span
          aria-hidden="true"
          className={
            suffixClassName
              ? `${suffixClassName} brand-wordmark-glyph`
              : "brand-wordmark-glyph"
          }
          data-glyph={suffix.trimStart()}
        />
      ) : null}
    </>
  );
}
