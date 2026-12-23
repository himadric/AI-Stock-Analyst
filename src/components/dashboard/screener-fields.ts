import type { ScreenerField } from "@/lib/api";
import { formatLargeNumber } from "@/lib/utils";

const percent = (n: number) => `${n.toFixed(1)}%`;
const ratio = (n: number) => n.toFixed(2);

interface FieldInfo {
    label: string;
    unit: string;  // shown beside the filter's number box
    format: (n: number) => string;
    lowIsBetter?: boolean;  // sorts lowest first when its column is first clicked
}

export const SCREENER_FIELDS: Record<ScreenerField, FieldInfo> = {
    score: { label: "Score", unit: "of 10", format: (n) => n.toFixed(1) },
    market_cap: { label: "Market cap", unit: "$ billion", format: (n) => `$${formatLargeNumber(n * 1e9)}` },
    price: { label: "Price", unit: "$", format: (n) => `$${n.toFixed(2)}` },
    revenue_growth: { label: "Revenue growth", unit: "%", format: percent },
    profit_margin: { label: "Profit margin", unit: "%", format: percent },
    pe: { label: "P/E", unit: "", format: ratio, lowIsBetter: true },
    forward_pe: { label: "Forward P/E", unit: "", format: ratio, lowIsBetter: true },
    peg: { label: "PEG", unit: "", format: ratio, lowIsBetter: true },
    dividend_yield: { label: "Dividend yield", unit: "%", format: percent },
    debt_to_equity: { label: "Debt to equity", unit: "", format: ratio, lowIsBetter: true },
    roic: { label: "Return on capital", unit: "%", format: percent },
    roe: { label: "Return on equity", unit: "%", format: percent },
    rnd_intensity: { label: "R&D share of revenue", unit: "%", format: percent },
    below_high: { label: "Below 52-week high", unit: "%", format: percent, lowIsBetter: true },
};

export const FIELD_NAMES = Object.keys(SCREENER_FIELDS) as ScreenerField[];
export const SIZES = ["Small Cap", "Mid Cap", "Large Cap"];
export const SECTORS = [
    "Basic Materials", "Communication Services", "Consumer Cyclical", "Consumer Defensive", "Energy",
    "Financial Services", "Healthcare", "Industrials", "Real Estate", "Technology", "Utilities",
];
