"use client";

import { Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import type { ScreenerCriteria, ScreenerField } from "@/lib/api";
import { FIELD_NAMES, SCREENER_FIELDS, SECTORS, SIZES } from "@/components/dashboard/screener-fields";

// The number stays as typed text, so "-", "1." and an empty box are allowed while editing.
export interface FilterRow {
    id: number;
    field: ScreenerField;
    op: "min" | "max";
    value: string;
}

export type FilterForm = Omit<ScreenerCriteria, "filters"> & { filters: FilterRow[] };

interface ScreenerFiltersProps {
    form: FilterForm;
    onChange: (form: FilterForm) => void;
}

const selectClass = "h-9 rounded-md border border-input bg-background px-2 text-sm";

function ToggleGroup({ label, options, selected, onChange }: {
    label: string;
    options: string[];
    selected: string[];
    onChange: (selected: string[]) => void;
}) {
    return (
        <div role="group" aria-label={label} className="flex flex-wrap items-center gap-2">
            <span className="w-16 shrink-0 text-sm text-muted-foreground">{label}</span>
            {options.map((option) => {
                const on = selected.includes(option);
                return (
                    <button
                        key={option}
                        type="button"
                        aria-pressed={on}
                        onClick={() => onChange(on ? selected.filter((s) => s !== option) : [...selected, option])}
                        className={cn(
                            "rounded-full border px-3 py-1 text-xs font-medium transition-colors",
                            on ? "border-primary bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted",
                        )}
                    >
                        {option}
                    </button>
                );
            })}
        </div>
    );
}

export function ScreenerFilters({ form, onChange }: ScreenerFiltersProps) {
    const setRow = (id: number, change: Partial<FilterRow>) =>
        onChange({ ...form, filters: form.filters.map((f) => (f.id === id ? { ...f, ...change } : f)) });

    const addRow = () => {
        const id = Math.max(0, ...form.filters.map((f) => f.id)) + 1;
        onChange({ ...form, filters: [...form.filters, { id, field: "revenue_growth", op: "min", value: "" }] });
    };

    return (
        <div className="space-y-4">
            <ToggleGroup label="Size" options={SIZES} selected={form.sizes} onChange={(sizes) => onChange({ ...form, sizes })} />
            <ToggleGroup label="Sector" options={SECTORS} selected={form.sectors} onChange={(sectors) => onChange({ ...form, sectors })} />
            <div className="flex items-center gap-2">
                <label htmlFor="screener-industry" className="w-16 shrink-0 text-sm text-muted-foreground">Industry</label>
                <Input
                    id="screener-industry"
                    value={form.industry}
                    maxLength={60}
                    onChange={(e) => onChange({ ...form, industry: e.target.value })}
                    placeholder="Any, or a word such as semiconductor"
                    className="h-9 max-w-xs"
                />
            </div>

            <div className="space-y-2">
                {form.filters.map((f) => {
                    const { label, unit } = SCREENER_FIELDS[f.field];
                    return (
                        <div key={f.id} className="flex flex-wrap items-center gap-2">
                            <select
                                aria-label="Figure"
                                value={f.field}
                                onChange={(e) => setRow(f.id, { field: e.target.value as ScreenerField })}
                                className={selectClass}
                            >
                                {FIELD_NAMES.map((name) => (
                                    <option key={name} value={name}>{SCREENER_FIELDS[name].label}</option>
                                ))}
                            </select>
                            <select
                                aria-label={`${label}: at least or at most`}
                                value={f.op}
                                onChange={(e) => setRow(f.id, { op: e.target.value as "min" | "max" })}
                                className={selectClass}
                            >
                                <option value="min">at least</option>
                                <option value="max">at most</option>
                            </select>
                            <Input
                                aria-label={`${label} value`}
                                type="number"
                                step="any"
                                value={f.value}
                                onChange={(e) => setRow(f.id, { value: e.target.value })}
                                className="h-9 w-24"
                            />
                            <span className="text-sm text-muted-foreground">{unit}</span>
                            <Button
                                type="button"
                                variant="ghost"
                                size="icon"
                                aria-label={`Remove ${label} filter`}
                                onClick={() => onChange({ ...form, filters: form.filters.filter((x) => x.id !== f.id) })}
                            >
                                <X className="h-4 w-4" />
                            </Button>
                        </div>
                    );
                })}
                <Button type="button" variant="outline" size="sm" onClick={addRow}>
                    <Plus className="mr-1 h-4 w-4" /> Add filter
                </Button>
            </div>
        </div>
    );
}
