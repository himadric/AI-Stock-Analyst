"use client";

import { BarChart3, FileText, Filter, Globe, Home, LayoutDashboard, Search, TrendingUp, Target, Users, Menu, Trophy, Shield, ShieldAlert, Landmark, Building2, Wallet } from "lucide-react";
import { useState, useEffect, ReactNode } from "react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Button } from "@/components/ui/button";
import { TickerSearch } from "@/components/dashboard/ticker-search";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { cn } from "@/lib/utils";
import { Sheet, SheetContent, SheetTrigger, SheetTitle, SheetDescription } from "@/components/ui/sheet";

export default function DashboardLayout({
  children,
}: {
  children: ReactNode;
}) {
  const searchParams = useSearchParams();
  const currentTicker = searchParams.get("ticker");
  const pathname = usePathname();

  // Initialize with current ticker if not on ETF page, else default or load from storage
  const [sidebarTicker, setSidebarTicker] = useState("AAPL");

  useEffect(() => {
    // Logic to update stored ticker
    // If we are on a main dashboard page (not /etf) and have a ticker, save it.
    if (currentTicker && !pathname.startsWith("/etf")) {
        setSidebarTicker(currentTicker);
        localStorage.setItem("lastStockTicker", currentTicker);
    } else if (!currentTicker && !pathname.startsWith("/etf")) {
        // If on main page without ticker, try to load last used
        const stored = localStorage.getItem("lastStockTicker");
        if (stored) {
            setSidebarTicker(stored);
        }
    } else if (pathname.startsWith("/etf")) {
         // On ETF page, we want sidebar to point to last stock, not current ETF
         const stored = localStorage.getItem("lastStockTicker");
         if (stored) {
             setSidebarTicker(stored);
         }
    }
  }, [currentTicker, pathname]);

  // Initial load
  useEffect(() => {
      const stored = localStorage.getItem("lastStockTicker");
      if (stored) {
          setSidebarTicker(stored);
      }
  }, []);

  const navItems = [
    { name: "Overview", href: "/", icon: LayoutDashboard },
    { name: "Financials", href: "/financials", icon: BarChart3 },
    { name: "Chart", href: "/chart", icon: TrendingUp },
    { name: "Simulation", href: "/simulation", icon: TrendingUp },
    { name: "Forecast", href: "/forecast", icon: Target },
    { name: "Ownership", href: "/ownership", icon: Users },
    { name: "Brand Sentiment", href: "/sentiment", icon: Users },
    { name: "ETF Analysis", href: "/etf", icon: BarChart3 },
    { name: "Watchlist", href: "/watchlist", icon: FileText },
    { name: "Portfolio", href: "/portfolio", icon: Wallet },
    { name: "Finder", href: "/finder", icon: Search },
    { name: "Screener", href: "/screener", icon: Filter },
    { name: "Market Heatmap", href: "/heatmap", icon: LayoutDashboard }, 
    { name: "Institutional Trackers", href: "/institutional", icon: Building2 },
    { name: "US House Tracker", href: "/house", icon: Landmark },
    { name: "US Senate Tracker", href: "/senate", icon: Landmark },
    { name: "Rankings", href: "/rankings", icon: Trophy },
    { name: "Govt Spending Tracker", href: "/govt", icon: Shield },
    { name: "Macro", href: "/macro", icon: Globe },
    // Feature flag - NEXT_PUBLIC_ENABLE_INJECTION_LAB, defaults to enabled.
    // See api/app/api/agent.py's _injection_lab_enabled() for the backend
    // half of this flag (same env var name, no NEXT_PUBLIC_ prefix there).
    ...(process.env.NEXT_PUBLIC_ENABLE_INJECTION_LAB !== "false"
      ? [{ name: "Red-Teaming Lab", href: "/injection-lab", icon: ShieldAlert }]
      : []),
  ];

  const SidebarContent = () => (
    <div className="h-full flex flex-col min-h-0">
      <Link href={`/?ticker=${sidebarTicker}`} className="flex items-center gap-2 mb-8 hover:opacity-80 transition-opacity shrink-0">
        <div className="h-8 w-8 bg-primary rounded-lg flex items-center justify-center">
          <TrendingUp className="h-5 w-5 text-primary-foreground" />
        </div>
        <h1 className="text-xl font-bold">AI Analyst</h1>
      </Link>

      <nav className="flex-1 min-h-0 space-y-2 overflow-y-auto">
        {navItems.map((item) => {
          const isActive = pathname === item.href;
          // For ETF page, use the current ETF ticker if available, otherwise just link to base
          // Actually, if we are ON the ETF page, the ETF link should probably stay on current ETF or reset?
          // If we navigate TO ETF page from sidebar, we might want a default or search?
          // Let's keep it simple: All non-ETF links use sidebarTicker. 
          // ETF link: If we are already on ETF page, preserve current ticker? 
          //           If we are NOT on ETF page, maybe default to "VOO" or just /etf (which defaults to VOO)?
          
          let linkHref = `${item.href}?ticker=${sidebarTicker}`;

          if (item.href === "/etf") {
              // If we are navigating TO the ETF page
              if (pathname.startsWith("/etf") && currentTicker) {
                  linkHref = `${item.href}?ticker=${currentTicker}`; // Keep current ETF while clicking ETF link
              } else {
                  linkHref = `${item.href}`; // Default behavior (defaults to VOO in page logic)
              }
          }

          return (
            <div key={item.href}>
                {item.name === "Watchlist" && <div className="my-2 mx-3 border-t border-border" />}
                <Link 
                href={linkHref} 
                className={cn(
                    "flex items-center gap-3 px-3 py-2 text-sm font-medium rounded-md transition-colors",
                    isActive 
                    ? "bg-secondary text-secondary-foreground" 
                    : "text-muted-foreground hover:bg-muted hover:text-foreground"
                )}
                >
                <item.icon className="h-4 w-4" />
                {item.name}
                </Link>
            </div>
          );
        })}
      </nav>
    </div>
  );

  return (
    <div className="flex h-screen overflow-hidden bg-background">
      {/* Sidebar (Desktop) */}
      <aside className="w-64 border-r bg-card hidden md:block">
        <div className="p-6 h-full">
            <SidebarContent />
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 flex flex-col overflow-hidden">
        {/* Header */}
        <header className="h-16 border-b flex items-center justify-between px-6 bg-card shrink-0">
            {/* Mobile Menu Trigger */}
            <div className="md:hidden mr-4">
                <Sheet>
                    <SheetTrigger asChild>
                        <Button variant="ghost" size="icon">
                            <Menu className="h-5 w-5" />
                        </Button>
                    </SheetTrigger>
                    <SheetContent side="left" className="p-6 w-64">
                         <SheetTitle className="sr-only">Navigation Menu</SheetTitle>
                         <SheetDescription className="sr-only">
                            Main navigation sidebar
                         </SheetDescription>
                         <SidebarContent />
                    </SheetContent>
                </Sheet>
            </div>

            {pathname.startsWith("/etf") ? (
                <TickerSearch redirectBase="/etf" placeholder="Search ETF (e.g. VOO)..." />
            ) : (
                <TickerSearch />
            )}
            <div className="flex items-center gap-4">
                <ThemeToggle />
                <Button variant="ghost" size="icon">
                    <div className="h-8 w-8 rounded-full bg-secondary" />
                </Button>
            </div>
        </header>

        {/* Scrollable Content */}
        <div className="flex-1 overflow-auto p-4 md:p-6">
            {children}
        </div>
      </main>
    </div>
  );
}
