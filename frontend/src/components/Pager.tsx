/** One way to page every list in the application.
 *
 * Back · page N of M · Next, and a line that says what is being shown of what.
 * Fifty per page everywhere, because the same control on every screen is worth
 * more than a page size tuned per screen; a list that grew by "show more" had no
 * way back and no position, and seven lists truncated with no control at all.
 *
 * Server-side lists pass `total` and read `offset`; client-side lists hand the
 * whole array to `paged()` and render the slice. Either way the reader sees the
 * same control.
 */
export const PAGE_SIZE = 50;

export function Pager({ total, offset, onOffset, noun = "rows", testid = "pager" }: {
  total: number;
  offset: number;
  onOffset: (offset: number) => void;
  noun?: string;
  testid?: string;
}) {
  if (total <= PAGE_SIZE) return null;
  const pages = Math.ceil(total / PAGE_SIZE);
  const page = Math.floor(offset / PAGE_SIZE) + 1;
  const from = offset + 1;
  const to = Math.min(offset + PAGE_SIZE, total);
  return (
    <div className="pager" data-testid={testid} role="navigation" aria-label="Pages">
      <button className="secondary" disabled={page <= 1} data-testid={`${testid}-back`}
              onClick={() => onOffset(Math.max(0, offset - PAGE_SIZE))}>
        ← Back
      </button>
      <span className="pos" data-testid={`${testid}-position`}>
        {from}–{to} of {total} {noun} · page {page} of {pages}
      </span>
      <button className="secondary" disabled={page >= pages} data-testid={`${testid}-next`}
              onClick={() => onOffset(offset + PAGE_SIZE)}>
        Next →
      </button>
    </div>
  );
}

/** The page of a client-side list. */
export function paged<T>(rows: T[], offset: number): T[] {
  return rows.slice(offset, offset + PAGE_SIZE);
}

/** Keep an offset inside the list it pages: a filter that shrinks the list
 * must not leave the reader on a page that no longer exists. */
export function clampOffset(offset: number, total: number): number {
  if (total === 0) return 0;
  const last = Math.floor((total - 1) / PAGE_SIZE) * PAGE_SIZE;
  return Math.min(offset, last);
}
