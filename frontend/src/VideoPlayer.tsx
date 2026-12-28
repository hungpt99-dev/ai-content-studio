import { useRef, useState, useEffect } from "react";

function fmt(s: number) {
  if (!Number.isFinite(s)) return "0:00";
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return `${m}:${String(sec).padStart(2, "0")}`;
}

export function VideoPlayer({ src, title, compact = false, autoPlay = false, onEnded }: { src: string; title?: string; compact?: boolean; autoPlay?: boolean; onEnded?: () => void }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const [playing, setPlaying] = useState(false);
  const [progress, setProgress] = useState(0);
  const [duration, setDuration] = useState(0);
  const [volume, setVolume] = useState(1);
  const [rate, setRate] = useState(1);
  const [showRate, setShowRate] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setProgress(0); setDuration(0); setError(null);
  }, [src]);

  const toggle = () => {
    const v = videoRef.current;
    if (!v) return;
    if (v.paused) { v.play().catch(() => setError("Playback failed")); } else v.pause();
  };

  const onTime = () => {
    const v = videoRef.current;
    if (!v) return;
    setProgress(v.currentTime / (v.duration || 1));
    setDuration(v.duration || 0);
  };

  const seek = (e: React.ChangeEvent<HTMLInputElement>) => {
    const v = videoRef.current;
    if (!v) return;
    const t = Number(e.target.value) * (v.duration || 0);
    v.currentTime = t;
    setProgress(Number(e.target.value));
  };

  const toggleFull = () => {
    if (document.fullscreenElement && wrapRef.current) document.exitFullscreen();
    else wrapRef.current?.requestFullscreen?.();
  };

  return (
    <div ref={wrapRef} className={`relative overflow-hidden rounded-xl2 bg-black ${compact ? "" : "aspect-video"}`}>
      <video
        ref={videoRef}
        src={src}
        className="h-full w-full"
        playsInline
        preload="metadata"
        autoPlay={autoPlay}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onTimeUpdate={onTime}
        onLoadedMetadata={onTime}
        onEnded={() => { setPlaying(false); onEnded?.(); }}
        onError={() => setError("This video could not be loaded.")}
      />
      {error && <div className="absolute inset-0 flex items-center justify-center bg-black/70 p-4 text-center text-sm text-white">{error}</div>}
      {!compact && (
        <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/85 via-black/40 to-transparent p-3 pt-10 text-white">
          <input
            type="range" min={0} max={1} step={0.001} value={progress}
            onChange={seek}
            aria-label="Seek"
            className="w-full accent-teal-500"
          />
          <div className="mt-1 flex items-center gap-2 text-xs">
            <button onClick={toggle} className="rounded-md p-1 hover:bg-white/15" aria-label={playing ? "Pause" : "Play"}>
              {playing ? "❚❚" : "▶"}
            </button>
            <span className="tabular-nums">{fmt(videoRef.current?.currentTime || 0)} / {fmt(duration)}</span>
            <div className="ml-auto flex items-center gap-2">
              <input
                type="range" min={0} max={1} step={0.01} value={volume}
                onChange={(e) => { const v = Number(e.target.value); setVolume(v); if (videoRef.current) { videoRef.current.volume = v; videoRef.current.muted = v === 0; } }}
                aria-label="Volume" className="w-16 accent-teal-500"
              />
              <div className="relative">
                <button onClick={() => setShowRate((s) => !s)} className="rounded-md px-1.5 py-0.5 text-xs hover:bg-white/15">{rate}×</button>
                {showRate && (
                  <div className="absolute bottom-7 right-0 flex flex-col rounded-lg bg-neutral-900/95 p-1 text-xs shadow-lg">
                    {[0.5, 0.75, 1, 1.25, 1.5, 2].map((r) => (
                      <button key={r} onClick={() => { setRate(r); if (videoRef.current) videoRef.current.playbackRate = r; setShowRate(false); }}
                        className={`rounded px-2 py-1 text-left ${r === rate ? "bg-white/15" : ""}`}>{r}×</button>
                    ))}
                  </div>
                )}
              </div>
              <button onClick={toggleFull} className="rounded-md p-1 hover:bg-white/15" aria-label="Fullscreen">⛶</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
