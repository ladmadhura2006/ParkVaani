"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import {
  Activity,
  Car,
  CircleCheck,
  Clock,
  Gauge,
  LayoutDashboard,
  LogOut,
  Mic,
  MicOff,
  Phone,
  PhoneOff,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  TriangleExclamationPoint,
  X,
  Zap,
} from "lucide-react";
import { JudgeDrawer } from "@/components/parkvaani/judge-drawer";
import { LightSlideshow } from "@/components/parkvaani/light-slideshow";
import { QrGatePass } from "@/components/parkvaani/qr-gate-pass";
import { apiFetch } from "@/lib/api";
import type {
  GatePass,
  ParkVaaniSnapshot,
  ScenarioResult,
  ScenarioSpec,
  TranscriptItem,
  TurnResponse,
} from "@/types/parkvaani";

const SESSION_ID = "demo-session";

interface SpeechRecognitionAlternativeLike {
  transcript: string;
  confidence: number;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  0: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike extends Event {
  resultIndex: number;
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionLike extends EventTarget {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: Event) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

declare global {
  interface Window {
    SpeechRecognition?: new () => SpeechRecognitionLike;
    webkitSpeechRecognition?: new () => SpeechRecognitionLike;
  }
}

type CallStatus =
  | "Ready"
  | "Listening"
  | "Processing"
  | "Speaking"
  | "Interrupted"
  | "Human Handoff Requested"
  | "Ended";

const STATUS_META: Record<CallStatus, { chip: string; dot: string }> = {
  Ready: { chip: "bg-[#F1F5FA] text-[#5B6B82] ring-[#E4EAF2]", dot: "bg-slate-400" },
  Listening: { chip: "bg-emerald-50 text-emerald-700 ring-emerald-200", dot: "bg-emerald-500" },
  Processing: { chip: "bg-amber-50 text-amber-700 ring-amber-200", dot: "bg-amber-500" },
  Speaking: { chip: "bg-sky-50 text-sky-700 ring-sky-200", dot: "bg-sky-500" },
  Interrupted: { chip: "bg-rose-50 text-rose-700 ring-rose-200", dot: "bg-rose-500" },
  "Human Handoff Requested": {
    chip: "bg-violet-50 text-violet-700 ring-violet-200",
    dot: "bg-violet-500",
  },
  Ended: { chip: "bg-[#F1F5FA] text-[#5B6B82] ring-[#E4EAF2]", dot: "bg-slate-400" },
};

const STATUS_COPY: Record<CallStatus, string> = {
  Ready: "Ready when you are",
  Listening: "Listening…",
  Processing: "Thinking…",
  Speaking: "Speaking…",
  Interrupted: "Interrupted",
  "Human Handoff Requested": "Handing off to a human",
  Ended: "Call ended",
};

const STATUS_HINT: Record<CallStatus, string> = {
  Ready: "Start a call to talk to the parking assistant, or type a message below.",
  Listening: "Go ahead — speak in English, Hindi or Hinglish. Pause and I will answer.",
  Processing: "Checking live bays, bookings and the parking knowledge base.",
  Speaking: "Tap the microphone or just start talking to interrupt.",
  Interrupted: "Stopped mid-answer. I am listening again.",
  "Human Handoff Requested": "A gate representative will follow up on this request.",
  Ended: "Session closed. Reset to start a fresh call.",
};

const NAV_ITEMS = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "assistant", label: "Voice agent", icon: Mic },
  { id: "bays", label: "Parking bays", icon: Car },
  { id: "ops", label: "Security & handoff", icon: ShieldCheck },
] as const;

