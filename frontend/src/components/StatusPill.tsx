interface StatusPillProps {
  label: string;
  tone: "neutral" | "safe" | "caution" | "risk";
}

const toneClasses: Record<StatusPillProps["tone"], string> = {
  neutral: "bg-line text-ink",
  safe: "bg-safe-light text-safe",
  caution: "bg-caution-light text-caution",
  risk: "bg-risk-light text-risk",
};

export default function StatusPill({ label, tone }: StatusPillProps) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 font-mono text-xs font-medium ${toneClasses[tone]}`}
    >
      {label}
    </span>
  );
}
