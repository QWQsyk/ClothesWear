/**
 * Smaller WebP version of a private /images/... file for lists and previews.
 * The backend snaps `width` to 200 / 320 / 500 / 800 / 1200 and caches the result.
 * Anything that isn't one of our image paths (blob:, data:, external URLs) is returned unchanged.
 */
export function thumb(url: string | null | undefined, width: number): string {
  if (!url) return "";
  if (!url.startsWith("/images/")) return url;
  const sep = url.includes("?") ? "&" : "?";
  return `${url}${sep}w=${width}`;
}
