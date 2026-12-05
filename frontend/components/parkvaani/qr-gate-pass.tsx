"use client";

import { useMemo, useState } from "react";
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
    <div className="rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-5">
      <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3">
        <div>
          <h3 className="text-sm font-semibold text-[#0F172A]">
            Digital QR Gate Pass
          </h3>
          <p className="font-mono text-[11px] text-[#475569]">
            {pass.appointment_id} &middot; {pass.zone}
          </p>
        </div>
        <span className="rounded-md border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-800">
          Confirmed
        </span>
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex-1 min-w-[180px] space-y-2 text-xs">
          <div className="flex justify-between">
            <span className="text-[#475569]">Bay Number</span>
            <span className="font-semibold text-[#0F172A]">
              Bay {pass.slot_id}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-[#475569]">Vehicle Plate</span>
            <span className="font-mono font-semibold text-[#0F172A]">
              {pass.vehicle_plate}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-[#475569]">Time Window</span>
            <span className="text-[#0F172A]">
              {pass.booking_date} &middot; {pass.time_window}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-[#475569]">Host ID</span>
            <span className="font-medium text-[#0F172A]">{pass.account_id}</span>
          </div>
        </div>

        <div className="flex flex-col items-center rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
          <svg
            width="84"
            height="84"
            viewBox="0 0 11 11"
            shapeRendering="crispEdges"
            aria-label={`QR code ${pass.qr_pass_token}`}
          >
            <rect width="11" height="11" fill="#FFFFFF" />
            {matrix.map((row, r) =>
              row.map((filled, c) =>
                filled ? (
                  <rect
                    key={`${r}-${c}`}
                    x={c}
                    y={r}
                    width="1"
                    height="1"
                    fill="#0F172A"
                  />
                ) : null
              )
            )}
          </svg>
          <span className="mt-1.5 font-mono text-[10px] font-medium text-[#0F172A]">
            {pass.qr_pass_token}
          </span>
        </div>
      </div>

      <button
        type="button"
        disabled={sharing}
        onClick={() => void handleShare()}
        className="mt-4 w-full rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2 text-xs font-medium text-[#0F172A] hover:bg-slate-100 disabled:opacity-50"
      >
        {isShared
          ? "Pass Dispatched via WhatsApp (Logged to MCP)"
          : sharing
          ? "Sending..."
          : "Share Pass via WhatsApp"}
      </button>
    </div>
  );
}
