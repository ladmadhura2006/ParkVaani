"use client";

import { useState } from "react";
import {
  CalendarCheck,
  CheckCircle2,
  Clock,
  Lock,
  MessageSquare,
  Mic,
  MicOff,
  PhoneForwarded,
  Send,
  Square,
  Volume2,
  VolumeX,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import type {
  BookingRecord,
  ChatTurnMessage,
  PacingState,
  SecurityStatus,
  SlotRecord,
  WhatsAppNotification,
} from "@/types/sahayak";

interface CitizenViewProps {
  messages: ChatTurnMessage[];
  pacing: PacingState;
  security: SecurityStatus;
  bookings: BookingRecord[];
  slots: SlotRecord[];
  latestCard: WhatsAppNotification | undefined;
  isListening: boolean;
  isSpeaking: boolean;
  isSending: boolean;
  audioEnabled: boolean;
  speechSupported: boolean;
  liveInterim: string;
  onToggleAudio: () => void;
  onStartListening: () => void;
  onStopListening: () => void;
  onBargeIn: () => void;
  onSendTurn: (
    transcript: string,
    opts?: { pauseMs?: number; confidence?: number; bargeIn?: boolean }
  ) => void;
  onVerifyPin: (pin: string) => void;
  onWhatsAppDecision: (
    notification: WhatsAppNotification,
    decision: "approved" | "change_requested"
  ) => void;
}

const SERVICE_LABELS: Record<string, string> = {
  lab_visit: "Home Blood & Lab Test",
  bp_checkup: "Home BP & Vitals Checkup",
  doctor_checkup: "Doctor Consultation",
  caregiver_visit: "Home Care Companion",
  pharmacy_refill: "Medicine Refill Delivery",
};

const CITIZEN_PROMPTS = [
  {
    label: "Book a fasting blood test",
    text: "Mujhe kal subah fasting blood test book karna hai",
  },
  {
    label: "Clinic hours & visit charges",
    text: "What are your clinic timings and home visit charges?",
  },
  {
    label: "Reschedule my appointment",
    text: "I want to reschedule my appointment",
  },
  {
    label: "Speak with a care coordinator",
    text: "Please connect me to a human care coordinator",
  },
];

export function CitizenView({
  messages,
  pacing,
  security,
  bookings,
  slots,
  latestCard,
  isListening,
  isSpeaking,
  isSending,
  audioEnabled,
  speechSupported,
  liveInterim,
  onToggleAudio,
  onStartListening,
  onStopListening,
  onBargeIn,
  onSendTurn,
  onVerifyPin,
  onWhatsAppDecision,
}: CitizenViewProps) {
  const [textInput, setTextInput] = useState("");
  const [pinInput, setPinInput] = useState("");

  const isSlowPace = pacing.tts_rate < 0.95;
  const activeBookings = bookings.filter((b) => b.status !== "canceled");
  const openSlots = slots.filter((s) => s.is_booked === 0);

  // Pick next open slot per service type for a clean, digestible directory
  const serviceSummary = Object.entries(SERVICE_LABELS).map(([key, label]) => {
    const matching = openSlots.filter((s) => s.service_type === key);
    return {
      key,
      label,
      nextSlot: matching[0] ?? null,
      count: matching.length,
    };
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = textInput.trim();
    if (!trimmed || isSending) return;
    setTextInput("");
    onSendTurn(trimmed, { bargeIn: isSpeaking });
  };

  return (
    <div className="mx-auto grid max-w-[1220px] gap-6 p-4 sm:p-6 lg:grid-cols-12">
      {/* Left: Voice & Conversation Card */}
      <section
        aria-label="Voice Care Assistant"
        className="flex flex-col rounded-lg border border-slate-200 bg-white shadow-xs lg:col-span-7"
      >
        {/* Clean Citizen Header */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
          <div>
            <h2 className="text-lg font-semibold text-slate-900">
              Talk to Sahayak
            </h2>
            <p className="text-sm text-slate-600">
              Welcome, <strong className="text-slate-900">Ramesh Sharma</strong> •
              Speak in English or Hinglish
            </p>
          </div>

          <div className="flex items-center gap-2">
            <span
              className={`rounded border px-2.5 py-1 text-xs font-medium ${
                isSlowPace
                  ? "border-amber-200 bg-amber-50 text-amber-900"
                  : "border-teal-200 bg-teal-50 text-teal-900"
              }`}
            >
              {isSlowPace ? "Speaking Slowly & Clearly" : "Normal Speech Pace"}
            </span>

            <button
              type="button"
              onClick={onToggleAudio}
              aria-label={audioEnabled ? "Mute voice" : "Unmute voice"}
              className="inline-flex size-9 items-center justify-center rounded-md border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
            >
              {audioEnabled ? (
                <Volume2 className="size-4 text-teal-700" />
              ) : (
                <VolumeX className="size-4 text-slate-400" />
              )}
            </button>
          </div>
        </div>

        {/* Conversation Feed */}
        <div className="flex-1 space-y-4 overflow-y-auto p-5 min-h-[360px] max-h-[470px]">
          {messages.map((msg) => {
            const isSenior = msg.role === "senior";
            const isSystem = msg.role === "system";

            if (isSystem) {
              return (
                <div
                  key={msg.id}
                  className="rounded-md border border-slate-200 bg-slate-50 px-3.5 py-2 text-xs font-medium text-slate-600"
                >
                  {msg.text}
                </div>
              );
            }

            return (
              <div
                key={msg.id}
                className={`flex flex-col ${isSenior ? "items-end" : "items-start"}`}
              >
                <span className="mb-1 text-xs font-medium text-slate-500">
                  {isSenior ? "You" : "Sahayak"} • {msg.timestamp}
                </span>
                <div
                  className={`max-w-[88%] rounded-md px-4 py-3 text-base leading-relaxed ${
                    isSenior
                      ? "bg-teal-700 text-white"
                      : "border border-slate-200 bg-slate-50 text-slate-900"
                  }`}
                >
                  {msg.text}
                </div>
              </div>
            );
          })}

          {liveInterim && (
            <div className="flex flex-col items-end">
              <div className="max-w-[85%] rounded-md border border-dashed border-slate-300 bg-slate-50 px-4 py-2.5 text-sm italic text-slate-700">
                Listening: &ldquo;{liveInterim}...&rdquo;
              </div>
            </div>
          )}
        </div>

        {/* Optional Inline PIN Prompt when requested */}
        {security.guardrail_status === "PIN_REQUIRED" && !security.pin_verified && (
          <div className="mx-5 mb-3 flex flex-wrap items-center justify-between gap-3 rounded-md border border-amber-300 bg-amber-50 px-4 py-2.5">
            <div className="flex items-center gap-2 text-xs font-medium text-amber-950">
              <Lock className="size-4 text-amber-700" />
              <span>Enter your 4-digit Care PIN (demo: 1948) to confirm changes</span>
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (pinInput.trim().length >= 4) {
                  onVerifyPin(pinInput.trim());
                  setPinInput("");
                }
              }}
              className="flex items-center gap-2"
            >
              <input
                type="password"
                maxLength={6}
                value={pinInput}
                onChange={(e) => setPinInput(e.target.value)}
                placeholder="PIN"
                className="h-8 w-24 rounded border border-amber-300 bg-white px-2.5 text-sm text-slate-900 focus:border-teal-700 focus:outline-none"
              />
              <Button
                type="submit"
                size="sm"
                className="rounded bg-teal-700 text-white hover:bg-teal-800"
              >
                Confirm PIN
              </Button>
            </form>
          </div>
        )}

        {/* Accessible Controls */}
        <div className="border-t border-slate-200 bg-slate-50 p-4 space-y-3 rounded-b-lg">
          <div className="flex flex-wrap items-center gap-2.5">
            {!isListening ? (
              <Button
                type="button"
                onClick={onStartListening}
                disabled={!speechSupported || isSending}
                className="h-12 flex-1 min-w-[200px] rounded-md bg-teal-700 text-base font-semibold text-white hover:bg-teal-800"
              >
                <Mic className="size-5" />
                <span>
                  {isSpeaking
                    ? "Tap to Interrupt & Speak"
                    : speechSupported
                      ? "Tap to Speak"
                      : "Microphone Not Supported in Browser"}
                </span>
              </Button>
            ) : (
              <Button
                type="button"
                onClick={onStopListening}
                className="h-12 flex-1 min-w-[200px] rounded-md bg-rose-600 text-base font-semibold text-white hover:bg-rose-700"
              >
                <MicOff className="size-5" />
                <span>Finish Speaking</span>
              </Button>
            )}

            {isSpeaking && (
              <Button
                type="button"
                variant="outline"
                onClick={onBargeIn}
                className="h-12 rounded-md border border-slate-300 bg-white px-4 text-sm font-semibold text-slate-800 hover:bg-slate-100"
              >
                <Square className="size-4 fill-current" />
                <span>Stop Voice</span>
              </Button>
            )}
          </div>

          <form onSubmit={handleSubmit} className="flex items-center gap-2">
            <input
              type="text"
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              placeholder="Or type your message here (English or Hinglish)..."
              className="h-11 flex-1 rounded-md border border-slate-300 bg-white px-3.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-700 focus:outline-none"
            />
            <Button
              type="submit"
              disabled={!textInput.trim() || isSending}
              className="h-11 rounded-md bg-slate-900 px-5 text-sm font-semibold text-white hover:bg-slate-800"
            >
              <Send className="size-4" />
              <span>{isSending ? "Sending" : "Send"}</span>
            </Button>
          </form>

          <div className="flex flex-wrap gap-2 pt-1">
            {CITIZEN_PROMPTS.map((item) => (
              <button
                key={item.label}
                type="button"
                disabled={isSending}
                onClick={() =>
                  onSendTurn(item.text, { bargeIn: isSpeaking })
                }
                className="rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:border-teal-600 hover:text-teal-800 disabled:opacity-50"
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
      </section>

      {/* Right: Upcoming Appointments, Family Notification & Care Directory */}
      <aside className="flex flex-col gap-5 lg:col-span-5">
        {/* Upcoming Appointments */}
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-xs">
          <div className="mb-3 flex items-center justify-between border-b border-slate-100 pb-2.5">
            <div className="flex items-center gap-2">
              <CalendarCheck className="size-4 text-teal-700" />
              <h3 className="text-sm font-semibold text-slate-900">
                Your Scheduled Care
              </h3>
            </div>
            <span className="text-xs font-medium text-slate-500">
              {activeBookings.length} active
            </span>
          </div>

          {activeBookings.length === 0 ? (
            <p className="py-4 text-sm text-slate-500">
              You have no upcoming appointments yet. Ask Sahayak to book a home
              lab test, BP checkup, or medicine delivery.
            </p>
          ) : (
            <div className="space-y-3">
              {activeBookings.map((bk) => (
                <div
                  key={bk.id}
                  className="rounded-md border border-slate-200 bg-slate-50 p-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-sm font-semibold text-slate-900">
                        {SERVICE_LABELS[bk.service_type] ?? bk.service_type}
                      </p>
                      <p className="text-xs text-slate-600">{bk.provider_name}</p>
                    </div>
                    <span className="rounded border border-teal-200 bg-teal-50 px-2 py-0.5 text-[11px] font-semibold capitalize text-teal-800">
                      {bk.status}
                    </span>
                  </div>

                  <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-slate-700">
                    <span className="inline-flex items-center gap-1 font-medium">
                      <Clock className="size-3.5 text-slate-500" />
                      {bk.slot_date} at {bk.slot_time}
                    </span>
                    <span className="text-slate-400">•</span>
                    <span className="text-xs font-medium text-slate-600">
                      Family:{" "}
                      <strong className="text-slate-900 capitalize">
                        {bk.family_status.replace("_", " ")}
                      </strong>
                    </span>
                  </div>

                  {bk.fasting_required === 1 && (
                    <p className="mt-2 rounded border border-amber-200 bg-amber-50 px-2.5 py-1 text-xs text-amber-900">
                      Fasting reminder: Avoid food, tea, or coffee for 8–10 hours
                      before the visit (plain water is fine).
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Family Caregiver Update */}
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-xs">
          <div className="mb-3 flex items-center justify-between border-b border-slate-100 pb-2.5">
            <div className="flex items-center gap-2">
              <MessageSquare className="size-4 text-emerald-700" />
              <h3 className="text-sm font-semibold text-slate-900">
                Family Caregiver Update
              </h3>
            </div>
            <span className="text-xs text-slate-500">Priya Sharma</span>
          </div>

          {latestCard ? (
            <div className="space-y-3">
              <p className="rounded-md border border-slate-200 bg-slate-50 p-3 text-sm text-slate-800 leading-relaxed">
                {latestCard.message_text}
              </p>

              {latestCard.approval_status !== "canceled" && (
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-medium text-slate-600">
                    Status:{" "}
                    <strong className="capitalize text-slate-900">
                      {latestCard.approval_status.replace("_", " ")}
                    </strong>
                  </span>

                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      size="sm"
                      disabled={
                        isSending || latestCard.approval_status === "approved"
                      }
                      onClick={() => onWhatsAppDecision(latestCard, "approved")}
                      className="rounded bg-emerald-700 text-white hover:bg-emerald-800"
                    >
                      <CheckCircle2 className="size-3.5" />
                      <span>
                        {latestCard.approval_status === "approved"
                          ? "Confirmed"
                          : "Confirm Visit"}
                      </span>
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={isSending}
                      onClick={() =>
                        onWhatsAppDecision(latestCard, "change_requested")
                      }
                      className="rounded border-slate-300 bg-white text-slate-800 hover:bg-slate-100"
                    >
                      Request Another Time
                    </Button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <p className="text-sm text-slate-500">
              Family updates appear here whenever you book or change a visit.
            </p>
          )}
        </div>

        {/* Available Home Care Services */}
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-xs">
          <div className="mb-3 flex items-center justify-between border-b border-slate-100 pb-2.5">
            <h3 className="text-sm font-semibold text-slate-900">
              Available Services
            </h3>
            <span className="inline-flex items-center gap-1 text-xs text-slate-500">
              <PhoneForwarded className="size-3.5 text-teal-700" />
              24/7 Helpline Ready
            </span>
          </div>

          <div className="divide-y divide-slate-100 text-xs">
            {serviceSummary.map((item) => (
              <div
                key={item.key}
                className="flex items-center justify-between gap-2 py-2.5"
              >
                <div>
                  <p className="font-medium text-slate-900">{item.label}</p>
                  <p className="text-slate-500">
                    {item.nextSlot
                      ? `Next open: ${item.nextSlot.slot_time} (${item.nextSlot.slot_date})`
                      : "No open slots"}
                  </p>
                </div>
                <span className="font-semibold text-slate-800 tabular-nums">
                  {item.nextSlot
                    ? item.nextSlot.price_inr === 0
                      ? "Free"
                      : `₹${item.nextSlot.price_inr}`
                    : "—"}
                </span>
              </div>
            ))}
          </div>
        </div>
      </aside>
    </div>
  );
}
