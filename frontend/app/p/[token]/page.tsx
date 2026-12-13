"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, CheckCircle2, Loader2, MapPin, X } from "lucide-react";
import { useParams } from "next/navigation";
import { useCallback, useRef, useState } from "react";
import { SignaturePad, type SignatureHandle } from "@/components/deliveries/SignaturePad";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { ApiError, api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { shrinkPhoto } from "@/lib/images";
import type { PublicDelivery } from "@/lib/schemas";

const MAX_PHOTOS = 4;
const qtyText = (q: string) => q.replace(".", ",");

/** What the QR code on a delivery note opens: the driver hands over the phone to sign. No login. */
export default function SignDeliveryPage() {
  const { token } = useParams<{ token: string }>();
  const q = useQuery({ queryKey: ["public-delivery", token], queryFn: () => api.publicDeliveries.get(token), retry: 1 });
  return (
    <main id="main" className="mx-auto min-h-dvh max-w-lg px-4 py-6">
      {q.isPending ? (
        <div className="card h-72 animate-pulse" aria-busy aria-label="Loading delivery note" />
      ) : q.isError ? (
        <div className="card p-6 text-center">
          <h1 className="text-lg font-semibold">We can&apos;t open this delivery note</h1>
          <p className="mt-2 text-sm text-foreground-secondary">
            {q.error instanceof ApiError ? "The link isn't valid. Scan the code on the page again." : "Check your connection and try again."}
          </p>
          <Button variant="outline" className="mt-4" onClick={() => void q.refetch()}>
            Try again
          </Button>
        </div>
      ) : q.data.can_sign ? (
        <SignForm token={token} note={q.data} />
      ) : (
        <Done note={q.data} />
      )}
    </main>
  );
}

function Header({ note }: { note: PublicDelivery }) {
  return (
    <header className="mb-5">
      {/* eslint-disable-next-line @next/next/no-img-element -- the business's own logo, any size */}
      {note.logo_url && <img src={note.logo_url} alt="" className="mb-3 max-h-12 max-w-40 object-contain" />}
      <p className="text-sm text-foreground-secondary">{note.business_name}</p>
      <h1 className="text-xl font-semibold tracking-tight">
        Delivery note <span className="money">{note.number}</span>
      </h1>
      <p className="mt-1 text-sm">For {note.customer_name}</p>
    </header>
  );
}

function Done({ note }: { note: PublicDelivery }) {
  return (
    <>
      <Header note={note} />
      <div className="card p-6 text-center">
        {note.status === "cancelled" ? (
          <p className="font-semibold">This delivery note was cancelled.</p>
        ) : (
          <>
            <CheckCircle2 className="mx-auto size-12 text-success" aria-hidden />
            <p className="mt-3 text-lg font-semibold">Delivery recorded</p>
            {note.delivered_at && <p className="mt-1 text-sm text-foreground-secondary">{formatDate(note.delivered_at)}</p>}
          </>
        )}
      </div>
    </>
  );
}

function SignForm({ token, note }: { token: string; note: PublicDelivery }) {
  const qc = useQueryClient();
  const pad = useRef<SignatureHandle>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [qty, setQty] = useState<Record<string, string>>(() => Object.fromEntries(note.lines.map((l) => [l.id, qtyText(l.qty_ordered)])));
  const [name, setName] = useState("");
  const [reason, setReason] = useState("");
  const [photos, setPhotos] = useState<File[]>([]);
  const [signed, setSigned] = useState(false);
  const [gps, setGps] = useState<{ lat: string; lng: string } | null>(null);
  const [gpsNote, setGpsNote] = useState<string | null>(null);

  const lines = note.lines.map((l) => ({ ...l, value: Number((qty[l.id] ?? "").replace(",", ".") || "NaN") }));
  const bad = lines.some((l) => !Number.isFinite(l.value) || l.value < 0 || l.value > Number(l.qty_ordered));
  const short = lines.some((l) => l.value < Number(l.qty_ordered));

  const locate = useCallback(() => {
    if (!("geolocation" in navigator)) return setGpsNote("This phone can't share its location.");
    setGpsNote("Finding your location…");
    navigator.geolocation.getCurrentPosition(
      (p) => {
        setGps({ lat: p.coords.latitude.toFixed(6), lng: p.coords.longitude.toFixed(6) });
        setGpsNote(null);
      },
      () => setGpsNote("Location not added. You can sign without it."),
      { enableHighAccuracy: true, timeout: 15_000 },
    );
  }, []);

  const send = useMutation({
    mutationFn: async () => {
      const signature = await pad.current?.toBlob();
      if (!signature) throw new Error("no signature");
      const form = new FormData();
      form.append(
        "data",
        JSON.stringify({
          signed_by: name.trim(),
          lines: lines.map((l) => ({ id: l.id, qty: String(l.value) })),
          reason: short ? reason.trim() || null : null,
          ...gps,
        }),
      );
      form.append("signature", signature, "signature.png");
      for (const p of photos) form.append("photos", await shrinkPhoto(p), "photo.jpg");
      await api.publicDeliveries.sign(token, form);
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["public-delivery", token] }),
  });

  return (
    <>
      <Header note={note} />
      <form
        onSubmit={(e) => {
          e.preventDefault();
          send.mutate();
        }}
        className="flex flex-col gap-5"
      >
        {(note.deliver_to || note.instructions) && (
          <div className="card p-4 text-sm">
            {note.deliver_to && <p className="whitespace-pre-line">{note.deliver_to}</p>}
            {note.instructions && <p className="mt-2 font-medium">{note.instructions}</p>}
          </div>
        )}

        <section className="card p-4" aria-labelledby="goods">
          <h2 id="goods" className="font-semibold">Check the goods</h2>
          <p className="text-sm text-muted">Change the number if something is missing or damaged.</p>
          <ul className="mt-3 flex flex-col divide-y divide-border">
            {lines.map((l) => (
              <li key={l.id} className="flex items-center gap-3 py-3">
                <label htmlFor={`q-${l.id}`} className="min-w-0 flex-1 text-sm">
                  <span className="whitespace-pre-line">{l.description}</span>
                  <span className="block text-xs text-muted">
                    {qtyText(l.qty_ordered)} {l.unit && l.unit !== "each" ? l.unit : ""} sent
                  </span>
                </label>
                <Input id={`q-${l.id}`} inputMode="decimal" className="money w-20 text-right" value={qty[l.id] ?? ""} onChange={(e) => setQty((s) => ({ ...s, [l.id]: e.target.value }))} />
              </li>
            ))}
          </ul>
          {bad && <p role="alert" className="text-sm text-danger-text">Received can&apos;t be more than what was sent.</p>}
          {short && !bad && (
            <Field label="What's wrong?" htmlFor="reason" optional>
              <Textarea id="reason" rows={2} maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. 2 bags torn" />
            </Field>
          )}
        </section>

        <section className="card flex flex-col gap-4 p-4" aria-labelledby="sign">
          <h2 id="sign" className="font-semibold">Customer signs here</h2>
          <Field label="Your name" htmlFor="name">
            <Input id="name" autoComplete="off" required minLength={2} maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <SignaturePad ref={pad} onChange={setSigned} />
        </section>

        <section className="card flex flex-col gap-3 p-4" aria-labelledby="extras">
          <h2 id="extras" className="font-semibold">
            Photo and location <span className="text-sm font-normal text-muted">(optional)</span>
          </h2>
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            capture="environment"
            className="sr-only"
            tabIndex={-1}
            aria-hidden
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) setPhotos((p) => [...p, f].slice(0, MAX_PHOTOS));
              e.target.value = "";
            }}
          />
          {photos.map((p, i) => (
            <p key={`${p.name}-${i}`} className="flex items-center justify-between rounded-xl bg-surface-muted px-3 py-1 text-sm">
              Photo {i + 1}
              <button type="button" onClick={() => setPhotos((all) => all.filter((_, j) => j !== i))} className="grid size-10 place-items-center rounded-lg text-muted" aria-label={`Remove photo ${i + 1}`}>
                <X className="size-4" />
              </button>
            </p>
          ))}
          <div className="grid grid-cols-2 gap-2">
            <Button type="button" variant="outline" onClick={() => fileRef.current?.click()} disabled={photos.length >= MAX_PHOTOS}>
              <Camera aria-hidden /> Add photo
            </Button>
            <Button type="button" variant="outline" onClick={locate} disabled={gps !== null}>
              <MapPin aria-hidden /> {gps ? "Added" : "Add location"}
            </Button>
          </div>
          {gpsNote && <p role="status" className="text-sm text-muted">{gpsNote}</p>}
        </section>

        {send.isError && (
          <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
            {send.error instanceof ApiError ? send.error.userMessage : "Not sent. Check your connection and tap again; nothing you entered is lost."}
          </p>
        )}
        <Button type="submit" size="lg" disabled={send.isPending || bad || !signed || name.trim().length < 2}>
          {send.isPending && <Loader2 className="animate-spin" aria-hidden />}
          Confirm delivery
        </Button>
        <p className="pb-6 text-center text-xs text-muted">
          Your name, signature and any photo or location you add are kept by {note.business_name} as proof of this delivery.
        </p>
      </form>
    </>
  );
}
