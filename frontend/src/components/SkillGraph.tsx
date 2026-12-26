import { useMemo, useState, type WheelEvent } from "react";
import type { SkillEvidence } from "../types";

export type SkillGraphMode = "dag" | "radar";

interface SkillGraphProps {
  skills: SkillEvidence[];
  visibleIds: Set<string>;
  selectedId: string | null;
  mode: SkillGraphMode;
  onSelect: (id: string) => void;
}

const STAGE_LEVEL: Record<string, number> = {
  no_evidence_recorded: 0,
  no_recorded_evidence: 0,
  guided_practice_recorded: 1,
  assisted_challenge_completion: 2,
  formative_rubric_bound: 2,
  learner_reviewed_guided_feedback: 3,
};

function evidenceStage(evidenceClass: string): number {
  return STAGE_LEVEL[evidenceClass] ?? 0;
}

function stageColors(evidenceClass: string): {
  stroke: string;
  fill: string;
  badgeText: string;
  label: string;
} {
  switch (evidenceClass) {
    case "learner_reviewed_guided_feedback":
      return {
        stroke: "var(--tn-success)",
        fill: "color-mix(in srgb, var(--tn-success) 14%, var(--tn-card))",
        badgeText: "var(--tn-success)",
        label: "Reviewed",
      };
    case "formative_rubric_bound":
      return {
        stroke: "var(--tn-accent)",
        fill: "color-mix(in srgb, var(--tn-accent) 14%, var(--tn-card))",
        badgeText: "var(--tn-accent)",
        label: "Rubric",
      };
    case "assisted_challenge_completion":
      return {
        stroke: "var(--tn-accent)",
        fill: "color-mix(in srgb, var(--tn-accent) 14%, var(--tn-card))",
        badgeText: "var(--tn-accent)",
        label: "Solved",
      };
    case "guided_practice_recorded":
      return {
        stroke: "var(--tn-warn)",
        fill: "color-mix(in srgb, var(--tn-warn) 12%, var(--tn-card))",
        badgeText: "var(--tn-warn)",
        label: "Practiced",
      };
    default:
      return {
        stroke: "var(--tn-line-strong)",
        fill: "var(--tn-card)",
        badgeText: "var(--tn-faint)",
        label: "No record",
      };
  }
}

function shortSkillName(name: string, maxLen = 24): string {
  return name.length > maxLen ? `${name.slice(0, maxLen - 1).trimEnd()}…` : name;
}

