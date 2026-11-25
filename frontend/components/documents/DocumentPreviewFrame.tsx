"use client";

import { Loader2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";

const PAGE_WIDTH = 820; // px: the template's A4 sheet (210mm) plus a little margin

/**
 * The server-rendered document (same HTML as the PDF), scaled to fit its column.
 * Sandboxed without scripts; `allow-same-origin` only so we can measure the page height.
 */
export function DocumentPreviewFrame({
  html,
  loading,
  title,
  className,
}: {
  html: string | undefined;
  loading?: boolean;
  title: string;
  className?: string;
}) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const frameRef = useRef<HTMLIFrameElement>(null);
  const [scale, setScale] = useState(0.5);
  const [height, setHeight] = useState(1160);

  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => {
      if (entry) setScale(Math.min(1, entry.contentRect.width / PAGE_WIDTH));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const measure = () => {
    const doc = frameRef.current?.contentDocument;
    if (doc?.documentElement) setHeight(Math.max(1160, doc.documentElement.scrollHeight));
  };

  return (
    <div ref={wrapRef} className={cn("relative w-full", className)}>
      <div
        className="overflow-hidden rounded-xl border border-border bg-white shadow-card"
        style={{ height: height * scale }}
      >
        {html !== undefined && (
          <iframe
            ref={frameRef}
            title={title}
            srcDoc={html}
            sandbox="allow-same-origin"
            onLoad={measure}
            className="origin-top-left border-0"
            style={{ width: PAGE_WIDTH, height, transform: `scale(${scale})` }}
          />
        )}
      </div>
      {(loading || html === undefined) && (
        <div className="absolute top-3 right-3 flex items-center gap-1.5 rounded-full bg-surface/90 px-2.5 py-1 text-xs text-muted shadow-card" role="status">
          <Loader2 className="size-3.5 animate-spin" aria-hidden /> Updating preview
        </div>
      )}
    </div>
  );
}
