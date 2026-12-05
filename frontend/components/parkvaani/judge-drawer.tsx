"use client";

import { useState } from "react";
import type {
  ParkVaaniSnapshot,
  ScenarioResult,
  ScenarioSpec,
} from "@/types/parkvaani";

interface JudgeDrawerProps {
  open: boolean;
  onClose: () => void;
  snapshot: ParkVaaniSnapshot | null;
  scenarios: ScenarioSpec[];
  evalResults: ScenarioResult[] | null;
  simulateApiTimeout: boolean;
  simulateSlotTaken: boolean;
  repOnline: boolean;
  isBusy: boolean;
  isRunningSuite: boolean;
  onToggleApiTimeout: () => void;
  onToggleSlotTaken: () => void;
  onToggleRepOnline: () => void;
  onRunSingleScenario: (sc: ScenarioSpec) => void;
  onRunAllScenarios: () => void;
  onResetSession: () => void;
}

export function JudgeDrawer({
  open,
  onClose,
  snapshot,
  scenarios,
  evalResults,
  simulateApiTimeout,
  simulateSlotTaken,
  repOnline,
  isBusy,
  isRunningSuite,
  onToggleApiTimeout,
  onToggleSlotTaken,
  onToggleRepOnline,
  onRunSingleScenario,
  onRunAllScenarios,
  onResetSession,
}: JudgeDrawerProps) {
  const [tab, setTab] = useState<"scenarios" | "metrics" | "mcp">("scenarios");

  if (!open) return null;

  const summary = snapshot?.metrics_summary;
  const turns = snapshot?.call_turns ?? [];
  const securityEvents = snapshot?.security_events ?? [];
  const mcpLogs = snapshot?.mcp_logs ?? [];

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        onClick={onClose}
        className="fixed inset-0 bg-slate-900/20"
        aria-hidden="true"
      />

      <aside
        aria-label="Judge X-Ray and Metrics Drawer"
        className="relative z-10 flex h-full w-full max-w-2xl flex-col border-l border-[#E2E8F0] bg-[#FFFFFF] text-[#0F172A]"
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#E2E8F0] px-6 py-4">
          <div>
            <h2 className="text-sm font-semibold text-[#0F172A]">
              Judge X-Ray &amp; Metrics Drawer
            </h2>
            <p className="text-xs text-[#475569]">
              Real timings, Cost per Resolved Call, MCP logs, Chaos Toggles &amp; 10-Scenario Suite
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={isBusy}
              onClick={onResetSession}
              className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
            >
              Reset DB
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded-md bg-[#0F172A] px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
            >
              Close
            </button>
          </div>
        </div>

        {/* Real KPI Strip */}
        <div className="grid grid-cols-4 gap-3 border-b border-[#E2E8F0] bg-[#F8FAFC] px-6 py-3 text-xs">
          <div className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-2.5">
            <div className="text-[#475569]">Avg Total</div>
            <div className="mt-0.5 font-mono text-sm font-semibold text-[#0F172A]">
              {summary?.avg_total_ms ?? 0} ms
            </div>
          </div>
          <div className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-2.5">
            <div className="text-[#475569]">Cost / Resolved</div>
            <div className="mt-0.5 font-mono text-sm font-semibold text-[#0F172A]">
              ${(summary?.cost_per_resolved_call_usd ?? 0).toFixed(6)}
            </div>
          </div>
          <div className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-2.5">
            <div className="text-[#475569]">Interrupts</div>
            <div className="mt-0.5 font-mono text-sm font-semibold text-[#0F172A]">
              {summary?.interrupted_turns ?? 0}
            </div>
          </div>
          <div className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-2.5">
            <div className="text-[#475569]">Security Alerts</div>
            <div className="mt-0.5 font-mono text-sm font-semibold text-[#0F172A]">
              {summary?.security_alerts ?? 0}
            </div>
          </div>
        </div>

        {/* Chaos & Resilience Toggles */}
        <div className="flex flex-wrap items-center gap-2 border-b border-[#E2E8F0] px-6 py-3 text-xs">
          <span className="font-medium text-[#475569] mr-1">Chaos Toggles:</span>
          <button
            type="button"
            onClick={onToggleApiTimeout}
            className={`rounded-md border px-2.5 py-1 font-medium ${
              simulateApiTimeout
                ? "border-amber-400 bg-amber-50 text-amber-900"
                : "border-[#E2E8F0] bg-[#FFFFFF] text-[#475569]"
            }`}
          >
            API Timeout: {simulateApiTimeout ? "ON" : "OFF"}
          </button>
          <button
            type="button"
            onClick={onToggleSlotTaken}
            className={`rounded-md border px-2.5 py-1 font-medium ${
              simulateSlotTaken
                ? "border-amber-400 bg-amber-50 text-amber-900"
                : "border-[#E2E8F0] bg-[#FFFFFF] text-[#475569]"
            }`}
          >
            Slot Taken Mid-Call: {simulateSlotTaken ? "ON" : "OFF"}
          </button>
          <button
            type="button"
            onClick={onToggleRepOnline}
            className={`rounded-md border px-2.5 py-1 font-medium ${
              !repOnline
                ? "border-amber-400 bg-amber-50 text-amber-900"
                : "border-[#E2E8F0] bg-[#FFFFFF] text-[#475569]"
            }`}
          >
            Representative: {repOnline ? "Online" : "Offline"}
          </button>
        </div>

        {/* Tabs */}
        <div className="flex gap-2 border-b border-[#E2E8F0] px-6 py-2.5 text-xs">
          {(
            [
              ["scenarios", "10 Evaluation Scenarios"],
              ["metrics", `Turn Metrics (${turns.length})`],
              ["mcp", `MCP & Security (${mcpLogs.length + securityEvents.length})`],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`rounded-md px-3 py-1.5 font-medium ${
                tab === id
                  ? "bg-[#0F172A] text-white"
                  : "border border-[#E2E8F0] bg-[#FFFFFF] text-[#475569] hover:bg-[#F8FAFC]"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-4 text-xs">
          {tab === "scenarios" && (
            <>
              <div className="flex items-center justify-between">
                <span className="font-semibold text-[#0F172A]">
                  Click a scenario to run live, or run the full 10-scenario suite:
                </span>
                <button
                  type="button"
                  disabled={isRunningSuite || isBusy}
                  onClick={onRunAllScenarios}
                  className="rounded-md bg-[#0F172A] px-3.5 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  {isRunningSuite ? "Running..." : "Run All 10 Scenarios"}
                </button>
              </div>

              {evalResults && (
                <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                  <div className="mb-2 font-semibold text-[#0F172A]">
                    Suite Score:{" "}
                    {evalResults.filter((r) => r.passed).length} /{" "}
                    {evalResults.length} Passed
                  </div>
                  <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                    {evalResults.map((r) => (
                      <div
                        key={r.scenario_id}
                        className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-2"
                      >
                        <div className="flex items-center justify-between font-medium">
                          <span>
                            {r.scenario_id}. {r.title}
                          </span>
                          <span
                            className={
                              r.passed ? "text-emerald-700" : "text-red-700"
                            }
                          >
                            {r.passed ? "PASS" : "FAIL"}
                          </span>
                        </div>
                        <div className="mt-0.5 text-[11px] text-[#475569]">
                          {r.note} &middot; {r.total_ms} ms
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="space-y-2">
                {scenarios.map((sc) => (
                  <button
                    key={sc.id}
                    type="button"
                    disabled={isBusy || isRunningSuite}
                    onClick={() => onRunSingleScenario(sc)}
                    className="w-full rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-3 text-left hover:bg-[#F8FAFC] disabled:opacity-50"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-[#0F172A]">
                        {sc.id}. {sc.title}
                      </span>
                      <span className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[10px] text-[#475569]">
                        {sc.category}
                      </span>
                    </div>
                    <p className="mt-1 text-[#475569]">
                      &ldquo;{sc.transcript}&rdquo;
                    </p>
                    <p className="mt-0.5 text-[11px] text-[#64748B]">
                      Expected: {sc.expected}
                    </p>
                  </button>
                ))}
              </div>
            </>
          )}

          {tab === "metrics" && (
            <>
              {turns.length === 0 ? (
                <p className="text-[#475569]">No turns recorded yet.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left text-[11px]">
                    <thead>
                      <tr className="border-b border-[#E2E8F0] text-[#475569]">
                        <th className="py-2 pr-3">#</th>
                        <th className="py-2 pr-3">Intent</th>
                        <th className="py-2 pr-3">Lang</th>
                        <th className="py-2 pr-3">STT / LLM / DB / TTS</th>
                        <th className="py-2 pr-3">Tokens</th>
                        <th className="py-2 pr-3">Chars</th>
                        <th className="py-2">Cost ($)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {turns.map((t) => (
                        <tr
                          key={t.id}
                          className="border-b border-[#E2E8F0] text-[#0F172A]"
                        >
                          <td className="py-2 pr-3">
                            {t.turn_number}
                            {t.interrupted ? " (int)" : ""}
                          </td>
                          <td className="py-2 pr-3">{t.intent}</td>
                          <td className="py-2 pr-3">{t.language_mode}</td>
                          <td className="py-2 pr-3 font-mono">
                            {t.stt_ms} / {t.llm_ms} / {t.db_ms} / {t.tts_ms} ms
                          </td>
                          <td className="py-2 pr-3 font-mono">
                            {t.input_tokens}/{t.output_tokens}
                          </td>
                          <td className="py-2 pr-3 font-mono">{t.tts_chars}</td>
                          <td className="py-2 font-mono">
                            ${t.cost_usd.toFixed(6)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}

          {tab === "mcp" && (
            <div className="space-y-4">
              <div>
                <h3 className="mb-2 font-semibold text-[#0F172A]">
                  Security Events ({securityEvents.length})
                </h3>
                {securityEvents.length === 0 ? (
                  <p className="text-[#475569]">No security events logged yet.</p>
                ) : (
                  <div className="space-y-1.5">
                    {securityEvents.map((ev) => (
                      <div
                        key={ev.id}
                        className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-2.5"
                      >
                        <div className="font-semibold text-[#0F172A]">
                          {ev.event_type} ({ev.account_id})
                        </div>
                        <div className="text-[#475569]">{ev.detail}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <h3 className="mb-2 font-semibold text-[#0F172A]">
                  MCP Tool Call Payloads ({mcpLogs.length})
                </h3>
                {mcpLogs.length === 0 ? (
                  <p className="text-[#475569]">No MCP tool calls yet.</p>
                ) : (
                  <div className="space-y-2">
                    {mcpLogs.map((m) => (
                      <div
                        key={m.id}
                        className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-2.5"
                      >
                        <div className="flex justify-between font-mono font-semibold text-[#0F172A]">
                          <span>{m.tool_name}</span>
                          <span>{m.latency_ms} ms</span>
                        </div>
                        <pre className="mt-1.5 overflow-x-auto rounded border border-[#E2E8F0] bg-[#FFFFFF] p-2 font-mono text-[10px] text-[#0F172A]">
                          {JSON.stringify(
                            { request: m.request, response: m.response },
                            null,
                            2
                          )}
                        </pre>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