export default function SkillGraph({
  skills,
  visibleIds,
  selectedId,
  mode,
  onSelect,
}: SkillGraphProps) {
  const [scale, setScale] = useState(1);

  const clampScale = (next: number) => Math.max(0.65, Math.min(1.65, Math.round(next * 100) / 100));

  function handleWheel(event: WheelEvent<HTMLDivElement>) {
    if (!event.ctrlKey && !event.metaKey) return;
    event.preventDefault();
    setScale((current) => clampScale(current + (event.deltaY < 0 ? 0.1 : -0.1)));
  }

  const dag = useMemo(() => {
    const byId = new Map(skills.map((s) => [s.id, s]));
    const depthCache = new Map<string, number>();

    function depthOf(id: string, stack = new Set<string>()): number {
      if (depthCache.has(id)) return depthCache.get(id)!;
      if (stack.has(id)) return 0;
      const skill = byId.get(id);
      if (!skill || !skill.prerequisites.length) {
        depthCache.set(id, 0);
        return 0;
      }
      stack.add(id);
      const validPrereqs = skill.prerequisites.filter((p) => byId.has(p));
      const d = validPrereqs.length
        ? 1 + Math.max(...validPrereqs.map((p) => depthOf(p, new Set(stack))))
        : 0;
      depthCache.set(id, d);
      return d;
    }

    const columns = new Map<number, SkillEvidence[]>();
    for (const skill of skills) {
      const d = depthOf(skill.id);
      const bucket = columns.get(d) ?? [];
      bucket.push(skill);
      columns.set(d, bucket);
    }

    // Order nodes in each column so hubs with outgoing dependents sit near the middle/top cleanly.
    const dependentsCount = new Map<string, number>();
    for (const skill of skills) {
      for (const p of skill.prerequisites) {
        dependentsCount.set(p, (dependentsCount.get(p) ?? 0) + 1);
      }
    }
    for (const bucket of columns.values()) {
      bucket.sort(
        (a, b) =>
          (dependentsCount.get(b.id) ?? 0) - (dependentsCount.get(a.id) ?? 0) ||
          a.id.localeCompare(b.id),
      );
    }

    const colKeys = [...columns.keys()].sort((a, b) => a - b);
    const nodeW = 216;
    const nodeH = 78;
    const colGap = 56;
    const rowGap = 18;
    const padX = 24;
    const topHeaderH = 30;
    const padTop = 38; // leaves clear corridor above row 0 for skip-column arcs
    const padBottom = 26;

    const maxRows = Math.max(1, ...colKeys.map((k) => columns.get(k)!.length));
    const bodyH = maxRows * nodeH + Math.max(0, maxRows - 1) * rowGap;
    const totalH = topHeaderH + padTop + bodyH + padBottom;
    const totalW = padX * 2 + colKeys.length * nodeW + Math.max(0, colKeys.length - 1) * colGap;

    const positions = new Map<string, { x: number; y: number; skill: SkillEvidence; col: number }>();
    const colHeaders: { x: number; label: string }[] = [];
    const tierNames = ["FOUNDATION", "CORE SURFACES", "ACCESS LAYER", "SPECIALIZED"];

    colKeys.forEach((colKey, colIndex) => {
      const items = columns.get(colKey)!;
      const x = padX + colIndex * (nodeW + colGap);
      colHeaders.push({
        x: x + nodeW / 2,
        label: tierNames[colIndex] ?? `LAYER ${colIndex + 1}`,
      });

      // Align downstream single-chain columns cleanly with their immediate-previous-column prerequisites
      // instead of drifting to the vertical middle and creating diagonal crossings.
      let startY: number;
      if (colIndex >= 2 && items.length < maxRows) {
        const directParentYs = items.flatMap((item) =>
          item.prerequisites
            .map((p) => positions.get(p))
            .filter((pos): pos is NonNullable<typeof pos> => pos !== undefined && pos.col === colIndex - 1)
            .map((pos) => pos.y),
        );
        if (directParentYs.length > 0) {
          const avgParentY = directParentYs.reduce((sum, v) => sum + v, 0) / directParentYs.length;
          const colH = items.length * nodeH + Math.max(0, items.length - 1) * rowGap;
          const minY = topHeaderH + padTop;
          const maxY = topHeaderH + padTop + bodyH - colH;
          startY = Math.max(minY, Math.min(maxY, avgParentY));
        } else {
          const colH = items.length * nodeH + Math.max(0, items.length - 1) * rowGap;
          startY = topHeaderH + padTop + (bodyH - colH) / 2;
        }
      } else {
        const colH = items.length * nodeH + Math.max(0, items.length - 1) * rowGap;
        startY = topHeaderH + padTop + (bodyH - colH) / 2;
      }

      items.forEach((skill, rowIndex) => {
        positions.set(skill.id, {
          x,
          y: startY + rowIndex * (nodeH + rowGap),
          skill,
          col: colIndex,
        });
      });
    });

    const edges: { from: string; to: string; path: string; skip: boolean }[] = [];
    let skipIndex = 0;
    for (const skill of skills) {
      const target = positions.get(skill.id);
      if (!target) continue;
      for (const prereqId of skill.prerequisites) {
        const source = positions.get(prereqId);
        if (!source) continue;
        const skipsColumn = target.col - source.col > 1;
        if (skipsColumn) {
          // Route skip-column edges smoothly across the top corridor so they never cut through middle nodes.
          const x1 = source.x + nodeW * 0.55;
          const y1 = source.y;
          const x2 = target.x + nodeW * 0.35;
          const y2 = target.y;
          const laneY = topHeaderH + 10 + (skipIndex % 3) * 8;
          skipIndex += 1;
          edges.push({
            from: prereqId,
            to: skill.id,
            skip: true,
            path: `M ${x1} ${y1} C ${x1} ${laneY}, ${x2} ${laneY}, ${x2} ${y2 - 4}`,
          });
        } else {
          const x1 = source.x + nodeW;
          const y1 = source.y + nodeH / 2;
          const x2 = target.x;
          const y2 = target.y + nodeH / 2;
          const span = Math.max(28, (x2 - x1) * 0.52);
          edges.push({
            from: prereqId,
            to: skill.id,
            skip: false,
            path: `M ${x1} ${y1} C ${x1 + span} ${y1}, ${x2 - span} ${y2}, ${x2 - 4} ${y2}`,
          });
        }
      }
    }

    const upstream = new Set<string>();
    const downstream = new Set<string>();
    if (selectedId && byId.has(selectedId)) {
      const walkUp = (id: string) => {
        for (const p of byId.get(id)?.prerequisites ?? []) {
          if (!upstream.has(p) && byId.has(p)) {
            upstream.add(p);
            walkUp(p);
          }
        }
      };
      walkUp(selectedId);
      const walkDown = (id: string) => {
        for (const s of skills) {
          if (s.prerequisites.includes(id) && !downstream.has(s.id)) {
            downstream.add(s.id);
            walkDown(s.id);
          }
        }
      };
      walkDown(selectedId);
    }

    return {
      width: totalW,
      height: totalH,
      nodeW,
      nodeH,
      colHeaders,
      positions,
      edges,
      upstream,
      downstream,
    };
  }, [skills, selectedId]);

  const radar = useMemo(() => {
    const width = 620;
    const height = 408;
    const cx = width / 2;
    const cy = height / 2;
    const maxR = 134;
    const rings = [
      { level: 1, label: "Practiced" },
      { level: 2, label: "Solved / Rubric" },
      { level: 3, label: "Reviewed" },
    ];
    const count = Math.max(3, skills.length);
    const axes = skills.map((skill, idx) => {
      const angle = (Math.PI * 2 * idx) / count - Math.PI / 2;
      const stage = evidenceStage(skill.evidence_class);
      // Map stage 0..3 to radius 14%..100% so stage 0 sits cleanly near the origin without overlapping.
      const r = stage === 0 ? maxR * 0.14 : (stage / 3) * maxR;
      const x = cx + Math.cos(angle) * r;
      const y = cy + Math.sin(angle) * r;
      const axisX = cx + Math.cos(angle) * maxR;
      const axisY = cy + Math.sin(angle) * maxR;
      const labelX = cx + Math.cos(angle) * (maxR + 22);
      const labelY = cy + Math.sin(angle) * (maxR + 18);
      const anchor: "start" | "middle" | "end" =
        Math.cos(angle) > 0.25 ? "start" : Math.cos(angle) < -0.25 ? "end" : "middle";
      return { skill, stage, x, y, axisX, axisY, labelX, labelY, anchor };
    });
    const polygon = axes.map((a) => `${a.x.toFixed(1)},${a.y.toFixed(1)}`).join(" ");
    return { width, height, cx, cy, maxR, rings, axes, polygon };
  }, [skills]);

  return (
    <div className="overflow-hidden rounded-2xl border border-line bg-card">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-app/50 px-3.5 py-2">
        <div className="flex flex-wrap items-center gap-3 font-mono text-[10px] text-faint">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-line-strong" />
            No record
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-warn" />
            Practiced
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-accent" />
            Solved / Rubric
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-success" />
            Reviewed
          </span>
        </div>

        <div className="flex items-center gap-1 font-mono text-[10px]" role="group" aria-label="Graph zoom scale">
          <button
            type="button"
            onClick={() => setScale((s) => clampScale(s - 0.15))}
            className="rounded-md border border-line bg-card px-2 py-0.5 text-muted transition-colors hover:border-line-strong hover:text-ink"
            aria-label="Zoom out graph"
            title="Zoom out"
          >
            −
          </button>
          <span className="w-11 text-center text-ink tabular-nums">{Math.round(scale * 100)}%</span>
          <button
            type="button"
            onClick={() => setScale((s) => clampScale(s + 0.15))}
            className="rounded-md border border-line bg-card px-2 py-0.5 text-muted transition-colors hover:border-line-strong hover:text-ink"
            aria-label="Zoom in graph"
            title="Zoom in"
          >
            +
          </button>
          <button
            type="button"
            onClick={() => setScale(1)}
            className="ml-1 rounded-md border border-line bg-card px-2 py-0.5 text-muted transition-colors hover:border-line-strong hover:text-ink"
            title="Fit to viewport"
          >
            Fit
          </button>
          {scale !== 1 && (
            <button
              type="button"
              onClick={() => setScale(1)}
              className="rounded-md border border-line bg-card px-2 py-0.5 text-faint transition-colors hover:text-ink"
            >
              Reset
            </button>
          )}
        </div>
      </div>

      <div
        onWheel={handleWheel}
        className="overflow-auto bg-app/35 p-3"
        style={{ maxHeight: "560px" }}
      >
        {mode === "dag" ? (
          <div
            style={{
              width: `${Math.round(scale * 100)}%`,
              minWidth: scale > 1 ? `${Math.round(dag.width * scale)}px` : undefined,
              margin: "0 auto",
            }}
          >
            <svg
              viewBox={`0 0 ${dag.width} ${dag.height}`}
              role="img"
              aria-label="Interactive web security skill dependency graph"
              className="block h-auto w-full select-none"
            >
              <defs>
                <pattern id="skill-grid-dots" width="20" height="20" patternUnits="userSpaceOnUse">
                  <circle cx="1" cy="1" r="0.9" fill="var(--tn-line)" opacity="0.55" />
                </pattern>
                <filter id="skill-glow" x="-25%" y="-25%" width="150%" height="150%">
                  <feGaussianBlur stdDeviation="4" result="blur" />
                  <feMerge>
                    <feMergeNode in="blur" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
                <marker
                  id="skill-arrow-muted"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="var(--tn-line-strong)" />
                </marker>
                <marker
                  id="skill-arrow-up"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="var(--tn-accent)" />
                </marker>
                <marker
                  id="skill-arrow-down"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="var(--tn-success)" />
                </marker>
              </defs>

              <rect x={0} y={0} width={dag.width} height={dag.height} fill="url(#skill-grid-dots)" />

              {dag.colHeaders.map((header) => (
                <text
                  key={header.label}
                  x={header.x}
                  y={16}
                  textAnchor="middle"
                  fontSize={9}
                  fontFamily="var(--font-mono)"
                  fontWeight={600}
                  letterSpacing="0.12em"
                  fill="var(--tn-faint)"
                >
                  {header.label}
                </text>
              ))}

              {dag.edges.map((edge) => {
                const isUp =
                  selectedId !== null &&
                  (edge.to === selectedId || dag.upstream.has(edge.to)) &&
                  dag.upstream.has(edge.from);
                const isDown =
                  selectedId !== null &&
                  (edge.from === selectedId || dag.downstream.has(edge.from)) &&
                  dag.downstream.has(edge.to);
                const stroke = isUp
                  ? "var(--tn-accent)"
                  : isDown
                    ? "var(--tn-success)"
                    : "var(--tn-line-strong)";
                const marker = isUp
                  ? "url(#skill-arrow-up)"
                  : isDown
                    ? "url(#skill-arrow-down)"
                    : "url(#skill-arrow-muted)";
                const opacity = selectedId && !isUp && !isDown ? 0.35 : 0.9;
                return (
                  <path
                    key={`${edge.from}->${edge.to}`}
                    d={edge.path}
                    fill="none"
                    stroke={stroke}
                    strokeWidth={isUp || isDown ? 2.4 : 1.5}
                    strokeDasharray={isUp || isDown ? undefined : "4 3"}
                    className={isUp || isDown ? "ops-edge-flow" : undefined}
                    opacity={opacity}
                    markerEnd={marker}
                  />
                );
              })}

              {[...dag.positions.values()].map(({ x, y, skill }) => {
                const isSelected = skill.id === selectedId;
                const isRelated =
                  isSelected || dag.upstream.has(skill.id) || dag.downstream.has(skill.id);
                const isFilteredOut = visibleIds.size > 0 && !visibleIds.has(skill.id);
                const tone = stageColors(skill.evidence_class);
                const stage = evidenceStage(skill.evidence_class);
                const nodeOpacity = isFilteredOut ? 0.3 : selectedId && !isRelated ? 0.65 : 1;

                return (
                  <g
                    key={skill.id}
                    transform={`translate(${x}, ${y})`}
                    opacity={nodeOpacity}
                    onClick={() => onSelect(skill.id)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        onSelect(skill.id);
                      }
                    }}
                    role="button"
                    tabIndex={0}
                    aria-pressed={isSelected}
                    aria-label={`${skill.name} (${tone.label})`}
                    className="cursor-pointer focus:outline-none"
                  >
                    {isSelected && (
                      <rect
                        x={-3}
                        y={-3}
                        width={dag.nodeW + 6}
                        height={dag.nodeH + 6}
                        rx={14}
                        fill="none"
                        stroke="var(--tn-accent)"
                        strokeWidth={2}
                        opacity={0.55}
                        filter="url(#skill-glow)"
                      />
                    )}
                    <rect
                      width={dag.nodeW}
                      height={dag.nodeH}
                      rx={12}
                      fill={tone.fill}
                      stroke={isSelected ? "var(--tn-accent)" : tone.stroke}
                      strokeWidth={isSelected ? 2 : 1.25}
                    />
                    <text
                      x={12}
                      y={20}
                      fontSize={9}
                      fontFamily="var(--font-mono)"
                      fill="var(--tn-faint)"
                    >
                      {shortSkillName(skill.id, 21)}
                    </text>
                    <text
                      x={dag.nodeW - 12}
                      y={20}
                      textAnchor="end"
                      fontSize={9}
                      fontFamily="var(--font-mono)"
                      fontWeight={600}
                      fill={tone.badgeText}
                    >
                      {tone.label}
                    </text>
                    <text
                      x={12}
                      y={42}
                      fontSize={12}
                      fontFamily="var(--font-display)"
                      fontWeight={600}
                      fill="var(--tn-ink)"
                    >
                      {shortSkillName(skill.name, 26)}
                    </text>

                    {/* 3-step honest evidence depth meter */}
                    {[0, 1, 2].map((seg) => (
                      <rect
                        key={seg}
                        x={12 + seg * 24}
                        y={56}
                        width={20}
                        height={4}
                        rx={2}
                        fill={seg < stage ? tone.stroke : "var(--tn-hover)"}
                      />
                    ))}

                    <text
                      x={dag.nodeW - 12}
                      y={62}
                      textAnchor="end"
                      fontSize={8.5}
                      fontFamily="var(--font-mono)"
                      fill="var(--tn-faint)"
                    >
                      {skill.activity.guided_attempts}a · {skill.activity.artifacts}f ·{" "}
                      {skill.activity.formative_reviews}r
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>
        ) : (
          <div
            style={{
              width: `${Math.round(scale * 100)}%`,
              maxWidth: scale <= 1 ? "640px" : undefined,
              minWidth: scale > 1 ? `${Math.round(radar.width * scale)}px` : undefined,
              margin: "0 auto",
            }}
          >
            <svg
              viewBox={`0 0 ${radar.width} ${radar.height}`}
              role="img"
              aria-label="Scaled web competency evidence depth radar graph"
              className="block h-auto w-full select-none"
            >
              <defs>
                <radialGradient id="skill-radar-fill" cx="50%" cy="50%" r="50%">
                  <stop offset="0%" stopColor="var(--tn-purple)" stopOpacity="0.28" />
                  <stop offset="100%" stopColor="var(--tn-accent)" stopOpacity="0.16" />
                </radialGradient>
              </defs>
              {/* Concentric scale rings */}
              {radar.rings.map((ring) => {
                const r = (ring.level / 3) * radar.maxR;
                return (
                  <g key={ring.level}>
                    <circle
                      cx={radar.cx}
                      cy={radar.cy}
                      r={r}
                      fill="none"
                      stroke="var(--tn-line)"
                      strokeDasharray={ring.level === 3 ? undefined : "3 3"}
                    />
                    <text
                      x={radar.cx + 4}
                      y={radar.cy - r + 11}
                      fontSize={8.5}
                      fontFamily="var(--font-mono)"
                      fill="var(--tn-faint)"
                    >
                      {ring.level} · {ring.label}
                    </text>
                  </g>
                );
              })}

              {/* Center unexplored marker */}
              <circle
                cx={radar.cx}
                cy={radar.cy}
                r={radar.maxR * 0.14}
                fill="var(--tn-app)"
                stroke="var(--tn-line)"
              />

              {/* Radial axes */}
              {radar.axes.map(({ skill, axisX, axisY, labelX, labelY, anchor }) => {
                const isSelected = skill.id === selectedId;
                return (
                  <g key={`axis-${skill.id}`}>
                    <line
                      x1={radar.cx}
                      y1={radar.cy}
                      x2={axisX}
                      y2={axisY}
                      stroke={isSelected ? "var(--tn-accent)" : "var(--tn-line)"}
                      strokeWidth={isSelected ? 1.5 : 1}
                    />
                    <text
                      x={labelX}
                      y={labelY}
                      textAnchor={anchor}
                      dominantBaseline="middle"
                      fontSize={10}
                      fontFamily="var(--font-mono)"
                      fontWeight={isSelected ? 700 : 500}
                      fill={isSelected ? "var(--tn-accent)" : "var(--tn-muted)"}
                      className="cursor-pointer"
                      onClick={() => onSelect(skill.id)}
                    >
                      {shortSkillName(skill.name, 18)}
                    </text>
                  </g>
                );
              })}

              {/* Scaled evidence coverage polygon */}
              {radar.axes.length >= 3 && (
                <polygon
                  points={radar.polygon}
                  fill="url(#skill-radar-fill)"
                  stroke="var(--tn-accent)"
                  strokeWidth={2}
                />
              )}

              {/* Clickable vertex nodes */}
              {radar.axes.map(({ skill, x, y }) => {
                const isSelected = skill.id === selectedId;
                const tone = stageColors(skill.evidence_class);
                return (
                  <g
                    key={`pt-${skill.id}`}
                    onClick={() => onSelect(skill.id)}
                    role="button"
                    tabIndex={0}
                    aria-label={`${skill.name}: ${tone.label}`}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        onSelect(skill.id);
                      }
                    }}
                    className="cursor-pointer focus:outline-none"
                  >
                    {isSelected && (
                      <circle
                        cx={x}
                        cy={y}
                        r={11}
                        fill="none"
                        stroke={tone.stroke}
                        strokeWidth={1.5}
                        opacity={0.45}
                      />
                    )}
                    <circle
                      cx={x}
                      cy={y}
                      r={isSelected ? 7 : 5}
                      fill={tone.stroke}
                      stroke="var(--tn-card)"
                      strokeWidth={2}
                    />
                  </g>
                );
              })}
            </svg>
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line bg-app/40 px-3.5 py-2 font-mono text-[10px] text-faint">
        <span>
          {mode === "dag"
            ? "Click any skill node to trace prerequisites (blue) and unlocked skills (green) · Ctrl+Scroll to scale"
            : "Evidence depth scale (0 = unexplored at center, 3 = learner-reviewed) · never a proficiency score"}
        </span>
        <span>a = attempts · f = artifacts · r = reviews</span>
      </div>
    </div>
  );
}
