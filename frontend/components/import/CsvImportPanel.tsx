"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Download, FileSpreadsheet, Loader2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { SlideOver } from "@/components/layout/SlideOver";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, type ImportKind } from "@/lib/api";
import type { ImportResult } from "@/lib/schemas";
import { cn } from "@/lib/utils";

const CONFIG: Record<
  ImportKind,
  {
    noun: string;
    nounOne: string;
    labels: Record<string, string>;
    columns: string[];
    template: string;
    hint: string;
  }
> = {
  customers: {
    noun: "customers",
    nounOne: "customer",
    labels: {
      name: "Name",
      contact_person: "Contact",
      email: "Email",
      phone_whatsapp: "Phone",
      address: "Address",
      vat_no: "VAT number",
      tags: "Tags",
      notes: "Notes",
      credit_limit: "Credit limit",
    },
    columns: ["name", "contact_person", "email", "phone_whatsapp"],
    template:
      "Name,Contact person,Email,Phone,Address,VAT number,Tags,Notes,Credit limit\r\n" +
      'Khumalo Construction,Sipho Khumalo,sipho@example.co.za,082 123 4567,"12 Main Rd, Durban",4123456789,VIP;Construction,Pays on the 25th,50000\r\n',
    hint: "Only a Name column is required. Duplicates (same email, or same name) are skipped. Imported customers are not opted in to WhatsApp.",
  },
  products: {
    noun: "products",
    nounOne: "product",
    labels: {
      name: "Name",
      description: "Description",
      unit: "Unit",
      unit_price: "Price",
      vat_applicable: "VAT",
    },
    columns: ["name", "unit", "unit_price"],
    template:
      "Name,Description,Unit,Price,VAT\r\n" +
      "Geyser install,150L incl. labour,job,4500.00,yes\r\n" +
      "Copper pipe 15mm,,m,85.50,yes\r\n",
    hint: "Name and Price are required. Prices exclude VAT. Products with a name you already have are skipped.",
  },
};

type Step = "choose" | "preview" | "done";

