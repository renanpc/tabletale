import { useEffect, useRef, useState } from "react";
import {applyOutput} from '../devices';

function toneWav(): Blob {
  const rate = 24000, count = rate * 0.45;
  const view = new DataView(new ArrayBuffer(44 + count * 2));
  const text = (offset: number, value: string) => [...value].forEach((c, i) => view.setUint8(offset + i, c.charCodeAt(0)));
  text(0, "RIFF"); view.setUint32(4, 36 + count * 2, true); text(8, "WAVE"); text(12, "fmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, rate, true); view.setUint32(28, rate * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  text(36, "data"); view.setUint32(40, count * 2, true);
  for (let i = 0; i < count; i++) {
    const fade = Math.min(1, i / 500, (count - i) / 500);
    view.setInt16(44 + i * 2, Math.sin(2 * Math.PI * 440 * i / rate) * fade * 4500, true);
  }
  return new Blob([view.buffer], { type: "audio/wav" });
}

export function AudioLab() {
  const audio = useRef<HTMLAudioElement>(null);
  const url = useRef<string | null>(null);
  const [status, setStatus] = useState("No sound plays until you ask.");
  const [source, setSource] = useState<string>();
  useEffect(() => {
    const player = audio.current;
    return () => {
      player?.pause();
      if (url.current) URL.revokeObjectURL(url.current);
    };
  }, []);
  const preview = async (blob: Blob, label: string) => {
    audio.current?.pause();
    if (url.current) URL.revokeObjectURL(url.current);
    url.current = URL.createObjectURL(blob);
    setSource(url.current);
    setStatus(label);
    if (audio.current) {
      audio.current.src = url.current;
      try { await applyOutput(audio.current);await audio.current.play(); setStatus(label + " Playing."); }
      catch { setStatus(label + " Press Play below to listen."); }
    }
  };
  return <section className="audio-lab panel" aria-labelledby="audio-heading">
    <div className="small-label">SOUND CHECK</div><h2 id="audio-heading">Make sure you're heard.</h2>
    <p className="muted">Check your output with a quiet test tone, or preview a reference recording locally. No microphone or AI model is started.</p>
    <div className="audio-actions"><button className="primary" onClick={() => void preview(toneWav(), "Local test tone ready.")}>Play test tone</button>
      <label className="file-button">Preview reference<input type="file" accept="audio/*" aria-label="Preview reference recording" onChange={e => {
        const file = e.target.files?.[0];
        if (file && file.size <= 25 * 1024 * 1024) void preview(file, "Reference preview ready (not saved).");
        else setStatus("Choose an audio file smaller than 25 MB.");
      }} /></label></div>
    <audio ref={audio} src={source} controls hidden={!source} aria-label="Local audio preview" onError={() => setStatus("Cannot play this audio. Try a WAV recording or check the browser output.")} />
    <p className="field-hint" role="status">{status}</p>
    <p className="field-hint">Use the Character voice tab for saved references and synthesized speech tests.</p>
  </section>;
}

