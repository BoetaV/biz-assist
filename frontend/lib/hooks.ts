"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

/** The value, updated only after it stops changing for `ms`. */
export function useDebounced<T>(value: T, ms = 250): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return debounced;
}

/**
 * Open state for a slide-over that can also be opened by a URL flag, e.g. `/customers?new=1`
 * from the "+ New" menu. Closing removes the flag so a refresh doesn't reopen it.
 */
export function useUrlFlag(flag: string): [boolean, (open: boolean) => void] {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const fromUrl = params.get(flag) === "1";
  const [open, setOpenState] = useState(fromUrl);

  useEffect(() => {
    if (fromUrl) setOpenState(true);
  }, [fromUrl]);

  const setOpen = useCallback(
    (next: boolean) => {
      setOpenState(next);
      if (!next && params.has(flag)) {
        const rest = new URLSearchParams(params);
        rest.delete(flag);
        router.replace(rest.size ? `${pathname}?${rest}` : pathname, { scroll: false });
      }
    },
    [flag, params, pathname, router],
  );
  return [open, setOpen];
}
