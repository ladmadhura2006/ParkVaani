"use client";

import { useMemo, useState } from "react";
import { Check, Send } from "lucide-react";
import type { GatePass } from "@/types/parkvaani";

interface QrGatePassProps {
  pass: GatePass;
  onShareWhatsApp: (appointmentId: string) => Promise<void>;
}

function generateQrMatrix(token: string): boolean[][] {
  const size = 11;
  const grid: boolean[][] = Array.from({ length: size }, () =>
    Array.from({ length: size }, () => false)
  );
  const corners = [
    [0, 0],
    [0, size - 3],
    [size - 3, 0],
  ];
  for (const [r0, c0] of corners) {
    for (let r = 0; r < 3; r++) {
      for (let c = 0; c < 3; c++) {
        grid[r0 + r][c0 + c] = !(r === 1 && c === 1);
      }
    }
  }
  let hash = 2166136261;
  for (let i = 0; i < token.length; i++) {
    hash ^= token.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  for (let r = 0; r < size; r++) {
    for (let c = 0; c < size; c++) {
      const inCorner =
        (r < 4 && c < 4) ||
        (r < 4 && c >= size - 4) ||
        (r >= size - 4 && c < 4);
      if (inCorner) continue;
      hash ^= (r * 31 + c * 17) & 0xff;
      hash = Math.imul(hash, 16777619);
      grid[r][c] = (hash & 1) === 1;
    }
  }
  return grid;
}

export function QrGatePass({ pass, onShareWhatsApp }: QrGatePassProps) {
  const [sharedToken, setSharedToken] = useState<string | null>(null);
  const [sharing, setSharing] = useState(false);

  const matrix = useMemo(
    () => generateQrMatrix(pass.qr_pass_token),
    [pass.qr_pass_token]
  );

  const isShared = sharedToken === pass.qr_pass_token;

  const handleShare = async () => {
    setSharing(true);
    try {
      await onShareWhatsApp(pass.appointment_id);
      setSharedToken(pass.qr_pass_token);
    } finally {
      setSharing(false);
    }
  };

  return (
    <section className="overflow-hidden rounded-2xl border border-[#E4EAF2] bg-white shadow-[0_1px_2px_rgba(11,21,38,0.03),0_20px_44px_-34px_rgba(11,21,38,0.5)]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EEF2F7] bg-gradient-to-r from-emerald-50/70 to-white px-4 py-3.5 sm:px-5">
        <div>
          <div className="flex items-center gap-2">
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald-600 text-white">
              <Check className="h-3.5 w-3.5" />
            </span>
            <h2 className="text-[13px] font-semibold tracking-tight">
              Digital QR gate pass
            </h2>
          </div>
          <p className="mt-1 font-mono text-[10.5px] text-[#5B6B82]">
            {pass.appointment_id} · {pass.zone}
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-[10.5px] font-semibold text-emerald-700 ring-1 ring-emerald-200">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
          Confirmed
        </span>
      </div>

      <div className="flex flex-wrap items-start justify-between gap-4 px-4 py-4 sm:px-5">
        <div className="min-w-[180px] flex-1 space-y-2 text-[11.5px]">
          {[
            ["Bay", pass.slot_id, "mono"],
            ["Vehicle", pass.vehicle_plate, "mono"],
            ["Window", `${pass.booking_date} · ${pass.time_window}`, "plain"],
            ["Host", pass.account_id, "plain"],
          ].map(([label, value, kind]) => (
            <div
              key={label}
              className="flex items-center justify-between gap-3 border-b border-dashed border-[#EEF2F7] pb-2 last:border-0 last:pb-0"
            >
              <span className="text-[10.5px] uppercase tracking-wide text-[#8294AC]">
                {label}
              </span>
              <span
                className={`text-right font-semibold text-[#0B1526] ${
                  kind === "mono" ? "font-mono" : ""
                }`}
              >
                {value}
              </span>
            </div>
          ))}
        </div>

        <div className="flex flex-col items-center rounded-xl border border-[#E4EAF2] bg-[#F8FAFC] p-2.5">
          <svg
            width="92"
            height="92"
            viewBox="0 0 11 11"
            shapeRendering="crispEdges"
            role="img"
            aria-label={`QR code ${pass.qr_pass_token}`}
          >
            <rect width="11" height="11" fill="#FFFFFF" />
            {matrix.map((row, r) =>
              row.map((filled, c) =>
                filled ? (
                  <rect key={`${r}-${c}`} x={c} y={r} width="1" height="1" fill="#0B1526" />
                ) : null
              )
            )}
          </svg>
          <span className="mt-2 rounded-md bg-[#0B1526] px-1.5 py-0.5 font-mono text-[9.5px] font-medium text-white">
            {pass.qr_pass_token}
          </span>
        </div>
      </div>

      <div className="px-4 pb-4 sm:px-5">
        <button
          type="button"
          disabled={sharing}
          onClick={() => void handleShare()}
          className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-[#E4EAF2] bg-[#F8FAFC] px-4 py-2.5 text-[11.5px] font-semibold text-[#0B1526] transition-all duration-200 hover:border-[#CBD5E1] hover:bg-[#F1F5FA] active:scale-[0.99] disabled:opacity-50"
        >
          <Send className="h-3.5 w-3.5 text-[#5B6B82]" />
          {isShared
            ? "Pass dispatched via WhatsApp (logged to MCP)"
            : sharing
            ? "Sending…"
            : "Share pass via WhatsApp"}
        </button>
      </div>
    </section>
  );
}
