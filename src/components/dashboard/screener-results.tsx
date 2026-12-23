"use client";

import Link from "next/link";
import { ArrowDown, ArrowUp } from "lucide-react";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { ScreenerField, ScreenerStock } from "@/lib/api";
import { SCREENER_FIELDS } from "@/components/dashboard/screener-fields";

interface ScreenerResultsProps {
    stocks: ScreenerStock[];
    fields: ScreenerField[];
    sortBy: ScreenerField;
    sortOrder: "desc" | "asc";
    onSort: (field: ScreenerField) => void;
}

export function ScreenerResults({ stocks, fields, sortBy, sortOrder, onSort }: ScreenerResultsProps) {
    const SortIcon = sortOrder === "desc" ? ArrowDown : ArrowUp;
    return (
        <Table>
            <TableHeader>
                <TableRow>
                    <TableHead>Stock</TableHead>
                    <TableHead>Sector</TableHead>
                    {fields.map((field) => (
                        <TableHead
                            key={field}
                            className="text-right"
                            aria-sort={sortBy !== field ? "none" : sortOrder === "desc" ? "descending" : "ascending"}
                        >
                            <button
                                type="button"
                                onClick={() => onSort(field)}
                                className="inline-flex items-center gap-1 whitespace-nowrap hover:text-foreground"
                            >
                                {SCREENER_FIELDS[field].label}
                                {sortBy === field && <SortIcon className="h-3 w-3" />}
                            </button>
                        </TableHead>
                    ))}
                </TableRow>
            </TableHeader>
            <TableBody>
                {stocks.map((stock) => (
                    <TableRow key={stock.ticker}>
                        <TableCell>
                            <Link href={`/?ticker=${stock.ticker}`} className="group block">
                                <span className="font-bold group-hover:underline">{stock.ticker}</span>
                                <span className="block max-w-[220px] truncate text-xs text-muted-foreground">{stock.name}</span>
                            </Link>
                        </TableCell>
                        <TableCell>
                            <span className="text-sm">{stock.sector ?? "—"}</span>
                            <span className="block text-xs text-muted-foreground">{stock.size}</span>
                        </TableCell>
                        {fields.map((field) => {
                            const value = stock[field];
                            return (
                                <TableCell key={field} className="text-right font-mono">
                                    {value == null ? "—" : SCREENER_FIELDS[field].format(value)}
                                </TableCell>
                            );
                        })}
                    </TableRow>
                ))}
            </TableBody>
        </Table>
    );
}
