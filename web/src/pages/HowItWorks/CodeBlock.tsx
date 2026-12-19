import { useState } from "react";

export function CodeBlock({
  code,
  language = "bash",
  label,
  copyLabel = "Copy",
  copiedLabel = "Copied",
}: {
  readonly code: string;
  readonly language?: string;
  readonly label?: string;
  readonly copyLabel?: string;
  readonly copiedLabel?: string;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="min-w-0 max-w-full overflow-hidden rounded-xl border border-border bg-card">
      <div className="flex items-center justify-between border-b border-border bg-muted/60 px-3.5 py-2 font-mono text-[11px] text-muted-foreground">
        <span>{label ?? language}</span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="rounded-md border border-border bg-card px-2 py-0.5 text-[11px] font-medium text-foreground transition-colors hover:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foreground"
        >
          {copied ? copiedLabel : copyLabel}
        </button>
      </div>
      <pre className="overflow-x-auto p-4 font-mono text-xs leading-relaxed text-foreground">
        <code>{code}</code>
      </pre>
    </div>
  );
}