export function CsvImportPanel({
  kind,
  open,
  onOpenChange,
}: {
  kind: ImportKind;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const cfg = CONFIG[kind];
  const qc = useQueryClient();
  const toast = useToast();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [step, setStep] = useState<Step>("choose");
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  const run = useMutation({
    mutationFn: ({ f, dryRun }: { f: File; dryRun: boolean }) => api[kind].importCsv(f, dryRun),
    onSuccess: (res) => {
      setError(null);
      setResult(res);
      if (res.dry_run) setStep("preview");
      else {
        setStep("done");
        void qc.invalidateQueries({ queryKey: [kind] });
        toast(`Imported ${res.created} ${res.created === 1 ? cfg.nounOne : cfg.noun}`);
      }
    },
    onError: (err) =>
      setError(err instanceof ApiError ? err.userMessage : "Upload failed. Check your connection."),
  });

  const reset = () => {
    setFile(null);
    setResult(null);
    setError(null);
    setStep("choose");
    if (inputRef.current) inputRef.current.value = "";
  };

  const close = (o: boolean) => {
    onOpenChange(o);
    if (!o) setTimeout(reset, 250);
  };

  const pick = (f: File | undefined) => {
    if (!f) return;
    if (!/\.(csv|txt)$/i.test(f.name)) {
      setError("Choose a .csv file. In Excel: File › Save As › CSV UTF-8.");
      return;
    }
    setFile(f);
    run.mutate({ f, dryRun: true });
  };

  const downloadTemplate = () => {
    const url = URL.createObjectURL(new Blob([cfg.template], { type: "text/csv" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: `${kind}-template.csv` });
    a.click();
    URL.revokeObjectURL(url);
  };

  const footer =
    step === "preview" && result ? (
      <>
        <Button variant="outline" onClick={reset}>
          Choose another file
        </Button>
        <Button disabled={result.valid === 0 || run.isPending} onClick={() => file && run.mutate({ f: file, dryRun: false })}>
          {run.isPending && <Loader2 className="animate-spin" aria-hidden />}
          Import {result.valid} {result.valid === 1 ? cfg.nounOne : cfg.noun}
        </Button>
      </>
    ) : step === "done" ? (
      <Button onClick={() => close(false)}>Done</Button>
    ) : null;

  return (
    <SlideOver
      open={open}
      onOpenChange={close}
      title={`Import ${cfg.noun}`}
      description="From Excel, Google Sheets or your old system, saved as CSV."
      footer={footer}
    >
      {step === "choose" && (
        <div className="flex flex-col gap-4">
          <label
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              pick(e.dataTransfer.files[0]);
            }}
            className={cn(
              "flex cursor-pointer flex-col items-center rounded-2xl border-2 border-dashed border-border px-6 py-10 text-center transition-colors hover:border-primary/50 hover:bg-primary-soft/40 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-primary",
              dragging && "border-primary bg-primary-soft/60",
            )}
          >
            <input
              ref={inputRef}
              type="file"
              accept=".csv,text/csv,.txt"
              className="sr-only"
              onChange={(e) => pick(e.target.files?.[0])}
            />
            {run.isPending ? (
              <Loader2 className="size-8 animate-spin text-primary" aria-hidden />
            ) : (
              <Upload className="size-8 text-primary-strong" aria-hidden />
            )}
            <span className="mt-3 font-semibold text-foreground">
              {run.isPending ? "Checking your file…" : "Choose a CSV file"}
            </span>
            <span className="mt-1 text-sm text-muted">or drag it here · up to 2 MB, 5 000 rows</span>
          </label>

          {error && (
            <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
              {error}
            </p>
          )}

          <p className="text-sm text-foreground-secondary">{cfg.hint}</p>
          <p className="text-sm text-foreground-secondary">
            Column names don&apos;t need to match exactly: &quot;Cell&quot;, &quot;Mobile&quot; and
            &quot;WhatsApp&quot; all count as phone. Nothing is saved until you confirm.
          </p>
          <Button variant="outline" onClick={downloadTemplate} className="self-start">
            <Download aria-hidden /> Download template
          </Button>
        </div>
      )}

      {step === "preview" && result && (
        <div className="flex flex-col gap-5">
          <p className="flex items-center gap-2 text-sm text-foreground-secondary">
            <FileSpreadsheet className="size-4 shrink-0" aria-hidden />
            <span className="truncate">{file?.name}</span>
          </p>
          <dl className="grid grid-cols-3 gap-2 text-center">
            <Stat label="Ready" value={result.valid} tone="success" />
            <Stat label="Duplicates" value={result.duplicates} />
            <Stat label="Problems" value={new Set(result.errors.map((e) => e.row)).size} tone={result.errors.length ? "danger" : undefined} />
          </dl>

          {result.unmapped_columns.length > 0 && (
            <p className="rounded-xl bg-surface-muted px-4 py-3 text-[13px] text-foreground-secondary">
              Ignored columns: {result.unmapped_columns.join(", ")}
            </p>
          )}

          {result.errors.length > 0 && (
            <section>
              <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-danger-text">
                <AlertTriangle className="size-4" aria-hidden />
                These rows will be skipped
              </h3>
              <ul className="max-h-48 divide-y divide-border overflow-y-auto rounded-xl border border-border text-[13px]">
                {result.errors.map((e, i) => (
                  <li key={i} className="flex gap-3 px-3 py-2">
                    <span className="money w-14 shrink-0 text-muted">Row {e.row}</span>
                    <span className="text-foreground">
                      {e.field && <strong className="font-medium">{cfg.labels[e.field] ?? e.field}: </strong>}
                      {e.message}
                    </span>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-[13px] text-muted">Fix them in your spreadsheet and import again, or add them by hand later.</p>
            </section>
          )}

          {result.preview.length > 0 && (
            <section>
              <h3 className="mb-2 text-sm font-semibold">Preview</h3>
              <div className="overflow-x-auto rounded-xl border border-border">
                <table className="w-full text-[13px]">
                  <thead className="bg-surface-muted text-left text-muted">
                    <tr>
                      {cfg.columns.map((c) => (
                        <th key={c} scope="col" className="px-3 py-2 font-medium whitespace-nowrap">
                          {cfg.labels[c]}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {result.preview.map((row, i) => (
                      <tr key={i} className="border-t border-border">
                        {cfg.columns.map((c) => (
                          <td key={c} className="max-w-40 truncate px-3 py-2">
                            {row[c] == null || row[c] === "" ? <span className="text-muted">—</span> : String(row[c])}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {result.valid > result.preview.length && (
                <p className="mt-2 text-[13px] text-muted">and {result.valid - result.preview.length} more</p>
              )}
            </section>
          )}

          {error && (
            <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
              {error}
            </p>
          )}
        </div>
      )}

      {step === "done" && result && (
        <div className="flex flex-col items-center py-8 text-center">
          <CheckCircle2 className="size-12 text-success" aria-hidden />
          <p className="mt-4 text-lg font-semibold">
            {result.created} {result.created === 1 ? cfg.nounOne : cfg.noun} imported
          </p>
          {(result.duplicates > 0 || result.errors.length > 0) && (
            <p className="mt-1 text-sm text-muted">
              {result.duplicates} duplicates and {new Set(result.errors.map((e) => e.row)).size} rows with problems were skipped.
            </p>
          )}
        </div>
      )}
    </SlideOver>
  );
}

function Stat({ label, value, tone }: { label: string; value: number; tone?: "success" | "danger" }) {
  return (
    <div className="rounded-xl border border-border px-2 py-3">
      <dd
        className={cn(
          "money text-2xl font-semibold",
          tone === "success" && value > 0 && "text-success-text",
          tone === "danger" && "text-danger-text",
        )}
      >
        {value}
      </dd>
      <dt className="text-xs text-muted">{label}</dt>
    </div>
  );
}