function timeNow(): string {
  return new Date().toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export default function ParkVaaniWorkspace() {
  const [snapshot, setSnapshot] = useState<ParkVaaniSnapshot | null>(null);
  const [scenarios, setScenarios] = useState<ScenarioSpec[]>([]);
  const [evalResults, setEvalResults] = useState<ScenarioResult[] | null>(null);
  const [transcript, setTranscript] = useState<TranscriptItem[]>([]);
  const [callStatus, setCallStatus] = useState<CallStatus>("Ready");
  const [callActive, setCallActive] = useState(false);
  const [bgContext, setBgContext] = useState<
    "default" | "ev" | "wrong_parking" | "gate"
  >("default");

  const [accountIdInput, setAccountIdInput] = useState("");
  const [pinInput, setPinInput] = useState("");
  const [verifyFeedback, setVerifyFeedback] = useState<string | null>(null);
  const [authUser, setAuthUser] = useState<{
    user_id: string;
    name: string;
    email: string;
    phone: string;
  } | null>(null);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [authName, setAuthName] = useState("");
  const [authEmail, setAuthEmail] = useState("");
  const [authPhone, setAuthPhone] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

  const [textDraft, setTextDraft] = useState("");
  const [liveInterim, setLiveInterim] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [isRunningSuite, setIsRunningSuite] = useState(false);

  const [simulateApiTimeout, setSimulateApiTimeout] = useState(false);
  const [simulateSlotTaken, setSimulateSlotTaken] = useState(false);
  const [repOnline, setRepOnline] = useState(true);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [activeNav, setActiveNav] = useState("overview");

  const speechSupported = useSyncExternalStore(
    () => () => {},
    () => Boolean(window.SpeechRecognition || window.webkitSpeechRecognition),
    () => false
  );

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const audioElRef = useRef<HTMLAudioElement | null>(null);
  const isSpeakingRef = useRef(false);
  const callActiveRef = useRef(false);
  const interruptedNextTurnRef = useRef(false);
  const listenStartRef = useRef<number>(0);
  const lastSentRef = useRef<{ text: string; at: number }>({ text: "", at: 0 });
  const restartTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const startTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const isSendingRef = useRef(false);
  // Holds a caller utterance captured while the agent was speaking (pre-roll) so it
  // can be sent as the next turn once the reply finishes, instead of racing into a
  // second /api/turn while one is in flight (Risk 1).
  const queuedPreRollRef = useRef<string | null>(null);
  // Serializes captures so two of them can never race into two overlapping
  // /api/turn calls (the "pre-roll fires a second turn while one is in flight" risk).
  const turnLockRef = useRef(false);
  const startBrowserSttRef = useRef<(() => void) | null>(null);
  const lastAssistantTextRef = useRef<string>("");
  const speechStartedAtRef = useRef<number>(0);
  const [speechLang, setSpeechLang] = useState<"en-IN" | "hi-IN">("en-IN");
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const vadRafRef = useRef<number | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const transcriptEndRef = useRef<HTMLDivElement | null>(null);
  const micDeniedRef = useRef(false);
  const cloudSttDownRef = useRef(false);
  const recognitionFailuresRef = useRef(0);

  const stopSpeechOutput = useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    if (audioElRef.current) {
      audioElRef.current.pause();
      audioElRef.current = null;
    }
    isSpeakingRef.current = false;
  }, []);

  const speakText = useCallback(
    (
      text: string,
      audioBase64?: string | null,
      mimeType?: string | null,
      nextStatus: CallStatus = "Ready"
    ) => {
      if (typeof window === "undefined") return;
      stopSpeechOutput();
      lastAssistantTextRef.current = text.toLowerCase();
      speechStartedAtRef.current = performance.now();

      if (audioBase64 && mimeType) {
        const audio = new Audio(`data:${mimeType};base64,${audioBase64}`);
        audioElRef.current = audio;
        isSpeakingRef.current = true;
        setCallStatus("Speaking");
        audio.onended = () => {
          isSpeakingRef.current = false;
          setCallStatus(nextStatus);
          const q = queuedPreRollRef.current;
          if (q) { queuedPreRollRef.current = null; void sendUtterance(q, { measuredSttMs: 0 }); }
        };
        audio.onerror = () => {
          isSpeakingRef.current = false;
          setCallStatus(nextStatus);
          const q = queuedPreRollRef.current;
          if (q) { queuedPreRollRef.current = null; void sendUtterance(q, { measuredSttMs: 0 }); }
        };
        void audio.play().catch(() => {
          isSpeakingRef.current = false;
          setCallStatus(nextStatus);
          const q = queuedPreRollRef.current;
          if (q) { queuedPreRollRef.current = null; void sendUtterance(q, { measuredSttMs: 0 }); }
        });
        return;
      }

      if ("speechSynthesis" in window) {
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.lang = /[\u0900-\u097F]/.test(text) ? "hi-IN" : "en-IN";
        utterance.rate = 1.0;
        const voices = window.speechSynthesis.getVoices();
        const inVoice =
          voices.find((v) => v.lang.toLowerCase().startsWith(utterance.lang.toLowerCase())) ??
          voices.find(
            (v) => v.lang.includes("IN") || v.name.toLowerCase().includes("india")
          );
        if (inVoice) utterance.voice = inVoice;
        isSpeakingRef.current = true;
        setCallStatus("Speaking");
        utterance.onend = () => {
          isSpeakingRef.current = false;
          setCallStatus(nextStatus);
          const q = queuedPreRollRef.current;
          if (q) { queuedPreRollRef.current = null; void sendUtterance(q, { measuredSttMs: 0 }); }
        };
        utterance.onerror = () => {
          isSpeakingRef.current = false;
          setCallStatus(nextStatus);
          const q = queuedPreRollRef.current;
          if (q) { queuedPreRollRef.current = null; void sendUtterance(q, { measuredSttMs: 0 }); }
        };
        window.speechSynthesis.speak(utterance);
        return;
      }

      // No cloud audio and no browser voice available: still advance the call instead of
      // leaving the UI stuck on "Speaking" forever.
      setCallStatus(nextStatus);
    },
    [stopSpeechOutput]
  );

  const refreshState = useCallback(async () => {
    try {
      const data = await apiFetch<ParkVaaniSnapshot>(
        `/api/state?session_id=${SESSION_ID}`
      );
      setSnapshot(data);
      setErrorBanner(null);
    } catch (err: unknown) {
      setErrorBanner(
        err instanceof Error ? err.message : "Backend not reachable on port 8000"
      );
    }
  }, []);

  useEffect(() => {
    if (typeof window !== "undefined") {
      window.speechSynthesis?.getVoices();
      const savedToken = window.localStorage.getItem("parkvaani_token");
      if (savedToken) {
        void fetch("/api/auth/me", {
          headers: { Authorization: `Bearer ${savedToken}` },
        })
          .then((r) => (r.ok ? r.json() : null))
          .then((data: { user?: { user_id: string; name: string; email: string; phone: string } } | null) => {
            if (data?.user) setAuthUser(data.user);
            else window.localStorage.removeItem("parkvaani_token");
          })
          .catch(() => {});
      }
    }
    let cancelled = false;
    Promise.all([
      apiFetch<ParkVaaniSnapshot>(`/api/state?session_id=${SESSION_ID}`),
      apiFetch<{ scenarios: ScenarioSpec[] }>("/api/scenarios"),
    ])
      .then(([stateData, scenarioData]) => {
        if (cancelled) return;
        setSnapshot(stateData);
        setScenarios(scenarioData.scenarios);
        setErrorBanner(null);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setErrorBanner(
          err instanceof Error ? err.message : "Backend not reachable on port 8000"
        );
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const sendUtterance = useCallback(
    async (
      rawText: string,
      opts?: {
        measuredSttMs?: number;
        timeoutOverride?: boolean;
        slotTakenOverride?: boolean;
        repOnlineOverride?: boolean;
        forceInterrupt?: boolean;
      }
    ) => {
      const clean = rawText.trim();
      if (!clean) return;

      const now = Date.now();
      if (
        lastSentRef.current.text.toLowerCase() === clean.toLowerCase() &&
        now - lastSentRef.current.at < 30000
      ) {
        return;
      }
      lastSentRef.current = { text: clean, at: now };

      const wasInterrupted =
        Boolean(opts?.forceInterrupt) ||
        isSpeakingRef.current ||
        interruptedNextTurnRef.current;
      if (isSpeakingRef.current) {
        stopSpeechOutput();
      }
      interruptedNextTurnRef.current = false;

      setIsSending(true);
      isSendingRef.current = true;
      queuedPreRollRef.current = null;
      setCallStatus("Processing");
      setCallActive(true);
      callActiveRef.current = true;
      setTranscript((prev) => {
        const updated = wasInterrupted
          ? prev.map((item, idx) =>
              idx === prev.length - 1 && item.role === "assistant"
                ? { ...item, interrupted: true }
                : item
            )
          : prev;
        return [
          ...updated,
          {
            id: `c-${Date.now()}`,
            role: "caller",
            text: clean,
            timestamp: timeNow(),
          },
        ];
      });

      try {
        const res = await apiFetch<{
          turn: TurnResponse;
          state: ParkVaaniSnapshot;
        }>("/api/turn", {
          method: "POST",
          body: JSON.stringify({
            session_id: SESSION_ID,
            transcript: clean,
            stt_ms: opts?.measuredSttMs ?? 0,
            interrupted_previous: wasInterrupted,
            representative_online: opts?.repOnlineOverride ?? repOnline,
            simulate_api_timeout:
              opts?.timeoutOverride ?? simulateApiTimeout,
            simulate_slot_taken: opts?.slotTakenOverride ?? simulateSlotTaken,
          }),
        });

        setSnapshot(res.state);
        setBgContext(res.turn.bg_context ?? "default");
        setErrorBanner(null);

        const nextState: CallStatus =
          res.turn.call_state === "Human Handoff Requested"
            ? "Human Handoff Requested"
            : callActiveRef.current
            ? "Listening"
            : "Ready";

        setTranscript((prev) => [
          ...prev,
          {
            id: `a-${res.turn.turn_number}-${Date.now()}`,
            role: "assistant",
            text: res.turn.assistant_reply,
            timestamp: timeNow(),
            meta: `${res.turn.metrics.intent} · ${res.turn.metrics.total_ms} ms`,
          },
        ]);

        speakText(
          res.turn.assistant_reply,
          res.turn.tts_audio_base64,
          res.turn.tts_mime_type,
          nextState
        );
      } catch (err: unknown) {
        setErrorBanner(
          err instanceof Error ? err.message : "Failed to send message"
        );
        setCallStatus("Ready");
      } finally {
        isSendingRef.current = false;
        setIsSending(false);
      }
    },
    [
      repOnline,
      simulateApiTimeout,
      simulateSlotTaken,
      speakText,
      stopSpeechOutput,
    ]
  );

  const stopSarvamVad = useCallback(() => {
    if (vadRafRef.current !== null) {
      window.clearInterval(vadRafRef.current);
      vadRafRef.current = null;
    }
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      try {
        mediaRecorderRef.current.stop();
      } catch {
        // ignore
      }
    }
    mediaRecorderRef.current = null;
    if (audioCtxRef.current) {
      void audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((t) => t.stop());
      mediaStreamRef.current = null;
    }
  }, []);

  const startSarvamVadListening = useCallback(async () => {
    if (
      typeof window === "undefined" ||
      !navigator.mediaDevices?.getUserMedia ||
      typeof MediaRecorder === "undefined"
    ) {
      return false;
    }
    // Re-entrancy guard: a second start while one VAD is alive leaves an orphaned
    // recorder whose silence timer never runs (its tick closure is dropped when
    // vadRafRef is overwritten), which is what produced the runaway 16 s captures.
    // Reuse a live VAD instead of starting another one.
    if (vadRafRef.current !== null || mediaStreamRef.current) {
      const tracks = mediaStreamRef.current?.getTracks() ?? [];
      const alive =
        tracks.length > 0 && tracks.some((t) => t.readyState === "live");
      if (alive && vadRafRef.current !== null) return true;
      stopSarvamVad();
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      if (!callActiveRef.current) {
        stream.getTracks().forEach((t) => t.stop());
        return false;
      }
      mediaStreamRef.current = stream;
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext })
          .webkitAudioContext;
      const ctx = new AudioCtx();
      audioCtxRef.current = ctx;
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      source.connect(analyser);

      const data = new Uint8Array(analyser.fftSize);
      let isRecording = false;
      let silenceStart = 0;
      let captureStartedAt = 0;
      let noiseFloor = 0;
      let voicedFrames = 0;
      let preRoll = false;
      let startedWhileBusy = false;
      let speechFrames = 0;
      let emptySttStreak = 0;
      let chunks: BlobPart[] = [];

      const startRecorder = (preRollOnly = false) => {
        if (
          isRecording ||
          !callActiveRef.current ||
          (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive")
        ) {
          return;
        }
        chunks = [];
        preRoll = preRollOnly;
        startedWhileBusy = preRollOnly;
        const recorder = new MediaRecorder(stream, {
          mimeType: MediaRecorder.isTypeSupported("audio/webm")
            ? "audio/webm"
            : undefined,
        });
        recorder.ondataavailable = (ev) => {
          if (ev.data.size > 0) chunks.push(ev.data);
        };
        recorder.onerror = () => {
          isRecording = false;
        };
        recorder.onstop = async () => {
          isRecording = false;
          // Drop the stale ref so a later capture isn't blocked by this recorder.
          if (mediaRecorderRef.current === recorder) mediaRecorderRef.current = null;
          speechFrames = 0;
          const wasPreRoll = preRoll;
          preRoll = false;
          const wasStartedWhileBusy = startedWhileBusy;
          startedWhileBusy = false;
          const voiced = voicedFrames;
          voicedFrames = 0;
          const blob = new Blob(chunks, { type: "audio/webm" });
          chunks = [];
          if (wasPreRoll) {
            // A capture opened while the agent was busy that never became confirmed speech
            // is our own voice or room noise: drop it rather than transcribe ourselves.
            if (callActiveRef.current && !isSpeakingRef.current) {
              setCallStatus("Listening");
            }
            return;
          }
          // Under ~300 ms of voiced audio is a click, a door or background noise, not speech:
          // never spend an STT round trip on it and never let it end the caller's turn.
          if (blob.size < 1200 || !callActiveRef.current || voiced < 3) {
            if (callActiveRef.current && !isSpeakingRef.current) {
              setCallStatus("Listening");
            }
            return;
          }
          setCallStatus("Processing");
          const form = new FormData();
          form.append("file", blob, "speech.webm");
          form.append("language_code", speechLang);
          let heard = "";
          let sttProvider = "";
          let sttRequestFailed = false;
          try {
            const res = await fetch("/api/stt", { method: "POST", body: form });
            if (res.ok) {
              const stt = (await res.json()) as {
                transcript?: string;
                provider?: string;
                latency_ms?: number;
              };
              heard = (stt.transcript || "").trim();
              sttProvider = stt.provider ?? "";
              if (heard) {
                emptySttStreak = 0;
                cloudSttDownRef.current = false;
                // A capture that opened while the agent was speaking (pre-roll) is queued
                // instead of sent immediately, so it becomes the next turn only after the
                // current reply finishes — no racing second /api/turn (Risk 1).
                if (wasStartedWhileBusy && isSpeakingRef.current) {
                  queuedPreRollRef.current = heard;
                  return;
                }
                // Serialize with any in-flight turn; drop rather than race.
                if (turnLockRef.current) {
                  if (!isSpeakingRef.current) setCallStatus("Listening");
                  return;
                }
                turnLockRef.current = true;
                try {
                  let waited = 0;
                  while (isSendingRef.current && waited < 8000) {
                    await new Promise((r) => setTimeout(r, 100));
                    waited += 100;
                  }
                  if (isSendingRef.current || !callActiveRef.current) return;
                  await sendUtterance(heard, {
                    measuredSttMs: stt.latency_ms ?? 0,
                  });
                } finally {
                  turnLockRef.current = false;
                }
                return;
              }
            } else {
              sttRequestFailed = true;
            }
          } catch {
            sttRequestFailed = true;
          }
          if (!callActiveRef.current) return;

          // Two different situations, and only one of them is an actual failure:
          // 1. The cloud transcriber is unavailable (quota/outage) -> seamlessly hand the
          //    microphone to the browser's own recognition and say so in an info notice.
          // 2. Nothing can hear the caller at all -> stop pretending to listen, explain
          //    what still works, and leave the text box as the way in.
          const cloudUnavailable =
            sttRequestFailed ||
            sttProvider.startsWith("sarvam_unavailable") ||
            sttProvider === "browser_webspeech" ||
            sttProvider === "";

          if (!cloudUnavailable) {
            // Provider was healthy but returned no words: that is silence or noise, not a bug.
            if (!isSpeakingRef.current) setCallStatus("Listening");
            return;
          }

          cloudSttDownRef.current = true;
          const browserSttAvailable = Boolean(
            window.SpeechRecognition || window.webkitSpeechRecognition
          );

          if (startBrowserSttRef.current && browserSttAvailable) {
            emptySttStreak = 0;
            stopSarvamVad();
            setVoiceNotice(
              "Cloud speech-to-text is unavailable right now, so ParkVaani is listening through your browser instead. Replies still use the live parking data."
            );
            startBrowserSttRef.current();
            return;
          }

          emptySttStreak += 1;
          if (emptySttStreak < 2) {
            if (!isSpeakingRef.current) setCallStatus("Listening");
            return;
          }
          callActiveRef.current = false;
          setCallActive(false);
          setCallStatus("Ready");
          stopSarvamVad();
          setErrorBanner(
            "Voice input is unavailable: the cloud speech service rejected the request and this browser has no speech recognition. Type your message below — booking, QR passes and verification still work."
          );
        };
        mediaRecorderRef.current = recorder;
        try {
          recorder.start();
          isRecording = true;
        } catch {
          isRecording = false;
        }
        silenceStart = 0;
        captureStartedAt = performance.now();
        // Count the onset frames too: a short "yes" is ~400 ms, roughly 200 ms before the
        // recorder opens and 200 ms after, and both halves are real speech.
        voicedFrames = speechFrames;
      };

      const tick = () => {
        if (!callActiveRef.current) return;
        analyser.getByteTimeDomainData(data);
        let sum = 0;
        for (let i = 0; i < data.length; i++) {
          const v = (data[i] - 128) / 128;
          sum += v * v;
        }
        const rms = Math.sqrt(sum / data.length);
        const now = performance.now();

        // Track the room's own noise level while nobody is talking and raise the speech
        // gate above it, so a fan, traffic or a noisy gate never opens a capture. The floor
        // only ever raises the gate (the 0.02 baseline is never lowered).
        if (!isRecording && !isSpeakingRef.current && rms < 0.05) {
          noiseFloor = noiseFloor === 0 ? rms : noiseFloor * 0.9 + rms * 0.1;
        }
        const speechThreshold = Math.max(0.02, Math.min(0.08, noiseFloor * 2.2));

        // The caller has to be heard while the agent is talking too: people answer as soon
        // as they have understood, and a long reply used to swallow the whole sentence.
        // Capture therefore always uses the same speech gate as normal listening; only
        // cutting our own reply short needs a louder signal, because our own voice measures
        // 0.012 avg / 0.033 peak here and must never interrupt us.
        // While a turn is in flight (STT/LLM/TTS-audio fetch) we must not open a
        // new capture: it would race into a second /api/turn on the same session.
        // Captures may still open while the agent is *speaking* (pre-roll), but never
        // while a turn is being processed.
        if (isSendingRef.current) {
          speechFrames = 0;
          return;
        }
        const busy = isSpeakingRef.current;
        const bargeGate = Math.max(0.04, speechThreshold * 1.8);
        const gate = speechThreshold;

        if (rms > gate) {
          silenceStart = 0;
          speechFrames += 1;
          if (isRecording) voicedFrames += 1;
          // While the agent is busy, open the recorder on the first frame so the caller's
          // opening words are kept; that pre-roll is dropped unless the speech is confirmed.
          if (!isRecording && (busy ? speechFrames >= 1 : speechFrames >= 3)) {
            startRecorder(busy);
          }
          const confirmed = speechFrames >= 3;
          if (isRecording && confirmed) {
            // 300 ms of speech above the listening gate: a real utterance, so the blob from
            // this capture will be sent even though it began while we were busy.
            preRoll = false;
          }
          if (
            isSpeakingRef.current &&
            confirmed &&
            rms > bargeGate &&
            now - speechStartedAtRef.current > 400
          ) {
            // Clearly louder than our own echo on top of confirmed speech: yield the floor.
            stopSpeechOutput();
            interruptedNextTurnRef.current = true;
            setCallStatus("Interrupted");
            const q = queuedPreRollRef.current;
            if (q) { queuedPreRollRef.current = null; void sendUtterance(q, { measuredSttMs: 0, forceInterrupt: true }); }
            setTranscript((prev) =>
              prev.map((item, idx) =>
                idx === prev.length - 1 && item.role === "assistant"
                  ? { ...item, interrupted: true }
                  : item
              )
            );
            void apiFetch("/api/interrupt", {
              method: "POST",
              body: JSON.stringify({ session_id: SESSION_ID }),
            }).catch(() => {});
          }
        } else {
          speechFrames = 0;
          if (isRecording) {
            if (silenceStart === 0) silenceStart = now;
            // A natural pause mid-sentence is common (thinking, dictating a plate number),
            // so short utterances get 1.2 s of silence while already-long captures are cut
            // at 800 ms to keep the turn responsive.
            const captureMs = now - captureStartedAt;
            const silenceLimit = captureMs > 5000 ? 800 : 1200;
            // Safety net: no capture may run forever (the runaway 16 s case). 20 s is far
            // beyond any real utterance and only triggers if silence detection is defeated
            // by echo/noise, so it cannot cut off a genuine customer sentence.
            const hardMaxMs = 20000;
            if (
              now - silenceStart > silenceLimit ||
              captureMs > hardMaxMs
            ) {
              isRecording = false;
              if (mediaRecorderRef.current) {
                try {
                  mediaRecorderRef.current.stop();
                } catch {
                  // ignore
                }
                mediaRecorderRef.current = null;
              }
            }
          } else {
            silenceStart = 0;
          }
        }
      };

      setErrorBanner(null);
      if (!isSpeakingRef.current) setCallStatus("Listening");
      // setInterval keeps the VAD alive when the tab is backgrounded (rAF freezes there).
      if (vadRafRef.current !== null) window.clearInterval(vadRafRef.current);
      vadRafRef.current = window.setInterval(tick, 100);
      return true;
    } catch (err: unknown) {
      // Remember a hard permission block so the UI can say so instead of pretending to listen.
      if (
        err instanceof DOMException &&
        (err.name === "NotAllowedError" || err.name === "SecurityError")
      ) {
        micDeniedRef.current = true;
      }
      return false;
    }
  }, [sendUtterance, speechLang, stopSpeechOutput, stopSarvamVad]);

  const startListening = useCallback(() => {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) return;

    if (isSpeakingRef.current) {
      stopSpeechOutput();
      interruptedNextTurnRef.current = true;
      setTranscript((prev) =>
        prev.map((item, idx) =>
          idx === prev.length - 1 && item.role === "assistant"
            ? { ...item, interrupted: true }
            : item
        )
      );
      void apiFetch("/api/interrupt", {
        method: "POST",
        body: JSON.stringify({ session_id: SESSION_ID }),
      }).catch(() => {});
    }

    if (recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // ignore if already stopped
      }
    }

    const recognition = new SpeechRec();
    recognition.lang = speechLang;
    recognition.interimResults = true;
    recognition.continuous = true;

    listenStartRef.current = performance.now();

    recognition.onresult = (event: SpeechRecognitionEventLike) => {
      let interim = "";
      let finalSegment = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const res = event.results[i];
        const piece = res[0]?.transcript ?? "";
        if (res.isFinal) {
          finalSegment += piece;
        } else {
          interim += piece;
        }
      }

      const spokenText = (finalSegment || interim).trim();
      const spokenLower = spokenText.toLowerCase();
      const isAssistantEcho =
        spokenLower.length >= 4 &&
        lastAssistantTextRef.current.includes(spokenLower);

      if (spokenText && isSpeakingRef.current) {
        if (
          isAssistantEcho ||
          performance.now() - speechStartedAtRef.current < 450
        ) {
          return;
        }
        stopSpeechOutput();
        interruptedNextTurnRef.current = true;
        setCallStatus("Interrupted");
        setTranscript((prev) =>
          prev.map((item, idx) =>
            idx === prev.length - 1 && item.role === "assistant"
              ? { ...item, interrupted: true }
              : item
          )
        );
        void apiFetch("/api/interrupt", {
          method: "POST",
          body: JSON.stringify({ session_id: SESSION_ID }),
        }).catch(() => {});
      }

      setLiveInterim(interim);

      if (finalSegment.trim()) {
        recognitionFailuresRef.current = 0;
        setLiveInterim("");
        const elapsedStt = Math.max(
          0,
          Math.round(performance.now() - listenStartRef.current)
        );
        listenStartRef.current = performance.now();
        void sendUtterance(finalSegment.trim(), { measuredSttMs: elapsedStt });
      }
    };

    recognition.onerror = (event: Event & { error?: string }) => {
      setLiveInterim("");
      const errCode = event.error;
      const stopForGood = (message: string) => {
        callActiveRef.current = false;
        setCallActive(false);
        setCallStatus("Ready");
        setErrorBanner(message);
        try {
          recognition.stop();
        } catch {
          // ignore
        }
      };

      if (errCode === "not-allowed" || errCode === "service-not-allowed") {
        stopForGood(
          "Microphone permission is blocked. Allow microphone access for this site and start the call again, or keep chatting with the text box below."
        );
      } else if (errCode === "audio-capture") {
        stopForGood(
          "No working microphone was found. Connect one and start the call again, or keep chatting with the text box below."
        );
      } else if (errCode === "language-not-supported") {
        stopForGood(
          "This browser cannot recognise the selected language. Change the language picker above, or use the text box below."
        );
      } else if (errCode === "no-speech") {
        // A normal pause between turns: recognition restarts on its own.
        if (callActiveRef.current && !isSpeakingRef.current) {
          setCallStatus("Listening");
        }
      } else {
        // Transient (network/aborted/...): retry a couple of times, then stop politely.
        recognitionFailuresRef.current += 1;
        if (recognitionFailuresRef.current >= 3) {
          stopForGood(
            "Browser speech recognition keeps failing (network or service error). Type your message below — the assistant, bookings and QR passes still work."
          );
        } else {
          setVoiceNotice("Browser speech recognition dropped for a moment — reconnecting…");
        }
      }
    };

    recognition.onend = () => {
      setLiveInterim("");
      if (callActiveRef.current) {
        if (restartTimerRef.current) {
          clearTimeout(restartTimerRef.current);
        }
        restartTimerRef.current = setTimeout(() => {
          if (!callActiveRef.current) return;
          try {
            recognition.start();
            if (!isSpeakingRef.current) {
              setCallStatus("Listening");
            }
          } catch {
            // ignore transient restart errors
          }
        }, 150);
      } else if (!isSpeakingRef.current) {
        setCallStatus("Ready");
      }
    };

    recognitionRef.current = recognition;
    setErrorBanner(null);
    if (!isSpeakingRef.current) {
      setCallStatus("Listening");
    }
    try {
      recognition.start();
    } catch {
      setCallStatus("Ready");
      setErrorBanner("Could not start microphone listening. Please try again or use text input.");
    }
  }, [sendUtterance, stopSpeechOutput]);

  // Give the audio VAD loop a way to hand control to browser recognition when cloud STT fails.
  startBrowserSttRef.current = startListening;

  // Keep the newest turn in view as the conversation grows.
  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [transcript.length, liveInterim]);

  const handleStartCall = async () => {
    callActiveRef.current = true;
    setCallActive(true);
    micDeniedRef.current = false;
    recognitionFailuresRef.current = 0;
    cloudSttDownRef.current = false;
    setVoiceNotice(null);
    setErrorBanner(null);
    const greeting =
      "Hello, I am ParkVaani, your parking and vehicle entry assistant. How can I help you today?";
    setTranscript((prev) =>
      prev.length === 0
        ? [
            {
              id: `greet-${Date.now()}`,
              role: "assistant",
              text: greeting,
              timestamp: timeNow(),
              meta: "greeting",
            },
          ]
        : prev
    );
    speakText(greeting, null, null, "Listening");

    // Open the microphone as soon as the greeting has finished playing (not on a fixed 2.8s timer).
    const startListeningWhenIdle = (attempt = 0) => {
      if (!callActiveRef.current) return;
      if (isSpeakingRef.current && attempt < 60) {
        startTimerRef.current = setTimeout(
          () => startListeningWhenIdle(attempt + 1),
          120
        );
        return;
      }
      void startSarvamVadListening().then((started) => {
        if (started) return;
        if (micDeniedRef.current) {
          // getUserMedia was refused: nothing can hear the caller, so never claim to listen.
          callActiveRef.current = false;
          setCallActive(false);
          setCallStatus("Ready");
          setVoiceNotice(null);
          stopSpeechOutput();
          setErrorBanner(
            "Microphone access is blocked for this site, so ParkVaani cannot hear you. Allow the microphone from the padlock icon in the address bar, then press Start call again — or type your booking below."
          );
          return;
        }
        if (callActiveRef.current && speechSupported && !recognitionRef.current) {
          startListening();
        }
      });
    };
    if (startTimerRef.current) clearTimeout(startTimerRef.current);
    startTimerRef.current = setTimeout(() => startListeningWhenIdle(), 120);
  };

  const handleEndCall = async () => {
    callActiveRef.current = false;
    stopSarvamVad();
    if (startTimerRef.current) {
      clearTimeout(startTimerRef.current);
      startTimerRef.current = null;
    }
    if (restartTimerRef.current) {
      clearTimeout(restartTimerRef.current);
      restartTimerRef.current = null;
    }
    if (recognitionRef.current) {
      recognitionRef.current.onresult = null;
      recognitionRef.current.onerror = null;
      recognitionRef.current.onend = null;
      try {
        recognitionRef.current.stop();
      } catch {
        // ignore
      }
      recognitionRef.current = null;
    }
    stopSpeechOutput();
    setLiveInterim("");
    setCallActive(false);
    setCallStatus("Ended");
    try {
      const res = await apiFetch<{ state: ParkVaaniSnapshot }>(
        "/api/session/state",
        {
          method: "POST",
          body: JSON.stringify({ session_id: SESSION_ID, call_state: "Ended" }),
        }
      );
      setSnapshot(res.state);
    } catch {
      // ignore
    }
  };

  const handleVerifyCaller = async (e: React.FormEvent) => {
    e.preventDefault();
    setVerifyFeedback(null);
    try {
      const res = await apiFetch<{
        verified: boolean;
        account: { account_id: string; full_name: string };
        state: ParkVaaniSnapshot;
      }>("/api/verify", {
        method: "POST",
        body: JSON.stringify({
          session_id: SESSION_ID,
          account_id: accountIdInput.trim(),
          pin: pinInput.trim(),
        }),
      });
      setSnapshot(res.state);
      setVerifyFeedback(
        `Verified ${res.account.full_name} (${res.account.account_id})`
      );
      setPinInput("");
    } catch (err: unknown) {
      setVerifyFeedback(
        err instanceof Error ? err.message : "Verification failed"
      );
      void refreshState();
    }
  };

  const handleTextSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!textDraft.trim() || isSending) return;
    const msg = textDraft.trim();
    setTextDraft("");
    void sendUtterance(msg, { measuredSttMs: 0 });
  };

  const handleResetSession = async () => {
    callActiveRef.current = false;
    recognitionRef.current?.stop();
    stopSpeechOutput();
    stopSarvamVad();
    if (startTimerRef.current) {
      clearTimeout(startTimerRef.current);
      startTimerRef.current = null;
    }
    setCallActive(false);
    setCallStatus("Ready");
    setBgContext("default");
    setTranscript([]);
    setEvalResults(null);
    setVerifyFeedback(null);
    setLiveInterim("");
    setSimulateApiTimeout(false);
    setSimulateSlotTaken(false);
    setRepOnline(true);
    setVoiceNotice(null);
    cloudSttDownRef.current = false;
    recognitionFailuresRef.current = 0;
    const res = await apiFetch<{ ok: boolean; state: ParkVaaniSnapshot }>(
      `/api/reset?session_id=${SESSION_ID}`,
      { method: "POST" }
    );
    setSnapshot(res.state);
  };

  const handleSharePassWhatsApp = async (appointmentId: string) => {
    const res = await apiFetch<{ ok: boolean; state: ParkVaaniSnapshot }>(
      "/api/pass/share",
      {
        method: "POST",
        body: JSON.stringify({
          session_id: SESSION_ID,
          appointment_id: appointmentId,
          channel: "WhatsApp",
        }),
      }
    );
    setSnapshot(res.state);
  };

  const handleRunSingleScenario = async (sc: ScenarioSpec) => {
    setSimulateApiTimeout(sc.simulate_api_timeout);
    setSimulateSlotTaken(sc.simulate_slot_taken);
    setRepOnline(sc.representative_online);
    await sendUtterance(sc.transcript, {
      measuredSttMs: 0,
      timeoutOverride: sc.simulate_api_timeout,
      slotTakenOverride: sc.simulate_slot_taken,
      repOnlineOverride: sc.representative_online,
      forceInterrupt: sc.interrupted_previous,
    });
  };

  const handleRunAllScenarios = async () => {
    setIsRunningSuite(true);
    stopSpeechOutput();
    try {
      const res = await apiFetch<{
        total: number;
        passed: number;
        results: ScenarioResult[];
        state: ParkVaaniSnapshot;
      }>("/api/scenarios/run", {
        method: "POST",
        body: JSON.stringify({ session_id: SESSION_ID }),
      });
      setEvalResults(res.results);
      setSnapshot(res.state);
    } catch (err: unknown) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to run scenario suite"
      );
    } finally {
      setIsRunningSuite(false);
    }
  };

  const slots = snapshot?.slots ?? [];
  const appointments = snapshot?.appointments ?? [];
  const confirmedAppt = appointments.find((a) => a.status === "confirmed");
  const activeGatePass: GatePass | null = confirmedAppt
    ? {
        appointment_id: confirmedAppt.appointment_id,
        slot_id: confirmedAppt.slot_id,
        zone:
          slots.find((s) => s.slot_id === confirmedAppt.slot_id)?.zone ||
          "Zone A",
        account_id: confirmedAppt.account_id,
        vehicle_plate: confirmedAppt.vehicle_plate,
        booking_date: confirmedAppt.booking_date,
        time_window: confirmedAppt.time_window,
        qr_pass_token: confirmedAppt.qr_pass_token,
      }
    : null;

  const wrongReports = snapshot?.wrong_parking_reports ?? [];
  const handoffTickets = snapshot?.handoff_tickets ?? [];

  const availableBays = slots.filter((s) => s.status === "available").length;
  const occupancyPct = slots.length > 0 ? Math.round((availableBays / slots.length) * 100) : 0;
  const metricsSummary = snapshot?.metrics_summary;
  const selectedAccount = snapshot?.session?.account_id ?? accountIdInput;
  const isLoading = snapshot === null;

  if (!authUser) {
    return (
      <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[#F4F7FB] px-4 py-10 text-[#0B1526]">
        <LightSlideshow bgContext="gate" />

        <div className="relative grid w-full max-w-[920px] overflow-hidden rounded-[28px] border border-[#E4EAF2] bg-white shadow-[0_40px_90px_-50px_rgba(11,21,38,0.55)] md:grid-cols-[0.95fr_1.05fr]">
          {/* Brand panel */}
          <div className="relative hidden flex-col justify-between overflow-hidden bg-[#0B1526] p-9 text-white md:flex">
            <div className="pointer-events-none absolute -right-16 -top-16 h-56 w-56 rounded-full bg-emerald-400/20 blur-3xl" />
            <div className="pointer-events-none absolute -bottom-24 -left-12 h-60 w-60 rounded-full bg-sky-400/10 blur-3xl" />

            <div className="relative">
              <div className="flex items-center gap-2.5">
                <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-400/15 text-emerald-300 ring-1 ring-emerald-300/30">
                  <Car className="h-5 w-5" />
                </span>
                <span className="text-[15px] font-semibold tracking-tight">ParkVaani</span>
              </div>
              <h1 className="mt-10 text-[27px] font-semibold leading-[1.2] tracking-tight">
                Parking operations that answer the phone.
              </h1>
              <p className="mt-2.5 text-[12.5px] leading-relaxed text-white/60">
                A bilingual voice agent for visitor bays, QR gate passes and wrong-parking
                escalation — grounded in live society data.
              </p>
            </div>

            <ul className="relative mt-9 space-y-3 text-[12.5px] text-white/70">
              {[
                "English, Hindi & Hinglish code-switching",
                "Sub-3s turns with instant barge-in",
                "Verified bookings with scannable QR passes",
              ].map((item) => (
                <li key={item} className="flex items-start gap-2.5">
                  <CircleCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-300" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>

            <p className="relative mt-9 text-[11px] text-white/40">
              Judge demo credentials are built in — no signup required.
            </p>
          </div>

          {/* Auth form */}
          <div className="p-7 sm:p-9">
            <div className="mb-6 flex items-center gap-2.5 md:hidden">
              <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#0B1526] text-white">
                <Car className="h-4 w-4" />
              </span>
              <span className="text-[14px] font-semibold tracking-tight">ParkVaani</span>
            </div>

            <h2 className="text-[19px] font-semibold tracking-tight">
              {authMode === "login" ? "Sign in" : "Create your account"}
            </h2>
            <p className="mt-1 text-[12.5px] text-[#5B6B82]">
              Access the voice agent, live bay grid and gate passes.
            </p>

            <div className="mt-5 inline-flex rounded-xl bg-[#F1F5FA] p-1">
              {(["login", "register"] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  aria-pressed={authMode === mode}
                  onClick={() => {
                    setAuthError(null);
                    setAuthMode(mode);
                  }}
                  className={`rounded-lg px-4 py-1.5 text-[12px] font-semibold capitalize transition-all duration-200 ${
                    authMode === mode
                      ? "bg-white text-[#0B1526] shadow-[0_1px_2px_rgba(11,21,38,0.08)]"
                      : "text-[#5B6B82] hover:text-[#0B1526]"
                  }`}
                >
                  {mode}
                </button>
              ))}
            </div>

            <form
              className="mt-5 flex flex-col gap-3"
              onSubmit={async (e) => {
                e.preventDefault();
                setAuthError(null);
                const endpoint =
                  authMode === "login" ? "/api/auth/login" : "/api/auth/register";
                const body =
                  authMode === "login"
                    ? { email: authEmail, password: authPassword }
                    : {
                        name: authName,
                        email: authEmail,
                        phone: authPhone,
                        password: authPassword,
                      };
                try {
                  const res = await apiFetch<{
                    token: string;
                    user: { user_id: string; name: string; email: string; phone: string };
                  }>(endpoint, {
                    method: "POST",
                    body: JSON.stringify(body),
                  });
                  window.localStorage.setItem("parkvaani_token", res.token);
                  setAuthUser(res.user);
                } catch (err: unknown) {
                  setAuthError(
                    err instanceof Error ? err.message : "Authentication failed"
                  );
                }
              }}
            >
              {authMode === "register" && (
                <>
                  <input
                    type="text"
                    required
                    placeholder="Full name"
                    value={authName}
                    onChange={(e) => setAuthName(e.target.value)}
                    className="w-full rounded-xl border border-[#E4EAF2] bg-white px-3.5 py-2.5 text-[13px] text-[#0B1526] outline-none transition placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:ring-4 focus:ring-emerald-500/10"
                  />
                  <input
                    type="tel"
                    required
                    placeholder="Phone number"
                    value={authPhone}
                    onChange={(e) => setAuthPhone(e.target.value)}
                    className="w-full rounded-xl border border-[#E4EAF2] bg-white px-3.5 py-2.5 text-[13px] text-[#0B1526] outline-none transition placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:ring-4 focus:ring-emerald-500/10"
                  />
                </>
              )}
              <input
                type="email"
                required
                placeholder="Email"
                value={authEmail}
                onChange={(e) => setAuthEmail(e.target.value)}
                className="w-full rounded-xl border border-[#E4EAF2] bg-white px-3.5 py-2.5 text-[13px] text-[#0B1526] outline-none transition placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:ring-4 focus:ring-emerald-500/10"
              />
              <input
                type="password"
                required
                minLength={6}
                placeholder="Password (min 6 characters)"
                value={authPassword}
                onChange={(e) => setAuthPassword(e.target.value)}
                className="w-full rounded-xl border border-[#E4EAF2] bg-white px-3.5 py-2.5 text-[13px] text-[#0B1526] outline-none transition placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:ring-4 focus:ring-emerald-500/10"
              />

              {authError && (
                <p
                  role="alert"
                  className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-[12px] leading-relaxed text-rose-800"
                >
                  <TriangleExclamationPoint className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  {authError}
                </p>
              )}

              <button
                type="submit"
                className="mt-1 w-full rounded-xl bg-[#0B1526] px-4 py-2.5 text-[13px] font-semibold text-white shadow-[0_10px_24px_-16px_rgba(11,21,38,0.9)] transition-all duration-200 hover:bg-[#16233b] hover:shadow-[0_14px_28px_-16px_rgba(11,21,38,0.9)] focus:outline-none focus-visible:ring-4 focus-visible:ring-[#0B1526]/15 active:scale-[0.99]"
              >
                {authMode === "login" ? "Sign in to workspace" : "Create account"}
              </button>
            </form>

            <div className="mt-6 rounded-2xl border border-[#E4EAF2] bg-[#F8FAFC] p-3.5">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#5B6B82]">
                <Sparkles className="h-3.5 w-3.5 text-[#0F766E]" />
                Non-production judge demo
              </div>
              <p className="mt-1.5 text-[11.5px] leading-relaxed text-[#5B6B82]">
                Opens the seeded workspace with bays, one verified resident and the
                evaluation drawer.
              </p>
              <button
                type="button"
                onClick={async () => {
                  setAuthError(null);
                  try {
                    const res = await apiFetch<{
                      token: string;
                      user: { user_id: string; name: string; email: string; phone: string };
                    }>("/api/auth/login", {
                      method: "POST",
                      body: JSON.stringify({
                        email: "judge@parkvaani.demo",
                        password: "Judge@123",
                      }),
                    });
                    window.localStorage.setItem("parkvaani_token", res.token);
                    setAuthUser(res.user);
                  } catch (err: unknown) {
                    setAuthError(
                      err instanceof Error ? err.message : "Demo login failed"
                    );
                  }
                }}
                className="mt-2.5 w-full rounded-xl border border-[#CBD5E1] bg-white px-3 py-2 text-[12px] font-semibold text-[#0B1526] transition-all duration-200 hover:border-[#0B1526]/30 hover:bg-white hover:shadow-[0_6px_16px_-12px_rgba(11,21,38,0.6)] active:scale-[0.99]"
              >
                Use judge account · judge@parkvaani.demo
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="relative min-h-screen text-[#0B1526]">
      <LightSlideshow bgContext={bgContext} />

      <div className="mx-auto flex w-full max-w-[1500px]">
        {/* Sidebar */}
        <aside className="sticky top-0 hidden h-screen w-[250px] shrink-0 flex-col justify-between border-r border-[#E4EAF2] bg-white/75 px-4 py-5 backdrop-blur-xl lg:flex">
          <div>
            <div className="flex items-center gap-2.5 px-2">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#0B1526] text-white shadow-[0_10px_20px_-14px_rgba(11,21,38,0.9)]">
                <Car className="h-[18px] w-[18px]" />
              </span>
              <div>
                <p className="text-[14px] font-semibold tracking-tight">ParkVaani</p>
                <p className="text-[10.5px] uppercase tracking-[0.14em] text-[#8294AC]">
                  Parking OS
                </p>
              </div>
            </div>

            <nav aria-label="Workspace sections" className="mt-7 space-y-1">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const isActive = activeNav === item.id;
                return (
                  <a
                    key={item.id}
                    href={`#${item.id}`}
                    onClick={() => setActiveNav(item.id)}
                    aria-current={isActive ? "true" : undefined}
                    className={`group flex items-center gap-2.5 rounded-xl px-3 py-2.5 text-[12.5px] font-medium transition-all duration-200 ${
                      isActive
                        ? "bg-[#0B1526] text-white shadow-[0_12px_24px_-18px_rgba(11,21,38,0.95)]"
                        : "text-[#5B6B82] hover:bg-[#F1F5FA] hover:text-[#0B1526]"
                    }`}
                  >
                    <Icon
                      className={`h-4 w-4 transition-colors ${
                        isActive ? "text-emerald-300" : "text-[#8294AC] group-hover:text-[#0B1526]"
                      }`}
                    />
                    <span className="flex-1">{item.label}</span>
                    {item.id === "bays" && (
                      <span
                        className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold tabular-nums ${
                          isActive ? "bg-white/15 text-white" : "bg-[#EAF0F7] text-[#5B6B82]"
                        }`}
                      >
                        {availableBays}/{slots.length || 8}
                      </span>
                    )}
                  </a>
                );
              })}
            </nav>

            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              className="mt-5 flex w-full items-center gap-2.5 rounded-xl border border-dashed border-[#CBD5E1] px-3 py-2.5 text-[12.5px] font-medium text-[#5B6B82] transition-all duration-200 hover:border-[#0F766E]/40 hover:bg-emerald-50/40 hover:text-[#0B1526]"
            >
              <Gauge className="h-4 w-4 text-[#8294AC]" />
              Judge X-Ray
            </button>
          </div>

          <div className="rounded-2xl border border-[#E4EAF2] bg-[#F8FAFC] p-3.5">
            <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[#8294AC]">
              Pipeline
            </p>
            <dl className="mt-2 space-y-1.5 text-[11px]">
              {[
                ["STT", snapshot?.providers?.stt ?? "browser"],
                ["LLM", snapshot?.providers?.llm ?? "gemini"],
                ["TTS", snapshot?.providers?.tts ?? "browser"],
              ].map(([label, value]) => (
                <div key={label} className="flex items-center justify-between gap-2">
                  <dt className="text-[#8294AC]">{label}</dt>
                  <dd className="truncate font-medium text-[#0B1526]" title={String(value)}>
                    {String(value)}
                  </dd>
                </div>
              ))}
            </dl>
            <div className="mt-3 flex items-center gap-1.5 border-t border-[#E4EAF2] pt-2.5 text-[10.5px] text-[#5B6B82]">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
              Session {SESSION_ID}
            </div>
          </div>
        </aside>

        {/* Main column */}
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-30 border-b border-[#E4EAF2] bg-white/80 backdrop-blur-xl">
            <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3.5 sm:px-6 lg:px-8">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <h1 className="truncate text-[15px] font-semibold tracking-tight">
                    Parking Operations
                  </h1>
                  <span className="hidden items-center gap-1.5 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-emerald-700 ring-1 ring-emerald-200 sm:inline-flex">
                    <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                    Live
                  </span>
                </div>
                <p className="mt-0.5 truncate text-[11.5px] text-[#5B6B82]">
                  Real-time voice agent, bay occupancy and gate activity
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <span className="hidden items-center gap-1.5 rounded-xl border border-[#E4EAF2] bg-white px-3 py-1.5 text-[11.5px] font-medium text-[#5B6B82] md:inline-flex">
                  <ShieldCheck
                    className={`h-3.5 w-3.5 ${
                      snapshot?.session?.verified ? "text-emerald-600" : "text-amber-500"
                    }`}
                  />
                  {snapshot?.session?.verified ? "Verified" : "Unverified"} ·{" "}
                  <span className="text-[#0B1526]">{selectedAccount}</span>
                </span>
                <span className="inline-flex items-center gap-1.5 rounded-xl border border-[#E4EAF2] bg-white px-3 py-1.5 text-[11.5px] font-medium text-[#5B6B82]">
                  <Gauge className="h-3.5 w-3.5 text-[#8294AC]" />
                  {authUser.name}
                </span>
                <button
                  type="button"
                  onClick={() => setDrawerOpen(true)}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[#E4EAF2] bg-white px-3 py-1.5 text-[11.5px] font-semibold text-[#0B1526] transition-all duration-200 hover:border-[#0F766E]/40 hover:bg-emerald-50/40"
                >
                  <Sparkles className="h-3.5 w-3.5 text-[#0F766E]" />
                  Judge X-Ray
                </button>
                <button
                  type="button"
                  onClick={() => void handleResetSession()}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[#E4EAF2] bg-white px-3 py-1.5 text-[11.5px] font-medium text-[#5B6B82] transition-all duration-200 hover:bg-[#F1F5FA] hover:text-[#0B1526]"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Reset
                </button>
                <button
                  type="button"
                  onClick={() => {
                    const token = window.localStorage.getItem("parkvaani_token");
                    if (token) {
                      void fetch("/api/auth/logout", {
                        method: "POST",
                        headers: { Authorization: `Bearer ${token}` },
                      });
                      window.localStorage.removeItem("parkvaani_token");
                    }
                    setAuthUser(null);
                  }}
                  aria-label="Logout"
                  className="inline-flex items-center gap-1.5 rounded-xl p-2 text-[#8294AC] transition-colors duration-200 hover:bg-rose-50 hover:text-rose-600"
                >
                  <LogOut className="h-4 w-4" />
                </button>
              </div>
            </div>

            {/* Mobile section switcher */}
            <div className="pv-scroll flex gap-1.5 overflow-x-auto border-t border-[#EEF2F7] px-4 py-2 lg:hidden">
              {NAV_ITEMS.map((item) => (
                <a
                  key={item.id}
                  href={`#${item.id}`}
                  onClick={() => setActiveNav(item.id)}
                  className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-[11.5px] font-medium transition-colors duration-200 ${
                    activeNav === item.id
                      ? "bg-[#0B1526] text-white"
                      : "bg-[#F1F5FA] text-[#5B6B82]"
                  }`}
                >
                  {item.label}
                </a>
              ))}
            </div>
          </header>

          <main className="flex-1 px-4 py-5 sm:px-6 lg:px-8">
            {/* KPI strip */}
            <section id="overview" className="scroll-mt-24">
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                {[
                  {
                    label: "Bays available",
                    value: isLoading ? "—" : `${availableBays}/${slots.length}`,
                    hint: "Visitor · EV · 2W · 4W",
                    icon: Car,
                    tone: "bg-emerald-50 text-emerald-700 ring-emerald-100",
                    bar: occupancyPct,
                  },
                  {
                    label: "Active reservations",
                    value: isLoading ? "—" : String(appointments.length),
                    hint: confirmedAppt
                      ? `Bay ${confirmedAppt.slot_id} · ${confirmedAppt.vehicle_plate}`
                      : "No confirmed pass yet",
                    icon: Clock,
                    tone: "bg-sky-50 text-sky-700 ring-sky-100",
                    bar: null,
                  },
                  {
                    label: "Avg response",
                    value: isLoading ? "—" : `${metricsSummary?.avg_total_ms ?? 0} ms`,
                    hint: `${metricsSummary?.total_turns ?? 0} turns measured`,
                    icon: Zap,
                    tone: "bg-amber-50 text-amber-700 ring-amber-100",
                    bar: null,
                  },
                  {
                    label: "Session state",
                    value:
                      isLoading
                        ? "—"
                        : snapshot?.session?.verified
                        ? "Verified"
                        : "Unverified",
                    hint: `${wrongReports.length} reports · ${handoffTickets.length} handoffs`,
                    icon: ShieldCheck,
                    tone: "bg-violet-50 text-violet-700 ring-violet-100",
                    bar: null,
                  },
                ].map((kpi, index) => {
                  const Icon = kpi.icon;
                  return (
                    <div
                      key={kpi.label}
                      style={{ animationDelay: `${index * 40}ms` }}
                      className="pv-rise rounded-2xl border border-[#E4EAF2] bg-white p-4 shadow-[0_1px_2px_rgba(11,21,38,0.03),0_16px_32px_-28px_rgba(11,21,38,0.4)] transition-shadow duration-200 hover:shadow-[0_1px_2px_rgba(11,21,38,0.04),0_18px_36px_-24px_rgba(11,21,38,0.35)]"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <p className="text-[10.5px] font-semibold uppercase tracking-[0.12em] text-[#8294AC]">
                          {kpi.label}
                        </p>
                        <span
                          className={`flex h-7 w-7 items-center justify-center rounded-lg ring-1 ${kpi.tone}`}
                        >
                          <Icon className="h-3.5 w-3.5" />
                        </span>
                      </div>
                      <p className="mt-2 text-[22px] font-semibold leading-none tracking-tight tabular-nums">
                        {kpi.value}
                      </p>
                      <p className="mt-1.5 truncate text-[11px] text-[#5B6B82]">{kpi.hint}</p>
                      {typeof kpi.bar === "number" && (
                        <div className="mt-2.5 h-1 w-full overflow-hidden rounded-full bg-[#EEF2F7]">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-emerald-500 to-teal-400 transition-all duration-500"
                            style={{ width: `${kpi.bar}%` }}
                          />
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>

            <div className="mt-5 grid gap-5 xl:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
              {/* LEFT: verification + voice assistant */}
              <div className="flex min-w-0 flex-col gap-5">
                <section className="rounded-2xl border border-[#E4EAF2] bg-white p-4 shadow-[0_1px_2px_rgba(11,21,38,0.03),0_16px_32px_-30px_rgba(11,21,38,0.4)] sm:p-5">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h2 className="text-[13px] font-semibold tracking-tight">
                        Caller verification
                      </h2>
                      <p className="mt-0.5 text-[11px] text-[#5B6B82]">
                        PIN unlocks reschedule, cancel and gate actions
                      </p>
                    </div>
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold ${
                        snapshot?.session?.verified
                          ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200"
                          : "bg-amber-50 text-amber-700 ring-1 ring-amber-200"
                      }`}
                    >
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${
                          snapshot?.session?.verified ? "bg-emerald-500" : "bg-amber-500"
                        }`}
                      />
                      {snapshot?.session?.verified ? "Verified" : "Unverified"} ·{" "}
                      {selectedAccount}
                    </span>
                  </div>

                  <form onSubmit={handleVerifyCaller} className="flex flex-wrap items-center gap-2">
                    <input
                      type="text"
                      value={accountIdInput}
                      onChange={(e) => setAccountIdInput(e.target.value)}
                      placeholder="Resident / visitor ID (e.g. A-402)"
                      aria-label="Resident or Visitor ID"
                      className="min-w-[150px] flex-1 rounded-xl border border-[#E4EAF2] bg-white px-3 py-2 text-[12.5px] text-[#0B1526] outline-none transition placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:ring-4 focus:ring-emerald-500/10"
                    />
                    <input
                      type="password"
                      maxLength={4}
                      value={pinInput}
                      onChange={(e) => setPinInput(e.target.value)}
                      placeholder="4-digit PIN"
                      aria-label="4-digit PIN"
                      className="w-[116px] rounded-xl border border-[#E4EAF2] bg-white px-3 py-2 text-[12.5px] tracking-[0.2em] text-[#0B1526] outline-none transition placeholder:tracking-normal placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:ring-4 focus:ring-emerald-500/10"
                    />
                    <button
                      type="submit"
                      className="rounded-xl bg-[#0B1526] px-4 py-2 text-[12px] font-semibold text-white transition-all duration-200 hover:bg-[#16233b] focus:outline-none focus-visible:ring-4 focus-visible:ring-[#0B1526]/15 active:scale-[0.98]"
                    >
                      Verify caller
                    </button>
                  </form>

                  <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-[10.5px] text-[#8294AC]">
                    <span>
                      Demo PINs · A-402 1948 · B-201 7392 · EMP-104 4821
                    </span>
                    {verifyFeedback && (
                      <span className="font-semibold text-[#0B1526]">{verifyFeedback}</span>
                    )}
                  </div>
                </section>

                <section
                  id="assistant"
                  className="scroll-mt-24 overflow-hidden rounded-2xl border border-[#E4EAF2] bg-white shadow-[0_1px_2px_rgba(11,21,38,0.03),0_20px_44px_-32px_rgba(11,21,38,0.45)]"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#EEF2F7] px-4 py-4 sm:px-5">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#0B1526] text-white">
                          <Mic className="h-4 w-4" />
                        </span>
                        <h2 className="text-[13px] font-semibold tracking-tight">
                          Voice agent
                        </h2>
                      </div>
                      <p className="mt-1 text-[11px] text-[#5B6B82]">
                        English · Hindi · Hinglish, grounded in your parking knowledge base
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <select
                        aria-label="Speech recognition language"
                        value={speechLang}
                        onChange={(e) => setSpeechLang(e.target.value as "en-IN" | "hi-IN")}
                        className="rounded-xl border border-[#E4EAF2] bg-white px-2.5 py-1.5 text-[11.5px] font-medium text-[#0B1526] outline-none transition-colors duration-200 hover:bg-[#F8FAFC] focus:border-[#0F766E] focus:ring-4 focus:ring-emerald-500/10"
                      >
                        <option value="en-IN">EN / Hinglish</option>
                        <option value="hi-IN">हिन्दी</option>
                      </select>
                      <span
                        className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold ring-1 ${STATUS_META[callStatus].chip}`}
                      >
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${STATUS_META[callStatus].dot} ${
                            callStatus === "Listening" || callStatus === "Processing"
                              ? "animate-pulse"
                              : ""
                          }`}
                        />
                        {callStatus}
                      </span>
                    </div>
                  </div>

                  {/* Agent stage */}
                  <div className="flex flex-col gap-4 border-b border-[#EEF2F7] bg-gradient-to-b from-[#FBFDFF] to-white px-4 py-5 sm:flex-row sm:items-center sm:px-5">
                    <div className="relative flex h-[88px] w-[88px] shrink-0 items-center justify-center">
                      <span
                        className={`absolute inset-0 rounded-full transition-colors duration-300 ${
                          callActive ? "bg-emerald-500/10" : "bg-[#F1F5FA]"
                        }`}
                      />
                      {callActive && callStatus === "Listening" && (
                        <span className="pv-pulse absolute inset-3 rounded-full" />
                      )}
                      {callActive && callStatus === "Speaking" && (
                        <span className="absolute inset-3 rounded-full ring-2 ring-sky-300/70" />
                      )}
                      <button
                        type="button"
                        aria-label={callActive ? "End voice call" : "Start voice call"}
                        onClick={callActive ? () => void handleEndCall() : handleStartCall}
                        className={`relative z-10 flex h-14 w-14 items-center justify-center rounded-full text-white shadow-[0_14px_30px_-18px_rgba(11,21,38,0.9)] transition-all duration-200 active:scale-95 ${
                          callActive
                            ? "bg-gradient-to-br from-rose-500 to-rose-600 hover:from-rose-500 hover:to-rose-700"
                            : "bg-gradient-to-br from-[#0B1526] to-[#1c2f4d] hover:to-[#22395c]"
                        }`}
                      >
                        {callActive ? (
                          <PhoneOff className="h-5 w-5" />
                        ) : (
                          <Phone className="h-[18px] w-[18px]" />
                        )}
                      </button>
                    </div>

                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <p className="text-[13px] font-semibold tracking-tight">
                          {STATUS_COPY[callStatus]}
                        </p>
                        {callStatus === "Speaking" && (
                          <span className="pv-wave" aria-hidden="true">
                            <span />
                            <span />
                            <span />
                            <span />
                            <span />
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-[11.5px] leading-relaxed text-[#5B6B82]">
                        {STATUS_HINT[callStatus]}
                      </p>

                      <div className="mt-3 flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={handleStartCall}
                          disabled={callActive}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-[#0B1526] px-3.5 py-2 text-[12px] font-semibold text-white transition-all duration-200 hover:bg-[#16233b] focus:outline-none focus-visible:ring-4 focus-visible:ring-[#0B1526]/15 active:scale-[0.98] disabled:pointer-events-none disabled:opacity-35"
                        >
                          <Phone className="h-3.5 w-3.5" />
                          Start call
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleEndCall()}
                          disabled={!callActive && callStatus === "Ready"}
                          className="inline-flex items-center gap-1.5 rounded-xl border border-[#E4EAF2] bg-white px-3.5 py-2 text-[12px] font-medium text-[#5B6B82] transition-all duration-200 hover:border-[#CBD5E1] hover:bg-[#F8FAFC] hover:text-[#0B1526] active:scale-[0.98] disabled:pointer-events-none disabled:opacity-35"
                        >
                          <PhoneOff className="h-3.5 w-3.5" />
                          End call
                        </button>
                        {!speechSupported && (
                          <span className="inline-flex items-center gap-1.5 rounded-lg bg-[#F1F5FA] px-2 py-1 text-[10.5px] font-medium text-[#5B6B82]">
                            <MicOff className="h-3 w-3" />
                            Browser recognition unavailable
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  {errorBanner && (
                    <div
                      role="alert"
                      className="mx-4 mt-4 flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-[11.5px] leading-relaxed text-rose-900 sm:mx-5"
                    >
                      <TriangleExclamationPoint className="mt-0.5 h-4 w-4 shrink-0 text-rose-500" />
                      <p className="flex-1">{errorBanner}</p>
                      <button
                        type="button"
                        onClick={() => setErrorBanner(null)}
                        aria-label="Dismiss error"
                        className="rounded-md p-0.5 text-rose-500 transition-colors hover:bg-rose-100 hover:text-rose-700"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}

                  {voiceNotice && !errorBanner && (
                    <div className="mx-4 mt-4 flex items-start gap-2.5 rounded-xl border border-sky-200 bg-sky-50 px-3.5 py-2.5 text-[11.5px] leading-relaxed text-sky-900 sm:mx-5">
                      <Activity className="mt-0.5 h-4 w-4 shrink-0 text-sky-500" />
                      <p className="flex-1">{voiceNotice}</p>
                      <button
                        type="button"
                        onClick={() => setVoiceNotice(null)}
                        aria-label="Dismiss notice"
                        className="rounded-md p-0.5 text-sky-500 transition-colors hover:bg-sky-100 hover:text-sky-700"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}

                  {liveInterim && (
                    <div className="mx-4 mt-3 flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50/70 px-3 py-2 text-[11.5px] text-emerald-900 sm:mx-5">
                      <span className="flex h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-500" />
                      <span className="text-[10.5px] font-semibold uppercase tracking-wide text-emerald-700">
                        Hearing
                      </span>
                      <span className="truncate">{liveInterim}</span>
                    </div>
                  )}

                  {/* Transcript */}
                  <div className="pv-scroll mx-4 mt-4 h-[300px] overflow-y-auto rounded-xl border border-[#EEF2F7] bg-[#F8FAFC] p-3 sm:mx-5">
                    {transcript.length === 0 ? (
                      <div className="flex h-full flex-col items-center justify-center gap-2 text-center">
                        <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-white text-[#8294AC] ring-1 ring-[#E4EAF2]">
                          <Mic className="h-4 w-4" />
                        </span>
                        <p className="text-[12px] font-medium text-[#5B6B82]">
                          No conversation yet
                        </p>
                        <p className="max-w-[260px] text-[11px] leading-relaxed text-[#94A3B8]">
                          Start a call and speak, or type below to test the agent without a
                          microphone.
                        </p>
                      </div>
                    ) : (
                      <div className="flex flex-col gap-2.5">
                        {transcript.map((item) => {
                          const isCaller = item.role === "caller";
                          return (
                            <div
                              key={item.id}
                              className={`pv-rise flex ${isCaller ? "justify-end" : "justify-start"}`}
                            >
                              <div
                                className={`max-w-[86%] rounded-xl px-3 py-2 text-[12px] shadow-[0_1px_2px_rgba(11,21,38,0.03)] ${
                                  isCaller
                                    ? "bg-[#0B1526] text-white"
                                    : "border border-[#E4EAF2] bg-white text-[#0B1526]"
                                }`}
                              >
                                <div
                                  className={`mb-1 flex items-center gap-2 text-[10px] font-semibold uppercase tracking-wide ${
                                    isCaller ? "text-white/50" : "text-[#8294AC]"
                                  }`}
                                >
                                  <span>{isCaller ? "Caller" : "ParkVaani"}</span>
                                  <span className="font-normal normal-case tracking-normal">
                                    {item.timestamp}
                                  </span>
                                  {item.interrupted && (
                                    <span className="rounded bg-rose-100 px-1 py-0.5 text-[9px] font-semibold uppercase text-rose-700">
                                      Interrupted
                                    </span>
                                  )}
                                </div>
                                <p className="leading-relaxed">{item.text}</p>
                                {item.meta && (
                                  <p
                                    className={`mt-1 font-mono text-[9.5px] ${
                                      isCaller ? "text-white/40" : "text-[#94A3B8]"
                                    }`}
                                  >
                                    {item.meta}
                                  </p>
                                )}
                              </div>
                            </div>
                          );
                        })}
                        <div ref={transcriptEndRef} />
                      </div>
                    )}
                  </div>

                  <form
                    onSubmit={handleTextSubmit}
                    className="flex items-center gap-2 px-4 py-4 sm:px-5"
                  >
                    <div className="relative flex-1">
                      <input
                        type="text"
                        value={textDraft}
                        onChange={(e) => setTextDraft(e.target.value)}
                        placeholder="Type a message (English or Hinglish)…"
                        aria-label="Message to the voice agent"
                        className="w-full rounded-xl border border-[#E4EAF2] bg-white py-2.5 pl-3.5 pr-10 text-[12.5px] text-[#0B1526] outline-none transition placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:ring-4 focus:ring-emerald-500/10"
                      />
                      <Send className="pointer-events-none absolute right-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#C2CCDA]" />
                    </div>
                    <button
                      type="submit"
                      disabled={isSending || !textDraft.trim()}
                      className="rounded-xl bg-[#0B1526] px-4 py-2.5 text-[12px] font-semibold text-white transition-all duration-200 hover:bg-[#16233b] focus:outline-none focus-visible:ring-4 focus-visible:ring-[#0B1526]/15 active:scale-[0.98] disabled:pointer-events-none disabled:opacity-35"
                    >
                      {isSending ? "Sending…" : "Send"}
                    </button>
                  </form>
                </section>

                {activeGatePass && (
                  <QrGatePass pass={activeGatePass} onShareWhatsApp={handleSharePassWhatsApp} />
                )}
              </div>

              {/* RIGHT: bays, reservations, incidents */}
              <div className="flex min-w-0 flex-col gap-5">
                <section
                  id="bays"
                  className="scroll-mt-24 rounded-2xl border border-[#E4EAF2] bg-white p-4 shadow-[0_1px_2px_rgba(11,21,38,0.03),0_16px_32px_-30px_rgba(11,21,38,0.4)] sm:p-5"
                >
                  <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <h2 className="text-[13px] font-semibold tracking-tight">
                        Live parking bays
                      </h2>
                      <p className="mt-0.5 text-[11px] text-[#5B6B82]">
                        Database state across visitor, EV, 2W and 4W bays
                      </p>
                    </div>
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-700 ring-1 ring-emerald-200">
                      {availableBays} free
                    </span>
                  </div>

                  <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 xl:grid-cols-2 2xl:grid-cols-4">
                    {isLoading
                      ? Array.from({ length: 8 }).map((_, index) => (
                          <div
                            key={`bay-skeleton-${index}`}
                            className="rounded-xl border border-[#EEF2F7] p-3"
                          >
                            <div className="pv-skeleton h-3.5 w-8 rounded" />
                            <div className="pv-skeleton mt-2.5 h-2 w-16 rounded" />
                            <div className="pv-skeleton mt-2 h-2 w-12 rounded" />
                          </div>
                        ))
                      : slots.map((slot) => {
                          const isAvail = slot.status === "available";
                          return (
                            <div
                              key={slot.slot_id}
                              className={`group rounded-xl border p-3 transition-all duration-200 ${
                                isAvail
                                  ? "border-[#E4EAF2] bg-white hover:border-emerald-300 hover:shadow-[0_10px_24px_-20px_rgba(16,185,129,0.9)]"
                                  : "border-[#E9EDF3] bg-[#F8FAFC]"
                              }`}
                            >
                              <div className="flex items-center justify-between">
                                <span className="text-[13px] font-semibold tracking-tight">
                                  {slot.slot_id}
                                </span>
                                <span
                                  className={`h-1.5 w-1.5 rounded-full ${
                                    isAvail ? "bg-emerald-500" : "bg-amber-500"
                                  }`}
                                />
                              </div>
                              <p className="mt-1 text-[10.5px] text-[#8294AC]">
                                {slot.zone} · {slot.slot_type}
                              </p>
                              <p
                                className={`mt-2 truncate rounded-md px-1.5 py-1 font-mono text-[10.5px] ${
                                  slot.vehicle_plate
                                    ? "bg-[#0B1526] text-white"
                                    : "bg-[#F1F5FA] text-[#94A3B8]"
                                }`}
                              >
                                {slot.vehicle_plate || "— free —"}
                              </p>
                            </div>
                          );
                        })}
                  </div>
                </section>

                <section className="rounded-2xl border border-[#E4EAF2] bg-white p-4 shadow-[0_1px_2px_rgba(11,21,38,0.03),0_16px_32px_-30px_rgba(11,21,38,0.4)] sm:p-5">
                  <div className="mb-3 flex items-center justify-between">
                    <h2 className="text-[13px] font-semibold tracking-tight">
                      Active reservations
                    </h2>
                    <span className="rounded-full bg-[#F1F5FA] px-2 py-0.5 text-[10.5px] font-semibold text-[#5B6B82]">
                      {appointments.length} total
                    </span>
                  </div>

                  {appointments.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-[#E4EAF2] bg-[#FBFDFF] px-4 py-6 text-center">
                      <Clock className="mx-auto h-5 w-5 text-[#C2CCDA]" />
                      <p className="mt-2 text-[11.5px] font-medium text-[#5B6B82]">
                        No reservations in this session
                      </p>
                      <p className="mt-0.5 text-[10.5px] text-[#94A3B8]">
                        Ask the agent to book a visitor bay to see it here.
                      </p>
                    </div>
                  ) : (
                    <div className="flex flex-col gap-2">
                      {appointments.map((apt) => (
                        <div
                          key={apt.appointment_id}
                          className="rounded-xl border border-[#E4EAF2] bg-white px-3 py-2.5 transition-colors duration-200 hover:border-[#CBD5E1]"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <span className="rounded-md bg-[#0B1526] px-1.5 py-0.5 text-[10.5px] font-semibold text-white">
                                {apt.slot_id}
                              </span>
                              <span className="font-mono text-[11.5px] font-medium">
                                {apt.vehicle_plate}
                              </span>
                            </div>
                            <span
                              className={`rounded-full px-2 py-0.5 text-[10px] font-semibold capitalize ${
                                apt.status === "confirmed"
                                  ? "bg-emerald-50 text-emerald-700"
                                  : "bg-amber-50 text-amber-700"
                              }`}
                            >
                              {apt.status}
                            </span>
                          </div>
                          <p className="mt-1.5 text-[10.5px] text-[#8294AC]">
                            Host {apt.account_id} · {apt.booking_date} {apt.time_window}
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </section>

                <section
                  id="ops"
                  className="scroll-mt-24 rounded-2xl border border-[#E4EAF2] bg-white p-4 shadow-[0_1px_2px_rgba(11,21,38,0.03),0_16px_32px_-30px_rgba(11,21,38,0.4)] sm:p-5"
                >
                  <div className="mb-3 flex items-center gap-2">
                    <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-amber-50 text-amber-600 ring-1 ring-amber-100">
                      <ShieldCheck className="h-3.5 w-3.5" />
                    </span>
                    <h2 className="text-[13px] font-semibold tracking-tight">
                      Security &amp; handoff
                    </h2>
                  </div>

                  {wrongReports.length === 0 && handoffTickets.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-[#E4EAF2] bg-[#FBFDFF] px-4 py-6 text-center">
                      <ShieldCheck className="mx-auto h-5 w-5 text-[#C2CCDA]" />
                      <p className="mt-2 text-[11.5px] font-medium text-[#5B6B82]">
                        No incidents logged
                      </p>
                      <p className="mt-0.5 text-[10.5px] text-[#94A3B8]">
                        Wrong-parking reports and human handoffs appear here.
                      </p>
                    </div>
                  ) : (
                    <div className="flex flex-col gap-2">
                      {wrongReports.map((rpt) => (
                        <div
                          key={rpt.report_id}
                          className="rounded-xl border border-[#E4EAF2] bg-[#FBFDFF] px-3 py-2.5"
                        >
                          <div className="flex items-center justify-between gap-2 text-[11.5px] font-semibold">
                            <span className="truncate">
                              {rpt.report_id} · Bay {rpt.slot_id}
                            </span>
                            <span className="shrink-0 rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-700">
                              {rpt.status}
                            </span>
                          </div>
                          <p className="mt-1 font-mono text-[10.5px] text-[#5B6B82]">
                            {rpt.offending_plate}
                          </p>
                          <p className="mt-1 text-[11px] leading-relaxed text-[#5B6B82]">
                            {rpt.description}
                          </p>
                        </div>
                      ))}

                      {handoffTickets.map((tkt) => (
                        <div
                          key={tkt.ticket_id}
                          className="rounded-xl border border-[#E4EAF2] bg-[#FBFDFF] px-3 py-2.5"
                        >
                          <div className="flex items-center justify-between gap-2 text-[11.5px] font-semibold">
                            <span className="truncate">{tkt.ticket_id}</span>
                            <span className="shrink-0 rounded-full bg-sky-50 px-2 py-0.5 text-[10px] font-semibold text-sky-700">
                              {tkt.status}
                            </span>
                          </div>
                          <p className="mt-1 text-[10.5px] text-[#8294AC]">
                            Account {tkt.account_id}
                          </p>
                          <p className="mt-1 text-[11px] leading-relaxed text-[#5B6B82]">
                            {tkt.transcript_summary}
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </section>
              </div>
            </div>

            <footer className="mt-6 flex flex-wrap items-center justify-between gap-2 border-t border-[#E4EAF2] py-4 text-[10.5px] text-[#94A3B8]">
              <span>ParkVaani · PS-01 AI Voice Agent demo</span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                Backend session {SESSION_ID}
              </span>
            </footer>
          </main>
        </div>
      </div>

      <JudgeDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        snapshot={snapshot}
        scenarios={scenarios}
        evalResults={evalResults}
        simulateApiTimeout={simulateApiTimeout}
        simulateSlotTaken={simulateSlotTaken}
        repOnline={repOnline}
        isBusy={isSending}
        isRunningSuite={isRunningSuite}
        onToggleApiTimeout={() => setSimulateApiTimeout((v) => !v)}
        onToggleSlotTaken={() => setSimulateSlotTaken((v) => !v)}
        onToggleRepOnline={() => setRepOnline((v) => !v)}
        onRunSingleScenario={(sc) => void handleRunSingleScenario(sc)}
        onRunAllScenarios={() => void handleRunAllScenarios()}
        onResetSession={() => void handleResetSession()}
      />
    </div>
  );
}
