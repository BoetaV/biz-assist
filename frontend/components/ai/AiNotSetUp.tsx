export function AiNotSetUp() {
  return (
    <p className="mb-4 rounded-2xl border border-warning/30 bg-warning-soft px-4 py-3 text-sm text-warning-text">
      AI writing isn&apos;t switched on for this server yet. Add an Anthropic API key (<code>ANTHROPIC_API_KEY</code>) to
      the backend environment and restart it. You can still edit and export documents you already have.
    </p>
  );
}
