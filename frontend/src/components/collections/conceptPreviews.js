import { matchesDialect } from '@/utils/dialectTreeAggregation';

// Audio previews are a sample of public readings, not a complete dialect index.
// Keep the unfiltered page, including rows without a playable recording, intact.
export function previewDialects(concepts) {
  return concepts.flatMap((concept) => (concept.preview_variants || [])
    .map((variant) => variant.dialect).filter((dialect) => dialect?.qualified_code));
}

export function matchingPreviews(concepts, prefix) {
  if (!prefix) return concepts;
  return concepts.flatMap((concept) => {
    const variants = (concept.preview_variants || [])
      .filter((variant) => matchesDialect(variant.dialect, prefix));
    return variants.length ? [{ ...concept, preview_variants: variants }] : [];
  });
}
