"use client";

import { useMemo, useState } from "react";
import type { RelationshipGraphEdge, RelationshipGraphNode } from "@/lib/api";

interface RelationshipGraphProps {
    ticker: string;
    nodes: RelationshipGraphNode[];
    edges: RelationshipGraphEdge[];
}

const SIZE = 240;
const CENTER = SIZE / 2;
const RADIUS = SIZE / 2 - 34;

const TYPE_COLOR: Record<RelationshipGraphNode["type"], string> = {
    company: "#f59e0b",
    sector: "#94a3b8",
    congress: "#8b5cf6",
    institution: "#3b82f6",
    linked_company: "#14b8a6",
    risk: "#f43f5e",
};

const TYPE_LABEL: Record<RelationshipGraphNode["type"], string> = {
    company: "Ticker",
    sector: "Sector",
    congress: "Congress",
    institution: "Institution",
    linked_company: "Company",
    risk: "Risk",
};

const LEGEND_TYPES: RelationshipGraphNode["type"][] = ["congress", "institution", "linked_company", "risk"];

function edgeColor(direction?: string | null) {
    if (direction === "buy") return "#22c55e";
    if (direction === "sell") return "#ef4444";
    return "#94a3b8";
}

function edgeTitle(edge: RelationshipGraphEdge, labels: Map<string, string>) {
    if (edge.direction) return `${edge.direction}${edge.date ? ` on ${edge.date}` : ""}`;
    if (!edge.date) return null;
    // Only filing relationships have a label and a date but no direction.
    return `${labels.get(edge.source)} ${edge.label} ${labels.get(edge.target)} (filed ${edge.date})`;
}

function truncate(label: string, max: number) {
    return label.length > max ? `${label.slice(0, max - 1)}…` : label;
}

// A compact radial view of the relationship tools' graphs: the ticker in the
// center, everything connected to it (sector, Congress members and tracked
// institutions; companies and risks named in SEC filings) arranged around it. Deliberately a hand-rolled SVG,
// not a new charting dependency - this app's existing chart convention
// (Recharts) has no network-graph primitive, and the node count here is
// small enough (capped upstream to 15 per actor type) that a fixed radial
// layout reads fine without a real force-directed layout library.
export function RelationshipGraph({ ticker, nodes, edges }: RelationshipGraphProps) {
    const [hovered, setHovered] = useState<string | null>(null);
    const companyNode = nodes.find((n) => n.type === "company");
    const outerNodes = useMemo(() => nodes.filter((n) => n.id !== companyNode?.id), [nodes, companyNode]);

    const positions = useMemo(() => {
        const map = new Map<string, { x: number; y: number }>();
        if (companyNode) map.set(companyNode.id, { x: CENTER, y: CENTER });
        outerNodes.forEach((n, i) => {
            const angle = (i / Math.max(outerNodes.length, 1)) * 2 * Math.PI - Math.PI / 2;
            map.set(n.id, { x: CENTER + RADIUS * Math.cos(angle), y: CENTER + RADIUS * Math.sin(angle) });
        });
        return map;
    }, [companyNode, outerNodes]);

    const labels = useMemo(() => new Map(nodes.map((n) => [n.id, n.label])), [nodes]);

    if (!companyNode) return null;

    const legendTypes = LEGEND_TYPES.filter((type) => nodes.some((n) => n.type === type));
    const hasTrades = edges.some((e) => e.direction);

    return (
        <div className="mt-2 pt-2 border-t border-border/50">
            <p className="text-xs font-medium text-muted-foreground mb-1">Relationship graph — {ticker}</p>
            <svg
                viewBox={`0 0 ${SIZE} ${SIZE}`}
                className="block w-full max-w-[260px] h-auto mx-auto"
                role="img"
                aria-label={`Relationship graph for ${ticker}: ${outerNodes.map((n) => n.label).join(", ")}`}
            >
                {edges.map((e, i) => {
                    const from = positions.get(e.source);
                    const to = positions.get(e.target);
                    if (!from || !to) return null;
                    const dimmed = hovered !== null && hovered !== e.source && hovered !== e.target;
                    const title = edgeTitle(e, labels);
                    return (
                        <line
                            key={`${e.source}-${e.target}-${i}`}
                            x1={from.x}
                            y1={from.y}
                            x2={to.x}
                            y2={to.y}
                            stroke={edgeColor(e.direction)}
                            strokeWidth={hovered === e.source || hovered === e.target ? 2 : 1}
                            opacity={dimmed ? 0.15 : 0.55}
                        >
                            {title && <title>{title}</title>}
                        </line>
                    );
                })}
                {nodes.map((n) => {
                    const pos = positions.get(n.id);
                    if (!pos) return null;
                    const isCompany = n.type === "company";
                    const dimmed = hovered !== null && hovered !== n.id;
                    return (
                        <g
                            key={n.id}
                            transform={`translate(${pos.x}, ${pos.y})`}
                            onMouseEnter={() => setHovered(n.id)}
                            onMouseLeave={() => setHovered((h) => (h === n.id ? null : h))}
                        >
                            <circle
                                r={isCompany ? 15 : 9}
                                fill={TYPE_COLOR[n.type]}
                                opacity={dimmed ? 0.3 : 0.9}
                            >
                                <title>
                                    {`${TYPE_LABEL[n.type]}: ${n.label}`}
                                    {n.chamber ? ` (${n.chamber})` : ""}
                                </title>
                            </circle>
                            <text y={isCompany ? 27 : 19} textAnchor="middle" className="fill-foreground" style={{ fontSize: isCompany ? 10 : 8 }}>
                                {truncate(n.label, isCompany ? 16 : 13)}
                            </text>
                        </g>
                    );
                })}
            </svg>
            <div className="mt-1 flex flex-wrap justify-center gap-x-3 gap-y-0.5 text-[10px] text-muted-foreground">
                {legendTypes.map((type) => (
                    <span key={type} className="flex items-center gap-1">
                        <span className="inline-block h-2 w-2 rounded-full" style={{ background: TYPE_COLOR[type] }} /> {TYPE_LABEL[type]}
                    </span>
                ))}
                {hasTrades && (
                    <>
                        <span className="flex items-center gap-1">
                            <span className="inline-block h-2 w-2 rounded-full" style={{ background: "#22c55e" }} /> Buy
                        </span>
                        <span className="flex items-center gap-1">
                            <span className="inline-block h-2 w-2 rounded-full" style={{ background: "#ef4444" }} /> Sell
                        </span>
                    </>
                )}
            </div>
        </div>
    );
}
