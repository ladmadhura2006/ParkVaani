"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Mic, Phone, PhoneOff } from "lucide-react";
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
  const lastAssistantTextRef = useRef<string>("");
  const speechStartedAtRef = useRef<number>(0);
  const [speechLang, setSpeechLang] = useState<"en-IN" | "hi-IN">("en-IN");
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const vadRafRef = useRef<number | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);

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
        };
        audio.onerror = () => {
          isSpeakingRef.current = false;
          setCallStatus(nextStatus);
        };
        void audio.play().catch(() => {
          isSpeakingRef.current = false;
          setCallStatus(nextStatus);
        });
        return;
      }

      if ("speechSynthesis" in window) {
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.lang = "en-IN";
        utterance.rate = 1.0;
        const voices = window.speechSynthesis.getVoices();
        const inVoice = voices.find(
          (v) => v.lang.includes("IN") || v.name.toLowerCase().includes("india")
        );
        if (inVoice) utterance.voice = inVoice;
        isSpeakingRef.current = true;
        setCallStatus("Speaking");
        utterance.onend = () => {
          isSpeakingRef.current = false;
          setCallStatus(nextStatus);
        };
        utterance.onerror = () => {
          isSpeakingRef.current = false;
          setCallStatus(nextStatus);
        };
        window.speechSynthesis.speak(utterance);
      }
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
        now - lastSentRef.current.at < 1500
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
      cancelAnimationFrame(vadRafRef.current);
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
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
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
      let loudFrames = 0;
      let chunks: BlobPart[] = [];

      const startRecorder = () => {
        if (isRecording || !callActiveRef.current) return;
        chunks = [];
        const recorder = new MediaRecorder(stream, {
          mimeType: MediaRecorder.isTypeSupported("audio/webm")
            ? "audio/webm"
            : undefined,
        });
        recorder.ondataavailable = (ev) => {
          if (ev.data.size > 0) chunks.push(ev.data);
        };
        recorder.onstop = async () => {
          const blob = new Blob(chunks, { type: "audio/webm" });
          chunks = [];
          if (blob.size < 1200 || !callActiveRef.current) return;
          setCallStatus("Processing");
          const form = new FormData();
          form.append("file", blob, "speech.webm");
          form.append("language_code", speechLang);
          try {
            const res = await fetch("/api/stt", { method: "POST", body: form });
            if (res.ok) {
              const stt = (await res.json()) as {
                transcript?: string;
                latency_ms?: number;
              };
              const text = (stt.transcript || "").trim();
              if (text) {
                await sendUtterance(text, {
                  measuredSttMs: stt.latency_ms ?? 0,
                });
                return;
              }
            }
          } catch {
            // fallback to listening
          }
          if (callActiveRef.current && !isSpeakingRef.current) {
            setCallStatus("Listening");
          }
        };
        mediaRecorderRef.current = recorder;
        recorder.start();
        isRecording = true;
        silenceStart = 0;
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

        if (isSpeakingRef.current) {
          if (
            now - speechStartedAtRef.current > 450 &&
            rms > 0.065
          ) {
            loudFrames += 1;
            if (loudFrames >= 2) {
              loudFrames = 0;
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
              startRecorder();
            }
          } else {
            loudFrames = 0;
          }
        } else {
          if (rms > 0.025) {
            silenceStart = 0;
            if (!isRecording) startRecorder();
          } else if (isRecording) {
            if (silenceStart === 0) silenceStart = now;
            if (now - silenceStart > 1600) {
              isRecording = false;
              try {
                mediaRecorderRef.current?.stop();
              } catch {
                // ignore
              }
            }
          }
        }

        vadRafRef.current = requestAnimationFrame(tick);
      };

      setErrorBanner(null);
      if (!isSpeakingRef.current) setCallStatus("Listening");
      vadRafRef.current = requestAnimationFrame(tick);
      return true;
    } catch {
      return false;
    }
  }, [sendUtterance, speechLang, stopSpeechOutput]);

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
      if (errCode === "not-allowed" || errCode === "service-not-allowed") {
        callActiveRef.current = false;
        setCallActive(false);
        setCallStatus("Ready");
        setErrorBanner(
          "Microphone permission denied. Please allow microphone access in your browser or use the text input below."
        );
      } else if (errCode === "audio-capture") {
        callActiveRef.current = false;
        setCallActive(false);
        setCallStatus("Ready");
        setErrorBanner(
          "No microphone detected. Please connect a microphone or use the text input below."
        );
      } else if (errCode === "network") {
        setErrorBanner(
          "Speech recognition network error. Please check your connection or use text input."
        );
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

  const handleStartCall = () => {
    callActiveRef.current = true;
    setCallActive(true);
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
    setTimeout(() => {
      if (!callActiveRef.current) return;
      void startSarvamVadListening().then((started) => {
        if (!started && callActiveRef.current && speechSupported && !recognitionRef.current) {
          startListening();
        }
      });
    }, 2800);
    speakText(greeting, null, null, "Listening");
  };

  const handleEndCall = async () => {
    callActiveRef.current = false;
    stopSarvamVad();
    if (restartTimerRef.current) {
      clearTimeout(restartTimerRef.current);
      restartTimerRef.current = null;
    }
    if (recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // ignore
      }
    }
    stopSpeechOutput();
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
    recognitionRef.current?.stop();
    stopSpeechOutput();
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

  if (!authUser) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F8FAFC] p-6 text-[#0F172A]">
        <div className="w-full max-w-md rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6 shadow-xs">
          <h1 className="text-lg font-semibold text-[#0F172A]">ParkVaani</h1>
          <p className="mt-1 text-xs text-[#475569]">
            Sign in or create an account to access parking bookings, voice assistant, and QR gate passes.
          </p>

          <div className="mt-4 flex gap-2 border-b border-[#E2E8F0] pb-3">
            <button
              type="button"
              onClick={() => {
                setAuthError(null);
                setAuthMode("login");
              }}
              className={`rounded-md px-3 py-1.5 text-xs font-medium ${
                authMode === "login"
                  ? "bg-[#0F172A] text-white"
                  : "border border-[#E2E8F0] bg-[#FFFFFF] text-[#475569]"
              }`}
            >
              Login
            </button>
            <button
              type="button"
              onClick={() => {
                setAuthError(null);
                setAuthMode("register");
              }}
              className={`rounded-md px-3 py-1.5 text-xs font-medium ${
                authMode === "register"
                  ? "bg-[#0F172A] text-white"
                  : "border border-[#E2E8F0] bg-[#FFFFFF] text-[#475569]"
              }`}
            >
              Register
            </button>
          </div>

          <form
            className="mt-4 flex flex-col gap-3"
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
                  placeholder="Full Name"
                  value={authName}
                  onChange={(e) => setAuthName(e.target.value)}
                  className="rounded-md border border-[#E2E8F0] px-3 py-2 text-xs text-[#0F172A]"
                />
                <input
                  type="tel"
                  required
                  placeholder="Phone Number"
                  value={authPhone}
                  onChange={(e) => setAuthPhone(e.target.value)}
                  className="rounded-md border border-[#E2E8F0] px-3 py-2 text-xs text-[#0F172A]"
                />
              </>
            )}
            <input
              type="email"
              required
              placeholder="Email"
              value={authEmail}
              onChange={(e) => setAuthEmail(e.target.value)}
              className="rounded-md border border-[#E2E8F0] px-3 py-2 text-xs text-[#0F172A]"
            />
            <input
              type="password"
              required
              minLength={6}
              placeholder="Password (min 6 chars)"
              value={authPassword}
              onChange={(e) => setAuthPassword(e.target.value)}
              className="rounded-md border border-[#E2E8F0] px-3 py-2 text-xs text-[#0F172A]"
            />
            {authError && <p className="text-xs text-red-600">{authError}</p>}
            <button
              type="submit"
              className="rounded-md bg-[#0F172A] px-4 py-2 text-xs font-medium text-white hover:bg-slate-800"
            >
              {authMode === "login" ? "Login" : "Create Account"}
            </button>
          </form>

          <div className="mt-5 border-t border-[#E2E8F0] pt-4">
            <p className="text-[11px] font-medium text-[#475569]">
              Non-Production Judge Demo Account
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
              className="mt-2 w-full rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2 text-xs font-medium text-[#0F172A] hover:bg-slate-100"
            >
              Try Judge Demo (judge@parkvaani.demo)
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="relative min-h-screen text-[#0F172A]">
      {/* Light-Veil Ambient Background Slideshow */}
      <LightSlideshow bgContext={bgContext} />

      {/* Top Bar */}
      <header className="border-b border-[#E2E8F0] bg-[#FFFFFF]/95">
        <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-4 px-6 py-4">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-[#0F172A]">
              ParkVaani
            </h1>
            <p className="text-xs text-[#475569]">
              Parking Slot &amp; Vehicle Entry Voice Agent
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {authUser ? (
              <>
                <span className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-1.5 text-xs font-medium text-[#0F172A]">
                  {authUser.name} ({authUser.email})
                </span>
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
                  className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#475569] hover:bg-[#F8FAFC]"
                >
                  Logout
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => {
                    setAuthError(null);
                    setAuthMode("login");
                  }}
                  className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
                >
                  Login
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setAuthError(null);
                    setAuthMode("register");
                  }}
                  className="rounded-md bg-[#0F172A] px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
                >
                  Register
                </button>
              </>
            )}
            <button
              type="button"
              onClick={() => void handleResetSession()}
              className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#475569] hover:bg-[#F8FAFC]"
            >
              Reset Session
            </button>
          </div>
        </div>
      </header>

      {errorBanner && (
        <div className="mx-auto mt-4 max-w-[1200px] px-6">
          <div className="rounded-md border border-red-300 bg-red-50 px-4 py-2.5 text-xs text-red-900">
            {errorBanner}
          </div>
        </div>
      )}

      {/* Spacious 2-Column Workspace */}
      <main className="mx-auto grid max-w-[1200px] grid-cols-1 gap-6 px-6 py-6 lg:grid-cols-12">
        {/* LEFT COLUMN */}
        <section className="flex flex-col gap-5 lg:col-span-6">
          {/* Caller Verification */}
          <div className="rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-5">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-[#0F172A]">
                Caller Verification
              </h2>
              <span className="text-xs font-medium text-[#475569]">
                Account: {snapshot?.session?.account_id ?? accountIdInput} &middot;{" "}
                {snapshot?.session?.verified ? (
                  <span className="text-emerald-700">Verified</span>
                ) : (
                  <span className="text-amber-700">Unverified</span>
                )}
              </span>
            </div>

            <form
              onSubmit={handleVerifyCaller}
              className="flex flex-wrap items-center gap-2.5"
            >
              <input
                type="text"
                value={accountIdInput}
                onChange={(e) => setAccountIdInput(e.target.value)}
                placeholder="Resident / Visitor ID (e.g. A-402)"
                aria-label="Resident or Visitor ID"
                className="flex-1 min-w-[140px] rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-xs text-[#0F172A] placeholder:text-[#64748B] focus:border-[#0F172A] focus:outline-none"
              />
              <input
                type="password"
                maxLength={4}
                value={pinInput}
                onChange={(e) => setPinInput(e.target.value)}
                placeholder="4-digit PIN"
                aria-label="4-digit PIN"
                className="w-28 rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-xs text-[#0F172A] placeholder:text-[#64748B] focus:border-[#0F172A] focus:outline-none"
              />
              <button
                type="submit"
                className="rounded-md bg-[#0F172A] px-4 py-2 text-xs font-medium text-white hover:bg-slate-800"
              >
                Verify
              </button>
            </form>

            <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#475569]">
              <span>
                Accounts: A-402 (PIN 1948) &middot; B-201 (PIN 7392) &middot; EMP-104 (PIN 4821)
              </span>
              {verifyFeedback && (
                <span className="font-medium text-[#0F172A]">{verifyFeedback}</span>
              )}
            </div>
          </div>

          {/* Voice Call & Transcript */}
          <div className="flex flex-col rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-5">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E2E8F0] pb-4">
              <div>
                <h2 className="text-sm font-semibold text-[#0F172A]">
                  Voice Call &amp; Live Transcript
                </h2>
                <p className="mt-0.5 text-xs text-[#475569]">
                  English and Hinglish code-switching with instant barge-in
                </p>
              </div>
              <div className="flex items-center gap-2">
                <select
                  aria-label="Speech recognition language"
                  value={speechLang}
                  onChange={(e) => setSpeechLang(e.target.value as "en-IN" | "hi-IN")}
                  className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-xs font-medium text-[#0F172A] transition-colors duration-150 hover:bg-slate-100"
                >
                  <option value="en-IN">EN / Hinglish</option>
                  <option value="hi-IN">Hindi (हिन्दी)</option>
                </select>
                <div className="flex items-center gap-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-1.5 text-xs font-medium text-[#0F172A] transition-colors duration-150">
                <span
                  className={`h-2 w-2 rounded-full ${
                    callStatus === "Listening"
                      ? "bg-emerald-500"
                      : callStatus === "Speaking"
                      ? "bg-blue-500"
                      : callStatus === "Processing"
                      ? "bg-amber-500"
                      : callStatus === "Interrupted"
                      ? "bg-rose-500"
                      : "bg-slate-400"
                  }`}
                />
                <Mic className="h-3.5 w-3.5 text-[#475569]" />
                <span>{callStatus}</span>
              </div>
              </div>
            </div>

            <div className="mt-4 flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                onClick={handleStartCall}
                disabled={callActive}
                className="inline-flex items-center gap-1.5 rounded-md bg-[#0F172A] px-4 py-2 text-xs font-medium text-white shadow-xs transition-colors duration-150 hover:bg-slate-800 disabled:opacity-40"
              >
                <Phone className="h-3.5 w-3.5" />
                Start Call
              </button>

              <button
                type="button"
                onClick={() => void handleEndCall()}
                disabled={!callActive && callStatus === "Ready"}
                className="inline-flex items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-4 py-2 text-xs font-medium text-[#475569] shadow-xs transition-colors duration-150 hover:bg-[#F8FAFC] hover:text-[#0F172A] disabled:opacity-40"
              >
                <PhoneOff className="h-3.5 w-3.5" />
                End Call
              </button>
            </div>

            {liveInterim && (
              <div className="mt-3 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 text-xs text-[#475569]">
                Hearing: {liveInterim}
              </div>
            )}

            <div className="mt-4 flex h-[300px] flex-col gap-3 overflow-y-auto rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-4">
              {transcript.length === 0 ? (
                <p className="text-xs text-[#475569]">
                  Click &ldquo;Start Call&rdquo; or type below to start a live parking session.
                </p>
              ) : (
                transcript.map((item) => (
                  <div
                    key={item.id}
                    className={`rounded-md border p-3 text-xs ${
                      item.role === "caller"
                        ? "ml-8 border-[#CBD5E1] bg-[#FFFFFF] text-[#0F172A]"
                        : "mr-8 border-[#E2E8F0] bg-[#FFFFFF] text-[#0F172A]"
                    }`}
                  >
                    <div className="mb-1 flex items-center justify-between text-[11px] text-[#475569]">
                      <span className="font-semibold text-[#0F172A]">
                        {item.role === "caller" ? "Caller" : "ParkVaani"}
                        {item.interrupted && (
                          <span className="ml-2 text-red-700">[Interrupted]</span>
                        )}
                      </span>
                      <span>{item.timestamp}</span>
                    </div>
                    <p className="leading-relaxed">{item.text}</p>
                    {item.meta && (
                      <div className="mt-1.5 text-[10px] text-[#64748B]">
                        {item.meta}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>

            <form onSubmit={handleTextSubmit} className="mt-4 flex gap-2.5">
              <input
                type="text"
                value={textDraft}
                onChange={(e) => setTextDraft(e.target.value)}
                placeholder="Fallback text input (English or Hinglish)..."
                className="flex-1 rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-xs text-[#0F172A] placeholder:text-[#64748B] focus:border-[#0F172A] focus:outline-none"
              />
              <button
                type="submit"
                disabled={isSending || !textDraft.trim()}
                className="rounded-md bg-[#0F172A] px-4 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {isSending ? "Sending..." : "Send"}
              </button>
            </form>
          </div>

          {/* Digital QR Gate Pass Card (appears only after real confirmed booking) */}
          {activeGatePass && (
            <QrGatePass
              pass={activeGatePass}
              onShareWhatsApp={handleSharePassWhatsApp}
            />
          )}
        </section>

        {/* RIGHT COLUMN */}
        <section className="flex flex-col gap-5 lg:col-span-6">
          {/* Live Parking Bay Grid */}
          <div className="rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-5">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <h2 className="text-sm font-semibold text-[#0F172A]">
                  Live Parking Bays (A1–B4)
                </h2>
                <p className="text-xs text-[#475569]">
                  Real-time database state across Visitor, EV, 2W &amp; 4W bays
                </p>
              </div>
              <span className="text-xs font-medium text-[#475569]">
                {slots.filter((s) => s.status === "available").length} /{" "}
                {slots.length} Available
              </span>
            </div>

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {slots.map((slot) => {
                const isAvail = slot.status === "available";
                return (
                  <div
                    key={slot.slot_id}
                    className={`rounded-md border p-3 ${
                      isAvail
                        ? "border-[#E2E8F0] bg-[#FFFFFF]"
                        : "border-[#CBD5E1] bg-[#F8FAFC]"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-semibold text-[#0F172A]">
                        {slot.slot_id}
                      </span>
                      <span
                        className={`text-[11px] font-medium ${
                          isAvail ? "text-emerald-700" : "text-amber-700"
                        }`}
                      >
                        {isAvail ? "Available" : "Occupied"}
                      </span>
                    </div>
                    <div className="mt-1 text-[11px] text-[#475569]">
                      {slot.zone} &middot; {slot.slot_type}
                    </div>
                    <div className="mt-1.5 font-mono text-[11px] text-[#0F172A]">
                      {slot.vehicle_plate || "—"}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Active Reservations */}
          <div className="rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-5">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-[#0F172A]">
                Active Reservations
              </h2>
              <span className="text-xs text-[#475569]">
                {appointments.length} total
              </span>
            </div>

            {appointments.length === 0 ? (
              <p className="text-xs text-[#475569]">
                No reservations created in this session yet.
              </p>
            ) : (
              <div className="flex flex-col gap-2">
                {appointments.map((apt) => (
                  <div
                    key={apt.appointment_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2.5 text-xs"
                  >
                    <div>
                      <span className="font-semibold text-[#0F172A]">
                        Bay {apt.slot_id}
                      </span>{" "}
                      &middot;{" "}
                      <span className="font-mono">{apt.vehicle_plate}</span>{" "}
                      &middot;{" "}
                      <span className="text-[#475569]">
                        Host {apt.account_id} ({apt.booking_date} {apt.time_window})
                      </span>
                    </div>
                    <span className="font-mono text-[11px] text-[#0F172A]">
                      {apt.status}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Wrong-Parking Reports & Human Handoff Tickets */}
          <div className="rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-5">
            <h2 className="mb-3 text-sm font-semibold text-[#0F172A]">
              Wrong-Parking Reports &amp; Handoffs
            </h2>

            {wrongReports.length === 0 && handoffTickets.length === 0 ? (
              <p className="text-xs text-[#475569]">
                No incidents or handoff tickets logged yet.
              </p>
            ) : (
              <div className="flex flex-col gap-2.5 text-xs">
                {wrongReports.map((rpt) => (
                  <div
                    key={rpt.report_id}
                    className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3"
                  >
                    <div className="flex items-center justify-between font-medium text-[#0F172A]">
                      <span>
                        {rpt.report_id} &middot; Bay {rpt.slot_id} (
                        {rpt.offending_plate})
                      </span>
                      <span className="text-[#475569]">{rpt.status}</span>
                    </div>
                    <p className="mt-1 text-[#475569]">{rpt.description}</p>
                  </div>
                ))}

                {handoffTickets.map((tkt) => (
                  <div
                    key={tkt.ticket_id}
                    className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3"
                  >
                    <div className="flex items-center justify-between font-medium text-[#0F172A]">
                      <span>
                        {tkt.ticket_id} &middot; {tkt.status}
                      </span>
                      <span className="text-[#475569]">
                        Account {tkt.account_id}
                      </span>
                    </div>
                    <p className="mt-1 text-[#475569]">
                      {tkt.transcript_summary}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      </main>

              {!authUser && authMode && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/25 p-4">
                  <div className="w-full max-w-sm rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-5 shadow-sm">
                    <div className="flex items-center justify-between">
                      <h2 className="text-sm font-semibold text-[#0F172A]">
                        {authMode === "login" ? "Login to ParkVaani" : "Create Account"}
                      </h2>
                      <button
                        type="button"
                        onClick={() => setAuthMode("login")}
                        className="text-xs text-[#475569] hover:text-[#0F172A]"
                      >
                        Close
                      </button>
                    </div>
                    <form
                      className="mt-4 flex flex-col gap-3"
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
                          setAuthMode("login");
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
                            placeholder="Full Name"
                            value={authName}
                            onChange={(e) => setAuthName(e.target.value)}
                            className="rounded-md border border-[#E2E8F0] px-3 py-2 text-xs text-[#0F172A]"
                          />
                          <input
                            type="tel"
                            required
                            placeholder="Phone Number"
                            value={authPhone}
                            onChange={(e) => setAuthPhone(e.target.value)}
                            className="rounded-md border border-[#E2E8F0] px-3 py-2 text-xs text-[#0F172A]"
                          />
                        </>
                      )}
                      <input
                        type="email"
                        required
                        placeholder="Email"
                        value={authEmail}
                        onChange={(e) => setAuthEmail(e.target.value)}
                        className="rounded-md border border-[#E2E8F0] px-3 py-2 text-xs text-[#0F172A]"
                      />
                      <input
                        type="password"
                        required
                        minLength={6}
                        placeholder="Password (min 6 chars)"
                        value={authPassword}
                        onChange={(e) => setAuthPassword(e.target.value)}
                        className="rounded-md border border-[#E2E8F0] px-3 py-2 text-xs text-[#0F172A]"
                      />
                      {authError && (
                        <p className="text-xs text-red-600">{authError}</p>
                      )}
                      <button
                        type="submit"
                        className="rounded-md bg-[#0F172A] px-4 py-2 text-xs font-medium text-white hover:bg-slate-800"
                      >
                        {authMode === "login" ? "Login" : "Register"}
                      </button>
                    </form>
                  </div>
                </div>
              )}
    </div>
  );
}
