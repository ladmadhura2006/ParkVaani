import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ParkVaani — Parking Slot & Vehicle Entry Voice Agent",
  description:
    "Real-time English and Hinglish voice agent for parking slot booking, entry verification, and gate security handoff.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full bg-[#F8FAFC] text-[#0F172A]">{children}</body>
    </html>
  );
}
