"use client";

import { useState } from "react";
import {
  CheckCircle2,
  Clock,
  Cpu,
  Database,
  DollarSign,
  Lock,
  MessageSquare,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Zap,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import type {
  SahayakSnapshot,
  TurnResponse,
  WhatsAppNotification,
} from "@/types/sahayak";

interface XRayTelemetryPaneProps {
  snapshot: SahayakSnapshot | null;
  lastTurn: TurnResponse | null;
  simulateApiTimeout: boolean;
  humanAgentAvailable: boolean;
  onToggleApiTimeout: () => void;
  onToggleHumanAvailable: () => void;
  onWhatsAppDecision: (
    notification: WhatsAppNotification,
    decision: "approved" | "change_requested"
  ) => void;
  onVerifyPin: (pin: string) => void;
  onAnalyzeImprovements: () => void;
  onDecideProposal: (proposalId: string, decision: "approve" | "reject") => void;
  onRollbackProposal: () => void;
  onResetDemo: () => void;
  isBusy: boolean;
}

const SERVICE_NAMES: Record<string, string> = {
  lab_visit: "Home Lab Test",
  bp_checkup: "BP Checkup",
  doctor_checkup: "Doctor Visit",
  caregiver_visit: "Caregiver Visit",
  pharmacy_refill: "Pharmacy Refill",
};

export function XRayTelemetryPane({
  snapshot,
  lastTurn,
  simulateApiTimeout,
  humanAgentAvailable,
  onToggleApiTimeout,
  onToggleHumanAvailable,
  onWhatsAppDecision,
  onVerifyPin,
  onAnalyzeImprovements,
  onDecideProposal,
  onRollbackProposal,
  onResetDemo,
  isBusy,
}: XRayTelemetryPaneProps) {
  const [activeTab, setActiveTab] = useState<
    "bookings" | "slots" | "logs" | "improve"
  >("bookings");
  const [pinDraft, setPinDraft] = useState("");

  const session = snapshot?.session;
  const telemetry = snapshot?.telemetry ?? [];
  const latestLog = telemetry[0];
  const notifications = snapshot?.whatsapp_notifications ?? [];
  const latestCard = notifications[0];
  const bookings = snapshot?.bookings ?? [];
  const slots = snapshot?.slots ?? [];
  const providers = snapshot?.providers;
  const handoffs = snapshot?.handoffs ?? [];
  const improvement = snapshot?.improvement;
  const mcpTools = snapshot?.mcp_tools ?? [];

  const sttMs = lastTurn?.latency.stt_ms ?? latestLog?.stt_ms ?? 0;
  const llmMs = lastTurn?.latency.llm_ms ?? latestLog?.llm_ms ?? 0;
  const ttsMs = lastTurn?.latency.tts_ms ?? latestLog?.tts_ms ?? 0;
  const totalMs = lastTurn?.latency.total_ms ?? latestLog?.total_ms ?? 0;

  const turnCost = lastTurn?.cost.turn_cost_usd ?? latestLog?.turn_cost_usd ?? 0;
  const totalCost = session?.total_call_cost_usd ?? 0;
  const resolvedCalls = session?.resolved_calls ?? 0;
  const costPerResolved =
    resolvedCalls > 0 ? totalCost / resolvedCalls : totalCost;
  const cacheHits = telemetry.filter((t) => t.cache_hit === 1).length;
  const isCacheHit = lastTurn?.cost.cache_hit ?? latestLog?.cache_hit === 1;

  const guardrail =
    lastTurn?.security.guardrail_status ??
    latestLog?.guardrail_status ??
    (session?.pin_verified ? "PIN_VERIFIED" : "SAFE");

  const sttPct = totalMs > 0 ? Math.max(8, Math.round((sttMs / totalMs) * 100)) : 33;
  const llmPct = totalMs > 0 ? Math.max(4, Math.round((llmMs / totalMs) * 100)) : 33;
  const ttsPct = Math.max(4, 100 - sttPct - llmPct);

  const isAlertGuardrail =
    guardrail === "INJECTION_BLOCKED" ||
    guardrail === "SLOT_TAMPER_BLOCKED" ||
    guardrail === "PRIVACY_BLOCKED" ||
    guardrail === "API_TIMEOUT";

  const guardrailBadgeColor = isAlertGuardrail
    ? "border-rose-500/40 bg-rose-950/60 text-rose-300"
    : guardrail === "PIN_REQUIRED"
      ? "border-amber-500/40 bg-amber-950/60 text-amber-300"
      : "border-emerald-500/40 bg-emerald-950/60 text-emerald-300";

  return (
    <section
      aria-label="Judge X-Ray Telemetry and Family WhatsApp Panel"
      className="flex h-full flex-col gap-4"
    >
      {/* Telemetry Panel */}
      <div className="rounded-lg border border-slate-800 bg-slate-950 p-4 text-slate-100 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-slate-800">
          <div className="flex items-center gap-2">
            <Cpu className="size-4 text-teal-400" />
            <h2 className="text-sm font-semibold tracking-tight">
              System Telemetry &amp; Guardrails
            </h2>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <span
              className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-semibold ${guardrailBadgeColor}`}
            >
              {isAlertGuardrail ? (
                <ShieldAlert className="size-3.5" />
              ) : (
                <ShieldCheck className="size-3.5" />
              )}
              <span>{guardrail}</span>
            </span>

            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={onResetDemo}
              disabled={isBusy}
              className="h-7 rounded border-slate-700 bg-slate-900 px-2.5 text-xs text-slate-200 hover:bg-slate-800 hover:text-white"
            >
              <RefreshCw className="size-3" />
              <span>Reset</span>
            </Button>
          </div>
        </div>

        {/* Active Providers + Resilience Toggles */}
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
          {providers && (
            <div className="flex flex-wrap items-center gap-2">
              <span>
                STT: <strong className="text-slate-200">{providers.stt}</strong>
              </span>
              <span className="text-slate-700">|</span>
              <span>
                LLM: <strong className="text-slate-200">{providers.llm}</strong>
              </span>
              <span className="text-slate-700">|</span>
              <span>
                MCP: <strong className="text-slate-200">{mcpTools.length} tools</strong>
              </span>
            </div>
          )}

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={onToggleApiTimeout}
              className={`rounded border px-2 py-0.5 text-[11px] font-medium transition-colors ${
                simulateApiTimeout
                  ? "border-rose-500/60 bg-rose-950 text-rose-200"
                  : "border-slate-700 bg-slate-900 text-slate-300 hover:bg-slate-800"
              }`}
            >
              API Timeout: {simulateApiTimeout ? "ON" : "OFF"}
            </button>
            <button
              type="button"
              onClick={onToggleHumanAvailable}
              className={`rounded border px-2 py-0.5 text-[11px] font-medium transition-colors ${
                humanAgentAvailable
                  ? "border-slate-700 bg-slate-900 text-slate-300 hover:bg-slate-800"
                  : "border-amber-500/60 bg-amber-950 text-amber-200"
              }`}
            >
              Human Desk: {humanAgentAvailable ? "Online" : "Busy"}
            </button>
          </div>
        </div>

        {/* Metrics Grid */}
        <div className="mt-3 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          <div className="rounded-md border border-slate-800 bg-slate-900 p-2.5">
            <div className="flex items-center justify-between text-[11px] text-slate-400">
              <span>Latency</span>
              <Clock className="size-3.5 text-slate-400" />
            </div>
            <p className="mt-1 text-lg font-semibold tabular-nums text-white">
              {totalMs} ms
            </p>
            <p className="mt-0.5 text-[11px] tabular-nums text-slate-400">
              {sttMs} / {llmMs} / {ttsMs}
            </p>
          </div>

          <div className="rounded-md border border-slate-800 bg-slate-900 p-2.5">
            <div className="flex items-center justify-between text-[11px] text-slate-400">
              <span>Cost / Resolved</span>
              <DollarSign className="size-3.5 text-emerald-400" />
            </div>
            <p className="mt-1 text-lg font-semibold tabular-nums text-emerald-400">
              ${costPerResolved.toFixed(4)}
            </p>
            <div className="mt-0.5 flex items-center gap-1.5 text-[11px]">
              <span className="text-slate-400 tabular-nums">
                Turn ${turnCost.toFixed(4)} ({resolvedCalls} ok)
              </span>
              {isCacheHit && (
                <span className="rounded border border-emerald-500/40 bg-emerald-950 px-1 py-0.2 text-[10px] font-semibold text-emerald-300">
                  CACHE
                </span>
              )}
            </div>
          </div>

          <div className="rounded-md border border-slate-800 bg-slate-900 p-2.5">
            <div className="flex items-center justify-between text-[11px] text-slate-400">
              <span>Adaptive TTS</span>
              <Zap className="size-3.5 text-amber-400" />
            </div>
            <p className="mt-1 text-lg font-semibold tabular-nums text-amber-300">
              {(session?.tts_rate ?? 1.0).toFixed(2)}x
            </p>
            <p className="mt-0.5 text-[11px] text-slate-400">
              {session?.pace_label ?? "Normal"} • {session?.barge_in_count ?? 0}{" "}
              barge-in
            </p>
          </div>

          <div className="rounded-md border border-slate-800 bg-slate-900 p-2.5">
            <div className="flex items-center justify-between text-[11px] text-slate-400">
              <span>Access Control</span>
              <Lock className="size-3.5 text-teal-400" />
            </div>
            <p className="mt-1 text-sm font-semibold text-white">
              {session?.pin_verified ? "PIN Unlocked" : "PIN Locked"}
            </p>
            <p className="mt-1 text-[11px] text-slate-400">
              Cache Hits: <strong className="text-white">{cacheHits}</strong>
            </p>
          </div>
        </div>

        {/* Latency Breakdown Bar */}
        <div className="mt-3">
          <div className="mb-1 flex items-center justify-between text-[11px] text-slate-400">
            <span>Pipeline Split</span>
            <span className="tabular-nums">
              STT {sttMs}ms | LLM {llmMs}ms | TTS {ttsMs}ms
            </span>
          </div>
          <div className="flex h-2 w-full overflow-hidden rounded-sm bg-slate-800">
            <div
              style={{ width: `${sttPct}%` }}
              className="bg-cyan-500 transition-all"
              title={`STT: ${sttMs}ms`}
            />
            <div
              style={{ width: `${llmPct}%` }}
              className="bg-violet-500 transition-all"
              title={`LLM / Cache: ${llmMs}ms`}
            />
            <div
              style={{ width: `${ttsPct}%` }}
              className="bg-amber-500 transition-all"
              title={`TTS: ${ttsMs}ms`}
            />
          </div>
        </div>

        {/* Quick PIN Unlock */}
        {!session?.pin_verified && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-800 bg-slate-900 px-3 py-2 text-xs">
            <span className="text-slate-300">
              Modify/Cancel requires Care PIN (demo:{" "}
              <code className="rounded bg-slate-800 px-1 py-0.5 text-amber-300">
                1948
              </code>
              )
            </span>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (pinDraft.trim().length >= 4) {
                  onVerifyPin(pinDraft.trim());
                  setPinDraft("");
                }
              }}
              className="flex items-center gap-1.5"
            >
              <input
                type="password"
                maxLength={6}
                value={pinDraft}
                onChange={(e) => setPinDraft(e.target.value)}
                placeholder="1948"
                className="h-7 w-20 rounded border border-slate-700 bg-slate-950 px-2 text-xs text-white focus:border-teal-500 focus:outline-none"
              />
              <Button
                type="submit"
                size="xs"
                className="rounded bg-teal-700 text-white hover:bg-teal-600"
              >
                Verify
              </Button>
            </form>
          </div>
        )}
      </div>

      {/* Family WhatsApp Approval Card */}
      <div className="rounded-lg border border-slate-200 bg-white shadow-xs overflow-hidden">
        <div className="flex items-center justify-between border-b border-emerald-900/20 bg-[#075e54] px-4 py-2.5 text-white">
          <div className="flex items-center gap-2.5">
            <MessageSquare className="size-4 text-emerald-200" />
            <div>
              <h3 className="text-sm font-semibold leading-tight">
                Family WhatsApp Approval
              </h3>
              <p className="text-[11px] text-emerald-100">
                Priya Sharma • {latestCard?.delivery_channel ?? "simulated"}
              </p>
            </div>
          </div>

          {latestCard && (
            <span
              className={`rounded px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide ${
                latestCard.approval_status === "approved"
                  ? "bg-emerald-300 text-slate-950"
                  : latestCard.approval_status === "change_requested"
                    ? "bg-amber-300 text-slate-950"
                    : latestCard.approval_status === "canceled"
                      ? "bg-rose-300 text-slate-950"
                      : "bg-white text-emerald-950"
              }`}
            >
              {latestCard.approval_status.replace("_", " ")}
            </span>
          )}
        </div>

        <div className="bg-slate-50 p-3.5">
          {latestCard ? (
            <div className="rounded-md border border-slate-200 bg-white p-3">
              <div className="mb-1.5 flex items-center justify-between gap-2 text-[11px] font-medium text-slate-500">
                <span>
                  {latestCard.action_type} • {latestCard.booking_id}
                </span>
                <span className="tabular-nums">
                  {latestCard.updated_at.split("T")[1] ?? latestCard.updated_at}
                </span>
              </div>
              <p className="text-sm text-slate-900 leading-snug">
                {latestCard.message_text}
              </p>
              {latestCard.family_note && (
                <p className="mt-2 rounded border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-900">
                  Note: {latestCard.family_note}
                </p>
              )}

              {latestCard.approval_status !== "canceled" && (
                <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-2.5">
                  <Button
                    type="button"
                    size="sm"
                    disabled={isBusy || latestCard.approval_status === "approved"}
                    onClick={() => onWhatsAppDecision(latestCard, "approved")}
                    className="rounded bg-emerald-700 text-white hover:bg-emerald-800"
                  >
                    <CheckCircle2 className="size-3.5" />
                    <span>
                      {latestCard.approval_status === "approved"
                        ? "Approved"
                        : "Approve Visit"}
                    </span>
                  </Button>

                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={isBusy}
                    onClick={() =>
                      onWhatsAppDecision(latestCard, "change_requested")
                    }
                    className="rounded border-slate-300 bg-white text-slate-800 hover:bg-slate-100"
                  >
                    <span>Request Change</span>
                  </Button>
                </div>
              )}
            </div>
          ) : (
            <p className="text-xs text-slate-500">
              No WhatsApp notifications dispatched yet.
            </p>
          )}
        </div>
      </div>

      {/* Live SQLite Database, X-Ray Turns & Self-Improvement Tabs */}
      <div className="flex-1 rounded-lg border border-slate-200 bg-white shadow-xs overflow-hidden flex flex-col">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-4 py-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-700">
            <Database className="size-3.5 text-teal-700" />
            <span>Database &amp; Operations</span>
          </div>
          <div className="flex items-center gap-1">
            {(
              [
                { id: "bookings", label: `Bookings (${bookings.length})` },
                { id: "slots", label: `Slots (${slots.length})` },
                { id: "logs", label: `Turns (${telemetry.length})` },
                {
                  id: "improve",
                  label: `Improve (${improvement?.events.filter((e) => e.resolved === 0).length ?? 0})`,
                },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                  activeTab === tab.id
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:bg-slate-200"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex-1 overflow-auto p-3 max-h-[290px]">
          {activeTab === "bookings" && (
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-[11px] uppercase text-slate-500">
                <tr>
                  <th className="py-1.5 pr-2">ID</th>
                  <th className="py-1.5 pr-2">Service</th>
                  <th className="py-1.5 pr-2">Time</th>
                  <th className="py-1.5 pr-2">Status</th>
                  <th className="py-1.5">Family</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {bookings.map((bk) => (
                  <tr key={bk.id} className="hover:bg-slate-50">
                    <td className="py-2 pr-2 font-mono font-semibold text-slate-800">
                      {bk.id}
                    </td>
                    <td className="py-2 pr-2">
                      <div className="font-medium text-slate-900">
                        {SERVICE_NAMES[bk.service_type] ?? bk.service_type}
                      </div>
                      <div className="text-[11px] text-slate-500">
                        {bk.provider_name}
                        {bk.fasting_required ? " • Fasting" : ""}
                      </div>
                    </td>
                    <td className="py-2 pr-2 whitespace-nowrap text-slate-700">
                      <div>{bk.slot_time}</div>
                      <div className="text-[11px] text-slate-400">
                        {bk.slot_date}
                      </div>
                    </td>
                    <td className="py-2 pr-2">
                      <span
                        className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                          bk.status === "canceled"
                            ? "border-rose-200 bg-rose-50 text-rose-800"
                            : bk.status === "rescheduled"
                              ? "border-indigo-200 bg-indigo-50 text-indigo-800"
                              : "border-teal-200 bg-teal-50 text-teal-800"
                        }`}
                      >
                        {bk.status}
                      </span>
                    </td>
                    <td className="py-2">
                      <span
                        className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                          bk.family_status === "approved"
                            ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                            : bk.family_status === "change_requested"
                              ? "border-amber-200 bg-amber-50 text-amber-800"
                              : bk.family_status === "canceled"
                                ? "border-slate-200 bg-slate-100 text-slate-700"
                                : "border-amber-200 bg-amber-50 text-amber-900"
                        }`}
                      >
                        {bk.family_status.replace("_", " ")}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {activeTab === "slots" && (
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-[11px] uppercase text-slate-500">
                <tr>
                  <th className="py-1.5 pr-2">Slot</th>
                  <th className="py-1.5 pr-2">Service</th>
                  <th className="py-1.5 pr-2">Time</th>
                  <th className="py-1.5 pr-2">Price</th>
                  <th className="py-1.5">State</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {slots.map((s) => (
                  <tr key={s.id} className="hover:bg-slate-50">
                    <td className="py-1.5 pr-2 font-mono text-[11px] text-slate-600">
                      {s.id}
                    </td>
                    <td className="py-1.5 pr-2">
                      <span className="font-medium text-slate-900">
                        {SERVICE_NAMES[s.service_type] ?? s.service_type}
                      </span>
                      {s.is_fasting_friendly === 1 && (
                        <span className="ml-1.5 rounded border border-amber-200 bg-amber-50 px-1 py-0.5 text-[10px] font-semibold text-amber-800">
                          Fasting
                        </span>
                      )}
                    </td>
                    <td className="py-1.5 pr-2 whitespace-nowrap text-slate-700">
                      {s.slot_time} ({s.slot_date})
                    </td>
                    <td className="py-1.5 pr-2 tabular-nums text-slate-700">
                      {s.price_inr === 0 ? "Free" : `₹${s.price_inr}`}
                    </td>
                    <td className="py-1.5">
                      <span
                        className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                          s.is_booked
                            ? "border-rose-200 bg-rose-50 text-rose-800"
                            : "border-emerald-200 bg-emerald-50 text-emerald-800"
                        }`}
                      >
                        {s.is_booked ? "Booked" : "Open"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {activeTab === "logs" && (
            <div className="space-y-2">
              {handoffs.length > 0 && (
                <div className="rounded border border-amber-200 bg-amber-50 p-2.5 text-xs">
                  <p className="font-semibold text-amber-950">
                    Latest Human Handoff ({handoffs[0].id} • {handoffs[0].status})
                  </p>
                  <p className="mt-0.5 text-amber-900">{handoffs[0].summary_text}</p>
                </div>
              )}
              {telemetry.length === 0 ? (
                <p className="py-6 text-center text-xs text-slate-500">
                  Speak or run a scenario to inspect per-turn latency, cost, and tool calls.
                </p>
              ) : (
                telemetry.map((log) => (
                  <div
                    key={log.id}
                    className="rounded border border-slate-200 bg-slate-50 p-2.5 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1 font-semibold">
                      <span className="text-slate-900">
                        Turn #{log.turn_number} •{" "}
                        <span className="text-teal-700">{log.provider_llm}</span>
                      </span>
                      <div className="flex items-center gap-1.5 text-[11px] tabular-nums">
                        <span className="rounded border border-slate-200 bg-white px-1.5 py-0.5">
                          {log.total_ms}ms
                        </span>
                        <span className="rounded border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 text-emerald-800">
                          ${log.turn_cost_usd.toFixed(4)}
                        </span>
                        <span className="rounded border border-amber-200 bg-amber-50 px-1.5 py-0.5 text-amber-900">
                          {log.tts_rate.toFixed(2)}x
                        </span>
                      </div>
                    </div>
                    <p className="mt-1 truncate text-slate-600">
                      User: &ldquo;{log.user_transcript}&rdquo;
                    </p>
                    {log.tools.length > 0 && (
                      <div className="mt-1 flex flex-wrap gap-1">
                        {log.tools.map((tool, i) => (
                          <span
                            key={`${log.id}-${i}`}
                            className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${
                              tool.status === "ok"
                                ? "border-teal-200 bg-teal-50 text-teal-900"
                                : "border-rose-200 bg-rose-50 text-rose-900"
                            }`}
                          >
                            {tool.tool_name}: {tool.result_summary}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          )}

          {activeTab === "improve" && (
            <div className="space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="font-semibold text-slate-900">
                    Controlled Self-Improvement Loop
                  </p>
                  <p className="text-[11px] text-slate-500">
                    Groups KB misses &amp; escalations, validates a draft fix + regression test, and requires operator approval.
                  </p>
                </div>
                <div className="flex items-center gap-1.5">
                  <Button
                    type="button"
                    size="xs"
                    disabled={isBusy}
                    onClick={onAnalyzeImprovements}
                    className="rounded bg-slate-900 text-white hover:bg-slate-800"
                  >
                    Analyze Gaps
                  </Button>
                  {improvement?.rollback_available && (
                    <Button
                      type="button"
                      size="xs"
                      variant="outline"
                      disabled={isBusy}
                      onClick={onRollbackProposal}
                      className="rounded border-slate-300 bg-white text-slate-800 hover:bg-slate-100"
                    >
                      <RotateCcw className="size-3" />
                      <span>Rollback</span>
                    </Button>
                  )}
                </div>
              </div>

              {improvement?.proposals.map((prop) => (
                <div
                  key={prop.id}
                  className="rounded border border-slate-200 bg-slate-50 p-3 space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">
                      {prop.recommended_topic} ({prop.gap_count} gap events)
                    </span>
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                        prop.status === "deployed"
                          ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                          : prop.status === "pending_approval"
                            ? "border-amber-200 bg-amber-50 text-amber-900"
                            : "border-slate-200 bg-white text-slate-600"
                      }`}
                    >
                      {prop.status.replace("_", " ")}
                    </span>
                  </div>
                  <p className="text-slate-700">{prop.recommended_answer_normal}</p>
                  <div className="rounded border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] text-slate-600">
                    Regression Test: &ldquo;{prop.regression_test_input}&rdquo; •{" "}
                    <strong
                      className={
                        prop.validation_passed ? "text-emerald-700" : "text-rose-700"
                      }
                    >
                      {prop.validation_passed ? "Draft Validated" : "Failed"}
                    </strong>
                  </div>
                  {prop.status === "pending_approval" && (
                    <div className="flex items-center gap-2 pt-1">
                      <Button
                        type="button"
                        size="xs"
                        onClick={() => onDecideProposal(prop.id, "approve")}
                        className="rounded bg-teal-700 text-white hover:bg-teal-800"
                      >
                        Approve &amp; Deploy KB Fix
                      </Button>
                      <Button
                        type="button"
                        size="xs"
                        variant="outline"
                        onClick={() => onDecideProposal(prop.id, "reject")}
                        className="rounded border-slate-300 bg-white text-slate-700"
                      >
                        Reject
                      </Button>
                    </div>
                  )}
                </div>
              ))}

              <div className="space-y-1">
                <p className="text-[11px] font-semibold uppercase text-slate-500">
                  Logged Gap Events ({improvement?.events.length ?? 0})
                </p>
                {improvement?.events.slice(0, 4).map((ev) => (
                  <div
                    key={ev.id}
                    className="flex items-center justify-between gap-2 rounded border border-slate-200 bg-white px-2.5 py-1.5 text-[11px]"
                  >
                    <span className="truncate text-slate-700">
                      [{ev.gap_type}] {ev.transcript}
                    </span>
                    <span className="shrink-0 font-medium text-slate-500">
                      {ev.resolved ? "Resolved" : "Open"}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
