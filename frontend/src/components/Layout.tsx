import { NavLink, useLocation } from "react-router-dom";
import type { ReactNode } from "react";
import type { BdmSummary, BootstrapResponse } from "../types";
import { formatMonth, formatShortDate } from "../utils";
import { FollowUpIcon, LogoMark, ManagerIcon, TodayIcon, UserIcon } from "./Icons";

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  return (parts[0][0] + (parts[1]?.[0] ?? "")).toUpperCase();
}

export function Layout({
  bootstrap,
  selectedBdm,
  children,
}: {
  bootstrap: BootstrapResponse;
  selectedBdm: BdmSummary | null;
  children: ReactNode;
}) {
  const location = useLocation();
  const onSelectPage = location.pathname === "/select";

  const navItems = [
    { to: "/today", label: "Today", icon: <TodayIcon width={22} height={22} /> },
    { to: "/follow-ups", label: "Follow-ups", icon: <FollowUpIcon width={22} height={22} /> },
    { to: "/manager", label: "Manager", icon: <ManagerIcon width={22} height={22} /> },
    {
      to: "/select",
      label: "BDM",
      icon: selectedBdm ? (
        <span className="nav-avatar" aria-hidden="true">
          {initials(selectedBdm.name)}
        </span>
      ) : (
        <UserIcon width={22} height={22} />
      ),
    },
  ];

  return (
    <div className="app-frame">
      <header className="app-header">
        <div className="app-header-inner">
          <NavLink to={selectedBdm ? "/today" : "/select"} className="brand" aria-label="Visit Companion home">
            <LogoMark />
            <span className="brand-text">
              <span className="brand-name">Visit Companion</span>
              <span className="brand-sub">iPhone distribution · Tamil Nadu</span>
            </span>
          </NavLink>
          <NavLink
            to="/select"
            className="bdm-chip"
            aria-label={
              selectedBdm
                ? `Demo BDM ${selectedBdm.name}, ${selectedBdm.bdm_code}. Change BDM`
                : "Select a demo BDM"
            }
          >
            <span className="demo-tag">DEMO</span>
            <span className="bdm-chip-name">
              {selectedBdm ? selectedBdm.name.split(" ")[0] : "Select BDM"}
            </span>
          </NavLink>
        </div>
      </header>

      <div className="context-strip" role="note">
        <span>
          <strong>Demo business date</strong> {formatShortDate(bootstrap.business_date)}
        </span>
        <span aria-hidden="true">·</span>
        <span>
          <strong>Latest reporting month</strong> {formatMonth(bootstrap.latest_reporting_month)}
        </span>
        {!onSelectPage && selectedBdm && (
          <>
            <span aria-hidden="true">·</span>
            <span className="context-territory">
              {selectedBdm.name} · {selectedBdm.territory ?? selectedBdm.territory_raw}
            </span>
          </>
        )}
      </div>

      <main className="app-main">{children}</main>
      <div className="app-demo-footnote">
        <NavLink to="/simulated-shopkeeper" className="text-link small">
          Open separate simulated shopkeeper device (demo only)
        </NavLink>
      </div>

      <nav className="bottom-nav" aria-label="Primary">
        <div className="bottom-nav-inner">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) => `nav-item ${isActive ? "nav-item-active" : ""}`}
            >
              <span className="nav-icon">{item.icon}</span>
              <span className="nav-label">{item.label}</span>
            </NavLink>
          ))}
        </div>
      </nav>
    </div>
  );
}
