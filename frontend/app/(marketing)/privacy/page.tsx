import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { COMPANY } from "@/lib/company";

export const metadata: Metadata = {
  title: "Privacy policy",
  description: "How Biz-Assist collects, uses and protects personal information under POPIA.",
};

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-20">
      <h2 id={`${id}-h`} className="mt-10 text-xl font-semibold tracking-tight">
        {title}
      </h2>
      <div className="mt-3 flex flex-col gap-3 text-[15px] leading-relaxed text-foreground-secondary [&_li]:ml-5 [&_li]:list-disc [&_strong]:text-foreground">
        {children}
      </div>
    </section>
  );
}

const OPERATORS: [string, string, string][] = [
  ["Railway", "Hosting of the application and database", "United States / European Union"],
  ["Cloudflare (R2)", "Storage of logos and documents", "Global network"],
  ["Anthropic", "AI writing features, only when you use them", "United States"],
  ["Meta (WhatsApp Business Platform)", "Sending and receiving WhatsApp messages", "Global"],
  ["PayFast", "Subscription billing for Biz-Assist plans", "South Africa"],
  ["Yoco / PayFast (your own account)", "Online payments your customers make to you", "South Africa"],
  ["Email provider", "Account and notification emails", "United States / European Union"],
];

export default function PrivacyPage() {
  return (
    <article className="mx-auto max-w-3xl px-5 py-14">
      <p className="text-sm text-muted">Last updated {COMPANY.policyUpdated}</p>
      <h1 className="mt-2 text-4xl font-semibold tracking-tight">Privacy policy</h1>
      <p className="mt-4 text-lg text-foreground-secondary">
        This policy explains how Biz-Assist handles personal information, in line with the Protection of Personal
        Information Act, 2013 (POPIA). We have written it to be read, not skimmed past.
      </p>

      <nav aria-label="On this page" className="card mt-8 p-5 text-sm">
        <p className="font-semibold">On this page</p>
        <ol className="mt-2 grid gap-1 text-primary-strong sm:grid-cols-2">
          {[
            ["who", "Who we are"],
            ["roles", "Your data and your customers' data"],
            ["collect", "What we collect"],
            ["use", "Why we use it"],
            ["whatsapp", "WhatsApp and direct marketing"],
            ["share", "Who we share it with"],
            ["keep", "How long we keep it"],
            ["secure", "How we protect it"],
            ["rights", "Your rights"],
            ["cookies", "Cookies"],
            ["contact", "Contact and complaints"],
          ].map(([id, label]) => (
            <li key={id}>
              <a href={`#${id}`} className="hover:underline">
                {label}
              </a>
            </li>
          ))}
        </ol>
      </nav>

      <Section id="who" title="1. Who we are">
        <p>
          Biz-Assist is operated by <strong>{COMPANY.legalName}</strong> (registration number {COMPANY.regNo}),{" "}
          {COMPANY.address}. Our Information Officer is {COMPANY.informationOfficer}, who you can reach at{" "}
          <a href={`mailto:${COMPANY.privacyEmail}`} className="font-medium text-primary-strong hover:underline">
            {COMPANY.privacyEmail}
          </a>
          .
        </p>
      </Section>

      <Section id="roles" title="2. Your data and your customers' data">
        <p>We handle two kinds of personal information, and our role differs for each:</p>
        <ul>
          <li>
            <strong>Your account.</strong> Information about you and the people on your team. Here we are the{" "}
            <em>responsible party</em> under POPIA.
          </li>
          <li>
            <strong>Your customers.</strong> The customer records, quotes, invoices, payments and messages you put into
            Biz-Assist. Your business is the responsible party for this information; we process it on your instructions
            as your <em>operator</em> (section 21 of POPIA), and only to provide the service to you.
          </li>
        </ul>
        <p>
          If you are one of our users&apos; customers and want to exercise your rights, please contact the business that
          sent you the invoice or message first. We will help them respond.
        </p>
      </Section>

      <Section id="collect" title="3. What we collect">
        <ul>
          <li>
            <strong>Account details:</strong> your name, email address, phone number and password (stored only as a
            one-way hash).
          </li>
          <li>
            <strong>Business profile:</strong> business name, registration and VAT numbers, address, logo, and the bank
            details you choose to print on your invoices.
          </li>
          <li>
            <strong>Customer and document data you enter:</strong> customer names, contact people, email addresses,
            WhatsApp numbers, addresses, VAT numbers, notes, quotes, invoices, statements and payments.
          </li>
          <li>
            <strong>WhatsApp messages</strong> sent and received through Biz-Assist, with their delivery and read status.
          </li>
          <li>
            <strong>Proof of delivery:</strong> the name and signature of the person who received the goods, photos of the
            delivery, and the location where it was signed, if the driver chooses to add it.
          </li>
          <li>
            <strong>Payment provider keys</strong> for your own Yoco or PayFast account, stored encrypted. We never see or
            store your customers&apos; card numbers; payment providers handle those.
          </li>
          <li>
            <strong>Usage and security records:</strong> an audit log of who changed what and when, and how many AI
            requests your business used.
          </li>
        </ul>
      </Section>

      <Section id="use" title="4. Why we use it">
        <p>We process personal information only for these purposes (section 11 of POPIA):</p>
        <ul>
          <li>to provide the service you signed up for: creating, sending and tracking documents and payments;</li>
          <li>to bill your subscription and keep records the law requires;</li>
          <li>to keep the service secure, prevent fraud, and fix problems;</li>
          <li>to tell you about important changes to the service or these terms.</li>
        </ul>
        <p>
          <strong>AI features.</strong> When you use the AI Writer, quote-from-text, or the monthly report narrative, we
          send the details needed for that request (for example the customer name and invoice amounts) to Anthropic to
          generate the text. Monthly reports send summary figures, not raw records. Under Anthropic&apos;s commercial
          terms, this data is not used to train their models. You always review AI output before it is sent.
        </p>
        <p>We do not sell personal information, and we do not use your customers&apos; data to market to them.</p>
      </Section>

      <Section id="whatsapp" title="5. WhatsApp and direct marketing">
        <p>
          Biz-Assist only sends a WhatsApp message to a customer when the business has recorded that customer&apos;s
          agreement, or when the customer has messaged the business in the last 24 hours. Customers can reply STOP at
          any time and Biz-Assist records that choice. Businesses must not use Biz-Assist to send marketing messages
          without the consent section 69 of POPIA requires.
        </p>
      </Section>

      <Section id="share" title="6. Who we share it with">
        <p>
          We use the service providers below to run Biz-Assist. Each is bound by a contract to protect the information
          and use it only for the service they provide to us. Some are outside South Africa; we only transfer
          information to providers subject to laws or binding agreements that give protection comparable to POPIA
          (section 72).
        </p>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-border text-foreground">
                <th className="py-2 pr-4 font-semibold">Provider</th>
                <th className="py-2 pr-4 font-semibold">Purpose</th>
                <th className="py-2 font-semibold">Where</th>
              </tr>
            </thead>
            <tbody>
              {OPERATORS.map(([name, purpose, where]) => (
                <tr key={name} className="border-b border-border/60 align-top">
                  <td className="py-2 pr-4 text-foreground">{name}</td>
                  <td className="py-2 pr-4">{purpose}</td>
                  <td className="py-2">{where}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>We may also disclose information where the law requires it, for example to SARS or under a court order.</p>
      </Section>

      <Section id="keep" title="7. How long we keep it">
        <ul>
          <li>
            <strong>Tax records</strong> (issued invoices, credit notes and payments) are kept for at least five years,
            as the Tax Administration Act and VAT Act require. That&apos;s why a customer who has invoices can&apos;t be
            deleted outright.
          </li>
          <li>
            <strong>Customers without documents</strong> can be deleted by the business at any time, and are removed
            completely.
          </li>
          <li>
            <strong>Your account:</strong> if you close your account, we delete or anonymise your data within 90 days,
            apart from records we must keep by law.
          </li>
        </ul>
      </Section>

      <Section id="secure" title="8. How we protect it">
        <ul>
          <li>all traffic is encrypted in transit (HTTPS);</li>
          <li>passwords are stored as one-way hashes, and payment provider keys are encrypted;</li>
          <li>every business&apos;s data is kept separate, and each request is checked against the signed-in business;</li>
          <li>sign-in uses secure, http-only cookies, and changes are recorded in an audit log.</li>
        </ul>
        <p>
          If we become aware of a security compromise affecting your information, we will notify you and the
          Information Regulator as section 22 of POPIA requires.
        </p>
      </Section>

      <Section id="rights" title="9. Your rights">
        <p>Under POPIA you may:</p>
        <ul>
          <li>ask whether we hold personal information about you, and for a copy of it;</li>
          <li>ask us to correct or delete information that is inaccurate, out of date or no longer needed;</li>
          <li>object to processing, and withdraw consent you have given;</li>
          <li>complain to the Information Regulator.</li>
        </ul>
        <p>
          Businesses can answer their own customers&apos; requests directly in Biz-Assist: each customer has an{" "}
          <strong>Export their data</strong> option that downloads everything held about them. To exercise your own rights,
          email{" "}
          <a href={`mailto:${COMPANY.privacyEmail}`} className="font-medium text-primary-strong hover:underline">
            {COMPANY.privacyEmail}
          </a>
          . We respond within 30 days.
        </p>
      </Section>

      <Section id="cookies" title="10. Cookies">
        <p>
          We use only the cookies needed to keep you signed in securely. Which business you were last working in is
          remembered on your own device. We do not use advertising or third-party tracking cookies.
        </p>
      </Section>

      <Section id="contact" title="11. Contact and complaints">
        <p>
          Questions or concerns? Email our Information Officer at{" "}
          <a href={`mailto:${COMPANY.privacyEmail}`} className="font-medium text-primary-strong hover:underline">
            {COMPANY.privacyEmail}
          </a>
          . If you are not satisfied with our answer, you may complain to the Information Regulator (South Africa) at{" "}
          <a
            href="https://inforegulator.org.za"
            className="font-medium text-primary-strong hover:underline"
            rel="noopener noreferrer"
            target="_blank"
          >
            inforegulator.org.za
          </a>
          .
        </p>
        <p>
          We may update this policy from time to time. We will tell you by email or in the app before material changes
          take effect.
        </p>
      </Section>

      <p className="mt-12 text-sm">
        <Link href="/" className="font-medium text-primary-strong hover:underline">
          ← Back to Biz-Assist
        </Link>
      </p>
    </article>
  );
}
