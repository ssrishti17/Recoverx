/**
 * The pipeline rail — RecoverX's signature visual. Five connected nodes
 * representing the real, literal execution order (Detect -> Diagnose ->
 * Decide -> Policy -> Simulate). Numbering is meaningful here, not
 * decorative: this genuinely is a sequential pipeline, and the Policy node
 * is the one true safety gate — its color is the single most important
 * signal on the page, so it gets a heavier ring treatment than the others.
 */
interface StageStatus {
  label: string;
  detail: string;
  tone: "neutral" | "safe" | "caution" | "risk";
}

interface PipelineRailProps {
  stages: StageStatus[];
  emphasizeIndex?: number; // which node gets the heavier ring (Policy, usually)
}

const toneClasses: Record<StageStatus["tone"], { ring: string; dot: string; text: string }> = {
  neutral: { ring: "ring-line", dot: "bg-muted", text: "text-muted" },
  safe: { ring: "ring-safe", dot: "bg-safe", text: "text-safe" },
  caution: { ring: "ring-caution", dot: "bg-caution", text: "text-caution" },
  risk: { ring: "ring-risk", dot: "bg-risk", text: "text-risk" },
};

export default function PipelineRail({ stages, emphasizeIndex }: PipelineRailProps) {
  return (
    <ol className="flex items-stretch gap-0 overflow-x-auto rounded-lg border border-line bg-white">
      {stages.map((stage, index) => {
        const tone = toneClasses[stage.tone];
        const isEmphasized = index === emphasizeIndex;
        return (
          <li key={stage.label} className="flex flex-1 min-w-[9rem] items-center">
            <div className="flex flex-1 flex-col gap-1 px-4 py-3">
              <div className="flex items-center gap-2">
                <span
                  className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full ring-2 ${tone.ring} ${
                    isEmphasized ? "ring-[3px]" : ""
                  }`}
                  aria-hidden="true"
                >
                  <span className={`h-2 w-2 rounded-full ${tone.dot}`} />
                </span>
                <span className="font-mono text-[11px] tracking-wide text-muted">
                  {String(index + 1).padStart(2, "0")}
                </span>
              </div>
              <span className="text-sm font-medium text-ink">{stage.label}</span>
              <span className={`font-mono text-xs ${tone.text}`}>{stage.detail}</span>
            </div>
            {index < stages.length - 1 && <div className="w-px self-stretch bg-line" aria-hidden="true" />}
          </li>
        );
      })}
    </ol>
  );
}

export type { StageStatus };
