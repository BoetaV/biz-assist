"use client";

import { Eraser } from "lucide-react";
import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef } from "react";

export type SignatureHandle = { toBlob: () => Promise<Blob | null> };

/** Draw with a finger, pen or mouse. Always dark ink on white, whatever the theme. */
export const SignaturePad = forwardRef<SignatureHandle, { onChange: (signed: boolean) => void }>(function SignaturePad(
  { onChange },
  ref,
) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const last = useRef<[number, number] | null>(null);

  const clear = useCallback(() => {
    const c = canvas.current;
    const ctx = c?.getContext("2d");
    if (!c || !ctx) return;
    const ratio = window.devicePixelRatio || 1;
    c.width = c.clientWidth * ratio;
    c.height = c.clientHeight * ratio;
    ctx.scale(ratio, ratio);
    ctx.lineWidth = 2.5;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.strokeStyle = "#0f172a";
    onChange(false);
  }, [onChange]);

  useEffect(clear, [clear]);

  useImperativeHandle(ref, () => ({
    toBlob: () => new Promise((resolve) => (canvas.current ? canvas.current.toBlob(resolve, "image/png") : resolve(null))),
  }));

  const point = (e: React.PointerEvent<HTMLCanvasElement>): [number, number] => {
    const box = e.currentTarget.getBoundingClientRect();
    return [e.clientX - box.left, e.clientY - box.top];
  };

  return (
    <div>
      <div className="mb-1.5 flex items-center justify-between">
        <span id="signature-label" className="text-sm font-medium">
          Signature
        </span>
        <button type="button" onClick={clear} className="inline-flex min-h-9 items-center gap-1.5 rounded-md px-2 text-sm font-medium text-foreground-secondary hover:text-foreground">
          <Eraser className="size-4" aria-hidden /> Clear
        </button>
      </div>
      <canvas
        ref={canvas}
        role="img"
        aria-labelledby="signature-label"
        className="h-44 w-full touch-none rounded-xl border-2 border-dashed border-border bg-white"
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId);
          last.current = point(e);
        }}
        onPointerMove={(e) => {
          const ctx = canvas.current?.getContext("2d");
          if (!last.current || !ctx) return;
          const next = point(e);
          ctx.beginPath();
          ctx.moveTo(...last.current);
          ctx.lineTo(...next);
          ctx.stroke();
          last.current = next;
          onChange(true);
        }}
        onPointerUp={() => (last.current = null)}
        onPointerCancel={() => (last.current = null)}
      />
    </div>
  );
});
