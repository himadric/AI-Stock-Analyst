"use client";

import { Suspense, useEffect, useState } from "react";
import { formatDistanceToNow } from "date-fns";
import { Loader2, Search } from "lucide-react";
import DashboardLayout from "@/components/layout/dashboard-layout";
import { ScreenerFilters, type FilterForm } from "@/components/dashboard/screener-filters";
import { ScreenerResults } from "@/components/dashboard/screener-results";
import { SCREENER_FIELDS } from "@/components/dashboard/screener-fields";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { parseScreenerSearch, runScreener, type ScreenerField, type ScreenerResult } from "@/lib/api";

const EMPTY_FORM: FilterForm = { filters: [], sizes: [], sectors: [], industry: "", sort_by: "score", sort_order: "desc" };
const EXAMPLES = [
    "Mid caps growing over 20% with a low PEG",
    "Tech stocks with a P/E under 20",
    "Large caps yielding over 3% with low debt",
    "Profitable small caps with high return on capital",
];
const DEFAULT_COLUMNS: ScreenerField[] = ["score", "market_cap", "revenue_growth", "pe", "peg"];

function ScreenerContent() {
    const [query, setQuery] = useState("");
    const [form, setForm] = useState<FilterForm>(EMPTY_FORM);
    const [unsupported, setUnsupported] = useState<string[]>([]);
    const [reading, setReading] = useState(false);
    const [readError, setReadError] = useState<string | null>(null);
    const [result, setResult] = useState<ScreenerResult | null>(null);
    const [running, setRunning] = useState(true);
    const [runError, setRunError] = useState(false);

    // Any change to the filters runs them, after a short pause in typing.
    useEffect(() => {
        let stale = false;
        const timer = setTimeout(async () => {
            setRunning(true);
            setRunError(false);
            try {
                const filters = form.filters
                    .filter((f) => f.value.trim() !== "" && Number.isFinite(Number(f.value)))
                    .map(({ field, op, value }) => ({ field, op, value: Number(value) }));
                const res = await runScreener({ ...form, filters });
                if (!stale) setResult(res);
            } catch (e) {
                console.error(e);
                if (!stale) setRunError(true);
            } finally {
                if (!stale) setRunning(false);
            }
        }, 300);
        return () => {
            stale = true;
            clearTimeout(timer);
        };
    }, [form]);

    async function handleSearch(text: string) {
        if (!text.trim() || reading) return;
        setQuery(text);
        setReading(true);
        setReadError(null);
        try {
            const { unsupported: skipped, ...criteria } = await parseScreenerSearch(text.trim());
            setForm({ ...criteria, filters: criteria.filters.map((f, id) => ({ ...f, id, value: String(f.value) })) });
            setUnsupported(skipped);
        } catch (e) {
            setReadError(e instanceof Error ? e.message : "Could not read that search.");
        } finally {
            setReading(false);
        }
    }

    function handleSort(field: ScreenerField) {
        const firstOrder = SCREENER_FIELDS[field].lowIsBetter ? "asc" : "desc";
        const flipped = form.sort_order === "desc" ? "asc" : "desc";
        setForm({ ...form, sort_by: field, sort_order: form.sort_by === field ? flipped : firstOrder });
    }

    const columns = [...new Set([...DEFAULT_COLUMNS, ...form.filters.map((f) => f.field), form.sort_by])];
    const hasFilters = form.filters.length + form.sizes.length + form.sectors.length > 0 || form.industry !== "";

    return (
        <div className="space-y-6">
            <div>
                <h2 className="text-3xl font-bold tracking-tight">Stock Screener</h2>
                <p className="text-muted-foreground">
                    Describe the stocks you want. AI turns it into filters you can check and change.
                </p>
            </div>

            <div className="space-y-3">
                <form
                    className="flex gap-2"
                    onSubmit={(e) => {
                        e.preventDefault();
                        handleSearch(query);
                    }}
                >
                    <Input
                        aria-label="Describe the stocks you want"
                        value={query}
                        maxLength={500}
                        onChange={(e) => setQuery(e.target.value)}
                        placeholder="Mid caps growing over 20% with a low PEG"
                    />
                    <Button type="submit" disabled={reading || !query.trim()}>
                        {reading ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Search className="mr-2 h-4 w-4" />}
                        Search
                    </Button>
                </form>
                <div className="flex flex-wrap gap-2">
                    {EXAMPLES.map((example) => (
                        <Button key={example} variant="outline" size="sm" disabled={reading} onClick={() => handleSearch(example)}>
                            {example}
                        </Button>
                    ))}
                </div>
                {readError && <p role="alert" className="text-sm text-destructive">{readError}</p>}
                {unsupported.length > 0 && (
                    <p role="status" className="rounded-md border bg-muted/50 p-3 text-sm">
                        The screener has no data for this part of your search, so it was ignored: {unsupported.join("; ")}
                    </p>
                )}
            </div>

            <Card>
                <CardHeader className="flex flex-row items-center justify-between space-y-0">
                    <CardTitle>Filters</CardTitle>
                    {hasFilters && (
                        <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => {
                                setForm(EMPTY_FORM);
                                setUnsupported([]);
                            }}
                        >
                            Clear all
                        </Button>
                    )}
                </CardHeader>
                <CardContent>
                    <ScreenerFilters form={form} onChange={setForm} />
                </CardContent>
            </Card>

            <Card>
                <CardHeader>
                    <CardTitle className="flex items-center gap-2">
                        {result ? `${result.total.toLocaleString()} ${result.total === 1 ? "stock" : "stocks"}` : "Results"}
                        {running && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
                    </CardTitle>
                    {result && result.universe > 0 && (
                        <p className="text-sm text-muted-foreground">
                            {result.total > result.results.length && `Showing the first ${result.results.length}. `}
                            Searched {result.universe.toLocaleString()} stocks in the S&amp;P 500, 400 and 600
                            {result.updated_at && `, updated ${formatDistanceToNow(new Date(result.updated_at), { addSuffix: true })}`}.
                            {result.missing_data > 0 &&
                                ` Left out ${result.missing_data.toLocaleString()} that could match but are missing a figure you filter by.`}
                        </p>
                    )}
                </CardHeader>
                <CardContent>
                    {runError ? (
                        <p role="alert" className="py-8 text-center text-destructive">
                            Could not load the results. Change a filter to try again.
                        </p>
                    ) : !result ? (
                        <div className="flex justify-center py-12"><Loader2 className="h-8 w-8 animate-spin text-primary" /></div>
                    ) : result.universe === 0 ? (
                        <p className="py-8 text-center text-muted-foreground">
                            No stocks saved yet. They appear after the next run of the Update Leaderboard job, which runs every 12 hours.
                        </p>
                    ) : result.total === 0 ? (
                        <p className="py-8 text-center text-muted-foreground">No stocks match. Try loosening or removing a filter.</p>
                    ) : (
                        <ScreenerResults
                            stocks={result.results}
                            fields={columns}
                            sortBy={form.sort_by}
                            sortOrder={form.sort_order}
                            onSort={handleSort}
                        />
                    )}
                </CardContent>
            </Card>
        </div>
    );
}

export default function ScreenerPage() {
    return (
        <Suspense fallback={<div className="flex justify-center p-12"><Loader2 className="animate-spin" /></div>}>
            <DashboardLayout><ScreenerContent /></DashboardLayout>
        </Suspense>
    );
}
