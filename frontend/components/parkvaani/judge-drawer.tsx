"use client";

import { useState } from "react";
import { Activity, CircleCheck, CircleX, Gauge, Sparkles } from "lucide-react";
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
        className="fixed inset-0 bg-[#0B1526]/25 backdrop-blur-[2px]"
        aria-hidden="true"
      />

      <aside
        aria-label="Judge X-Ray and Metrics Drawer"
        className="relative z-10 flex h-full w-full max-w-2xl flex-col border-l border-[#E4EAF2] bg-[#F8FAFC] text-[#0B1526] shadow-[-24px_0_60px_-40px_rgba(11,21,38,0.6)]"
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-[#E4EAF2] bg-white px-5 py-4 sm:px-6">
          <div>
            <div className="flex items-center gap-2">
              <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#0B1526] text-emerald-300">
                <Gauge className="h-4 w-4" />
              </span>
              <h2 className="text-[13.5px] font-semibold tracking-tight">
                Judge X-Ray &amp; Metrics
              </h2>
            </div>
            <p className="mt-1 text-[11px] text-[#5B6B82]">
              Real timings, cost per resolved call, MCP logs, chaos toggles and the
              10-scenario suite
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              disabled={isBusy}
              onClick={onResetSession}
              className="rounded-xl border border-[#E4EAF2] bg-white px-3 py-1.5 text-[11.5px] font-medium text-[#5B6B82] transition-colors duration-200 hover:bg-[#F1F5FA] hover:text-[#0B1526] disabled:opacity-40"
            >
              Reset DB
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl bg-[#0B1526] px-3 py-1.5 text-[11.5px] font-semibold text-white transition-colors duration-200 hover:bg-[#16233b]"
            >
              Close
            </button>
          </div>
        </div>

        {/* KPI strip */}
        <div className="grid grid-cols-2 gap-2.5 border-b border-[#E4EAF2] bg-[#F8FAFC] px-5 py-3 sm:grid-cols-4 sm:px-6">
          {[
            { label: "Avg total", value: `${summary?.avg_total_ms ?? 0} ms` },
            {
              label: "Cost / resolved",
              value: `$${(summary?.cost_per_resolved_call_usd ?? 0).toFixed(6)}`,
            },
            { label: "Interrupts", value: String(summary?.interrupted_turns ?? 0) },
            { label: "Security alerts", value: String(summary?.security_alerts ?? 0) },
          ].map((kpi) => (
            <div
              key={kpi.label}
              className="rounded-xl border border-[#E4EAF2] bg-white px-3 py-2.5 shadow-[0_1px_2px_rgba(11,21,38,0.03)]"
            >
              <p className="text-[10px] font-semibold uppercase tracking-[0.1em] text-[#8294AC]">
                {kpi.label}
              </p>
              <p className="mt-1 font-mono text-[13px] font-semibold tabular-nums text-[#0B1526]">
                {kpi.value}
              </p>
            </div>
          ))}
        </div>

        {/* Chaos toggles */}
        <div className="flex flex-wrap items-center gap-2 border-b border-[#E4EAF2] bg-white px-5 py-3 text-[11.5px] sm:px-6">
          <span className="mr-1 font-semibold uppercase tracking-[0.1em] text-[#8294AC]">
            Chaos
          </span>
          {[
            {
              label: "API timeout",
              active: simulateApiTimeout,
              onClick: onToggleApiTimeout,
            },
            {
              label: "Slot taken",
              active: simulateSlotTaken,
              onClick: onToggleSlotTaken,
            },
            {
              label: "Rep offline",
              active: !repOnline,
              onClick: onToggleRepOnline,
            },
          ].map((toggle) => (
            <button
              key={toggle.label}
              type="button"
              aria-pressed={toggle.active}
              onClick={toggle.onClick}
              className={`rounded-full border px-2.5 py-1 font-medium transition-colors duration-200 ${
                toggle.active
                  ? "border-amber-300 bg-amber-50 text-amber-800"
                  : "border-[#E4EAF2] bg-white text-[#5B6B82] hover:bg-[#F8FAFC]"
              }`}
            >
              {toggle.label}: {toggle.active ? "ON" : "OFF"}
            </button>
          ))}
        </div>

        {/* Tabs */}
        <div className="flex gap-1.5 border-b border-[#E4EAF2] bg-white px-5 py-2.5 text-[11.5px] sm:px-6">
          {(
            [
              ["scenarios", `Scenarios (${scenarios.length})`],
              ["metrics", `Turns (${turns.length})`],
              ["mcp", `MCP & Security (${mcpLogs.length + securityEvents.length})`],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`rounded-lg px-3 py-1.5 font-semibold transition-colors duration-200 ${
                tab === id
                  ? "bg-[#0B1526] text-white"
                  : "text-[#5B6B82] hover:bg-[#F1F5FA] hover:text-[#0B1526]"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {/* Body */}
        <div className="pv-scroll flex-1 space-y-3 overflow-y-auto px-5 py-4 text-[12px] sm:px-6">
          {tab === "scenarios" && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[11.5px] font-medium text-[#5B6B82]">
                  Run a single scenario live, or the full suite.
                </span>
                <button
                  type="button"
                  disabled={isRunningSuite || isBusy}
                  onClick={onRunAllScenarios}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-[#0B1526] px-3.5 py-1.5 text-[11.5px] font-semibold text-white transition-colors duration-200 hover:bg-[#16233b] disabled:opacity-40"
                >
                  <Sparkles className="h-3.5 w-3.5 text-emerald-300" />
                  {isRunningSuite ? "Running…" : "Run all 10 scenarios"}
                </button>
              </div>

              {evalResults && (
                <div className="rounded-2xl border border-[#E4EAF2] bg-white p-3.5">
                  <div className="mb-2 flex items-center justify-between">
                    <p className="text-[11.5px] font-semibold">Suite score</p>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10.5px] font-semibold ${
                        evalResults.filter((r) => r.passed).length === evalResults.length
                          ? "bg-emerald-50 text-emerald-700"
                          : "bg-amber-50 text-amber-700"
                      }`}
                    >
                      {evalResults.filter((r) => r.passed).length} / {evalResults.length} passed
                    </span>
                  </div>
                  <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                    {evalResults.map((r) => (
                      <div
                        key={r.scenario_id}
                        className="rounded-xl border border-[#EEF2F7] bg-[#FBFDFF] px-2.5 py-2"
                      >
                        <div className="flex items-center justify-between gap-2 text-[11px] font-semibold">
                          <span className="truncate">
                            {r.scenario_id}. {r.title}
                          </span>
                          <span
                            className={`inline-flex shrink-0 items-center gap-1 ${
                              r.passed ? "text-emerald-600" : "text-rose-600"
                            }`}
                          >
                            {r.passed ? (
                              <CircleCheck className="h-3 w-3" />
                            ) : (
                              <CircleX className="h-3 w-3" />
                            )}
                            {r.passed ? "PASS" : "FAIL"}
                          </span>
                        </div>
                        <p className="mt-0.5 text-[10.5px] text-[#8294AC]">
                          {r.note} · {r.total_ms} ms
                        </p>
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
                    className="group w-full rounded-xl border border-[#E4EAF2] bg-white p-3 text-left transition-all duration-200 hover:border-[#0F766E]/40 hover:shadow-[0_10px_24px_-22px_rgba(11,21,38,0.8)] disabled:opacity-40"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11.5px] font-semibold">
                        {sc.id}. {sc.title}
                      </span>
                      <span className="shrink-0 rounded-full bg-[#F1F5FA] px-2 py-0.5 text-[9.5px] font-semibold uppercase tracking-wide text-[#5B6B82]">
                        {sc.category}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] text-[#5B6B82]">
                      &ldquo;{sc.transcript}&rdquo;
                    </p>
                    <p className="mt-0.5 text-[10.5px] text-[#94A3B8]">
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
                <div className="rounded-xl border border-dashed border-[#E4EAF2] bg-white px-4 py-8 text-center">
                  <Activity className="mx-auto h-5 w-5 text-[#C2CCDA]" />
                  <p className="mt-2 text-[11.5px] font-medium text-[#5B6B82]">
                    No turns recorded yet
                  </p>
                </div>
              ) : (
                <div className="overflow-x-auto rounded-xl border border-[#E4EAF2] bg-white">
                  <table className="w-full border-collapse text-left text-[10.5px]">
                    <thead>
                      <tr className="border-b border-[#E4EAF2] bg-[#F8FAFC] text-[#8294AC]">
                        <th className="px-2 py-2 font-semibold">#</th>
                        <th className="px-2 py-2 font-semibold">Intent</th>
                        <th className="px-2 py-2 font-semibold">Lang</th>
                        <th className="px-2 py-2 font-semibold">STT / LLM / DB / TTS</th>
                        <th className="px-2 py-2 font-semibold">Tokens</th>
                        <th className="px-2 py-2 font-semibold">Chars</th>
                        <th className="px-2 py-2 font-semibold">Cost</th>
                      </tr>
                    </thead>
                    <tbody>
                      {turns.map((t) => (
                        <tr
                          key={t.id}
                          className="border-b border-[#F1F5FA] text-[#0B1526] last:border-0"
                        >
                          <td className="px-2 py-2 tabular-nums">
                            {t.turn_number}
                            {t.interrupted ? " (int)" : ""}
                          </td>
                          <td className="px-2 py-2">{t.intent}</td>
                          <td className="px-2 py-2">{t.language_mode}</td>
                          <td className="px-2 py-2 font-mono">
                            {t.stt_ms} / {t.llm_ms} / {t.db_ms} / {t.tts_ms} ms
                          </td>
                          <td className="px-2 py-2 font-mono">
                            {t.input_tokens}/{t.output_tokens}
                          </td>
                          <td className="px-2 py-2 font-mono tabular-nums">{t.tts_chars}</td>
                          <td className="px-2 py-2 font-mono">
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
                <h3 className="mb-2 text-[11.5px] font-semibold">
                  Security events ({securityEvents.length})
                </h3>
                {securityEvents.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-[#E4EAF2] bg-white px-4 py-6 text-center text-[11px] text-[#5B6B82]">
                    No security events logged yet.
                  </div>
                ) : (
                  <div className="space-y-1.5">
                    {securityEvents.map((ev) => (
                      <div
                        key={ev.id}
                        className="rounded-xl border border-[#E4EAF2] bg-white px-3 py-2.5"
                      >
                        <div className="flex items-center justify-between gap-2 text-[11px] font-semibold">
                          <span className="truncate">{ev.event_type}</span>
                          <span className="shrink-0 rounded-full bg-rose-50 px-2 py-0.5 text-[9.5px] font-semibold text-rose-700">
                            {ev.account_id}
                          </span>
                        </div>
                        <p className="mt-1 text-[10.5px] leading-relaxed text-[#5B6B82]">
                          {ev.detail}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <h3 className="mb-2 text-[11.5px] font-semibold">
                  MCP tool payloads ({mcpLogs.length})
                </h3>
                {mcpLogs.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-[#E4EAF2] bg-white px-4 py-6 text-center text-[11px] text-[#5B6B82]">
                    No MCP tool calls yet.
                  </div>
                ) : (
                  <div className="space-y-2">
                    {mcpLogs.map((m) => (
                      <div
                        key={m.id}
                        className="rounded-xl border border-[#E4EAF2] bg-white px-3 py-2.5"
                      >
                        <div className="flex justify-between gap-2 font-mono text-[10.5px] font-semibold">
                          <span className="truncate">{m.tool_name}</span>
                          <span className="shrink-0 text-[#8294AC]">{m.latency_ms} ms</span>
                        </div>
                        <pre className="pv-scroll mt-1.5 overflow-x-auto rounded-lg border border-[#EEF2F7] bg-[#F8FAFC] p-2 font-mono text-[9.5px] leading-relaxed text-[#0B1526]">
                          {JSON.stringify({ request: m.request, response: m.response }, null, 2)}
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
