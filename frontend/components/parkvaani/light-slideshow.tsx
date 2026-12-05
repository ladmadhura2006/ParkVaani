"use client";

import { useEffect, useState } from "react";

interface LightSlideshowProps {
  bgContext: "default" | "ev" | "wrong_parking" | "gate";
}

const SCENES = [
  { id: "gate", src: "/scenes/courtyard-gate.jpg", label: "Courtyard Entry Gate" },
  { id: "ev", src: "/scenes/ev-charging-bay.jpg", label: "EV Charging Bay" },
  { id: "deck", src: "/scenes/corporate-parking-deck.jpg", label: "Office Parking Deck" },
  { id: "wrong_parking", src: "/scenes/night-security-gate.jpg", label: "Security Gatehouse" },
];

export function LightSlideshow({ bgContext }: LightSlideshowProps) {
  const [autoIdx, setAutoIdx] = useState(0);
  const [failed, setFailed] = useState<Record<string, boolean>>({});

  useEffect(() => {
    if (bgContext !== "default") return;
    const id = setInterval(() => {
      setAutoIdx((prev) => (prev + 1) % SCENES.length);
    }, 9000);
    return () => clearInterval(id);
  }, [bgContext]);

  const activeIdx =
    bgContext === "ev"
      ? 1
      : bgContext === "wrong_parking"
      ? 3
      : bgContext === "gate"
      ? 0
      : autoIdx;

  return (
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 -z-10 overflow-hidden bg-[#F8FAFC]"
    >
      {SCENES.map((scene, idx) => {
        if (failed[scene.src]) return null;
        return (
          <div
            key={scene.id}
            className={`absolute inset-0 transition-opacity duration-[1400ms] ease-in-out ${
              idx === activeIdx ? "opacity-100" : "opacity-0"
            }`}
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={scene.src}
              alt={scene.label}
              onError={() => setFailed((p) => ({ ...p, [scene.src]: true }))}
              className="h-full w-full object-cover object-center"
            />
          </div>
        );
      })}

      {/* Light translucent veil keeping the UI bright, airy, and high-contrast */}
      <div
        className="absolute inset-0"
        style={{ backgroundColor: "rgba(248, 250, 252, 0.86)" }}
      />
    </div>
  );
}
